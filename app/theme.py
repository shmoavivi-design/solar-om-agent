"""Design: "midnight · cyan" (chosen by the developer, 2.12). Dark page, slightly lighter rounded cards,
hairline borders. The accent (cyan) is never a status colour — green/yellow/red/grey are reserved for
inverter states. config.toml carries the base theme; this CSS adds card surfaces, hides the Streamlit
chrome (product look), and fixes the RTL sidebar overflow."""
from __future__ import annotations

import streamlit as st

THEME = dict(bg="#070d17", card="#0f1828", card2="#152035", border="#22304a", accent="#22d3ee",
             text="#e6eefb", muted="#8ea0bd")

# Inverter states: full, bright fills, readable on a shared screen.
STATUS = {
    "ok":        dict(fill="#22c55e", text="#05210f"),
    "watch":     dict(fill="#facc15", text="#2a2100"),
    "fault":     dict(fill="#ef4444", text="#ffffff"),
    "curtailed": dict(fill="#9ca3af", text="#111318"),
}


def current() -> dict:
    return THEME


def css(t: dict) -> str:
    return f"""<style>
.stApp {{ background: {t['bg']}; color: {t['text']}; }}
[data-testid="stSidebar"] {{ background: {t['card']}; border-inline-start: 1px solid {t['border']}; overflow: hidden; }}
/* RTL fix: when the sidebar is collapsed its right-aligned text used to spill onto the main area */
[data-testid="stSidebar"][aria-expanded="false"] [data-testid="stSidebarContent"],
[data-testid="stSidebar"][aria-expanded="false"] [data-testid="stSidebarUserContent"] {{ visibility: hidden; }}
[data-testid="stHeader"] {{ background: transparent; }}
/* product look: no Deploy button, no Streamlit main menu */
[data-testid="stAppDeployButton"], [data-testid="stMainMenu"], #MainMenu {{ display: none !important; }}
/* cards */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]),
div[data-testid="stExpander"] details, [data-testid="stMetric"], [data-testid="stStatusWidget"] {{
  background: {t['card']}; border-color: {t['border']} !important; border-radius: 14px;
}}
[data-testid="stMetric"] {{ padding: 12px 14px; }}
[data-testid="stMetricLabel"] p {{ color: {t['muted']}; }}
div[data-testid="stExpander"] summary {{ background: {t['card']}; border-radius: 14px; }}
.stButton button[kind="primary"] {{ background: {t['accent']}; border-color: {t['accent']}; color: #04121a; font-weight: 600; }}
.stButton button[kind="primary"]:hover {{ filter: brightness(1.1); }}
h1, h2, h3, h4, h5, h6 {{ color: {t['text']}; }}
.st-key-notif_card, .st-key-notif_head, .st-key-notif_week {{ background: {t['card2']} !important;
  border-inline-start: 4px solid {t['accent']} !important; }}
.evt-dot {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-inline-end:6px; vertical-align:middle; }}
</style>"""


def apply() -> None:
    st.html(css(current()))


def dot(state: str) -> str:
    """Status dot + word as inline HTML-free markdown (coloured circle via Material icon colours)."""
    return {"open": ":red[●] פתוח", "in_progress": ":orange[●] בטיפול", "done": ":green[●] טופל",
            "info": ":gray[●] מידע"}[state]
