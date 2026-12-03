"""Live demo (SPEC §12). The sidebar runs the whole presentation: scenarios 1–3 step by step, scenario 4 =
the weekly report. Main area: KPI cards, inverter tiles, production chart, event board, audit log."""
import pandas as pd
import streamlit as st

import config
from agents import backup
from agents.investigator import investigate
from agents.weekly import generate
from app import demo_state as ds
from app.components import agent_panel, audit_panel, charts, event_board, report_card, tiles, weekly_view
from core import incidents
from core.db import connect

WEEKDAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
ALERT_COLOR = {"red": "red", "blue": "blue", "yellow": "yellow", "gray": "gray", "green": "green"}
ALERT_ICON = {"red": ":material/error:", "blue": ":material/power:", "yellow": ":material/visibility:",
              "gray": ":material/cloud:", "green": ":material/check_circle:"}

ds.ensure_state()
ss = st.session_state
sc = ds.scenarios()[ss.scenario]
weekly = ds.is_weekly()

# ----------------------------------------------------------------------------- sidebar (presentation control)
with st.sidebar:
    st.subheader(":material/movie: תרחיש")
    choice = st.selectbox("בחירת תרחיש", ds.ENABLED_SCENARIOS, index=ds.ENABLED_SCENARIOS.index(ss.scenario),
                          format_func=lambda k: f"תרחיש {k[-1]} — {ds.scenarios()[k]['title']}",
                          label_visibility="collapsed", key="scenario_select")
    if choice != ss.scenario:
        ds.reset(choice)
        st.rerun()
    with st.container(border=True):
        st.caption("  \n".join(f"• {b}" for b in sc.get("bullets", [])))
    label, enabled = ds.next_label()
    st.button(label, key="btn_next", on_click=ds.advance, disabled=not enabled, type="primary", width="stretch",
              icon=":material/skip_next:")
    nav = st.container(horizontal=True)
    nav.button("הצעד הקודם", key="btn_back", on_click=ds.back, disabled=not ss.history, width="stretch",
               icon=":material/skip_previous:")
    nav.button("איפוס", key="btn_reset", on_click=ds.reset, args=(ss.scenario,), width="stretch",
               icon=":material/restart_alt:")
    st.toggle("מצב גיבוי (ריצה שמורה)", key="backup_mode",
              help="מנגן ריצה שמורה ומאומתת של הסוכן במקום ריצה חיה. עובר לזה גם אוטומטית אם הסוכן החי לא זמין.")
    st.divider()
    st.caption(":material/science: סימולציה — אתר בדיוני, נתונים ומחברים מדומים. הסוכנים רצים חי על Claude.")


def run_agent(kind: str, live) -> None:
    """Run the agent in place with live steps (or the saved run); store the result."""
    ss.run_agent = False
    status = st.status("הסוכן חוקר… קורא נתונים דרך הכלים שלו", expanded=True)   # spinner while waiting

    def on_step(s):
        with status:
            agent_panel.write_step(s)

    def on_fallback(reason: str):                 # a live run that did not finish in time / failed
        status.update(label=agent_panel.FALLBACK_TEXT)
        with status:
            st.caption(f":material/history: {agent_panel.FALLBACK_TEXT}")

    view = backup.run_with_fallback(kind, lambda: live(on_step), audit_db=config.WORKING_DB, demo_now=ss.now,
                                    on_step=on_step, force_backup=ss.backup_mode, announce=False,
                                    on_fallback=on_fallback,
                                    delay_s=0 if ss.get("instant_replay") else backup.REPLAY_DELAY_S)
    ds.store_agent(view)
    status.update(label=agent_panel.summary_label(view), expanded=False,
                  state="complete" if view["status"] != "failed" else "error")


# ----------------------------------------------------------------------------- header: simulated clock
now = pd.Timestamp(ss.now)
st.markdown(f":material/solar_power: **{config.SITE_NAME}** &nbsp;·&nbsp; :material/schedule: "
            f"יום {WEEKDAYS[now.weekday()]}, {now.day}.{now.month}, {now:%H:%M}")

# ============================================================================= scenario 4: weekly report
if weekly:
    if ss.run_agent:
        run_agent("weekly", lambda on_step: generate(config.WORKING_DB, label="weekly", on_step=on_step,
                                                     timeout_s=config.AGENT_DEADLINE_S["weekly"]))
    elif ss.agent:
        agent_panel.render_done(ss.agent)
    if ss.agent and ss.agent.get("rendered"):
        weekly_view.render(ss.agent, ss.now)          # the sent cards, then the report itself as a collapsed row
    elif not ss.run_agent:
        st.caption("הקוד מחשב את כל המדדים; הסוכן השבועי מפרש אותם. לחץ \"הפק דוח שבועי\" בסרגל.")
    audit_panel.render(since_id=ss.audit_since)
    st.stop()

