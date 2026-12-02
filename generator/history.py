"""Seeded history (SPEC §6.2): incidents with technician notes, feedback, lessons,
curtailment orders, and historical audit entries.

Story consistency (decided at build time):
- INV-07 had TWO cooling incidents before the weekly report (INC-0024 May, INC-0033 June);
  the live investigation in scenario 3 (17.7) is the third.
- L-01 (hot hours in model A → cooling) is active since March; investigations after it were right.
- The two misses on sensors (INC-0030, INC-0041) are the basis for the L-02 the weekly agent proposes.
"""
from __future__ import annotations

import json

# Incidents. Fields not listed default to None.
INCIDENTS = [
    dict(id="INC-0003", inverter_id="INV-03", detected_at="2026-01-14 13:00", detected_by="agent",
         symptom="hot_hours_drop", fault_type="cooling", urgency="planned_visit", status="closed",
         dispatched_at="2026-01-15 08:00", closed_at="2026-01-19 15:00",
         technician_notes="ניקינו את המחרוזות, לא עזר. מאוורר הקירור של הממיר מסתובב לאט, פתחי האוורור סתומים באבק. ניקוי פתחים + החלפת מאוורר.",
         root_cause_actual="מאוורר קירור חלש ופתחי אוורור סתומים", loss_ils=610),
    dict(id="INC-0011", inverter_id="INV-11", detected_at="2026-03-09 13:00", detected_by="agent",
         symptom="hot_hours_drop", fault_type="cooling", urgency="planned_visit", status="closed",
         dispatched_at="2026-03-10 08:00", closed_at="2026-03-12 14:00",
         technician_notes="הגענו לניקוי — הפאנלים נקיים יחסית. הממיר חם מאוד במגע, המאוורר לא מסתובב. הוחלף.",
         root_cause_actual="מאוורר קירור תקול", loss_ils=540),
    dict(id="INC-0014", inverter_id="INV-17", detected_at="2026-03-23 11:00", detected_by="agent",
         symptom="gradual_drop", fault_type="hardware", urgency="planned_visit", status="closed",
         dispatched_at="2026-03-25 08:00", closed_at="2026-03-25 12:00",
         technician_notes="נתיך של מחרוזת 6 שרוף. הוחלף, כל המחרוזות מייצרות.",
         root_cause_actual="נתיך מחרוזת שרוף", loss_ils=380),
    dict(id="INC-0019", inverter_id="INV-07", detected_at="2026-04-21 10:45", detected_by="rule",
         symptom="zero_output", fault_type="grid", urgency="next_business_day", status="closed",
         closed_at="2026-04-21 12:30", error_code="E-012",
         technician_notes="ניתוק בגלל מתח רשת חריג, חזר לבד אחרי איפוס.",
         root_cause_actual="מתח רשת חריג", loss_ils=410),
    dict(id="INC-0021", inverter_id="INV-20", detected_at="2026-04-28 09:00", detected_by="agent",
         symptom="zero_output", fault_type="comms", urgency="next_business_day", status="closed",
         dispatched_at="2026-04-29 08:00", closed_at="2026-04-29 11:00",
         technician_notes="הממיר ייצר כל הזמן, נפל רק כרטיס התקשורת. הוחלף כרטיס, הנתונים חזרו.",
         root_cause_actual="כרטיס תקשורת תקול", loss_ils=0),
    dict(id="INC-0024", inverter_id="INV-07", detected_at="2026-05-18 13:00", detected_by="agent",
         symptom="hot_hours_drop", fault_type="cooling", urgency="planned_visit", status="closed",
         dispatched_at="2026-05-19 08:00", closed_at="2026-05-19 13:00",
         technician_notes="הוחלף מאוורר, פתחי האוורור מאובקים. מומלץ לבדוק שוב בעוד חודשיים.",
         root_cause_actual="מאוורר קירור תקול", loss_ils=520),
    dict(id="INC-0027", inverter_id="INV-14", detected_at="2026-03-02 12:15", detected_by="rule",
         symptom="zero_output", fault_type="overtemp", urgency="next_business_day", status="closed",
         dispatched_at="2026-03-03 08:00", closed_at="2026-03-03 10:30", error_code="E-045",
         technician_notes="התחממות בגלל חסימה זמנית, נוקה. לא קשור לבידוד.",
         root_cause_actual="חסימה זמנית בפתח האוורור", loss_ils=290),
    dict(id="INC-0030", inverter_id=None, detected_at="2026-05-26 12:00", detected_by="agent",
         symptom="sensor_mismatch", fault_type="sensor", urgency="planned_visit", status="closed",
         dispatched_at="2026-05-27 08:00", closed_at="2026-05-27 10:00",
         technician_notes="הממירים תקינים (INV-15 עד INV-18). חיישן הקרינה ליד בלוק 4 מכוסה אבק — נוקה.",
         root_cause_actual="חיישן קרינה מלוכלך", loss_ils=0),
    dict(id="INC-0033", inverter_id="INV-07", detected_at="2026-06-22 13:00", detected_by="agent",
         symptom="hot_hours_drop", fault_type="cooling", urgency="planned_visit", status="closed",
         dispatched_at="2026-06-23 08:00", closed_at="2026-06-23 12:00",
         technician_notes="המאוורר שהוחלף במאי עובד, אבל המסננים ופתחי האוורור שוב סתומים לגמרי באבק. נוקו. נראה שהבעיה חוזרת — כדאי לבדוק מול היצרן.",
         root_cause_actual="מסננים ופתחי אוורור סתומים", loss_ils=470),
    dict(id="INC-0036", inverter_id="INV-02", detected_at="2026-06-30 12:00", detected_by="agent",
         symptom="gradual_drop", fault_type="hardware", urgency="planned_visit", status="closed",
         dispatched_at="2026-07-01 08:00", closed_at="2026-07-01 11:00",
         technician_notes="מחבר DC שרוף במחרוזת 3, כנראה חדירת אבק אחרי הסופה. הוחלף.",
         root_cause_actual="מחבר DC פגום", loss_ils=330),
    # ---- week of the weekly report: 5–11.7 ----
    # Opened Sunday 5.7 at "next business day", investigated, but nobody approved a dispatch: still open on
    # 12.7 while INV-16 keeps losing → the weekly report escalates it (SPEC §7.5א, scenario 4).
    dict(id="INC-0037", inverter_id="INV-16", detected_at="2026-07-05 12:00", detected_by="agent",
         symptom="gradual_drop", fault_type="hardware", urgency="next_business_day", status="open",
         technician_notes=None, root_cause_actual=None, loss_ils=None,
         manager_notes="אין טכנאי פנוי עד 14.7, הקבלן בעומס."),
    dict(id="INC-0038", inverter_id="INV-21", detected_at="2026-07-05 11:00", detected_by="agent",
         symptom="gradual_drop", fault_type="hardware", urgency="planned_visit", status="closed",
         dispatched_at="2026-07-09 08:00", closed_at="2026-07-09 10:00",
         technician_notes="שני נתיכים שרופים במחרוזות 2 ו-9. הוחלפו בביקור הקבוע.",
         root_cause_actual="נתיכי מחרוזת שרופים", loss_ils=None),
    dict(id="INC-0039", inverter_id="INV-05", detected_at="2026-07-09 11:30", detected_by="rule",
         symptom="zero_output", fault_type="grid", urgency="next_business_day", status="closed",
         closed_at="2026-07-09 13:00", error_code="E-012",
         technician_notes="ניתוק רשת, חזר לבד. לא נדרש ביקור.",
         root_cause_actual="מתח רשת חריג", loss_ils=None),
    dict(id="INC-0040", inverter_id="INV-12", detected_at="2026-07-10 09:00", detected_by="rule",
         symptom="zero_output", fault_type="comms", urgency="planned_visit", status="dispatched",
         dispatched_at="2026-07-10 14:00",       # in progress: the technician came, a part is on order
         technician_notes="מודם התקשורת תקול. הממיר מייצר, רק לא מדווח. הוזמן מודם חלופי — ממתינים לחלק.",
         root_cause_actual=None, loss_ils=0),
    dict(id="INC-0041", inverter_id=None, detected_at="2026-07-08 12:00", detected_by="agent",
         symptom="sensor_mismatch", fault_type="sensor", urgency="planned_visit", status="closed",
         dispatched_at="2026-07-09 08:00", closed_at="2026-07-09 09:30",
         technician_notes="שוב חיישן קרינה מלוכלך (ליד INV-19 עד INV-21). הממירים בסדר.",
         root_cause_actual="חיישן קרינה מלוכלך", loss_ils=0),
]

