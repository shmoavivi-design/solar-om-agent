"""Event board: one continuous list. Every row has the same format — a coloured status square on the right
(red = not handled, yellow = in progress, green = handled), date, inverter, description. The first row is the
current scenario's event: it opens into a thread with a status timeline (detected → code decided → agent
investigated → awaiting approval → technician sent → feedback); the rest are past incidents, one static line
each. One legend at the top of the board."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from app.components.report_card import FAULT_HE
from core.db import connect
from core.urgency import LABELS_HE

HISTORY_ROWS = 5
STAGES = ["זוהה", "הקוד החליט", "הסוכן חקר", "ממתין לאישור", "טכנאי נשלח", "משוב"]
SQUARE = {"open": ":red[■]", "in_progress": ":yellow[■]", "done": ":green[■]", "info": ":green[■]"}
LEGEND = ":red[■] לא טופל &nbsp;·&nbsp; :yellow[■] בטיפול &nbsp;·&nbsp; :green[■] טופל"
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
        lines.append(f"דחיפות מינימלית: **{LABELS_HE[case['urgency_floor']]}**")
        lines += [f"• {why}" for why in case["urgency_reasons"]]
    elif watch:
        sub = "אף כלל לא מתאים · מעקב"
        lines.append("• ירידה חלקית בממיר בודד, שום כלל ידוע לא מסביר אותה → **מעקב**, בלי טכנאי")
        lines.append(f"• הפסד מצטבר **{watch['cumulative_loss_ils']:,.0f} / {config.WATCHLIST_AGENT_TRIGGER_ILS:,} ₪** "
                     f"מאז {pd.Timestamp(watch['since_ts']):%d.%m %H:%M} ({watch['days_seen']} ימים)")
        if request:
            lines.append(f"• הסף נחצה → **הסוכן מופעל לחקירה**. דחיפות מינימלית: **{LABELS_HE[request['urgency_floor']]}**")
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


def row_text(state: str, when, inverter: str, what: str) -> str:
    """One list row: status square (right, RTL), date, inverter, description."""
    return f"{SQUARE[state]} &nbsp;{pd.Timestamp(when):%d.%m.%Y} · **{inverter}** · {what}"


def legend() -> None:
    st.caption(LEGEND)


def event_header(state: str, when, inverter: str, what: str, force_open: bool = False) -> bool:
    """The current event's row — same format as the history rows — with a collapse button. Open when the
    presenter arrives at it (demo_state sets event_open on every step). Returns: is it open."""
    is_open = force_open or st.session_state.get("event_open", True)
    head = st.container(horizontal=True, vertical_alignment="center", key="event_row")
    head.markdown(row_text(state, when, inverter, what))
    head.button("", key="btn_event_toggle", on_click=_toggle_event, type="tertiary",
                icon=":material/expand_less:" if is_open else ":material/expand_more:",
                help="סגור את האירוע" if is_open else "פתח את האירוע")
    return is_open


def history_rows(now: str, exclude: set[str]) -> None:
    """The rest of the list: the last past incidents, one static line each — no clicks, nothing expands."""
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
        lines.append(row_text(state, r["detected_at"], r["inverter_id"] or "אתר",
                              f"{FAULT_HE.get(r['fault_type'], r['fault_type'])} — {what[:70]}"))
    st.markdown("  \n".join(lines[:HISTORY_ROWS]))