# ============================================================================= scenarios 1–3: live demo
res = ss.step
states = [t["state"] for t in res["tiles"].values()]
with connect(config.WORKING_DB, read_only=True) as conn:
    site_mw = conn.execute("SELECT SUM(ac_kw) / 1000 FROM readings WHERE ts = ?", (ss.now,)).fetchone()[0] or 0
# One thin strip instead of KPI cards + alert boxes: counts, site production, and the code's alerts.
healthy = states.count("ok") + states.count("curtailed")       # curtailed inverters are healthy, just capped
strip = st.container(horizontal=True, border=True, vertical_alignment="center", gap="medium", key="kpi_strip")
strip.markdown(f":green[:material/check_circle:] **{healthy}/{len(states)}** תקינים")
strip.markdown(f":red[:material/error:] **{states.count('fault')}** תקלות")
strip.markdown(f":yellow[:material/visibility:] **{states.count('watch')}** במעקב")
strip.markdown(f":material/solar_power: **{site_mw:,.1f} MW** ייצור עכשיו")
alerts = [f":{ALERT_COLOR[a['level']]}[{ALERT_ICON[a['level']]} {a['text']}]" for a in res["alerts"]]
if not res["alerts"] and not res["watchlist"]:
    alerts = [":green[:material/check_circle: כל הממירים תקינים. אין חריגות.]"]
if alerts:
    strip.markdown("  \n".join(alerts), width="stretch")

tiles.render(res["tiles"])
focus = sc.get("inverter")
watch_days = 1
if ss.request and ss.request.get("since_ts"):
    watch_days = (now.normalize() - pd.Timestamp(ss.request["since_ts"]).normalize()).days + 1
elif res["watchlist"]:
    watch_days = res["watchlist"][0]["days_seen"]
cur = sc.get("curtailment")
cap = (config.INVERTER_AC_KW * cur["limit_pct"] / 100,
       (f"{sc['date']} {cur['start']}", f"{sc['date']} {cur['end']}")) if cur else (None, None)
zoom = bool(res["watchlist"]) or bool(ss.request and ss.request["mode"] == "investigation")
# Every inverter as a faint line, the model median dashed, the focus inverter strong. Scenario 3 (partial drop):
# daytime only and a y axis that does not start at 0, so the 7.5% dip is obvious. No shaded area.
st.plotly_chart(charts.production_chart(ss.now, focus, days=max(1, watch_days), hours=(9, 17) if zoom else (5, 20),
                                        zoom=zoom,
                                        cap_kw=cap[0], cap_window=cap[1]),
                config={"displayModeBar": False},
                alt=f"ייצור כל הממירים עד {now:%H:%M}" + (f", {focus} מודגש מול חציון הדגם" if focus else ""))


@st.dialog("הטכנאי חזר מהשטח")
def feedback_dialog():
    st.markdown("האם האבחנה של הסוכן הייתה נכונה?")
    st.caption(f"הסוכן אבחן: {report_card.FAULT_HE[ss.agent['rendered']['fault_type']]}")
    verdict = st.segmented_control("האבחנה", ["צדק", "לא צדק"], key="fb_verdict", label_visibility="collapsed")
    actual = st.text_input("הסיבה בפועל", key="fb_actual", placeholder="למשל: מאוורר תקין, המסננים היו סתומים")
    if st.button("שמור משוב", key="btn_feedback", type="primary", disabled=verdict is None, icon=":material/save:"):
        with connect(config.WORKING_DB) as conn:
            ss.feedback_id = incidents.record_feedback(conn, ss.incident_id, ss.agent["rendered"]["fault_type"],
                                                       verdict == "צדק", actual or None, None, ss.now)
        ss.feedback_dialog = False
        st.rerun()


if ss.get("feedback_dialog") and not ss.feedback_id:
    ss.feedback_dialog = False
    feedback_dialog()

# ----------------------------------------------------------------------------- event board: one list
st.subheader(":material/dashboard: לוח אירועים")
case = next((c for c in res["cases"] if c["urgency_floor"]), None)
info_case = next((c for c in res["cases"] if c["rule"] in ("R2", "R3")), None)
watch = res["watchlist"][0] if res["watchlist"] else None
summaries = res.get("summaries") or []