# Reading-level effects of historical incidents inside the data window (applied by build.py).
# kind: 'zero' (output 0, status fault) | 'drop' (multiply by 1-pct) | 'derate' (drop when module temp > thr)
HISTORICAL_FAULTS = [
    dict(inverter="INV-07", start="2026-04-21 10:45", end="2026-04-21 12:30", kind="zero", error_code="E-012"),
    dict(inverter="INV-20", start="2026-04-28 06:00", end="2026-04-29 11:00", kind="none"),  # comms only
    dict(inverter="INV-07", start="2026-05-15 00:00", end="2026-05-19 13:00", kind="derate", pct=0.10, thr_c=52),
    dict(inverter="INV-07", start="2026-06-19 00:00", end="2026-06-23 12:00", kind="derate", pct=0.10, thr_c=55),
    dict(inverter="INV-02", start="2026-06-28 12:00", end="2026-07-01 11:00", kind="drop", pct=0.07),
    dict(inverter="INV-21", start="2026-07-03 08:00", end="2026-07-09 10:00", kind="drop", pct=0.13),
    # INC-0037: string fuse on INV-16, never fixed during the week (repaired 13.7 early, before the live scenarios)
    dict(inverter="INV-16", start="2026-07-05 08:00", end="2026-07-13 06:00", kind="drop", pct=0.12),
    dict(inverter="INV-05", start="2026-07-09 11:30", end="2026-07-09 13:00", kind="zero", error_code="E-012"),
]

