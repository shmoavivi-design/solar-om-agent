"""Demo-tab state machine: scenario → checkpoints → pipeline steps / agent run / human approval.

Kept out of the page script so the page only renders. Everything lives in st.session_state.
"""
from __future__ import annotations

from dataclasses import asdict

import streamlit as st

import config
from core.db import connect
from core.pipeline import step
from generator.scenarios import load_scenarios, prepare_working_db

ENABLED_SCENARIOS = ["scenario_1"]          # stage 5, part 1 — scenarios 2 and 3 after the look is approved


@st.cache_data
def scenarios() -> dict:
    return load_scenarios()


def checkpoints(key: str) -> list[str]:
    return scenarios()[key]["checkpoints"]


def reset(key: str) -> None:
    """Fresh working.db for the scenario, then run the first checkpoint."""
    prepare_working_db(key)
    with connect(config.WORKING_DB) as conn:
        audit_since = conn.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()[0]
    st.session_state.update(scenario=key, cp=0, now=None, prev_now=None, step=None, request=None, agent=None,
                            run_agent=False, incident_id=None, feedback_id=None, audit_since=audit_since)
    advance()


def ensure_state() -> None:
    if "scenario" not in st.session_state:
        st.session_state.backup_mode = False
        reset(ENABLED_SCENARIOS[0])


def next_item() -> str | None:
    cps = checkpoints(st.session_state.scenario)
    return cps[st.session_state.cp] if st.session_state.cp < len(cps) else None


def advance() -> None:
    """'Next step' button: a time checkpoint runs the pipeline; 'agent' asks the page to run the agent."""
    item = next_item()
    if item is None or item == "approve":
        return
    if item == "agent":
        if st.session_state.request:
            st.session_state.run_agent = True        # the page runs it in place, with live steps
        st.session_state.cp += 1
        return
    with connect(config.WORKING_DB) as conn:
        res = step(conn, item, st.session_state.now)
    st.session_state.update(prev_now=st.session_state.now, now=item, step=asdict(res))
    if res.agent_requests and st.session_state.request is None:
        st.session_state.request = res.agent_requests[0]
    st.session_state.cp += 1


def next_label() -> tuple[str, bool]:
    """Label of the 'next step' button and whether it is enabled."""
    item = next_item()
    if item is None:
        return "התרחיש הסתיים", False
    if item == "agent":
        return "הפעל את סוכן החקירה", bool(st.session_state.request)
    if item == "approve":
        return "ממתין לאישור הפרויקטור", False
    return f"הצעד הבא: {item[8:10]}.{int(item[5:7])} {item[11:]}", True
