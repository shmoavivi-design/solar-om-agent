"""Streamlit entry point. Stage 0: RTL hello page."""
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

st.set_page_config(page_title="Solar O&M Agent", page_icon=":material/solar_power:", layout="wide")
st.html(f"<style>{(Path(__file__).parent / 'rtl.css').read_text(encoding='utf-8')}</style>")

st.title(f"שלום — {config.SITE_NAME}")
st.write("שכבת סוכני AI מעל מערכת הניטור. סימולציה: אתר בדיוני, נתונים מדומים.")
st.info("שלב 0: שלד הפרויקט פועל.", title="סטטוס")
