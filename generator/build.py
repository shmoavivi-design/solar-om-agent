"""Build data/baseline.db (SPEC §6). Run: python -m generator.build"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config
from core.db import connect, create_schema
from generator import history, physics
from generator.manual import MANUAL_SECTIONS

MODEL_INFO = {
    "A": dict(model_name="SunVert A-2500", manufacturer="SunVert (בדיוני)"),
    "B": dict(model_name="PowerGrid B-2500", manufacturer="PowerGrid (בדיוני)"),
}
PLAN_SOILING_ALLOWANCE = 0.99   # the plan assumes "normal" soiling
PLAN_AVAILABILITY = 0.995
PLAN_BASELINE_DATE = "2026-01-01"  # the annual plan is re-baselined to each inverter's level at year start


def inverter_rows() -> list[dict]:
    rows = []
    for inv in config.MODEL_A_IDS + config.MODEL_B_IDS:
        m = "A" if inv in config.MODEL_A_IDS else "B"
        install = physics.INSTALL_DATES[m]
        rows.append(dict(
            id=inv, model=m, **MODEL_INFO[m], ac_kw=config.INVERTER_AC_KW, dc_kwp=config.INVERTER_DC_KWP,
            install_date=install, warranty_end=str(int(install[:4]) + 5) + install[4:],
            expected_degradation_pct_per_year=physics.DEGRADATION_SPEC[m] * 100,
        ))
    return rows


def model_of(inv: str) -> str:
    return "A" if inv in config.MODEL_A_IDS else "B"


def build_readings(rng, w: physics.Weather, ts: pd.DatetimeIndex):
    """Return readings DataFrame and per-inverter clean expected output (kW)."""
    soil = physics.soiling_factor(ts)
    frames, expected = [], {}
    for inv in config.MODEL_A_IDS + config.MODEL_B_IDS:
        m = model_of(inv)
        mismatch = rng.normal(1.0, 0.004)
        factor = soil * physics.degradation_factor(m, ts, actual=True) * mismatch
        ac = physics.ac_power(w.irradiance, w.module, factor)
        ac = np.clip(ac * (1 + rng.normal(0, 0.01, len(ts))), 0, config.INVERTER_AC_KW)
        ac[w.irradiance < 5] = 0.0
        expected[inv] = physics.ac_power(w.irradiance, w.module, physics.degradation_factor(m, ts, actual=False))
        frames.append(pd.DataFrame({
            "ts": ts.strftime("%Y-%m-%d %H:%M"), "inverter_id": inv, "ac_kw": ac,
            "status": "ok", "error_code": None,
        }))
    df = pd.concat(frames, ignore_index=True)
    return df, expected


def apply_historical_faults(df: pd.DataFrame, w: physics.Weather) -> None:
    module_by_ts = pd.Series(w.module, index=w.ts.strftime("%Y-%m-%d %H:%M"))
    for f in history.HISTORICAL_FAULTS:
        mask = (df.inverter_id == f["inverter"]) & (df.ts >= f["start"]) & (df.ts < f["end"])
        if f["kind"] == "zero":
            mask &= df.ac_kw > 0
            df.loc[mask, ["ac_kw", "status", "error_code"]] = [0.0, "fault", f["error_code"]]
        elif f["kind"] == "drop":
            df.loc[mask, "ac_kw"] *= 1 - f["pct"]
        elif f["kind"] == "derate":
            hot = df.ts.map(module_by_ts) > f["thr_c"]
            df.loc[mask & hot, "ac_kw"] *= 1 - f["pct"]
            df.loc[mask & hot, "status"] = "derating"


def apply_curtailments(df: pd.DataFrame) -> None:
    for _id, start, end, pct in history.CURTAILMENT_ORDERS:
        cap = config.INVERTER_AC_KW * pct / 100
        mask = (df.ts >= start) & (df.ts < end) & (df.ac_kw > cap)
        df.loc[mask, ["ac_kw", "status"]] = [cap, "curtailed"]


def build_plan(rng) -> tuple[list[tuple], list[tuple]]:
    ts = physics.timestamps("2026-04-01", "2026-07-31")
    irr, module = physics.typical_weather(ts)
    total = np.zeros(len(ts))
    for inv in config.MODEL_A_IDS + config.MODEL_B_IDS:
        m = model_of(inv)
        base = physics.degradation_factor(m, pd.DatetimeIndex([PLAN_BASELINE_DATE]), actual=True)[0]
        years = (ts - pd.Timestamp(PLAN_BASELINE_DATE)).days.to_numpy() / 365.25
        factor = (base - physics.DEGRADATION_SPEC[m] * years) * PLAN_SOILING_ALLOWANCE * PLAN_AVAILABILITY
        total += physics.ac_power(irr, module, factor)
    s = pd.DataFrame({"mwh": total * 0.25 / 1000, "irr": irr * 0.25 / 1000}, index=ts)
    daily = s.resample("D").sum()
    monthly = s.resample("MS").sum()
    plan_m = [(d.strftime("%Y-%m"), round(r.mwh, 1), round(r.irr, 1)) for d, r in monthly.iterrows()]
    plan_d = [(d.strftime("%Y-%m-%d"), round(r.mwh, 2)) for d, r in daily.iterrows()]
    return plan_m, plan_d


def daily_summary(df: pd.DataFrame, expected: dict, w: physics.Weather) -> pd.DataFrame:
    ts_str = w.ts.strftime("%Y-%m-%d %H:%M")
    exp = pd.concat(
        [pd.DataFrame({"ts": ts_str, "inverter_id": inv, "exp_kw": v}) for inv, v in expected.items()],
        ignore_index=True,
    )
    irr = pd.Series(w.irradiance, index=ts_str)
    d = df.merge(exp, on=["ts", "inverter_id"])
    d["date"] = d.ts.str[:10]
    d["daylight"] = d.ts.map(irr) >= 50
    d["producing"] = d.daylight & (d.ac_kw > 0)
    g = d.groupby(["date", "inverter_id"])
    out = pd.DataFrame({
        "actual_kwh": g.ac_kw.sum() * 0.25,
        "expected_kwh": g.exp_kw.sum() * 0.25,
        "availability": g.producing.sum() / g.daylight.sum().clip(lower=1),
    }).reset_index()
    out["pr"] = out.actual_kwh / out.expected_kwh.clip(lower=1)
    return out[["date", "inverter_id", "actual_kwh", "expected_kwh", "pr", "availability"]].round(4)


def weather_rows(w: physics.Weather) -> list[tuple]:
    rows = []
    for date, r in w.daily.iterrows():
        rain = 8.5 if date == physics.LAST_RAIN_DATE else 0.0
        cloud = 85 if date == physics.LAST_RAIN_DATE else r.cloud_cover_pct
        rows.append((date, float(r.max_temp_c), float(cloud), rain, int(r.dust_event), int(date > config.DATA_END)))
    return rows


def params_rows() -> list[tuple]:
    p = [
        ("price_ils_per_kwh", config.PRICE_ILS_PER_KWH, "מחיר חשמל (מכרז 2020)", 1),
        ("cleaning_cost_ils", config.CLEANING_COST_ILS, "עלות ניקוי אתר מלא", 1),
        ("tech_visit_cost_ils", config.TECH_VISIT_COST_ILS, "עלות ביקור טכנאי", 1),
        ("deviation_threshold", config.DEVIATION_THRESHOLD, "סף חריגה מחציון השכנים", 1),
        ("min_deviation_minutes", config.MIN_DEVIATION_MINUTES, "משך מינימלי לחריגה", 1),
        ("min_irradiance_wm2", config.MIN_IRRADIANCE_WM2, "קרינה מינימלית לבדיקה", 1),
        ("watchlist_agent_trigger_ils", config.WATCHLIST_AGENT_TRIGGER_ILS, "סף הפסד מצטבר להפעלת חקירה", 1),
        ("escalation_nbd_business_days", config.ESCALATION_NBD_BUSINESS_DAYS,
         "הסלמה: 'יום העבודה הבא' פתוח יותר מ-N ימי עבודה; 'עכשיו' — לא טופל עד סוף היום", 1),
        ("degradation_spec_pct_per_year", 0.5, "בלאי צפוי לפי מפרט", 1),
        ("plan_soiling_allowance", PLAN_SOILING_ALLOWANCE, "הפסד אבק שהתכנון מניח", 1),
    ]
    return [(k, str(v), d, a) for k, v, d, a in p]


def build(path=config.BASELINE_DB) -> None:
    rng = np.random.default_rng(config.RANDOM_SEED)
    config.DATA_DIR.mkdir(exist_ok=True)
    if path.exists():
        path.unlink()

    # Weather over a wider window (history from 1.4 for "last rain"; forecast to 26.7).
    w_all = physics.make_weather(rng, physics.timestamps("2026-04-01", "2026-07-26"))
    in_window = (w_all.ts >= pd.Timestamp(config.DATA_START)) & (w_all.ts < pd.Timestamp(config.DATA_END) + pd.Timedelta(days=1))
    w = physics.Weather(w_all.ts[in_window], w_all.irradiance[in_window], w_all.ambient[in_window],
                        w_all.module[in_window], w_all.daily)

    df, expected = build_readings(rng, w, w.ts)
    apply_historical_faults(df, w)
    apply_curtailments(df)
    df["ac_kw"] = df.ac_kw.round(1)
    summary = daily_summary(df, expected, w)
    plan_m, plan_d = build_plan(rng)

    with connect(path) as conn:
        create_schema(conn)
        conn.execute("INSERT INTO site VALUES (?,?,?,?,?)", (
            config.SITE_ID, config.SITE_NAME, config.SITE_LAT, config.SITE_LON,
            config.N_INVERTERS * config.INVERTER_AC_KW / 1000))
        conn.executemany(
            "INSERT INTO inverters VALUES (:id,:model,:model_name,:manufacturer,:ac_kw,:dc_kwp,"
            ":install_date,:warranty_end,:expected_degradation_pct_per_year)", inverter_rows())
        df.to_sql("readings", conn, if_exists="append", index=False)
        pd.DataFrame({
            "ts": w.ts.strftime("%Y-%m-%d %H:%M"), "irradiance_wm2": w.irradiance,
            "ambient_temp_c": w.ambient, "module_temp_c": w.module,
        }).to_sql("site_sensors", conn, if_exists="append", index=False)
        summary.to_sql("daily_summary", conn, if_exists="append", index=False)
        conn.executemany("INSERT INTO weather_daily VALUES (?,?,?,?,?,?)", weather_rows(w_all))
        conn.executemany("INSERT INTO production_plan VALUES (?,?,?)", plan_m)
        conn.executemany("INSERT INTO production_plan_daily VALUES (?,?)", plan_d)

        cols = ["id", "inverter_id", "detected_at", "detected_by", "symptom", "fault_type", "urgency", "status",
                "dispatched_at", "closed_at", "technician_notes", "root_cause_actual", "loss_ils",
                "error_code", "briefing_json", "manager_notes"]
        conn.executemany(
            f"INSERT INTO incidents ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
            [tuple(i.get(c) for c in cols) for i in history.INCIDENTS])

        site_pr = summary.groupby("date").apply(lambda g: g.actual_kwh.sum() / g.expected_kwh.sum())
        for n, d in enumerate(physics.CLEANING_DATES, start=1):
            before = (pd.Timestamp(d) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            after = (pd.Timestamp(d) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            conn.execute("INSERT INTO cleaning_events VALUES (?,?,?,?,?,?)", (
                f"CLN-{n:03d}", d, "אתר מלא", config.CLEANING_COST_ILS,
                round(float(site_pr[before]), 4), round(float(site_pr[after]), 4)))

        conn.executemany("INSERT INTO curtailment_orders VALUES (?,?,?,?,?)",
                         [(*o, history.CURTAILMENT_SOURCE) for o in history.CURTAILMENT_ORDERS])
        conn.executemany("INSERT INTO manual_sections VALUES (:id,:model,:title,:keywords,:body)", MANUAL_SECTIONS)
        conn.executemany(
            "INSERT INTO audit_log (ts, wall_ts, component, action, incident_id, details_json, duration_ms) "
            "VALUES (?,?,?,?,?,?,?)", history.AUDIT_HISTORY)
        conn.executemany("INSERT INTO feedback VALUES (?,?,?,?,?,?,?)", history.FEEDBACK)
        conn.executemany(
            "INSERT INTO lessons VALUES (:id,:pattern,:lesson,:based_on,:status,:created_at,:approved_at)",
            history.LESSONS)
        conn.executemany("INSERT INTO params VALUES (?,?,?,?)", params_rows())

        # Loss for week incidents that have readings, computed from data (not hand-written).
        for inc_id, inv, start, end in [("INC-0037", "INV-16", "2026-07-05 08:00", config.WEEKLY_REPORT_DATE),
                                        ("INC-0038", "INV-21", "2026-07-03 08:00", "2026-07-09 10:00"),
                                        ("INC-0039", "INV-05", "2026-07-09 11:30", "2026-07-09 13:00")]:
            conn.execute("UPDATE incidents SET loss_ils = ? WHERE id = ?",
                         (round(peer_loss_ils(df, inv, start, end)), inc_id))
    print(f"built {path} — {len(df):,} readings, {len(summary):,} daily rows")


def peer_loss_ils(df: pd.DataFrame, inv: str, start: str, end: str) -> float:
    """Loss vs. the median of same-model peers over [start, end)."""
    peers = config.MODEL_A_IDS if model_of(inv) == "A" else config.MODEL_B_IDS
    w = df[(df.ts >= start) & (df.ts < end) & df.inverter_id.isin(peers)]
    p = w.pivot(index="ts", columns="inverter_id", values="ac_kw")
    med = p.drop(columns=inv).median(axis=1)
    return float((med - p[inv]).clip(lower=0).sum() * 0.25 * config.PRICE_ILS_PER_KWH)


if __name__ == "__main__":
    build()
