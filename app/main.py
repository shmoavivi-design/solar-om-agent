"""Streamlit entry point: page setup, RTL, navigation (SPEC §12)."""
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

st.set_page_config(page_title="Solar O&M Agent", page_icon=":material/solar_power:", layout="wide")
st.html(f"<style>{(Path(__file__).parent / 'rtl.css').read_text(encoding='utf-8')}</style>")

from app import theme  # noqa: E402

with st.sidebar:   # temporary: lets the developer compare design sets in the browser, then pick one
    st.segmented_control("ערכת עיצוב", list(theme.THEMES), default=theme.DEFAULT, key="theme_name",
                         required=True)
theme.apply()

pages = [
    st.Page(Path(__file__).parent / "app_pages" / "demo.py", title="הדגמה חיה", icon=":material/play_circle:",
            default=True),
]
st.navigation(pages, position="top").run()