def save_note(inv: str) -> None:
    text = (ss.get("note_input") or "").strip()
    if text:
        with connect(config.WORKING_DB) as conn:
            incidents.save_note(conn, inv, ss.incident_id, text, ss.now)
        ss.event_note = text


def fault_event_body(inv: str) -> None:
    """The current fault / watch event, open: stage bar, the code's box (grey), the agent's box (turquoise),
    the alert sent to the project manager, the human approval, the note."""
    event_board.timeline(event_board.stage_of(ss))
    event_board.code_box(case, ss.request, watch)
    event_board.notify_strip((ss.request or case or {}).get("urgency_floor"))     # code action, before the agent

    if ss.request and (ss.run_agent or ss.agent):
        with st.container(border=True, key="box_ai"):
            report_card.ai_head(None if ss.run_agent else ss.agent)
            if ss.run_agent:
                run_agent(ss.scenario, lambda on_step: investigate(
                    config.WORKING_DB, ss.request, ss.now, label=f"{ss.scenario}_investigator", on_step=on_step,
                    timeout_s=config.AGENT_DEADLINE_S["investigator"]))
            else:
                agent_panel.render_done(ss.agent)
            if ss.agent and ss.agent.get("rendered"):
                report_card.render(ss.agent, ss.now)

    if ss.agent and ss.agent.get("rendered"):
        report_card.notification(ss.agent, ss.now)
        if ss.incident_id is None:
            if st.button("אשר שליחת טכנאי", key="btn_approve", type="primary", icon=":material/how_to_reg:"):
                with connect(config.WORKING_DB) as conn:
                    ss.incident_id = incidents.approve_dispatch(conn, ss.agent, ss.now, note=ss.get("event_note"))
                st.rerun()
            st.caption("האישור נרשם כקריאה במאגר וביומן. בהדגמה לא נשלח טכנאי בפועל.")
        elif ss.feedback_id is None:
            st.success(f"נפתחה קריאה {ss.incident_id} והתדריך צורף אליה — טכנאי נשלח.",
                       icon=":material/local_shipping:")
        else:
            st.success(f"קריאה {ss.incident_id} טופלה. המשוב נשמר ({ss.feedback_id}) — ייכנס למדד האמינות "
                       "בדוח השבועי.", icon=":material/task_alt:")

    # The project manager's note on the event (e.g. why it is delayed) → database + audit log; the weekly agent
    # reads it.
    if ss.get("event_note"):
        st.caption(f":material/sticky_note_2: **הערת הפרויקטור:** {ss.event_note}")
    row = st.container(horizontal=True, vertical_alignment="bottom")
    row.text_input("הערות", key="note_input", placeholder="למשל: סיבה לעיכוב — אין טכנאי פנוי עד מחר")
    row.button("שמור הערה", key="btn_note", on_click=save_note, args=(inv,), icon=":material/save:")


with st.container(border=True):
    event_board.legend()
    # One continuous list: the current event first (same row format, closed until clicked), then the past
    # incidents. Row: status square · urgency (text, the final one) · date · inverter · description.
    with st.container(key="event_list"):
        if case or watch or ss.request:
            inv = (ss.request or case or watch)["inverter_id"]
            what = "ממיר נפל" if (case and case["rule"] == "R1") else "ירידה חלקית — במעקב"
            urgency = (ss.request or case or {}).get("urgency_floor")
            if ss.agent and ss.agent.get("rendered"):
                what += f" — {report_card.FAULT_HE[ss.agent['rendered']['fault_type']]}"
                urgency = ss.agent["rendered"]["recommended_urgency"]
            if event_board.event_header(event_board.status_of(ss), urgency, now, inv, what, force_open=ss.run_agent):
                with st.container(border=True):
                    fault_event_body(inv)
        elif info_case or summaries:                      # curtailment: closed by code, not a fault
            title = "הגבלת רשת" if (info_case and info_case["rule"] == "R2") or summaries else "מזג אוויר"
            if event_board.event_header("info", None, now, "כל האתר", f"{title} — נרשם, לא תקלה"):
                with st.container(border=True):
                    event_board.code_box(None, None, None, curtailment=cur, summary=summaries[0] if summaries else None)
                    event_board.notify_strip(None, closed_by_code=True)
        event_board.history_rows(ss.now, exclude={ss.incident_id} if ss.incident_id else set())

# ----------------------------------------------------------------------------- audit log
audit_panel.render(since_id=ss.audit_since)
