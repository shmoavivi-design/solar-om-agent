"""Audit log panel (SPEC §11), collapsed by default at the bottom of the demo. One row per step, in Hebrew;
tick one row (checkbox on the right) to see its full JSON. Backup-mode rows are not shown on screen
(they stay in the database)."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import config
from core.db import connect

COMPONENT_HE = {"scanner": "סורק", "filter": "סינון", "rules": "כללים", "urgency": "דחיפות", "watchlist": "מעקב",
                "investigator": "סוכן", "weekly": "סוכן", "validator": "בודק", "human": "אדם", "mcp": "סוכן"}
ACTION_HE = {
    "scan": "סריקה", "per_inverter": "בדיקה לפי ממיר", "curtailment": "הגבלת רשת", "clouds": "מזג אוויר",
    "site_level": "בעיה באתר", "sensor_cluster": "חשד לחיישן", "floor": "דחיפות מינימלית",
    "entered": "נכנס למעקב", "updated": "מעקב עודכן", "triggered": "עבר את הסף — חקירה", "reset": "המעקב אופס",
    "curtailment_ended": "ההגבלה הסתיימה", "agent_start": "הסוכן הופעל", "isolation_check": "בדיקת בידוד",
    "agent_finished": "הסוכן סיים", "agent_error": "שגיאת סוכן", "accepted": "התשובה אומתה", "rejected": "התשובה נדחתה",
    "investigation_validated": "הדוח אומת", "investigation_unverified": "הדוח לא אומת",
    "investigation_failed": "החקירה נכשלה", "approve_dispatch": "אישור שליחת טכנאי", "feedback": "משוב",
    "note": "הערת פרויקטור", "approve_lesson": "לקח אושר", "reject_lesson": "לקח נדחה",
    "metrics_computed": "חישוב מדדים", "report_validated": "הדוח אומת", "report_unverified": "הדוח לא אומת",
    "get_inverter_info": "פרטי ממיר", "get_readings": "נתוני ייצור", "get_incident_history": "היסטוריית תקלות",
    "search_manual": "חיפוש במדריך", "get_cleaning_history": "היסטוריית ניקויים", "get_weather": "מזג אוויר",
    "get_curtailment_orders": "הוראות הגבלה", "get_lessons": "לקחים", "get_weekly_metrics": "מדדי השבוע",
    "R1": "כלל R1 — ממיר נפל", "R2": "כלל R2 — הגבלת רשת", "R3": "כלל R3 — מזג אוויר", "R4": "כלל R4 — בעיה באתר",
}
DIAG_HE = {"inverter_trip": "ממיר נפל", "unknown": "לא ידוע", "planned_visit": "ביקור מתוכנן", "now": "עכשיו",
           "next_business_day": "יום העבודה הבא", "True": "כן", "False": "לא"}
HIDDEN_ACTIONS = ("fallback_to_backup", "agent_unavailable")
ROWS = 15


def _summary(details: str) -> str:
    """Short Hebrew-first summary: prefer the code's own Hebrew reasoning; otherwise values only."""
    try:
        d = json.loads(details or "{}")
    except json.JSONDecodeError:
        return ""
    for k in ("reasoning", "reasons", "errors"):
        if d.get(k):
            return "; ".join(map(str, d[k]))[:110]
    if d.get("args") is not None:
        return ", ".join(str(v) for v in d["args"].values())[:110]
    keep = [str(d[k]) for k in ("inverter_id", "floor", "fault_type", "urgency", "cumulative_loss_ils", "ok",
                                "was_correct", "incident_id", "diagnosis", "error_code") if d.get(k) not in (None, "")]
    return " · ".join(DIAG_HE.get(k, k) for k in keep)[:110]


def _select_only(row_id: str, ids: list[str]) -> None:
    for other in ids:
        if other != row_id:
            st.session_state[f"aud_{other}"] = False


def render(since_id: int = 0) -> None:
    with connect(config.WORKING_DB, read_only=True) as conn:
        df = pd.read_sql(f"SELECT id, ts, component, action, details_json FROM audit_log WHERE id > ? "
                         f"AND action NOT IN ({','.join('?' * len(HIDDEN_ACTIONS))}) ORDER BY id DESC LIMIT ?",
                         conn, params=(since_id, *HIDDEN_ACTIONS, ROWS))
    with st.expander(f":material/receipt_long: יומן ביקורת · {len(df)} הרשומות האחרונות בתרחיש", expanded=False):
        if df.empty:
            st.caption("עוד אין רישומים בתרחיש הזה.")
            return
        st.caption("כל צעד של כל רכיב, על סמך מה ומה יצא. סמן רשומה כדי לראות את כל הפרטים.")
        ids = df.id.astype(str).tolist()
        chosen = None
        for _, r in df.iterrows():
            rid = str(r.id)
            ts = pd.Timestamp(r.ts)
            label = (f"{ts:%d.%m %H:%M} · **{COMPONENT_HE.get(r.component, r.component)}** · "
                     f"{ACTION_HE.get(r.action, r.action)} — {_summary(r.details_json)}")
            if st.checkbox(label, key=f"aud_{rid}", on_change=_select_only, args=(rid, ids)):
                chosen = r
        if chosen is not None:
            st.json(json.loads(chosen.details_json or "{}"), expanded=True)
