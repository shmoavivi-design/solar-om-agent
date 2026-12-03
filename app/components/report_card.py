"""What appears after the agent — three audiences (SPEC §12):
1. the project manager's alert (simulated phone/email notification, shown at once),
2. "report for the project manager" (collapsed): cause, confidence, urgency vs. floor, evidence, warranty,
   and a code-computed chart of the inverter vs. its model median over the relevant period,
3. "technician brief" (collapsed): 3–5 fault-specific items — what to bring, what to check first.
Every number in agent text was substituted by code from a metric."""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from app.components import charts
from core.db import connect
from core.urgency import LABELS_HE, rank

FAULT_HE = {"insulation": "תקלת בידוד", "cooling": "בעיית קירור", "soiling": "אבק", "sensor": "חיישן", "grid": "רשת",
            "comms": "תקשורת", "hardware": "חומרה", "unknown": "לא ידוע", "overtemp": "התחממות"}
CONF_HE = {"low": "נמוך", "medium": "בינוני", "high": "גבוה"}
SRC_HE = {"incident": "תקלה", "manual": "מדריך יצרן", "weather": "מזג אוויר", "cleaning": "ניקוי", "lesson": "לקח",
          "readings": "נתוני ייצור", "inverter_info": "פרטי ממיר", "curtailment": "הוראת הגבלה"}
SRC_ICON = {"incident": "history", "manual": "menu_book", "weather": "partly_cloudy_day", "cleaning": "cleaning_services",
            "lesson": "school", "readings": "show_chart", "inverter_info": "memory", "curtailment": "power"}
URG_ICON = {"now": ":material/notification_important:", "next_business_day": ":material/event:",
            "planned_visit": ":material/calendar_month:"}


def _badges(view: dict, row) -> None:
    row.badge("פרשנות AI", icon=":material/auto_awesome:", color="primary")
    if view["status"] == "unverified":
        row.badge("לא אומת", icon=":material/warning:", color="orange")
    else:
        row.badge("אומת ע\"י הבודק", icon=":material/verified:", color="green")


def notification(view: dict, now: str) -> None:
    """1. The alert the project manager would get on the phone / by email (simulated)."""
    r = view["rendered"]
    t = pd.Timestamp(now)
    sent_card("notif_card", "התראה לפרויקטור", t, f"{r['inverter_id']} · {FAULT_HE[r['fault_type']]}",
              f"{URG_ICON[r['recommended_urgency']]} **דחיפות: {LABELS_HE[r['recommended_urgency']]}**  \n"
              f"{r['alert_headline']}", channel="נשלח במייל ובהודעה לנייד")


def sent_card(key: str, title: str, t: pd.Timestamp, sub: str, body: str, channel: str) -> None:
    """A message 'sent' to a person: the manager alert, the alert to the department head, the weekly-report
    notice. Same look for all three, like a real notification: the site name first and bold, the inverter /
    incident after it in small type, then the message, and a small grey line with who got it and how."""
    with st.container(border=True, key=key):
        st.markdown(f"**{config.SITE_NAME}** &nbsp; :small[:gray[{sub}]]")
        st.markdown(body)
        st.caption(f":material/send: {title} · {channel} · {t:%H:%M}")


HOT_DAY_C = 40


def raise_tag(view: dict, now: str) -> str:
    """'הועלה מ"ביקור מתוכנן": בעיה חוזרת וגל חום' — the level the code set, then why in plain words, built by
    code from the agent's evidence (a past incident = recurring problem) and the weather in the investigated
    period (a day at 40°C or more = heat wave)."""
    r, req = view["rendered"], view["request"]
    why = []
    if any(e["source_type"] == "incident" for e in r["evidence"]):
        why.append("בעיה חוזרת")
    since = (req.get("since_ts") or req.get("since") or now)[:10]
    with connect(config.WORKING_DB, read_only=True) as conn:
        hot = conn.execute("SELECT MAX(max_temp_c) FROM weather_daily WHERE date BETWEEN ? AND ?",
                           (since, now[:10])).fetchone()[0]
    if hot is not None and hot >= HOT_DAY_C:
        why.append("גל חום")
    tag = f"הועלה מ'{LABELS_HE[req['urgency_floor']]}'"
    return f"{tag}: {' ו'.join(why)}" if why else tag


def plain(text: str) -> str:
    """Agent text about urgency, without the internal word 'רצפה' (floor)."""
    for old, new in (("רצפת הקוד", "הרמה שהקוד קבע"), ("הרצפה", "הרמה שהקוד קבע"), ("מהרצפה", "מהרמה שהקוד קבע"),
                     ("רצפה", "הרמה שהקוד קבע")):
        text = text.replace(old, new)
    return text


