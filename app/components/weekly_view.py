"""Scenario 4 — the weekly report (SPEC §9.2, compact version decided 2.12).

Top: two "sent" cards (the alert to the department head about an incident past its handling time; the report
itself was sent). Under them the report itself, collapsed by default to one row; open: the bottom line (3 points). "Production vs plan" holds the report's only chart
(cumulative vs plan + two paths + gap bar). The other sections are collapsible: a title + one line; inside,
1–2 key numbers and 2–3 short points. A proposed lesson has approve / reject buttons (a person decides).
Every number is computed by code; agent text references metrics only."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from app.components import charts
from app.components.report_card import FAULT_HE, sent_card
from core import incidents
from core.db import connect
from core.metrics import fmt

WEEK = "שבוע 5–11.7"

# Card labels say what each number is a share of (the metric descriptions are written for the agent).
SECTIONS = {
    "plan": ("ייצור מול תכנון", ":material/trending_up:", [
        ("gap_total_pct", "פער מהתכנון מתחילת החודש"),
        ("gap_uncontrollable_share_pct", "מתוך הפער: לא בשליטתנו (מזג אוויר והגבלות)"),
        ("eom_gap_no_cleaning_pct", "פער מהתכנון בסוף החודש – בלי ניקוי"),
        ("eom_gap_with_cleaning_pct", "פער מהתכנון בסוף החודש – עם ניקוי"),
        ("cleaning_payback_days", None)]),      # "הניקוי מחזיר את עצמו תוך כ-X ימים (בהנחה שאין גשם)"
    "faults": ("תקלות", ":material/build:", [
        ("incidents_open_now", "תקלות פתוחות כרגע"),
        ("escalations_count", "חורגות מזמן הטיפול")]),
    "cleaning": ("ניקיון", ":material/cleaning_services:", [
        ("days_to_breakeven", "ימים עד שהפסד האבק יעבור את עלות הניקוי"),
        ("soiling_loss_since_cleaning_ils", "הפסד מאבק מאז הניקוי האחרון")]),
    "degradation": ("בלאי", ":material/hourglass_bottom:", [
        ("degradation_b_estimated_pct_per_year", "בלאי שנתי מוערך – דגם B"),
        ("degradation_b_vs_a_gap_pct", "דגם B מתחת לדגם A (יחסית למפרט)")]),
    "system": ("אמינות המערכת ולקחים", ":material/verified:", [
        ("agent_accuracy_pct", "מהחקירות: הסוכן צדק (לפי משוב טכנאים)"),
        ("validator_rejections_week", "תשובות שהבודק דחה השבוע")]),
}


def _cards(m: dict, cards: list[tuple[str, str | None]]) -> None:
    present = [(k, label) for k, label in cards if k in m]
    for col, (k, label) in zip(st.columns(len(present)), present):
        if k == "cleaning_payback_days":
            col.metric("הניקוי מחזיר את עצמו (בהנחה שאין גשם)", f"תוך כ-{m[k]['value']:.0f} ימים" if m[k]["value"] else "—", border=True)
        else:
            col.metric(label, fmt(m[k]), border=True)


def sent_cards(view: dict, now: str) -> None:
    m, esc = view["metrics"], (view.get("tables") or {}).get("escalations") or []
    t = pd.Timestamp(now)
    for e in esc:
        note = f"  \n:material/sticky_note_2: **הערת הפרויקטור:** {e['manager_notes']}" if e.get("manager_notes") else ""
        sent_card(f"notif_head_{e['id']}", "התראה לראש המחלקה", t,
                  f"{e['inverter_id']} · {e['id']} · {FAULT_HE.get(e['fault_type'], e['fault_type'])}",
                  f":material/priority_high: **פתוחה {e['days_open']} ימים · חורגת מזמן הטיפול**  \n"
                  f"רמת \"יום העבודה הבא\" — עד {config.ESCALATION_NBD_BUSINESS_DAYS} ימי עבודה; עברו "
                  f"{e['business_days_open']}. הפסד מצטבר מאז הפתיחה: **{e['loss_ils']:,.0f} ₪**." + note,
                  channel="נשלח ב-Teams ובהודעה לנייד")
    sent_card("notif_week", "הדוח השבועי נשלח לפרויקטור ולראש המחלקה", t, WEEK,
              f":material/summarize: פער מהתכנון {fmt(m['gap_total_pct'])} · "
              f"{fmt(m['incidents_open_now'])} פתוחות", channel="נשלח במייל")


def lesson_card(i: int, pl: dict, now: str) -> None:
    """A lesson the weekly agent proposed. A person approves (→ 'active': the next investigations read it) or
    rejects it; both are written to the database and the audit log."""
    with connect(config.WORKING_DB, read_only=True) as conn:
        decided = incidents.lesson_decision(conn, pl["based_on"])
    with st.container(border=True):
        state = "ממתין לאישור" if not decided else "אושר" if decided[1] == "active" else "נדחה"
        st.markdown(f"**:material/school: לקח מוצע — {state}:** {pl['lesson']}")
        st.caption(f"דפוס: {pl['pattern']} · מבוסס על: {', '.join(pl['based_on'])}")
        if decided is None:
            row = st.container(horizontal=True)
            approve = row.button("אשר לקח", key=f"btn_lesson_ok_{i}", type="primary", icon=":material/check:")
            reject = row.button("דחה", key=f"btn_lesson_no_{i}", icon=":material/close:")
            if approve or reject:
                with connect(config.WORKING_DB) as conn:
                    incidents.decide_lesson(conn, pl, approve, now)
                st.rerun()
        elif decided[1] == "active":
            st.success(f"אושר – ייכנס לחקירות הבאות ({decided[0]}, פעיל במאגר)", icon=":material/task_alt:")
        else:
            st.caption(f":material/block: נדחה ({decided[0]}) — נרשם במאגר וביומן, לא ישמש בחקירות.")


def _toggle_report() -> None:
    st.session_state.weekly_open = not st.session_state.get("weekly_open", False)


def render(view: dict, now: str) -> None:
    """The sent cards, then the report itself as one collapsed row (a toggle button, not an expander: the report's
    sections are expanders, and Streamlit does not nest them)."""
    sent_cards(view, now)
    is_open = st.session_state.get("weekly_open", False)
    with st.container(border=True, key="weekly_report"):
        head = st.container(horizontal=True, vertical_alignment="center")
        head.markdown(f":material/summarize: **הדוח השבועי · {config.SITE_NAME} · {WEEK}**")
        head.button("", key="btn_weekly_toggle", on_click=_toggle_report, type="tertiary",
                    icon=":material/expand_less:" if is_open else ":material/expand_more:",
                    help="סגור את הדוח" if is_open else "פתח את הדוח")
        if is_open:
            report(view, now)


def report(view: dict, now: str) -> None:
    r, m, tables = view["rendered"], view["metrics"], view.get("tables") or {}
    with st.container(border=True):
        head = st.container(horizontal=True, vertical_alignment="center")
        head.markdown("#### :material/summarize: השורה התחתונה")
        head.badge("פרשנות AI", icon=":material/auto_awesome:", color="primary")
        st.markdown("\n".join(f"- {p}" for p in r["bottom_line"]))

    by_key = {s["key"]: s for s in r["sections"]}
    for key, (title, icon, cards) in SECTIONS.items():
        s = by_key.get(key, {})
        with st.expander(f"{icon} **{title}** — {s.get('summary_line', '')}", expanded=(key == "plan")):
            _cards(m, cards)
            if key == "plan":
                st.plotly_chart(charts.cumulative_vs_plan(tables, m), config={"displayModeBar": False},
                                key="weekly_cum", alt="ייצור מצטבר מול תכנון, עם תחזית לסוף החודש עם ניקוי ובלי")
                st.caption(f":material/stacked_bar_chart: פער מהתכנון {fmt(m['gap_total_pct'])} — "
                           ":gray[אפור: לא בשליטתנו] · :orange[כתום: בשליטתנו]")
                st.plotly_chart(charts.gap_bar(m), config={"displayModeBar": False}, key="weekly_gap",
                                alt="פירוק הפער מהתכנון לפי סיבה")
            if key == "faults":
                for e in tables.get("escalations") or []:
                    st.markdown(f":orange-badge[פתוחה {e['days_open']} ימים · חורגת מזמן הטיפול] **{e['id']} · "
                                f"{e['inverter_id']}** — הפסד מצטבר **{e['loss_ils']:,.0f} ₪** מאז הפתיחה")
                    if e.get("manager_notes"):
                        st.caption(f":material/sticky_note_2: הערת הפרויקטור: {e['manager_notes']}")
            if s:
                st.markdown("\n".join(f"- {p}" for p in s["points"]))
                st.caption(":material/auto_awesome: פרשנות AI · המספרים מחושבים בקוד")

    for i, pl in enumerate(r.get("proposed_lessons", [])):
        lesson_card(i, pl, now)
