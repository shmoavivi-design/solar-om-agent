"""Streamlit entry point: page setup, RTL, navigation (SPEC §12)."""
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

st.set_page_config(page_title="Solar O&M Agent", page_icon=":material/solar_power:", layout="wide")
st.html(f"<style>{(Path(__file__).parent / 'rtl.css').read_text(encoding='utf-8')}</style>")

from app import theme  # noqa: E402

theme.apply()

PAGES = Path(__file__).parent / "app_pages"
# Order (final round, 2.12): the app opens on the live demo.
pages = [
    st.Page(PAGES / "demo.py", title="הדגמה חיה", icon=":material/play_circle:", url_path="demo", default=True),
    st.Page(PAGES / "data_sources.py", title="מקורות נתונים", icon=":material/database:", url_path="data"),
    st.Page(PAGES / "architecture.py", title="התהליך: מהצורך לפתרון", icon=":material/account_tree:",
            url_path="architecture"),
    st.Page(PAGES / "how_i_worked.py", title="עבודה עם AI", icon=":material/route:", url_path="how"),
]
st.navigation(pages, position="top").run()
