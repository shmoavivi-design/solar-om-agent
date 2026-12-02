"""Demo state machine: scenario → checkpoints → pipeline steps / agent run / human approval.

The sidebar drives the whole presentation (scenarios 1–3 live, scenario 4 = weekly report).
'Previous step' restores the snapshot before the last step. The agent never runs twice in a scenario:
its result is cached, so stepping back and forward again shows the saved result.
Everything lives in st.session_state; the page only renders.
"""
from __future__ import annotations

from dataclasses import asdict

import streamlit as st

import config
from core.db import connect
from core.pipeline import step
from generator.scenarios import load_scenarios, prepare_working_db

ENABLED_SCENARIOS = ["scenario_1", "scenario_2", "scenario_3", "scenario_4"]
SNAPSHOT_KEYS = ("cp", "now", "prev_now", "step", "request", "agent", "incident_id", "feedback_id")


@st.cache_data
def scenarios() -> dict:
    return load_scenarios()


def checkpoints(key: str) -> list[str]:
    return scenarios()[key]["checkpoints"]


def is_weekly(key: str | None = None) -> bool:
    return bool(scenarios()[key or st.session_state.scenario].get("weekly"))


def reset(key: str) -> None:
    """Fresh working.db for the scenario, then run the first checkpoint."""
    prepare_working_db(key)
    with connect(config.WORKING_DB) as conn:
        audit_since = conn.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()[0]
    st.session_state.update(scenario=key, cp=0, now=None, prev_now=None, step=None, request=None, agent=None,
                            agent_cache=None, run_agent=False, incident_id=None, feedback_id=None,
                            audit_since=audit_since, history=[], step_cache={}, feedback_dialog=False,
                            event_open=False, event_note=None, note_input="",
                            weekly_open=False)
    advance(record=False)


def ensure_state() -> None:
    if "scenario" not in st.session_state:
        st.session_state.backup_mode = False
        reset(ENABLED_SCENARIOS[0])
        _jump_from_url()


def _jump_from_url() -> None:
    """Dev aid for screenshots (README, visual checks): ?s=3&steps=4 (&open=1) opens scenario 3 after 4 'next' steps,
    in backup mode with no replay delay, so no live agent run is spent. Not part of the presentation."""
    q = st.query_params
    if "s" not in q:
        return
    ss = st.session_state
    ss.backup_mode, ss.instant_replay = True, True
    reset(f"scenario_{q['s']}")
    for _ in range(int(q.get("steps", 0))):
        advance()
    if q.get("open"):                       # ?open=1: the current event / the weekly report row opened
        ss.weekly_open = ss.event_open = True


def next_item() -> str | None:
    cps = checkpoints(st.session_state.scenario)
    return cps[st.session_state.cp] if st.session_state.cp < len(cps) else None


def _snapshot() -> dict:
    return {k: st.session_state.get(k) for k in SNAPSHOT_KEYS}


def advance(record: bool = True) -> None:
    """'Next step': a time checkpoint runs the pipeline; 'agent' runs the agent (or shows its cached result)."""
    ss = st.session_state
    item = next_item()
    if item is None:
        return
    if item == "approve":                        # only reachable after approval: "the technician is done"
        if ss.incident_id and not ss.feedback_id:
            ss.feedback_dialog = True
        return
    if record:
        ss.history.append(_snapshot())
    if item == "agent":
        ss.event_open = True                     # the agent runs (or its result shows) inside the event: open it
        if ss.agent_cache is not None:
            ss.agent = ss.agent_cache            # already ran once in this scenario: don't run it again
        elif ss.request:
            ss.run_agent = True                  # the page runs it in place, with live steps
        ss.cp += 1
        return
    if is_weekly():
        ss.update(prev_now=ss.now, now=item, step=None, request={"mode": "weekly"})
    else:
        # Each checkpoint runs the pipeline once per scenario: stepping back and forward reuses the result,
        # so the audit log records every step exactly once.
        if item not in ss.step_cache:
            with connect(config.WORKING_DB) as conn:
                ss.step_cache[item] = asdict(step(conn, item, ss.now))
        res = ss.step_cache[item]
        ss.update(prev_now=ss.now, now=item, step=res)
        if res["agent_requests"] and ss.request is None:
            ss.request = res["agent_requests"][0]
    ss.cp += 1


def back() -> None:
    """'Previous step': restore the state before the last step. The agent result stays cached."""
    ss = st.session_state
    if ss.history:
        ss.update(ss.history.pop())
        ss.run_agent = False


def store_agent(view: dict) -> None:
    st.session_state.agent = view
    st.session_state.agent_cache = view


def next_label() -> tuple[str, bool]:
    """Label of the 'next step' button and whether it is enabled."""
    ss = st.session_state
    item = next_item()
    if item is None:
        return "התרחיש הסתיים", False
    if item == "agent":
        if is_weekly():
            return "הפק דוח שבועי", True
        return ("הצג את תוצאת הסוכן" if ss.agent_cache else "הפעל את סוכן החקירה"), bool(ss.request)
    if item == "approve":
        if ss.feedback_id:
            return "התרחיש הסתיים", False
        if ss.incident_id:
            return "הטכנאי סיים", True                # opens the feedback dialog
        return "שליחת טכנאי", False                   # approval happens only on the event board
    return f"הצעד הבא: {int(item[8:10])}.{int(item[5:7])} {item[11:]}", True
