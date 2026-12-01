"""Scanner (SPEC §7.1): turn raw readings into per-inverter deviation measures.

Two references for "expected":
- peer median: median of the OTHER inverters of the same model at the same 15 minutes.
  Catches single-inverter problems; blind to anything that hits the whole site equally.
- site model: clear-sky irradiance × each inverter's recent performance factor `k`.
  Catches site-wide drops (curtailment, site faults, clouds). The same model fed the MEASURED
  irradiance (`dev_irr`) tells weather apart: if output still matches the measured sun, it was clouds (SPEC §7.2).

Data visibility: a reading stamped `ts` is visible at simulated time `now` if ts <= now.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

import config
from generator import physics

TS_FMT = "%Y-%m-%d %H:%M"
SLOTS_PER_HOUR = 4


@dataclass
class Scan:
    now: str
    latest_ts: str
    frame: pd.DataFrame   # one row per (ts, inverter)
    site: pd.DataFrame    # one row per ts: irr, clear_sky, irr_ratio, frac_site_dev


def _model_kw(irr: pd.Series, module: pd.Series) -> pd.Series:
    """Unclipped AC estimate of a clean, new inverter (k = 1)."""
    return irr / 1000 * config.INVERTER_DC_KWP * (1 - physics.TEMP_COEFF * (module - 25)) * physics.INVERTER_EFF


def _peer_medians(r: pd.DataFrame) -> pd.DataFrame:
    """Leave-one-out median of same-model inverters, per (ts, inverter)."""
    out = []
    for model in ("A", "B"):
        p = r[r.model == model].pivot(index="ts", columns="inverter_id", values="ac_kw")
        for inv in p.columns:
            out.append(pd.DataFrame({"ts": p.index, "inverter_id": inv,
                                     "peer_median": p.drop(columns=inv).median(axis=1).to_numpy()}))
    return pd.concat(out, ignore_index=True)


def scan(conn, now: str, lookback_days: int = config.SCAN_LOOKBACK_DAYS) -> Scan:
    start = (pd.Timestamp(now).normalize() - pd.Timedelta(days=lookback_days)).strftime(TS_FMT)
    r = pd.read_sql(
        "SELECT r.ts, r.inverter_id, r.ac_kw, r.error_code, i.model FROM readings r "
        "JOIN inverters i ON i.id = r.inverter_id WHERE r.ts >= ? AND r.ts <= ?",
        conn, params=(start, now))
    s = pd.read_sql(
        "SELECT ts, irradiance_wm2 AS irr, module_temp_c AS module FROM site_sensors WHERE ts >= ? AND ts <= ?",
        conn, params=(start, now))
    s["clear_sky"] = physics.clear_sky_ghi(pd.DatetimeIndex(pd.to_datetime(s.ts)))

    f = r.merge(s, on="ts").merge(_peer_medians(r), on=["ts", "inverter_id"])
    f = f.sort_values(["inverter_id", "ts"]).reset_index(drop=True)

    # --- peer comparison
    f["dev_peer"] = ((f.peer_median - f.ac_kw) / f.peer_median).where(f.peer_median > 0, 0.0)
    f["loss_ils"] = (f.peer_median - f.ac_kw).clip(lower=0) * 0.25 * config.PRICE_ILS_PER_KWH
    f["zero"] = (f.ac_kw <= 0) & (f.irr >= config.ZERO_OUTPUT_MIN_IRRADIANCE) & (f.peer_median > 0)
    flag = (f.dev_peer >= config.DEVIATION_THRESHOLD) & (f.irr >= config.MIN_IRRADIANCE_WM2) & ~f.zero
    run_id = ((flag != flag.shift()) | (f.inverter_id != f.inverter_id.shift())).cumsum()
    run_len = flag.groupby(run_id).transform("size")
    f["flag"] = flag
    f["sustained"] = flag & (run_len >= config.MIN_DEVIATION_MINUTES // 15)

    # --- site model: k = recent median of actual / clean-model, from previous days only
    f["model_kw"] = _model_kw(f.irr, f.module)
    today = now[:10]
    cal = f[(f.ts < today) & (f.irr >= config.MIN_IRRADIANCE_WM2)
            & (f.ac_kw > 0) & (f.ac_kw < 0.98 * config.INVERTER_AC_KW)]
    k = (cal.ac_kw / cal.model_kw).groupby(cal.inverter_id).median()
    f["k"] = f.inverter_id.map(k).fillna(k.median() if len(k) else 0.95)
    f["exp_irr"] = (f.k * f.model_kw).clip(upper=config.INVERTER_AC_KW)               # given measured sun
    f["exp_cs"] = (f.k * _model_kw(f.clear_sky, f.module)).clip(upper=config.INVERTER_AC_KW)  # given clear sky
    f["dev_site"] = ((f.exp_cs - f.ac_kw) / f.exp_cs).where(f.clear_sky >= config.MIN_IRRADIANCE_WM2, 0.0)
    f["dev_irr"] = ((f.exp_irr - f.ac_kw) / f.exp_irr).where(f.exp_irr > 0, 0.0)

    site = (f.assign(site_dev=f.dev_site >= config.DEVIATION_THRESHOLD)
             .groupby("ts").agg(irr=("irr", "first"), clear_sky=("clear_sky", "first"),
                                frac_site_dev=("site_dev", "mean")))
    site["irr_ratio"] = (site.irr / site.clear_sky).where(site.clear_sky >= config.MIN_IRRADIANCE_WM2)
    return Scan(now=now, latest_ts=f.ts.max(), frame=f, site=site)


def last_hour(scan: Scan) -> pd.DataFrame:
    cutoff = (pd.Timestamp(scan.latest_ts) - pd.Timedelta(minutes=45)).strftime(TS_FMT)
    return scan.frame[scan.frame.ts >= cutoff]
