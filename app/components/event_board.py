"""Event board: the current scenario's event as one thread with a status timeline
(detected → code decided → agent investigated → awaiting approval → technician sent → feedback),
and below it a static history of past incidents already in the database."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from app.components.report_card import FAULT_HE
from core.db import connect
from core.urgency import LABELS_HE

HISTORY_ROWS = 5
STAGES = ["זוהה", "הקוד החליט", "הסוכן חקר", "ממתין לאישור", "טכנאי נשלח", "משוב"]
DOT = {"open": ":red[●] פתוח", "in_progress": ":orange[●] בטיפול", "done": ":green[●] טופל", "info": ":gray[●] מידע"}
DIAG_HE = {"inverter_trip": "ממיר נפל", "site_level": "בעיה משותפת לאתר", "curtailment": "הגבלת רשת",
           "clouds": "מזג אוויר"}
SYMPTOM_HE = {"zero_output": "ייצור 0", "hot_hours_drop": "ירידה בשעות החמות", "gradual_drop": "ירידה הדרגתית",
              "site_wide_drop": "ירידה בכל האתר", "sensor_mismatch": "אי-התאמה לחיישן", "partial_drop": "ירידה חלקית"}


def stage_of(ss) -> int:
    """Index of the last completed stage of the current event."""
    if ss.feedback_id:
        return 5
    if ss.incident_id:
        return 4
    if ss.agent:
        return 3
    return 1


def status_of(ss) -> str:
    return "done" if ss.feedback_id else "in_progress" if ss.incident_id else "open"


def timeline(done_upto: int) -> None:
    row = st.container(horizontal=True, gap="small")
    for i, name in enumerate(STAGES):
        if i <= done_upto:
            row.badge(name, icon=":material/check:", color="primary")
        elif i == done_upto + 1:
            row.badge(name, icon=":material/pending:", color="blue")
        else:
            row.badge(name, color="gray")


def code_decision(case: dict | None, request: dict | None, watch: dict | None) -> None:
    """'What the code decided (before the agent)': rule (small), floor, the code's reasons — compact."""
    lines = []
    if case:
        sub = f"כלל {case['rule']} · {DIAG_HE.get(case['diagnosis'], case['diagnosis'])}"
        lines.append(f"רצפת דחיפות: **{LABELS_HE[case['urgency_floor']]}**")
        lines += [f"• {why}" for why in case["urgency_reasons"]]
    elif watch:
        sub = "אף כלל לא מתאים · מעקב"
        lines.append("• ירידה חלקית בממיר בודד, שום כלל ידוע לא מסביר אותה → **מעקב**, בלי טכנאי")
        lines.append(f"• הפסד מצטבר **{watch['cumulative_loss_ils']:,.0f} / {config.WATCHLIST_AGENT_TRIGGER_ILS:,} ₪** "
                     f"מאז {pd.Timestamp(watch['since_ts']):%d.%m %H:%M} ({watch['days_seen']} ימים)")
        if request:
            lines.append(f"• הסף נחצה → **הסוכן מופעל לחקירה**. רצפת דחיפות: **{LABELS_HE[request['urgency_floor']]}**")
        else:
            lines.append("• הסוכן יופעל רק כשההפסד יעבור את הסף — חקירה זולה, טכנאי לא")
    else:
        return
    with st.container(border=True):
        st.markdown("**:material/rule: מה הקוד החליט (לפני הסוכן)**")
        st.caption(sub)
        st.markdown("  \n".join(lines))


def _toggle_event() -> None:
    st.session_state.event_open = not st.session_state.get("event_open", True)


def event_header(title: str, state: str, when: pd.Timestamp, force_open: bool = False) -> bool:
    """The event's title line (inverter · what happened · status · date) with a collapse button.
    Open when the presenter arrives at it (demo_state sets event_open on every step). Returns: is it open."""
    is_open = force_open or st.session_state.get("event_open", True)
    head = st.container(horizontal=True, vertical_alignment="center")
    head.markdown(f"#### {title}")
    head.markdown(f"{DOT[state]} · {when:%d.%m.%Y}")
    head.button("", key="btn_event_toggle", on_click=_toggle_event, type="tertiary",
                icon=":material/expand_less:" if is_open else ":material/expand_more:",
                help="סגור את האירוע" if is_open else "פתח את האירוע")
    return is_open


def history_rows(now: str, exclude: set[str]) -> None:
    """The rest of the event list: the last past incidents, one static line each (date, inverter,
    description, status) — no clicks, nothing expands."""
    with connect(config.WORKING_DB, read_only=True) as conn:
        rows = conn.execute("SELECT id, inverter_id, detected_at, symptom, fault_type, status, closed_at, "
                            "root_cause_actual FROM incidents WHERE detected_at <= ? ORDER BY detected_at DESC "
                            "LIMIT ?", (now, HISTORY_ROWS + len(exclude))).fetchall()
    lines = []
    for r in rows:
        if r["id"] in exclude:
            continue
        state = "open" if r["status"] == "open" else ("done" if r["closed_at"] and r["closed_at"] <= now else "in_progress")
        what = r["root_cause_actual"] or SYMPTOM_HE.get(r["symptom"], r["symptom"])
        lines.append(f"{pd.Timestamp(r['detected_at']):%d.%m.%Y} · **{r['inverter_id'] or 'אתר'}** · "
                     f"{FAULT_HE.get(r['fault_type'], r['fault_type'])} — {what[:70]} &nbsp; {DOT[state]}")
    st.caption(f":material/history: אירועים קודמים · {HISTORY_ROWS} האחרונים")
    st.markdown(chr(10).join(f"- {l}" for l in lines[:HISTORY_ROWS]))