UPDATED = {"now": "🔔 עודכן: נשלחה התראה מיידית למנהל הפרויקט",
           "next_business_day": "🔔 עודכן: נכנס לסיכום הבוקר של מנהל הפרויקט"}


def updated_notice(view: dict) -> str | None:
    """When the agent raised the urgency above the code's level, the notification changes with it."""
    r, floor = view["rendered"], view["request"].get("urgency_floor")
    if floor and rank(r["recommended_urgency"]) > rank(floor):
        return UPDATED.get(r["recommended_urgency"])
    return None


def findings(view: dict, now: str) -> None:
    """The agent's findings at a glance: diagnosis, confidence, urgency (with the plain-words tag next to it when
    the agent raised the level the code set), and the probable cause."""
    r, req = view["rendered"], view["request"]
    floor = req.get("urgency_floor")
    raised = floor and rank(r["recommended_urgency"]) > rank(floor)
    cols = st.container(key="mgr_metrics").columns(3)
    cols[0].metric("אבחנה", FAULT_HE[r["fault_type"]], border=True)
    cols[1].metric("ביטחון", CONF_HE[r["confidence"]], border=True)
    cols[2].metric("דחיפות", LABELS_HE[r["recommended_urgency"]], border=True,
                   delta=raise_tag(view, now) if raised else None, delta_color="orange", delta_arrow="up")
    if notice := updated_notice(view):
        st.markdown(notice)
    st.markdown(f"**סיבה משוערת:** {r['probable_cause']}")


def ai_head(view: dict | None) -> None:
    """Title of the turquoise box: 'after investigation (agent)' + the AI badge (+ validator verdict)."""
    head = st.container(horizontal=True, vertical_alignment="center")
    head.markdown("**:material/auto_awesome: לאחר חקירה (סוכן)**")
    head.badge("פרשנות AI", icon=":material/auto_awesome:", color="primary")
    if view and view.get("rendered"):
        if view["status"] == "unverified":
            head.badge("לא אומת", icon=":material/warning:", color="orange")
        else:
            head.badge("אומת ע\"י הבודק", icon=":material/verified:", color="green")


def manager_report(view: dict, now: str) -> None:
    """2. Collapsed report: the evidence behind the findings + a code-computed chart."""
    r, req = view["rendered"], view["request"]
    with st.expander(":material/description: דוח לפרויקטור — ראיות וגרף", expanded=False):
        st.caption(f":material/gavel: **נימוק הדחיפות:** {plain(r['urgency_reason'])}")
        st.markdown("###### ראיות")
        for e in r["evidence"]:
            st.markdown(f":material/{SRC_ICON[e['source_type']]}: {e['text']} "
                        f":gray-badge[{SRC_HE[e['source_type']]}: {e['source_id']}]")
        if r.get("warranty_note"):
            st.info(r["warranty_note"], title="אחריות", icon=":material/verified_user:")
        if r.get("lessons_used"):
            st.caption(f":material/school: לקחים שנעשה בהם שימוש: {', '.join(r['lessons_used'])}")

        st.markdown(f"###### {r['inverter_id']} מול חציון הדגם שלו")
        since = req.get("since_ts") or req.get("since") or now
        days = (pd.Timestamp(now).normalize() - pd.Timestamp(since).normalize()).days + 1
        inv_mode = req["mode"] == "investigation"
        st.plotly_chart(charts.production_chart(now, r["inverter_id"], days=max(1, days), height=240, zoom=inv_mode,
                                                hours=(9, 17) if inv_mode else (5, 20)),
                        config={"displayModeBar": False}, key=f"mgr_chart_{r['inverter_id']}",
                        alt=f"{r['inverter_id']} מול חציון הדגם, מחושב בקוד")
        st.caption(":material/calculate: הגרף מחושב בקוד מנתוני הייצור — לא ע\"י הסוכן.")
        st.markdown(f"> **בשורה התחתונה:** {r['summary_for_manager']}")


def technician_brief(view: dict) -> None:
    """3. Collapsed brief: first-time fix — what to bring, what to check first, where."""
    r = view["rendered"]
    with st.expander(":material/engineering: תדריך לטכנאי", expanded=False):
        st.caption("רק מה שספציפי לתקלה הזו — כדי לתקן בביקור הראשון.")
        for kind, title, icon in (("bring", "להביא", ":material/handyman:"), ("check", "לבדוק קודם", ":material/search:")):
            items = [b["text"] for b in r["technician_brief"] if b["kind"] == kind]
            if items:
                st.markdown(f"**{icon} {title}**")
                for t in items:
                    st.markdown(f"- {t}")


def render(view: dict, now: str) -> None:
    """Inside the turquoise box: findings, then the collapsed report and technician brief."""
    findings(view, now)
    manager_report(view, now)
    technician_brief(view)
