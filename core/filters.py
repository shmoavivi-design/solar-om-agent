"""False-alarm filter (SPEC §7.2): decide what KIND of deviation this is before any rule runs.

Order:
1. >= 80% of inverters below the site model now → site-level event:
   active curtailment order matching the cap → curtailment; irradiance dropped too → clouds;
   otherwise → a shared site problem.
2. 3–6 adjacent inverters deviating together, rest fine → if lesson L-02 is active, suspect the sensor.
3. Otherwise single inverters go on to the rules: those at zero now, and those with a partial drop.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import config
from core.scanner import Scan, last_hour


@dataclass
class FilterResult:
    site_cause: str | None = None          # 'curtailment' | 'clouds' | 'site_level' | None
    curtailment_order: dict | None = None
    trips: list[dict] = field(default_factory=list)       # inverters at zero now
    partial: list[str] = field(default_factory=list)      # inverters with sustained partial drop (last hour)
    sensor_cluster: list[str] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)    # Hebrew, for the audit log


def _active_order(conn, ts: str) -> dict | None:
    row = conn.execute("SELECT * FROM curtailment_orders WHERE start_ts <= ? AND end_ts > ? "
                       "ORDER BY start_ts DESC LIMIT 1", (ts, ts)).fetchone()
    return dict(row) if row else None


def _lesson_active(conn, lesson_id: str) -> bool:
    row = conn.execute("SELECT status FROM lessons WHERE id = ?", (lesson_id,)).fetchone()
    return bool(row and row["status"] == "active")


def _adjacent_runs(ids: list[str]) -> list[list[str]]:
    nums = sorted(int(i.split("-")[1]) for i in ids)
    runs, cur = [], []
    for n in nums:
        if cur and n != cur[-1] + 1:
            runs.append(cur)
            cur = []
        cur.append(n)
    if cur:
        runs.append(cur)
    return [[f"INV-{n:02d}" for n in r] for r in runs]


def classify(conn, scan: Scan) -> FilterResult:
    res = FilterResult()
    now_ts = scan.latest_ts
    site_now = scan.site.loc[now_ts]

    # 1. site-wide
    if site_now.frac_site_dev >= config.SITE_WIDE_FRACTION:
        latest = scan.frame[scan.frame.ts == now_ts]
        order = _active_order(conn, now_ts)
        cap_kw = config.INVERTER_AC_KW * order["limit_pct"] / 100 if order else None
        res.reasoning.append(f"{site_now.frac_site_dev:.0%} מהממירים מתחת לצפוי — חריגה ברמת אתר")
        if order and (latest.ac_kw <= cap_kw * 1.02).mean() >= config.SITE_WIDE_FRACTION:
            res.site_cause, res.curtailment_order = "curtailment", order
            res.reasoning.append(f"נבדק מחבר מנהל הרשת: הוראה {order['id']} פעילה, תקרה {order['limit_pct']:.0f}%")
        elif (latest.dev_irr < config.DEVIATION_THRESHOLD).mean() >= config.SITE_WIDE_FRACTION:
            # Output still matches what the MEASURED irradiance predicts → the sun dropped, not the site.
            res.site_cause = "clouds"
            res.reasoning.append(f"הקרינה ירדה ל-{site_now.irr_ratio:.0%} משמיים בהירים והייצור תואם לה — מזג אוויר")
        else:
            res.site_cause = "site_level"
            res.reasoning.append("קרינה תקינה ואין הוראת הגבלה — בעיה משותפת לאתר")
        return res

    # Inverters at zero right now (SPEC §7.1: zero output with irradiance >= 200).
    latest = scan.frame[scan.frame.ts == now_ts]
    for _, row in latest[latest.zero].iterrows():
        inv_rows = scan.frame[scan.frame.inverter_id == row.inverter_id]
        nonzero = inv_rows[~inv_rows.zero & (inv_rows.ts < now_ts)]
        since = inv_rows[inv_rows.ts > nonzero.ts.max()].ts.min() if len(nonzero) else inv_rows.ts.min()
        res.trips.append(dict(inverter_id=row.inverter_id, since=since, error_code=row.error_code,
                              loss_ils_per_hour=float(row.peer_median * config.PRICE_ILS_PER_KWH)))

    # Partial sustained drop within the last hour.
    lh = last_hour(scan)
    tripped = {t["inverter_id"] for t in res.trips}
    partial = sorted(set(lh[lh.sustained].inverter_id) - tripped)

    # 2. adjacent cluster
    lo, hi = config.SENSOR_CLUSTER_SIZE
    deviating = sorted(set(partial) | tripped)
    runs = _adjacent_runs(deviating) if deviating else []
    if len(runs) == 1 and lo <= len(runs[0]) <= hi:
        if _lesson_active(conn, "L-02"):
            res.sensor_cluster = runs[0]
            res.reasoning.append(f"{len(runs[0])} ממירים סמוכים חורגים יחד, השאר תקינים — לפי לקח L-02 חשד לחיישן")
            return res
        res.reasoning.append("קבוצת ממירים סמוכים חורגת יחד; לקח L-02 לא פעיל — כל ממיר נבדק בנפרד")

    # 3. single inverters
    res.partial = partial
    if res.trips:
        res.reasoning.append("ממיר בודד בייצור 0, השכנים מאותו דגם תקינים, אין הגבלה")
    if partial:
        res.reasoning.append(f"ירידה חלקית מתמשכת: {', '.join(partial)}")
    if not res.reasoning:
        res.reasoning.append("אין חריגות")
    return res


def order_summary(conn, scan: Scan, order: dict) -> dict:
    """Energy not produced during a curtailment order (site model given measured irradiance)."""
    f = scan.frame
    w = f[(f.ts >= order["start_ts"]) & (f.ts < order["end_ts"])]
    kwh = float((w.exp_irr - w.ac_kw).clip(lower=0).sum() * 0.25)
    return dict(order_id=order["id"], start_ts=order["start_ts"], end_ts=order["end_ts"],
                limit_pct=order["limit_pct"], lost_mwh=kwh / 1000, lost_ils=kwh * config.PRICE_ILS_PER_KWH)


def orders_ended(conn, after: str, until: str) -> list[dict]:
    rows = conn.execute("SELECT * FROM curtailment_orders WHERE end_ts > ? AND end_ts <= ? ORDER BY end_ts",
                        (after, until)).fetchall()
    return [dict(r) for r in rows]
