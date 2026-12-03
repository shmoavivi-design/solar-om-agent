"""Event board: one continuous list. Every row has the same format — a coloured status square on the right
(red = not handled, yellow = in progress, green = handled), the urgency in text (not colour, so it is never
mistaken for the status), then date · inverter · description. One legend at the top.

The first row is the current scenario's event. It starts collapsed and opens on click. Open, it shows the
stage bar (detected → code decided → agent investigated → human approved → technician sent → feedback) and two
boxes, one under the other: "initial analysis (code)" on grey and "after investigation (agent)" in turquoise —
grey = code, turquoise = AI, everywhere in the app."""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

import config
from app.components.report_card import FAULT_HE
from app.theme import STATUS
from core.db import connect
from core.urgency import LABELS_HE

HISTORY_ROWS = 5
STAGES = ["זוהה", "הקוד החליט", "הסוכן חקר", "אדם אישר", "טכנאי נשלח", "משוב"]
STATE_FILL = {"open": STATUS["fault"]["fill"], "in_progress": STATUS["watch"]["fill"], "done": STATUS["ok"]["fill"],
              "info": STATUS["ok"]["fill"]}
STATE_HE = {"open": "לא טופל", "in_progress": "בטיפול", "done": "טופל", "info": "טופל"}
DIAG_HE = {"inverter_trip": "ממיר נפל", "site_level": "בעיה משותפת לאתר", "curtailment": "הגבלת רשת",
           "clouds": "מזג אוויר"}
SYMPTOM_HE = {"zero_output": "ייצור 0", "hot_hours_drop": "ירידה בשעות החמות", "gradual_drop": "ירידה הדרגתית",
              "site_wide_drop": "ירידה בכל האתר", "sensor_mismatch": "אי-התאמה לחיישן", "partial_drop": "ירידה חלקית"}


def stage_of(ss) -> int:
    """Index of the last completed stage. Waiting for approval = the agent is done and 'human approved' is next."""
    if ss.feedback_id:
        return 5
    if ss.incident_id:
        return 4
    if ss.agent:
        return 2
    return 1


def status_of(ss) -> str:
    return "done" if ss.feedback_id else "in_progress" if ss.incident_id else "open"


def timeline(done_upto: int) -> None:
    row = st.container(horizontal=True, gap="small")
    for i, name in enumerate(STAGES):
        if i <= done_upto:
            row.badge(name, icon=":material/check:", color="primary")
        elif i == done_upto + 1:
            row.badge(name, icon=":material/pending:", color="blue")      # the step we are waiting for
        else:
            row.badge(name, color="gray")


# ----------------------------------------------------------------------------- list rows
def square(state: str) -> str:
    return (f'<span class="ev-sq" style="background:{STATE_FILL[state]}" title="{STATE_HE[state]}" '
            f'aria-label="{STATE_HE[state]}"></span>')


def row_html(state: str, urgency: str | None, when, inverter: str, what: str) -> str:
    """Status square · urgency (text) · date · inverter · description. A handled event shows a dim grey 'טופל'
    instead of its urgency (the original urgency stays inside the event, in the code and agent boxes)."""
    if state in ("done", "info"):
        urg = f'<span class="ev-urg ev-urg-done">{STATE_HE["done"]}</span>'
    else:
        urg = f'<span class="ev-urg">{LABELS_HE[urgency]}</span>' if urgency else ""
    return (f'<span class="ev-row">{square(state)}{urg}<span>{pd.Timestamp(when):%d.%m.%Y} · '
            f'<b>{html.escape(inverter)}</b> · {html.escape(what)}</span></span>')


def legend() -> None:
    st.markdown('<span class="ev-legend">' + " &nbsp;·&nbsp; ".join(
        f'{square(s)}{STATE_HE[s]}' for s in ("open", "in_progress", "done")) + "</span>", unsafe_allow_html=True)


def _toggle_event() -> None:
    st.session_state.event_open = not st.session_state.get("event_open", False)


def event_header(state: str, urgency: str | None, when, inverter: str, what: str, force_open: bool = False) -> bool:
    """The current event's row — same format as the history rows — with an open/close button. Starts closed
    (demo_state); opens on click. Returns: is it open."""
    is_open = force_open or st.session_state.get("event_open", False)
    head = st.container(horizontal=True, vertical_alignment="center", key="event_row", gap="small")
    head.markdown(row_html(state, urgency, when, inverter, what), unsafe_allow_html=True)
    head.button("", key="btn_event_toggle", on_click=_toggle_event, type="tertiary",
                icon=":material/expand_less:" if is_open else ":material/expand_more:",
                help="סגור את האירוע" if is_open else "פתח את האירוע")
    return is_open


def history_rows(now: str, exclude: set[str]) -> None:
    """The rest of the list: the last past incidents, one static line each — no clicks, nothing expands."""
    with connect(config.WORKING_DB, read_only=True) as conn:
        rows = conn.execute("SELECT id, inverter_id, detected_at, symptom, fault_type, urgency, status, closed_at, "
                            "root_cause_actual FROM incidents WHERE detected_at <= ? ORDER BY detected_at DESC "
                            "LIMIT ?", (now, HISTORY_ROWS + len(exclude))).fetchall()
    shown = 0
    for r in rows:
        if r["id"] in exclude or shown == HISTORY_ROWS:
            continue
        state = "open" if r["status"] == "open" else ("done" if r["closed_at"] and r["closed_at"] <= now else "in_progress")
        what = r["root_cause_actual"] or SYMPTOM_HE.get(r["symptom"], r["symptom"])
        st.markdown(row_html(state, r["urgency"], r["detected_at"], r["inverter_id"] or "אתר",
                             f"{FAULT_HE.get(r['fault_type'], r['fault_type'])} — {what[:70]}"), unsafe_allow_html=True)
        shown += 1


