"""Live demo tab (SPEC §12): scenario → 'next step' → tiles, chart, alerts → live agent → report → approval."""
import pandas as pd
import streamlit as st

import config
from agents import backup
from agents.investigator import investigate
from app import demo_state as ds
from app.components import agent_panel, audit_panel, charts, report_card, tiles
from core import incidents
from core.db import connect

WEEKDAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
ALERT = {"red": st.error, "blue": st.info, "yellow": st.warning, "gray": st.info, "green": st.success}
ALERT_ICON = {"red": ":material/error:", "blue": ":material/power:", "yellow": ":material/visibility:",
              "gray": ":material/cloud:", "green": ":material/check_circle:"}

ds.ensure_state()
ss = st.session_state
sc = ds.scenarios()[ss.scenario]

# ----------------------------------------------------------------------------- sidebar (demo only)
with st.sidebar:
    st.subheader(":material/movie: תרחיש")
    choice = st.selectbox("בחירת תרחיש", ds.ENABLED_SCENARIOS, index=ds.ENABLED_SCENARIOS.index(ss.scenario),
                          format_func=lambda k: ds.scenarios()[k]["title"], label_visibility="collapsed")
    if choice != ss.scenario:
        ds.reset(choice)
        st.rerun()
    st.caption(sc["description"])
    label, enabled = ds.next_label()
    st.button(label, key="btn_next", on_click=ds.advance, disabled=not enabled, type="primary", width="stretch",
              icon=":material/skip_next:")
    st.button("איפוס תרחיש", key="btn_reset", on_click=ds.reset, args=(ss.scenario,), width="stretch", icon=":material/restart_alt:")
    st.toggle("מצב גיבוי (ריצה שמורה)", key="backup_mode",
              help="מנגן ריצה שמורה ומאומתת של הסוכן במקום ריצה חיה. עובר לזה גם אוטומטית אם הסוכן החי לא זמין.")
    st.divider()
    st.caption(":material/science: סימולציה — אתר בדיוני, נתונים ומחברים מדומים. הסוכנים רצים חי על Claude.")

# ----------------------------------------------------------------------------- header: simulated clock
now = pd.Timestamp(ss.now)
head = st.container(horizontal=True, vertical_alignment="bottom")
head.title(f"{config.SITE_NAME}")
head.markdown(f"### :material/schedule: יום {WEEKDAYS[now.weekday()]}, {now.day}.{now.month}, {now:%H:%M}")

res = ss.step
states = [t["state"] for t in res["tiles"].values()]
with connect(config.WORKING_DB, read_only=True) as conn:
    site_mw = conn.execute("SELECT SUM(ac_kw) / 1000 FROM readings WHERE ts = ?", (ss.now,)).fetchone()[0] or 0
kpi = st.container(horizontal=True)
kpi.metric("ממירים תקינים", f"{states.count('ok')}/{len(states)}", border=True, icon=":material/check_circle:")
kpi.metric("תקלות", states.count("fault"), border=True, icon=":material/error:")
kpi.metric("במעקב", states.count("watch"), border=True, icon=":material/visibility:")
kpi.metric("ייצור האתר עכשיו", f"{site_mw:,.1f} MW", border=True, icon=":material/solar_power:")

for a in res["alerts"]:
    ALERT[a["level"]](a["text"], icon=ALERT_ICON[a["level"]])
if not res["alerts"] and not res["watchlist"]:
    st.success("כל הממירים תקינים. אין חריגות.", icon=":material/check_circle:")

# ----------------------------------------------------------------------------- tiles + chart
tiles.render(res["tiles"])
focus = sc.get("inverter")
st.plotly_chart(charts.production_chart(ss.now, focus), config={"displayModeBar": False},
                alt=f"ייצור כל הממירים היום עד {now:%H:%M}" + (f", {focus} מודגש מול חציון הדגם" if focus else ""))

