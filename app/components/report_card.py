"""The briefing / investigation report card (SPEC §12): computed facts vs. AI interpretation are
visually distinct; every number in the agent's text was substituted by code from a metric."""
from __future__ import annotations

import streamlit as st

from core.urgency import LABELS_HE, rank

FAULT_HE = {"insulation": "בידוד", "cooling": "קירור", "soiling": "אבק", "sensor": "חיישן", "grid": "רשת",
            "comms": "תקשורת", "hardware": "חומרה", "unknown": "לא ידוע"}
CONF_HE = {"low": "נמוך", "medium": "בינוני", "high": "גבוה"}
SRC_HE = {"incident": "תקלה", "manual": "מדריך יצרן", "weather": "מזג אוויר", "cleaning": "ניקוי", "lesson": "לקח",
          "readings": "נתוני ייצור", "inverter_info": "פרטי ממיר", "curtailment": "הוראת הגבלה"}
SRC_ICON = {"incident": "history", "manual": "menu_book", "weather": "partly_cloudy_day", "cleaning": "cleaning_services",
            "lesson": "school", "readings": "show_chart", "inverter_info": "memory", "curtailment": "power"}
URG_COLOR = {"now": "red", "next_business_day": "orange", "planned_visit": "blue"}


def render(view: dict) -> None:
    r, req = view["rendered"], view["request"]
    title = "תדריך לטכנאי" if r["mode"] == "briefing" else "דוח חקירה"
    with st.container(border=True):
        head = st.container(horizontal=True, vertical_alignment="center")
        head.subheader(f":material/smart_toy: {title} — {r['inverter_id']}")
        head.badge("פרשנות AI", icon=":material/auto_awesome:", color="violet")
        if view.get("source") == "backup":
            head.badge("ריצה שמורה", icon=":material/history:", color="gray")
        if view["status"] == "unverified":
            head.badge("לא אומת", icon=":material/warning:", color="orange")
        else:
            head.badge("אומת ע\"י הבודק", icon=":material/verified:", color="green")

        st.markdown(f"**סיבה משוערת:** {r['probable_cause']}")
        floor = req.get("urgency_floor")
        cols = st.columns(3)
        cols[0].metric("סוג תקלה", FAULT_HE[r["fault_type"]], border=True)
        cols[1].metric("ביטחון", CONF_HE[r["confidence"]], border=True)
        raised = floor and rank(r["recommended_urgency"]) > rank(floor)
        cols[2].metric("דחיפות מומלצת", LABELS_HE[r["recommended_urgency"]], border=True,
                       delta=f"הועלה מרצפת הקוד: {LABELS_HE[floor]}" if raised else "= רצפת הקוד",
                       delta_color="off" if not raised else "inverse", delta_arrow="up" if raised else "off")
        st.caption(f":material/gavel: **נימוק הדחיפות:** {r['urgency_reason']}")

        st.markdown("##### ראיות")
        for e in r["evidence"]:
            st.markdown(f":material/{SRC_ICON[e['source_type']]}: {e['text']}  \n"
                        f":gray-badge[{SRC_HE[e['source_type']]}: {e['source_id']}]")

        left, right = st.columns([3, 2])
        with left:
            st.markdown("##### צ'קליסט לשטח")
            for i, c in enumerate(r["field_checklist"]):
                st.checkbox(c, key=f"chk_{view.get('result_path') or view.get('saved_from')}_{i}")
        with right:
            if r.get("warranty_note"):
                st.info(r["warranty_note"], title="אחריות", icon=":material/verified_user:")
            if r.get("lessons_used"):
                st.success(", ".join(r["lessons_used"]), title="לקחים שנעשה בהם שימוש", icon=":material/school:")
        st.markdown(f"> **לפרויקטור:** {r['summary_for_manager']}")
