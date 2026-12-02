"""Scenario 4 — the weekly report in the main area (SPEC §9.2). Each section: computed data first
("מחושב"), then the agent's assessment ("פרשנות AI"). Charts and the escalation cards come in part E."""
from __future__ import annotations

import streamlit as st

from core.metrics import fmt

SECTIONS = [("plan", "ייצור מול תכנון", ":material/trending_up:",
             ["gap_total_pct", "gap_uncontrollable_share_pct", "eom_gap_no_cleaning_pct", "eom_gap_with_cleaning_pct"]),
            ("faults", "תקלות", ":material/build:",
             ["incidents_opened_week", "incidents_closed_week", "incidents_open_now", "faults_loss_week_ils"]),
            ("cleaning", "ניקיון", ":material/cleaning_services:",
             ["soiling_loss_since_cleaning_ils", "cleaning_cost_ils", "days_to_breakeven", "rain_forecast_mm"]),
            ("degradation", "בלאי", ":material/hourglass_bottom:",
             ["degradation_b_estimated_pct_per_year", "degradation_spec_pct_per_year", "degradation_b_vs_a_gap_pct"]),
            ("system", "אמינות המערכת ולקחים", ":material/verified:",
             ["cases_closed_by_rules_week", "cases_to_agent_week", "validator_rejections_week", "agent_accuracy_pct"])]


def render(view: dict) -> None:
    r, m = view["rendered"], view["metrics"]
    st.subheader(f":material/summarize: {r['headline']}")
    by_key = {s["key"]: s for s in r["sections"]}
    for key, title, icon, keys in SECTIONS:
        with st.container(border=True):
            st.markdown(f"#### {icon} {title}")
            row = st.container(horizontal=True)
            for k in keys:
                if k in m:
                    row.metric(m[k]["description"], fmt(m[k]), border=True)
            st.caption(":material/calculate: מחושב בקוד")
            s = by_key.get(key)
            if s:
                st.badge("פרשנות AI", icon=":material/auto_awesome:", color="violet")
                st.markdown(s["assessment"])
                for rec in s["recommendations"]:
                    st.markdown(f"- {rec}")
    for pl in r.get("proposed_lessons", []):
        with st.container(border=True):
            st.markdown("#### :material/school: לקח מוצע — ממתין לאישור")
            st.markdown(f"**דפוס:** {pl['pattern']}  \n**לקח:** {pl['lesson']}  \n"
                        f":gray-badge[מבוסס על: {', '.join(pl['based_on'])}]")
