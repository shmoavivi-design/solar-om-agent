"""Audit log panel (SPEC §11): fixed at the bottom of the demo. Rendered as an HTML table (st.table) so it
reads right-to-left like the rest of the UI; pick a row to see its full JSON."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import config
from core.db import connect

COMPONENT_HE = {"scanner": "סורק", "filter": "סינון", "rules": "כללים", "urgency": "דחיפות", "watchlist": "מעקב",
                "investigator": "סוכן חקירה", "weekly": "סוכן שבועי", "validator": "בודק", "human": "אדם", "mcp": "כלי MCP"}
ROWS = 15


def _summary(details: str) -> str:
    try:
        d = json.loads(details or "{}")
    except json.JSONDecodeError:
        return ""
    for k in ("reasoning", "reasons", "errors", "args"):
        if d.get(k):
            v = d[k]
            return ("; ".join(map(str, v)) if isinstance(v, list) else json.dumps(v, ensure_ascii=False))[:110]
    return ", ".join(f"{k}={v}" for k, v in list(d.items())[:3])[:110]


def render(since_id: int = 0) -> None:
    with connect(config.WORKING_DB, read_only=True) as conn:
        df = pd.read_sql("SELECT id, ts, component, action, details_json FROM audit_log WHERE id > ? "
                         "ORDER BY id DESC LIMIT ?", conn, params=(since_id, ROWS))
    with st.container(border=True):
        st.markdown(f"**:material/receipt_long: יומן ביקורת** · {ROWS} הרשומות האחרונות בתרחיש")
        if df.empty:
            st.caption("עוד אין רישומים בתרחיש הזה.")
            return
        view = pd.DataFrame({"#": df.id, "זמן מדומה": df.ts.str[5:].str.replace("-", "."),
                             "רכיב": df.component.map(COMPONENT_HE).fillna(df.component), "פעולה": df.action,
                             "פרטים": df.details_json.map(_summary)})
        st.table(view.set_index("#"))
        pick = st.selectbox("פרטים מלאים של רשומה", ["—"] + df.id.astype(str).tolist(), key="audit_pick",
                            help="מה נכנס, מה יצא ועל סמך מה — כפי שנרשם ביומן")
        if pick != "—":
            st.json(json.loads(df.set_index(df.id.astype(str)).details_json[pick] or "{}"), expanded=True)