# Feedback on past agent investigations: 10 investigations, 6 correct. All 4 misses fall in two patterns.
FEEDBACK = [
    ("FB-001", "INC-0003", "2026-01-19", "soiling", 0, "cooling", "חשבו אבק, התברר מאוורר ופתחי אוורור."),
    ("FB-002", "INC-0011", "2026-03-12", "soiling", 0, "cooling", "שוב אבק לפי הסוכן, בפועל מאוורר תקול."),
    ("FB-003", "INC-0014", "2026-03-25", "hardware", 1, "hardware", None),
    ("FB-004", "INC-0021", "2026-04-29", "comms", 1, "comms", None),
    ("FB-005", "INC-0024", "2026-05-19", "cooling", 1, "cooling", "הלקח L-01 עזר."),
    ("FB-006", "INC-0030", "2026-05-27", "hardware", 0, "sensor", "הסוכן חשד בממירים 15–18, בפועל חיישן קרינה."),
    ("FB-007", "INC-0033", "2026-06-23", "cooling", 1, "cooling", None),
    ("FB-008", "INC-0036", "2026-07-01", "hardware", 1, "hardware", None),
    ("FB-009", "INC-0038", "2026-07-09", "hardware", 1, "hardware", None),
    ("FB-010", "INC-0041", "2026-07-09", "hardware", 0, "sensor", "שוב חיישן ולא ממירים."),
]

LESSONS = [
    dict(id="L-01", pattern="ירידה רק בשעות החמות בדגם A",
         lesson="בדרך כלל קירור (מאוורר או פתחי אוורור סתומים), לא אבק. לבדוק קירור לפני שמזמינים ניקוי.",
         based_on=json.dumps(["INC-0003", "INC-0011"]), status="active",
         created_at="2026-03-14", approved_at="2026-03-15"),
]

CURTAILMENT_ORDERS = [
    ("CUR-001", "2026-04-25 12:00", "2026-04-25 13:30", 70),
    ("CUR-002", "2026-05-09 12:30", "2026-05-09 14:00", 65),
    ("CUR-003", "2026-05-30 11:30", "2026-05-30 13:30", 60),
    ("CUR-004", "2026-06-13 12:00", "2026-06-13 14:00", 70),
    ("CUR-005", "2026-07-06 12:00", "2026-07-06 13:30", 75),
    ("CUR-006", "2026-07-08 12:30", "2026-07-08 14:00", 70),
    ("CUR-007", "2026-07-10 13:00", "2026-07-10 14:30", 75),
]
CURTAILMENT_SOURCE = "מנהל מערכת החשמל (מחבר מדומה)"


def _a(ts, component, action, incident_id=None, duration_ms=None, **details):
    return (ts, ts, component, action, incident_id, json.dumps(details, ensure_ascii=False), duration_ms)