# ----------------------------------------------------------------------------- the code's notification strip
NOTIFY = {"now": "🔔 נשלחה התראה מיידית למנהל הפרויקט",
          "next_business_day": "🔔 נכנס לסיכום הבוקר של מנהל הפרויקט",
          "planned_visit": "🔔 נכנס לדוח השבועי"}
CLOSED_BY_CODE = "לא נשלחה התראה: הקוד זיהה הגבלת רשת"


def notify_text(code_urgency: str | None, closed_by_code: bool = False) -> str | None:
    """What the code did about notifying the project manager, by the urgency the code set (not the agent's)."""
    if closed_by_code:
        return CLOSED_BY_CODE
    return NOTIFY.get(code_urgency) if code_urgency else None


def notify_strip(code_urgency: str | None, closed_by_code: bool = False) -> None:
    """A thin grey strip (a code action) between the code box and the agent box."""
    text = notify_text(code_urgency, closed_by_code)
    if text:
        with st.container(key="notify_strip"):
            st.markdown(text)


# ----------------------------------------------------------------------------- the two boxes of an open event
def code_box(case: dict | None, request: dict | None, watch: dict | None, *, curtailment: dict | None = None,
             summary: dict | None = None) -> None:
    """'Initial analysis (code)', grey: what was detected, which rule fired, the loss, the urgency the code set,
    and what the code did next (asked the agent / closed the case / keeps watching)."""
    lines: list[str] = []
    if case and case["rule"] == "R1":
        code = f" (קוד {case['error_code']})" if case.get("error_code") else ""
        lines += [f"**זוהה:** {case['inverter_id']} הפסיק לייצר מ-{case['since'][11:]}{code}",
                  f"**כלל:** R1 — {DIAG_HE['inverter_trip']}",
                  f"**הפסד:** כ-{case['loss_ils_per_hour']:,.0f} ₪ לשעה",
                  f"**דחיפות שהקוד קבע:** {LABELS_HE[case['urgency_floor']]}"]
        lines += [f"  · {why}" for why in case["urgency_reasons"]]
        mode = "תדריך לטכנאי" if (request or {}).get("mode") == "briefing" else "חקירה"
        last = f":material/arrow_back: הקוד ביקש מהסוכן {mode}"
    elif watch or (request and request.get("mode") == "investigation"):
        w = watch or {}
        loss = (request or {}).get("cumulative_loss_ils", w.get("cumulative_loss_ils", 0))
        since = (request or {}).get("since_ts") or w.get("since_ts")
        days = (request or {}).get("days_seen") or w.get("days_seen")
        inv = (request or w)["inverter_id"]
        symptom = SYMPTOM_HE.get((request or w).get("symptom"), "ירידה חלקית")
        lines += [f"**זוהה:** {inv} — {symptom} מול ממירים מאותו דגם",
                  "**כלל:** אף כלל ידוע לא מסביר → מעקב, בלי טכנאי",
                  f"**הפסד מצטבר:** {loss:,.0f} / {config.WATCHLIST_AGENT_TRIGGER_ILS:,} ₪ מאז "
                  f"{pd.Timestamp(since):%d.%m %H:%M} ({days} ימים)"]
        if request:
            lines.append(f"**דחיפות שהקוד קבע:** {LABELS_HE[request['urgency_floor']]}")
            last = ":material/arrow_back: הסף נחצה — הקוד הפעיל את הסוכן לחקירה"
        else:
            lines.append("**דחיפות שהקוד קבע:** — (מעקב)")
            last = ":material/visibility: הסוכן יופעל רק כשההפסד יעבור את הסף — חקירה זולה, טכנאי לא"
    elif curtailment or summary:
        if summary:
            lines += [f"**זוהה:** כל האתר ירד יחד לתקרה של {summary['limit_pct']:.0f}%",
                      f"**כלל:** R2 — הגבלת רשת (הוראה {summary['order_id']}, "
                      f"{summary['start_ts'][11:]}–{summary['end_ts'][11:]})",
                      f"**הפסד:** {summary['lost_mwh']:.1f} MWh ≈ {summary['lost_ils']:,.0f} ₪ — נרשם לדוח השבועי"]
        else:
            c = curtailment
            lines += [f"**זוהה:** כל האתר ירד יחד לתקרה של {c['limit_pct']}%",
                      f"**כלל:** R2 — הגבלת רשת (הוראת מנהל הרשת, {c['start']}–{c['end']})",
                      "**הפסד:** יחושב בסוף ההגבלה, לדוח השבועי"]
        lines.append("**דחיפות שהקוד קבע:** אין צורך בטכנאי")
        last = ":material/block: הסוכן לא הופעל: הקוד סגר את המקרה"
    else:
        return
    with st.container(border=True, key="box_code"):
        head = st.container(horizontal=True, vertical_alignment="center")
        head.markdown("**:material/rule: ניתוח ראשוני (קוד)**")
        head.badge("קוד", icon=":material/code:", color="gray")
        st.markdown("  \n".join(lines))
        st.caption(last)
