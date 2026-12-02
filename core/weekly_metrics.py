"""Weekly report metrics (SPEC §9.2). Code computes every number; the weekly agent only interprets.

Each metric: {value, unit, description, section}. Sections: plan, faults, cleaning, degradation, system.
Also returns `tables` (incident rows, lesson candidates) for the agent and the UI.

Method (all from data the site really has — readings, irradiance, daily summaries, records):
- expected_kwh (daily_summary) = what a clean inverter with datasheet degradation makes under the MEASURED sun.
- Gap from plan (month to date) = plan − actual, split into:
    curtailment  = energy the site model expected during grid orders but wasn't produced   (not ours)
    faults       = loss vs same-model peer median while an inverter deviated (sustained/zero) (ours)
    soiling      = loss from the site PR dropping below its level right after the last cleaning,
                   beyond the 1% soiling the plan already assumes                               (ours)
    weather      = the rest: less sun / more heat than the typical year the plan assumes   (not ours)
- Soiling rate = slope of the "clean-equivalent" site PR since the last cleaning (faults and
  curtailment added back), used for the cleaning break-even and end-of-month forecasts.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

import config
from core import escalation, filters, scanner

PLAN_SOILING_ALLOWANCE = 0.01      # the plan assumes 1% "normal" soiling (generator/build.py)
CLEANING_LEAD_DAYS = 2             # "clean now" = cleaning done 2 days after the report


def _m(value, unit: str, description: str, section: str) -> dict:
    v = round(float(value), 3) if isinstance(value, (int, float, np.floating, np.integer)) else value
    return {"value": v, "unit": unit, "description": description, "section": section}


def _days(start: str, end: str) -> list[str]:
    return [d.strftime("%Y-%m-%d") for d in pd.date_range(start, end)]


def site_daily(conn, start: str, end: str) -> pd.DataFrame:
    """Per-day site actual/expected (kWh) plus fault and curtailment losses (kWh)."""
    ds = pd.read_sql("SELECT date, SUM(actual_kwh) actual, SUM(expected_kwh) expected FROM daily_summary "
                     "WHERE date BETWEEN ? AND ? GROUP BY date", conn, params=(start, end)).set_index("date")
    # Peer-loss of deviating inverters and curtailment energy, from the scanner over the whole window.
    span = (pd.Timestamp(end) - pd.Timestamp(start)).days + 1
    sc = scanner.scan(conn, f"{end} 23:45", lookback_days=span)
    f = sc.frame[sc.frame.ts >= start].copy()
    f["date"] = f.ts.str[:10]
    fault_kwh = f[f.sustained | f.zero].groupby("date").loss_ils.sum() / config.PRICE_ILS_PER_KWH
    curt = []
    for o in conn.execute("SELECT * FROM curtailment_orders WHERE start_ts BETWEEN ? AND ?",
                          (start, f"{end} 23:59")).fetchall():
        s = filters.order_summary(conn, sc, dict(o))
        curt.append((o["start_ts"][:10], s["lost_mwh"] * 1000))
    curt_kwh = pd.Series(dict(curt)).groupby(level=0).sum() if curt else pd.Series(dtype=float)
    ds["fault_kwh"] = fault_kwh.reindex(ds.index).fillna(0)
    ds["curtail_kwh"] = curt_kwh.reindex(ds.index).fillna(0)
    ds["pr"] = ds.actual / ds.expected
    ds["pr_clean"] = (ds.actual + ds.fault_kwh + ds.curtail_kwh) / ds.expected   # soiling (+ weather noise) only
    return ds


def cleaning_payback_days(cost_ils: float, expected_kwh_per_day: float, pr_clean: float, pr_dirty: float,
                          price_ils_per_kwh: float) -> int | None:
    """Days after cleaning until the extra production pays for it, assuming no rain. Cleaning lifts the PR from
    `pr_dirty` (where it would be without cleaning) to `pr_clean`; afterwards both paths lose PR at the same
    soiling rate, so the daily gain stays constant: expected kWh × (pr_clean − pr_dirty) × price.
    None when cleaning would not raise production."""
    gain = expected_kwh_per_day * (pr_clean - pr_dirty) * price_ils_per_kwh
    if gain <= 0:
        return None
    return math.ceil(cost_ils / gain)


def compute(conn, week_start: str = config.WEEKLY_WEEK_START, report_date: str = config.WEEKLY_REPORT_DATE) -> dict:
    week_end = (pd.Timestamp(week_start) + pd.Timedelta(days=6)).strftime("%Y-%m-%d")
    last_day = (pd.Timestamp(report_date) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")   # data through yesterday
    month_start = report_date[:8] + "01"
    month_end = (pd.Timestamp(month_start) + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d")
    m: dict[str, dict] = {}
    tables: dict[str, list] = {}

    cleaning = conn.execute("SELECT * FROM cleaning_events WHERE date <= ? ORDER BY date DESC LIMIT 1",
                            (last_day,)).fetchone()
    hist_start = min(cleaning["date"], month_start)
    ds = site_daily(conn, hist_start, last_day)

    # ---------------------------------------------------------------- cleaning / soiling
    since = ds.loc[ds.index > cleaning["date"]]
    x = np.arange(len(since))
    slope, intercept = np.polyfit(x, since.pr_clean.to_numpy(), 1)          # PR per day
    pr_now = intercept + slope * (len(since) - 1)
    pr_ref = float(cleaning["pr_after"])
    soil_kwh = (since.expected * (pr_ref - since.pr_clean).clip(lower=0))
    cum_soil_ils = float(soil_kwh.sum() * config.PRICE_ILS_PER_KWH)
    exp_daily = float(ds.expected.tail(7).mean())
    # project forward until the cumulative soiling loss crosses the cleaning cost
    cum, d, pr = cum_soil_ils, 0, pr_now
    while cum < config.CLEANING_COST_ILS and d < 120:
        d += 1
        pr = pr_now + slope * d
        cum += exp_daily * max(0.0, pr_ref - pr) * config.PRICE_ILS_PER_KWH
    breakeven = (pd.Timestamp(report_date) + pd.Timedelta(days=d - 1)).strftime("%Y-%m-%d")
    rain = conn.execute("SELECT COALESCE(SUM(rain_mm),0) r, COUNT(*) n FROM weather_daily WHERE date BETWEEN ? AND ?",
                        (report_date, (pd.Timestamp(report_date) + pd.Timedelta(days=14)).strftime("%Y-%m-%d"))).fetchone()
    storm = conn.execute("SELECT date FROM weather_daily WHERE dust_event = 1 AND date > ? AND date <= ?",
                         (cleaning["date"], last_day)).fetchone()
    S = "cleaning"
    m["last_cleaning_date"] = _m(cleaning["date"], "תאריך", "הניקוי האחרון", S)
    m["days_since_cleaning"] = _m(len(since), "ימים", "ימים מאז הניקוי האחרון", S)
    m["pr_after_cleaning"] = _m(pr_ref * 100, "%", "PR של האתר מיד אחרי הניקוי האחרון", S)
    m["pr_now"] = _m(pr_now * 100, "%", "PR של האתר היום (בלי השפעת תקלות והגבלות)", S)
    m["soiling_rate_pct_per_day"] = _m(-slope * 100, "%", "קצב ירידת ה-PR מאבק (נקודות אחוז ליום)", S)
    m["soiling_loss_since_cleaning_ils"] = _m(cum_soil_ils, "₪", "הפסד מצטבר מאבק מאז הניקוי האחרון", S)
    m["soiling_loss_per_day_now_ils"] = _m(exp_daily * (pr_ref - pr_now) * config.PRICE_ILS_PER_KWH, "₪/יום",
                                           "הפסד יומי מאבק בקצב הנוכחי", S)
    m["cleaning_cost_ils"] = _m(config.CLEANING_COST_ILS, "₪", "עלות ניקוי אתר מלא (הנחה)", S)
    m["cleaning_cost_remaining_ils"] = _m(config.CLEANING_COST_ILS - cum_soil_ils, "₪",
                                          "כמה חסר עד שההפסד המצטבר ישווה לעלות הניקוי", S)
    m["days_to_breakeven"] = _m(d, "ימים", "בעוד כמה ימים ההפסד המצטבר יעבור את עלות הניקוי (בקצב הנוכחי)", S)
    m["breakeven_date"] = _m(breakeven, "תאריך", "התאריך הצפוי שבו ההפסד יעבור את עלות הניקוי", S)
    m["rain_forecast_mm"] = _m(rain["r"], "מ\"מ", "גשם צפוי בשבועיים הקרובים", S)
    m["dust_storm_date"] = _m(storm["date"] if storm else "—", "תאריך", "סופת אבק מאז הניקוי", S)

    # ---------------------------------------------------------------- plan (month to date)
    mtd = ds.loc[month_start:last_day]
    plan_d = pd.read_sql("SELECT date, planned_mwh FROM production_plan_daily WHERE date BETWEEN ? AND ?",
                         conn, params=(month_start, month_end)).set_index("date").planned_mwh
    P = float(plan_d.loc[month_start:last_day].sum()) * 1000
    A = float(mtd.actual.sum())
    C = float(mtd.curtail_kwh.sum())
    F = float(mtd.fault_kwh.sum())
    soil_mtd = float((mtd.expected * ((pr_ref - mtd.pr_clean).clip(lower=0) - PLAN_SOILING_ALLOWANCE).clip(lower=0)).sum())
    gap = P - A
    W = gap - C - F - soil_mtd
    P_ = "plan"
    pct = lambda kwh: kwh / P * 100  # noqa: E731
    m["mtd_plan_mwh"] = _m(P / 1000, "MWh", "תכנון מתחילת החודש עד אתמול", P_)
    m["mtd_actual_mwh"] = _m(A / 1000, "MWh", "ייצור בפועל מתחילת החודש עד אתמול", P_)
    m["gap_total_pct"] = _m(pct(gap), "%", "הפער מהתכנון מתחילת החודש", P_)
    m["gap_total_mwh"] = _m(gap / 1000, "MWh", "הפער מהתכנון מתחילת החודש", P_)
    m["gap_total_ils"] = _m(gap * config.PRICE_ILS_PER_KWH, "₪", "הפער מהתכנון מתחילת החודש, בכסף", P_)
    m["gap_weather_pct"] = _m(pct(W), "%", "חלק הפער ממזג אוויר (פחות שמש / יותר חום מהשנה הטיפוסית) — לא בשליטה", P_)
    m["gap_curtailment_pct"] = _m(pct(C), "%", "חלק הפער מהגבלות רשת — לא בשליטה", P_)
    m["gap_faults_pct"] = _m(pct(F), "%", "חלק הפער מתקלות ממירים — בשליטה", P_)
    m["gap_soiling_pct"] = _m(pct(soil_mtd), "%", "חלק הפער מאבק מעבר למה שהתכנון מניח — בשליטה", P_)
    m["gap_uncontrollable_pct"] = _m(pct(W + C), "%", "סך הפער שלא בשליטתנו (מזג אוויר + הגבלות)", P_)
    m["gap_controllable_pct"] = _m(pct(F + soil_mtd), "%", "סך הפער שבשליטתנו (תקלות + אבק)", P_)
    m["gap_uncontrollable_share_pct"] = _m((W + C) / gap * 100 if gap > 0 else 0, "%",
                                           "איזה חלק מהפער לא בשליטתנו", P_)

    # end-of-month forecast with / without cleaning
    rest = plan_d.loc[report_date:month_end] * 1000
    ratio_now = float((mtd.actual + mtd.fault_kwh + mtd.curtail_kwh).tail(7).sum() / (plan_d.loc[
        mtd.index[-7]:last_day].sum() * 1000))
    clean_day = CLEANING_LEAD_DAYS
    no_clean, with_clean = 0.0, 0.0
    fc_rows = []
    for i, (day, p) in enumerate(rest.items()):
        r_no = ratio_now * (pr_now + slope * (i + 1)) / pr_now
        r_cl = r_no if i < clean_day else ratio_now * (pr_ref + slope * (i - clean_day)) / pr_now
        no_clean += p * r_no
        with_clean += p * r_cl
        fc_rows.append({"date": day, "plan_mwh": p / 1000, "no_cleaning_mwh": p * r_no / 1000,
                        "with_cleaning_mwh": p * r_cl / 1000})
    P_month = float(plan_d.sum()) * 1000
    eom_no, eom_cl = A + no_clean, A + with_clean
    m["eom_plan_mwh"] = _m(P_month / 1000, "MWh", "תכנון לכל החודש", P_)
    m["eom_forecast_no_cleaning_mwh"] = _m(eom_no / 1000, "MWh", "תחזית לסוף החודש בלי ניקוי", P_)
    m["eom_forecast_with_cleaning_mwh"] = _m(eom_cl / 1000, "MWh", "תחזית לסוף החודש עם ניקוי בימים הקרובים", P_)
    m["eom_gap_no_cleaning_pct"] = _m((P_month - eom_no) / P_month * 100, "%", "פער צפוי מהתכנון בסוף החודש בלי ניקוי", P_)
    m["eom_gap_with_cleaning_pct"] = _m((P_month - eom_cl) / P_month * 100, "%", "פער צפוי מהתכנון בסוף החודש עם ניקוי", P_)
    m["cleaning_benefit_mwh"] = _m((eom_cl - eom_no) / 1000, "MWh", "תוספת ייצור עד סוף החודש אם מנקים עכשיו", P_)
    m["cleaning_benefit_ils"] = _m((eom_cl - eom_no) * config.PRICE_ILS_PER_KWH, "₪",
                                   "שווי התוספת עד סוף החודש אם מנקים עכשיו", P_)
    # Same two paths as the forecast: with cleaning the PR returns to its after-cleaning level and dust builds up
    # again from zero at the same rate as before; without it the PR keeps falling. Their gap is constant.
    pr_at_cleaning = pr_now + slope * (clean_day + 1)
    m["cleaning_payback_days"] = _m(cleaning_payback_days(config.CLEANING_COST_ILS, exp_daily, pr_ref, pr_at_cleaning,
                                                          config.PRICE_ILS_PER_KWH), "ימים",
                                    "תוך כמה ימים מהניקוי התוספת בייצור מחזירה את עלות הניקוי (בהנחה שאין גשם)",
                                    S)
    tables["forecast"] = fc_rows
    # cumulative month-to-date vs plan (the report's one chart)
    plan_cum = plan_d.cumsum()
    act = (mtd.actual / 1000).cumsum()
    tables["cumulative"] = [{"date": d, "plan_mwh": float(plan_cum[d]),
                             "actual_mwh": float(act[d]) if d in act.index else None} for d in plan_d.index]

    # ---------------------------------------------------------------- faults (this week)
    Fs = "faults"
    inc = [dict(r) for r in conn.execute(
        "SELECT id, inverter_id, detected_at, detected_by, symptom, fault_type, urgency, status, closed_at, loss_ils, "
        "manager_notes "
        "FROM incidents WHERE (detected_at BETWEEN ? AND ?) OR (closed_at BETWEEN ? AND ?) OR status != 'closed' "
        "ORDER BY detected_at", (week_start, f"{week_end} 23:59", week_start, f"{week_end} 23:59"))]
    for r in inc:
        r["duration_h"] = round((pd.Timestamp(r["closed_at"]) - pd.Timestamp(r["detected_at"])).total_seconds() / 3600, 1) \
            if r["closed_at"] else None
    tables["week_incidents"] = inc
    opened = [r for r in inc if week_start <= r["detected_at"][:10] <= week_end]
    closed = [r for r in inc if r["closed_at"] and week_start <= r["closed_at"][:10] <= week_end]
    open_now = [r for r in inc if r["status"] != "closed"]
    m["incidents_opened_week"] = _m(len(opened), "תקלות", "תקלות שנפתחו השבוע", Fs)
    m["incidents_closed_week"] = _m(len(closed), "תקלות", "תקלות שנסגרו השבוע", Fs)
    m["incidents_open_now"] = _m(len(open_now), "תקלות", "תקלות פתוחות כרגע", Fs)
    m["faults_loss_week_ils"] = _m(sum((r["loss_ils"] or 0) for r in closed + open_now), "₪",
                                   "הפסד מתקלות שנסגרו השבוע או פתוחות", Fs)
    m["watchlist_count"] = _m(conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0], "ממירים",
                              "ממירים במעקב כרגע", Fs)
    esc = escalation.find(conn, f"{report_date} 08:00")
    tables["escalations"] = esc
    m["escalations_count"] = _m(len(esc), "תקלות", "תקלות פתוחות שחורגות מזמן הטיפול של רמת הדחיפות (התראה לראש המחלקה)", Fs)
    if esc:
        e = esc[0]
        m["escalated_incident_id"] = _m(e["id"], "מזהה", f"התקלה שחורגת מזמן הטיפול ({e['inverter_id']})", Fs)
        m["escalated_incident_days_open"] = _m(e["days_open"], "ימים", f"{e['id']}: ימים מאז הפתיחה, בלי טכנאי", Fs)
        m["escalated_incident_business_days"] = _m(e["business_days_open"], "ימי עבודה",
                                                   f"{e['id']}: ימי עבודה מאז הפתיחה (הסף: "
                                                   f"{config.ESCALATION_NBD_BUSINESS_DAYS})", Fs)
        m["escalated_incident_loss_ils"] = _m(e["loss_ils"], "₪", f"{e['id']}: הפסד מצטבר מאז הפתיחה", Fs)
        m["escalated_incident_loss_per_day_ils"] = _m(e["loss_ils"] / max(1, e["days_open"]), "₪",
                                                      f"{e['id']}: כמה עולה כל יום נוסף בלי תיקון (ממוצע)", Fs)
    rec = conn.execute(
        "SELECT inverter_id, fault_type, COUNT(*) n, MIN(detected_at) first, MAX(detected_at) last, "
        "GROUP_CONCAT(id) ids FROM incidents WHERE inverter_id IS NOT NULL AND detected_at >= ? AND detected_at < ? "
        "GROUP BY inverter_id, fault_type HAVING n >= 2",
        ((pd.Timestamp(report_date) - pd.Timedelta(days=90)).strftime("%Y-%m-%d"), report_date)).fetchall()
    tables["recurring"] = [dict(r) for r in rec]
    for r in rec:
        key = f"{r['inverter_id'].lower().replace('-', '')}_{r['fault_type']}_incidents_90d"
        days = (pd.Timestamp(r["last"]) - pd.Timestamp(r["first"])).days
        m[key] = _m(r["n"], "תקלות", f"{r['inverter_id']}: תקלות {r['fault_type']} ב-90 הימים האחרונים ({r['ids']})", Fs)
        m[key.replace("_incidents_90d", "_days_between")] = _m(days, "ימים",
                                                                f"{r['inverter_id']}: ימים בין התקלה הראשונה לאחרונה", Fs)

    # ---------------------------------------------------------------- degradation
    D = "degradation"
    # Healthy inverters only: an inverter-day more than 5% below its model's median is a fault day, not wear
    # (e.g. INV-16's blown fuse, INC-0037) — it must not look like the whole model wearing out.
    dm = pd.read_sql("SELECT d.date, i.model, d.actual_kwh / d.expected_kwh AS pr FROM daily_summary d "
                     "JOIN inverters i ON i.id = d.inverter_id WHERE d.date <= ? AND d.expected_kwh > 0",
                     conn, params=(last_day,))
    med = dm.groupby(["date", "model"]).pr.transform("median")
    healthy = dm[dm.pr >= med * (1 - config.DEVIATION_THRESHOLD)]           # drop inverter-days with a fault
    p = healthy.groupby(["date", "model"]).pr.mean().unstack("model")
    rel = (p.B / p.A).to_numpy()            # soiling and weather hit both models equally → cancel out
    # first two weeks vs last two weeks: a ~0.4% change over 3 months is too small for a noisy daily slope
    n = 14
    span_years = (len(rel) - n) / 365.25
    b_excess = (rel[:n].mean() - rel[-n:].mean()) / span_years * 100
    spec = float(conn.execute("SELECT expected_degradation_pct_per_year FROM inverters WHERE model='B' LIMIT 1").fetchone()[0])
    m["degradation_spec_pct_per_year"] = _m(spec, "%", "בלאי שנתי לפי מפרט (שני הדגמים)", D)
    m["degradation_b_excess_pct_per_year"] = _m(b_excess, "%", "בלאי שנתי עודף של דגם B מעבר לדגם A (3 חודשים)", D)
    m["degradation_b_estimated_pct_per_year"] = _m(spec + b_excess, "%", "הערכת הבלאי השנתי בפועל של דגם B", D)
    m["degradation_b_vs_spec_ratio"] = _m((spec + b_excess) / spec, "×", "פי כמה דגם B מתבלה מהר מהמפרט", D)
    m["degradation_b_vs_a_gap_pct"] = _m((1 - rel[-7:].mean()) * 100, "%", "כמה דגם B נמוך מדגם A כרגע (יחסית למפרט)", D)
    m["degradation_period_days"] = _m(len(rel), "ימים", "תקופת המדידה", D)

    # ---------------------------------------------------------------- system
    Y = "system"
    aud = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    wk = (week_start, f"{week_end} 23:59")
    by = dict(conn.execute("SELECT detected_by, COUNT(*) FROM incidents WHERE detected_at BETWEEN ? AND ? "
                           "GROUP BY detected_by", wk).fetchall())
    m["cases_closed_by_rules_week"] = _m(by.get("rule", 0), "מקרים", "מקרים שזוהו וטופלו בכללי קוד השבוע", Y)
    m["cases_to_agent_week"] = _m(by.get("agent", 0), "מקרים", "מקרים שהגיעו לסוכן החקירה השבוע", Y)
    m["curtailments_week"] = _m(aud("SELECT COUNT(*) FROM curtailment_orders WHERE start_ts BETWEEN ? AND ?", *wk),
                                "הוראות", "הוראות הגבלת רשת השבוע (סוננו בלי סוכן)", Y)
    rej = conn.execute("SELECT ts, details_json FROM audit_log WHERE component='validator' AND action='rejected' "
                       "AND ts BETWEEN ? AND ?", wk).fetchall()
    tables["validator_rejections"] = [dict(ts=r[0], **json.loads(r[1])) for r in rej]
    m["validator_rejections_week"] = _m(len(rej), "דחיות", "תשובות סוכן שהבודק דחה השבוע (ותוקנו בניסיון חוזר)", Y)
    fb = conn.execute("SELECT COUNT(*), SUM(was_correct) FROM feedback WHERE created_at <= ?", (last_day,)).fetchone()
    m["feedback_total"] = _m(fb[0], "חקירות", "חקירות סוכן עם משוב", Y)
    m["feedback_correct"] = _m(fb[1] or 0, "חקירות", "חקירות שהסוכן צדק בהן (לפי המשוב)", Y)
    m["agent_accuracy_pct"] = _m((fb[1] or 0) / fb[0] * 100 if fb[0] else 0, "%", "אחוז החקירות שהסוכן צדק בהן", Y)
    m["lessons_active"] = _m(aud("SELECT COUNT(*) FROM lessons WHERE status='active'"), "לקחים", "לקחים פעילים", Y)
    cands = lesson_candidates(conn, last_day)
    tables["lesson_candidates"] = cands
    m["lesson_candidates"] = _m(len(cands), "דפוסים", "דפוסי טעות שחזרו פעמיים ואין להם עדיין לקח", Y)
    return {"week_start": week_start, "week_end": week_end, "report_date": report_date, "metrics": m, "tables": tables}


def lesson_candidates(conn, until: str) -> list[dict]:
    """Corrections that repeat (same agent diagnosis → same actual cause, >= 2 incidents) and that no
    active lesson already covers. The rule: propose a lesson only when the same fix showed up twice."""
    rows = conn.execute("SELECT f.incident_id, f.agent_diagnosis, f.actual_cause, i.symptom, i.technician_notes "
                        "FROM feedback f JOIN incidents i ON i.id = f.incident_id "
                        "WHERE f.was_correct = 0 AND f.created_at <= ? ORDER BY f.created_at", (until,)).fetchall()
    covered = set()
    for (based_on,) in conn.execute("SELECT based_on FROM lessons WHERE status IN ('active','proposed')"):
        covered |= set(json.loads(based_on))
    groups: dict[tuple, list] = {}
    for r in rows:
        groups.setdefault((r["agent_diagnosis"], r["actual_cause"], r["symptom"]), []).append(dict(r))
    out = []
    for (diag, actual, symptom), items in groups.items():
        ids = [i["incident_id"] for i in items]
        if len(ids) >= 2 and not set(ids) <= covered:
            out.append({"agent_diagnosis": diag, "actual_cause": actual, "symptom": symptom, "incidents": ids,
                        "technician_notes": [i["technician_notes"] for i in items]})
    return out
