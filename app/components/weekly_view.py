"""Scenario 4 — the weekly report (SPEC §9.2, compact version decided 2.12).

Top: two "sent" cards (escalation to the department head; the report itself was sent), then the bottom line
(3 points). "Production vs plan" holds the report's only chart (cumulative vs plan + two paths + gap bar).
The other sections are collapsible: a title + one line; inside, 1–2 key numbers and 2–3 short points.
Every number is computed by code; agent text references metrics only."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from app.components import charts
from app.components.report_card import FAULT_HE, sent_card
from core.metrics import fmt

SECTIONS = {
    "plan": ("ייצור מול תכנון", ":material/trending_up:", ["gap_total_pct", "gap_uncontrollable_share_pct"]),
    "faults": ("תקלות", ":material/build:", ["incidents_open_now", "escalations_count"]),
    "cleaning": ("ניקיון", ":material/cleaning_services:", ["days_to_breakeven", "soiling_loss_since_cleaning_ils"]),
    "degradation": ("בלאי", ":material/hourglass_bottom:", ["degradation_b_estimated_pct_per_year",
                                                          "degradation_b_vs_a_gap_pct"]),
    "system": ("אמינות המערכת ולקחים", ":material/verified:", ["agent_accuracy_pct", "validator_rejections_week"]),
}


def _cards(m: dict, keys: list[str]) -> None:
    row = st.container(horizontal=True)
    for k in keys:
        if k in m:
            row.metric(m[k]["description"], fmt(m[k]), border=True)


def sent_cards(view: dict, now: str) -> None:
    m, esc = view["metrics"], (view.get("tables") or {}).get("escalations") or []
    t = pd.Timestamp(now)
    if esc:
        e = esc[0]
        sent_card("notif_head", "התראה לראש המחלקה", t,
                  f":material/priority_high: **{e['id']} · {e['inverter_id']} · {FAULT_HE.get(e['fault_type'], e['fault_type'])}"
                  f" — לא טופלה בזמן**  \nפתוחה {e['days_open']} ימים בלי טכנאי ({e['business_days_open']} ימי עבודה; "
                  f"לפי רמת \"יום העבודה הבא\" — עד 3). הפסד מצטבר מאז הפתיחה: **{e['loss_ils']:,.0f} ₪**.")
    sent_card("notif_week", "הדוח השבועי נשלח לפרויקטור ולראש המחלקה", t,
              f":material/summarize: שבוע 5–11.7 · פער מהתכנון {fmt(m['gap_total_pct'])} · "
              f"{fmt(m['incidents_open_now'])} פתוחות" + (" · הסלמה אחת" if esc else ""))


def render(view: dict, now: str) -> None:
    r, m, tables = view["rendered"], view["metrics"], view.get("tables") or {}
    sent_cards(view, now)

    with st.container(border=True):
        head = st.container(horizontal=True, vertical_alignment="center")
        head.markdown("#### :material/summarize: השורה התחתונה")
        head.badge("פרשנות AI", icon=":material/auto_awesome:", color="violet")
        st.markdown("\n".join(f"- {p}" for p in r["bottom_line"]))

    by_key = {s["key"]: s for s in r["sections"]}
    for key, (title, icon, keys) in SECTIONS.items():
        s = by_key.get(key, {})
        with st.expander(f"{icon} **{title}** — {s.get('summary_line', '')}", expanded=(key == "plan")):
            if key == "plan":
                cols = st.container(horizontal=True)
                cols.metric("סוף החודש בלי ניקוי", fmt(m["eom_gap_no_cleaning_pct"]), border=True)
                cols.metric("סוף החודש עם ניקוי", fmt(m["eom_gap_with_cleaning_pct"]), border=True)
                cols.metric("ההפרש עד סוף החודש", fmt(m["cleaning_benefit_ils"]), border=True)
                st.plotly_chart(charts.cumulative_vs_plan(tables, m), config={"displayModeBar": False},
                                key="weekly_cum", alt="ייצור מצטבר מול תכנון, עם תחזית לסוף החודש עם ניקוי ובלי")
                st.caption(f":material/stacked_bar_chart: פער מהתכנון {fmt(m['gap_total_pct'])} — "
                           ":gray[אפור: לא בשליטתנו] · :orange[כתום: בשליטתנו]")
                st.plotly_chart(charts.gap_bar(m), config={"displayModeBar": False}, key="weekly_gap",
                                alt="פירוק הפער מהתכנון לפי סיבה")
            else:
                _cards(m, keys)
            if key == "faults":
                for e in tables.get("escalations") or []:
                    st.markdown(f":red-badge[:material/priority_high: לא טופלה — הוסלמה] **{e['id']} · "
                                f"{e['inverter_id']}** — פתוחה {e['days_open']} ימים, הפסד מצטבר "
                                f"**{e['loss_ils']:,.0f} ₪** מאז הפתיחה")
            if s:
                st.markdown("\n".join(f"- {p}" for p in s["points"]))
                st.caption(":material/auto_awesome: פרשנות AI · המספרים מחושבים בקוד")

    for pl in r.get("proposed_lessons", []):
        with st.container(border=True):
            st.markdown(f"**:material/school: לקח מוצע — ממתין לאישור:** {pl['lesson']}")
            st.caption(f"דפוס: {pl['pattern']} · מבוסס על: {', '.join(pl['based_on'])}")