# Historical audit trail for the week 5–11.7, including two validator rejections.
AUDIT_HISTORY = [
    _a("2026-07-05 11:00", "scanner", "anomaly_detected", "INC-0038", inverter="INV-21", deviation_pct=13),
    _a("2026-07-05 11:00", "filter", "single_inverter", "INC-0038", inverter="INV-21"),
    _a("2026-07-05 11:00", "rules", "no_rule_matched", "INC-0038", inverter="INV-21", note="ירידה חלקית — נכנס למעקב"),
    _a("2026-07-05 14:15", "watchlist", "trigger_agent", "INC-0038", inverter="INV-21", cumulative_loss_ils=510),
    _a("2026-07-05 14:16", "investigator", "run_completed", "INC-0038", duration_ms=41200, fault_type="hardware"),
    _a("2026-07-05 14:16", "validator", "passed", "INC-0038"),
    _a("2026-07-05 15:02", "human", "approved_dispatch", "INC-0038", urgency="planned_visit"),
    _a("2026-07-05 12:00", "watchlist", "trigger_agent", "INC-0037", inverter="INV-16", cumulative_loss_ils=505),
    _a("2026-07-05 12:01", "investigator", "run_completed", "INC-0037", duration_ms=38900, fault_type="hardware",
       recommended_urgency="next_business_day"),
    _a("2026-07-05 12:01", "validator", "passed", "INC-0037"),
    _a("2026-07-06 12:00", "filter", "site_wide", None, deviating=22, irradiance="normal"),
    _a("2026-07-06 12:00", "rules", "R2_curtailment", None, order="CUR-005", agent_invoked=False),
    _a("2026-07-08 12:00", "scanner", "anomaly_detected", "INC-0041", inverters=["INV-19", "INV-20", "INV-21"]),
    _a("2026-07-08 12:00", "filter", "adjacent_group", "INC-0041", inverters=["INV-19", "INV-20", "INV-21"]),
    _a("2026-07-08 12:31", "investigator", "run_completed", "INC-0041", duration_ms=38900, fault_type="hardware"),
    _a("2026-07-08 12:31", "validator", "rejected", "INC-0041",
       errors=["ראיה מצטטת ניקוי בתאריך 2026-06-10 — אין ניקוי כזה במאגר (הניקוי האחרון: 2026-06-14)"]),
    _a("2026-07-08 12:32", "investigator", "retry_completed", "INC-0041", duration_ms=17400),
    _a("2026-07-08 12:32", "validator", "passed", "INC-0041", note="תוקן בניסיון חוזר"),
    _a("2026-07-08 12:50", "human", "approved_dispatch", "INC-0041", urgency="planned_visit"),
    _a("2026-07-08 12:30", "filter", "site_wide", None, deviating=22, irradiance="normal"),
    _a("2026-07-08 12:30", "rules", "R2_curtailment", None, order="CUR-006", agent_invoked=False),
    _a("2026-07-09 10:10", "human", "feedback", "INC-0038", was_correct=True),
    _a("2026-07-09 10:20", "human", "feedback", "INC-0041", was_correct=False, actual_cause="sensor"),
    _a("2026-07-09 11:30", "rules", "R1_inverter_trip", "INC-0039", inverter="INV-05", error_code="E-012"),
    _a("2026-07-09 11:30", "urgency", "floor_set", "INC-0039", floor="next_business_day", reason="אין קוד בטיחות"),
    _a("2026-07-09 13:00", "scanner", "recovered", "INC-0039", inverter="INV-05"),
    _a("2026-07-10 09:00", "rules", "comms_loss", "INC-0040", inverter="INV-12"),
    _a("2026-07-10 09:05", "investigator", "run_completed", "INC-0040", duration_ms=29800, fault_type="comms"),
    _a("2026-07-10 09:05", "validator", "rejected", "INC-0040",
       errors=["מספר חופשי בטקסט: '3.2%' — לא הפניה למדד"]),
    _a("2026-07-10 09:06", "investigator", "retry_completed", "INC-0040", duration_ms=14100),
    _a("2026-07-10 09:06", "validator", "passed", "INC-0040", note="תוקן בניסיון חוזר"),
    _a("2026-07-10 13:00", "filter", "site_wide", None, deviating=22, irradiance="normal"),
    _a("2026-07-10 13:00", "rules", "R2_curtailment", None, order="CUR-007", agent_invoked=False),
]
