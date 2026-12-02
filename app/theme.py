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
[data-testid="stSidebar"] {{ background: {t['card']}; overflow: hidden; border: none !important; box-shadow: none !important; }}
/* collapsed sidebar: nothing may spill or leave a line on the main area */
[data-testid="stSidebar"][aria-expanded="false"] {{ border: none !important; box-shadow: none !important; background: transparent; }}
[data-testid="stSidebar"][aria-expanded="false"] [data-testid="stSidebarContent"],
[data-testid="stSidebar"][aria-expanded="false"] [data-testid="stSidebarUserContent"] {{ visibility: hidden; }}
[data-testid="stHeader"] {{ background: transparent; }}
/* product look: no Deploy button, no Streamlit main menu */
[data-testid="stAppDeployButton"], [data-testid="stMainMenu"], #MainMenu {{ display: none !important; }}
/* every card / rectangle: one uniform surface, slightly lighter than the page */
[data-testid="stVerticalBlockBorderWrapper"], [data-testid="stExpander"] details, [data-testid="stExpander"] summary,
[data-testid="stMetric"], [data-testid="stStatusWidget"], [data-testid="stTable"] {{
  background: {t['card']} !important; border-color: {t['border']} !important; border-radius: 14px;
}}
/* alerts: same card surface as every other rectangle; the coloured icon and text keep the meaning */
[data-testid="stAlertContainer"], [data-testid="stAlert"] [role="alert"] {{
  background: {t['card']} !important; border: 1px solid {t['border']} !important; border-radius: 14px; }}
/* compact metric cards everywhere: low, small number, little inner space; labels wrap instead of truncating */
[data-testid="stMetric"] {{ padding: 5px 11px 6px; height: auto !important; }}
[data-testid="stMetric"] > div {{ padding: 2px 0 !important; }}
[data-testid="stMetricValue"] {{ font-size: 1.3rem !important; line-height: 1.25; }}
[data-testid="stMetricLabel"] {{ min-height: 0 !important; }}
[data-testid="stMetricLabel"] p {{ color: {t['muted']}; font-size: 0.8rem; }}
[data-testid="stMetricLabel"] *, [data-testid="stMetricValue"] * {{ white-space: normal !important; overflow: visible !important;
  text-overflow: clip !important; }}
/* compact page head: the site name / clock line sits right under the top tabs */
[data-testid="stMainBlockContainer"] {{ padding-top: 2.6rem !important; }}
/* the one thin strip under the head (counts + the code's alerts) */
.st-key-kpi_strip {{ padding: 4px 12px !important; gap: 0.4rem 1.1rem !important; }}
.st-key-kpi_strip p {{ font-size: 0.88rem; line-height: 1.5; }}
/* event list rows: the current event's row and the history lines, same type size */
.st-key-event_row {{ gap: 0.3rem !important; }}
/* small metric cards inside the manager report: text must fit, never truncate */
.st-key-mgr_metrics [data-testid="stMetricValue"] {{ font-size: 1rem !important; }}
.st-key-mgr_metrics [data-testid="stMetricValue"] *, .st-key-mgr_metrics [data-testid="stMetricDelta"] * {{
  white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }}
.st-key-mgr_metrics [data-testid="stMetricDelta"] {{ font-size: 0.75rem !important; }}
.stButton button[kind="primary"] {{ background: {t['accent']}; border-color: {t['accent']}; color: #04121a; font-weight: 600; }}
.stButton button[kind="primary"]:hover {{ filter: brightness(1.1); }}
.stButton button[kind="primary"]:disabled {{ background: transparent; color: {t['muted']}; border-color: {t['border']}; }}
h1, h2, h3, h4, h5, h6 {{ color: {t['text']}; }}
.st-key-notif_card, [class*="st-key-notif_head"], .st-key-notif_week {{ border-inline-start: 4px solid {t['accent']} !important; }}
</style>"""


def apply() -> None:
    st.html(css(current()))


def dot(state: str) -> str:
    """Status dot + word as inline HTML-free markdown (coloured circle via Material icon colours)."""
    return {"open": ":red[●] פתוח", "in_progress": ":orange[●] בטיפול", "done": ":green[●] טופל",
            "info": ":gray[●] מידע"}[state]