if res["watchlist"]:
    st.markdown("##### :material/visibility: תקלות במעקב")
    st.dataframe(pd.DataFrame([{"ממיר": w["inverter_id"], "תסמין": w["symptom"], "ממתי": w["since_ts"],
                                "ימים": w["days_seen"], "הפסד מצטבר / סף (₪)":
                                f"{w['cumulative_loss_ils']:,.0f} / {config.WATCHLIST_AGENT_TRIGGER_ILS:,}"}
                               for w in res["watchlist"]]), hide_index=True)

for case in res["cases"]:
    if case["urgency_floor"]:
        with st.container(border=True):
            st.markdown(f"**:material/rule: כלל {case['rule']} → רצפת דחיפות מהקוד: "
                        f"{report_card.LABELS_HE[case['urgency_floor']]}**")
            for why in case["urgency_reasons"]:
                st.caption(f"• {why}")

# ----------------------------------------------------------------------------- agent
if ss.request:
    st.divider()
    st.subheader(":material/smart_toy: סוכן החקירה")
    if ss.run_agent:
        ss.run_agent = False
        status = st.status("הסוכן עובד…", expanded=True)

        def on_step(s):
            with status:
                agent_panel.write_step(s)

        ss.agent = backup.run_with_fallback(
            ss.scenario,
            lambda: investigate(config.WORKING_DB, ss.request, ss.now, label=f"{ss.scenario}_investigator",
                                on_step=on_step),
            audit_db=config.WORKING_DB, demo_now=ss.now, on_step=on_step, force_backup=ss.backup_mode)
        status.update(label=agent_panel.summary_label(ss.agent), expanded=False,
                      state="complete" if ss.agent["status"] != "failed" else "error")
    elif ss.agent:
        agent_panel.render_done(ss.agent)
    else:
        mode = "תדריך לטכנאי" if ss.request["mode"] == "briefing" else "חקירה"
        st.caption(f"הקוד ביקש מהסוכן {mode} על {ss.request['inverter_id']}. לחץ \"הפעל את סוכן החקירה\".")

    if ss.agent and ss.agent.get("rendered"):
        if ss.agent.get("fallback_reason") and not ss.backup_mode:
            st.warning(f"הסוכן החי לא היה זמין ({ss.agent['fallback_reason'][:120]}) — מוצגת הריצה השמורה.",
                       icon=":material/history:")
        report_card.render(ss.agent, ss.now)

        # ------------------------------------------------------------- human in the loop
        with st.container(border=True):
            st.markdown("##### :material/person: החלטת הפרויקטור")
            if ss.incident_id is None:
                verb = "אשר שליחת טכנאי" if ss.request["mode"] == "briefing" else "אשר קריאה"
                if st.button(verb, key="btn_approve", type="primary", icon=":material/how_to_reg:"):
                    with connect(config.WORKING_DB) as conn:
                        ss.incident_id = incidents.approve_dispatch(conn, ss.agent, ss.now)
                    ss.cp = len(ds.checkpoints(ss.scenario))
                    st.rerun()
                st.caption("שום קריאת שירות לא נפתחת בלי אישור שלך. הסוכן רק ממליץ.")
            else:
                st.success(f"נפתחה קריאה {ss.incident_id} והתדריך צורף אליה. נרשם ביומן.",
                           icon=":material/task_alt:")
                if ss.feedback_id is None:
                    st.markdown("**הסוכן צדק?** (בעולם אמיתי: חלק מטופס סגירת הקריאה של הטכנאי)")
                    fb = st.feedback("thumbs", key="fb_thumbs")
                    actual = st.text_input("הסיבה בפועל (אם הסוכן טעה)", key="fb_actual")
                    if st.button("שמור משוב", key="btn_feedback", disabled=fb is None, icon=":material/save:"):
                        with connect(config.WORKING_DB) as conn:
                            ss.feedback_id = incidents.record_feedback(
                                conn, ss.incident_id, ss.agent["rendered"]["fault_type"], fb == 1, actual or None,
                                None, ss.now)
                        st.rerun()
                else:
                    st.caption(f":material/check: משוב נשמר ({ss.feedback_id}) — ייכנס למדד האמינות בדוח השבועי.")

# ----------------------------------------------------------------------------- audit log
st.divider()
audit_panel.render(since_id=ss.audit_since)
