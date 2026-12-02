"""Dark design sets inspired by the reference dashboard: near-black page, slightly lighter rounded cards,
hairline borders, KPI cards on top. The accent is never a status colour (green/yellow/red/grey are
reserved for inverter states). CSS here because the developer asked to switch sets live in the browser;
config.toml carries the shared base (dark, radii)."""
from __future__ import annotations

import streamlit as st

THEMES = {
    "גרפיט · סגול": dict(bg="#0b0b0f", card="#16161d", card2="#1d1d26", border="#2a2a35", accent="#8b7cf6",
                         text="#ececf1", muted="#9a9aab"),
    "חצות · טורקיז": dict(bg="#070d17", card="#0f1828", card2="#152035", border="#22304a", accent="#22d3ee",
                          text="#e6eefb", muted="#8ea0bd"),
    "פחם · ורוד": dict(bg="#0c0a0c", card="#181418", card2="#211b21", border="#332a33", accent="#f472b6",
                       text="#f1ecf0", muted="#a8999f"),
}
DEFAULT = "גרפיט · סגול"

# Inverter states: full, bright fills, readable on a shared screen. Same in every set.
STATUS = {
    "ok":        dict(fill="#22c55e", text="#05210f"),
    "watch":     dict(fill="#facc15", text="#2a2100"),
    "fault":     dict(fill="#ef4444", text="#ffffff"),
    "curtailed": dict(fill="#9ca3af", text="#111318"),
}


def current() -> dict:
    return THEMES.get(st.session_state.get("theme_name", DEFAULT), THEMES[DEFAULT])


def css(t: dict) -> str:
    return f"""<style>
.stApp {{ background: {t['bg']}; color: {t['text']}; }}
[data-testid="stSidebar"] {{ background: {t['card']}; border-inline-start: 1px solid {t['border']}; }}
[data-testid="stHeader"] {{ background: transparent; }}
/* cards: bordered containers, expanders, metrics, status */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) ,
div[data-testid="stExpander"] details, [data-testid="stMetric"], [data-testid="stStatusWidget"] {{
  background: {t['card']}; border-color: {t['border']} !important; border-radius: 14px;
}}
[data-testid="stMetric"] {{ padding: 12px 14px; }}
[data-testid="stMetricLabel"] p {{ color: {t['muted']}; }}
div[data-testid="stExpander"] summary {{ background: {t['card']}; border-radius: 14px; }}
/* accent */
.stButton button[kind="primary"] {{ background: {t['accent']}; border-color: {t['accent']}; color: #0b0b0f; font-weight: 600; }}
.stButton button[kind="primary"]:hover {{ filter: brightness(1.1); }}
a, .accent {{ color: {t['accent']}; }}
h1, h2, h3, h4, h5, h6 {{ color: {t['text']}; }}
.st-key-notif_card {{ background: {t['card2']} !important; border-inline-start: 4px solid {t['accent']} !important; }}
</style>"""


def apply() -> None:
    st.html(css(current()))
