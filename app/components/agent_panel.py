"""Live agent steps (SPEC §9.3, §12): a status box that fills as the agent calls its tools, then the
validator's verdict. The same renderer replays saved steps after a rerun or in backup mode."""
from __future__ import annotations

import streamlit as st

ICONS = {"tool": ":material/manage_search:", "result": ":material/subdirectory_arrow_left:",
         "thought": ":material/psychology:", "info": ":material/info:"}


def write_step(s: dict) -> None:
    kind = s["kind"]
    if kind == "validator":
        if s["ok"]:
            st.markdown(f":green[:material/verified: {s['text']}]")
        else:
            st.markdown(f":orange[:material/rule: {s['text']}]")
            for e in s.get("errors", [])[:5]:
                st.caption(f"• {e}")
    elif kind == "result":
        st.caption(f"{ICONS['result']} {s['text']}")
    else:
        st.markdown(f"{ICONS.get(kind, '')} {s['text']}")


FALLBACK_TEXT = "עובר להרצה שמורה"


def summary_label(view: dict) -> str:
    tools = sum(1 for s in view["steps"] if s["kind"] == "tool")
    verdict = {"validated": "הבודק ✓ אומת", "unverified": "הבודק: לא אומת", "failed": "נכשל"}[view["status"]]
    # A live run that fell back (timeout / failure) says so in small type; backup mode chosen on purpose doesn't.
    switched = f" · {FALLBACK_TEXT}" if view.get("fallback_reason") and view["fallback_reason"] != "backup mode selected" else ""
    return f"הסוכן סיים — {tools} קריאות לכלים · {verdict}{switched}"


def render_done(view: dict) -> None:
    with st.status(summary_label(view), state="complete" if view["status"] != "failed" else "error", expanded=False):
        for s in view["steps"]:
            write_step(s)
