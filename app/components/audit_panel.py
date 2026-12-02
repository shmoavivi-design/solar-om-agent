"""Audit log panel (SPEC §11): fixed at the bottom of the demo tab; select a row to see its full JSON."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import config
from core.db import connect

COMPONENT_HE = {"scanner": "סורק", "filter": "סינון", "rules": "כללים", "urgency": "דחיפות", "watchlist": "מעקב",
                "investigator": "סוכן חקירה", "weekly": "סוכן שבועי", "validator": "בודק", "human": "אדם", "mcp": "כלי MCP"}


def _summary(details: str) -> str:
    try:
        d = json.loads(details or "{}")
    except json.JSONDecodeError:
        return ""
    for k in ("reasoning", "reasons", "errors", "args"):
        if d.get(k):
            v = d[k]
            return "; ".join(map(str, v)) if isinstance(v, list) else json.dumps(v, ensure_ascii=False)
    return ", ".join(f"{k}={v}" for k, v in list(d.items())[:3])[:140]


def render(since_id: int = 0, limit: int = 60) -> None:
    with connect(config.WORKING_DB, read_only=True) as conn:
        df = pd.read_sql("SELECT id, ts, component, action, incident_id, details_json, duration_ms FROM audit_log "
                         "WHERE id > ? ORDER BY id DESC LIMIT ?", conn, params=(since_id, limit))
    st.subheader(":material/receipt_long: יומן ביקורת")
    if df.empty:
        st.caption("עוד אין רישומים בתרחיש הזה.")
        return
    view = pd.DataFrame({
        "זמן מדומה": df.ts, "רכיב": df.component.map(COMPONENT_HE).fillna(df.component), "פעולה": df.action,
        "פרטים": df.details_json.map(_summary), "ms": df.duration_ms,
    })
    sel = st.dataframe(view, hide_index=True, height=280, on_select="rerun", selection_mode="single-row",
                       key="audit_table", alt="יומן ביקורת: כל צעד של כל רכיב")
    rows = sel.selection.rows if sel else []
    if rows:
        st.json(json.loads(df.details_json.iloc[rows[0]] or "{}"), expanded=True)
    else:
        st.caption("בחר שורה כדי לראות את כל הפרטים (קלט, פלט, נימוק).")
