"""Data sources tab: what the agents read, one sub-tab per store — a plain table, the real system it stands
for, and the agent tool that reads it. Read-only view of the demo database."""
import pandas as pd
import streamlit as st

import config
from core.db import connect


def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    """Query + display formatting: floats with at most one decimal (st.table would show four)."""
    with connect(config.WORKING_DB, read_only=True) as conn:
        df = pd.read_sql(sql, conn, params=params)
    for c in df.select_dtypes("float").columns:
        df[c] = df[c].map(lambda v: "—" if pd.isna(v) else (f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.2f}".rstrip("0").rstrip(".")))
    return df


def source(system: str, tools: str, note: str = "") -> None:
    st.caption(f":material/hub: מייצג: **{system}** · הסוכן קורא דרך: `{tools}`" + (f" · {note}" if note else ""))


st.markdown(":material/database: **מקורות נתונים**")   # same head line as every tab
st.caption("כל מה שהסוכנים יכולים לקרוא — קריאה בלבד. בהדגמה כל מאגר הוא טבלה; במערכת אמיתית — מחבר למערכת הארגון.")

tabs = st.tabs(["נתוני ייצור", "תקלות והערות טכנאים", "רכיבים ואחריות", "מדריך יצרן", "מזג אוויר",
                "הגבלות רשת", "ניקויים", "משוב ולקחים"])

with tabs[0]:
    source("פלטפורמת הניטור (BaxEnergy)", "get_readings",
           f"דוגמה בלבד — במאגר {q('SELECT COUNT(*) n FROM readings').n[0]:,} מדידות (22 ממירים, כל 15 דקות)")
    df = q("SELECT r.ts, r.inverter_id, r.ac_kw, r.status, r.error_code, s.irradiance_wm2, s.module_temp_c "
           "FROM readings r JOIN site_sensors s USING(ts) WHERE r.inverter_id IN ('INV-13','INV-14') "
           "AND r.ts BETWEEN '2026-07-14 10:45' AND '2026-07-14 12:00' ORDER BY r.ts, r.inverter_id")
    st.table(df.rename(columns={"ts": "זמן", "inverter_id": "ממיר", "ac_kw": "ייצור (kW)", "status": "מצב",
                                "error_code": "קוד תקלה", "irradiance_wm2": "קרינה (W/m²)",
                                "module_temp_c": "טמפ' פאנל (°C)"}).fillna("—").set_index("זמן"))

with tabs[1]:
    source("מערכת התחזוקה (CMMS)", "get_incident_history")
    df = q("SELECT id, detected_at, inverter_id, symptom, fault_type, status, technician_notes, manager_notes, root_cause_actual "
           "FROM incidents ORDER BY detected_at DESC")
    st.table(df.rename(columns={"id": "מזהה", "detected_at": "זוהה", "inverter_id": "ממיר", "symptom": "תסמין",
                                "fault_type": "סוג", "status": "סטטוס", "technician_notes": "הערת טכנאי", "manager_notes": "הערת פרויקטור",
                                "root_cause_actual": "הסיבה בפועל"}).fillna("—").set_index("מזהה"))

with tabs[2]:
    source("מאגר הנכסים", "get_inverter_info")
    df = q("SELECT id, model, model_name, manufacturer, ac_kw, install_date, warranty_end, "
           "expected_degradation_pct_per_year FROM inverters ORDER BY id")
    st.table(df.rename(columns={"id": "ממיר", "model": "דגם", "model_name": "שם דגם", "manufacturer": "יצרן",
                                "ac_kw": "הספק (kW)", "install_date": "הותקן", "warranty_end": "אחריות עד",
                                "expected_degradation_pct_per_year": "בלאי צפוי (%/שנה)"}).set_index("ממיר"))

with tabs[3]:
    source("מסמכי יצרן (מדריכי הממירים)", "search_manual")
    df = q("SELECT id, model, title, body FROM manual_sections ORDER BY model, id")
    st.table(df.rename(columns={"id": "סעיף", "model": "דגם", "title": "כותרת", "body": "תוכן"}).set_index("סעיף"))

with tabs[4]:
    source("API חיצוני של מזג אוויר", "get_weather", "ימים אחרי \"היום\" בהדגמה מוחזרים לסוכן כתחזית")
    df = q("SELECT date, max_temp_c, cloud_cover_pct, rain_mm, dust_event FROM weather_daily "
           "WHERE date BETWEEN '2026-06-25' AND '2026-07-20' ORDER BY date DESC")
    df["dust_event"] = df.dust_event.map({1: "סופת אבק", 0: ""})
    st.table(df.rename(columns={"date": "תאריך", "max_temp_c": "טמפ' מקס' (°C)", "cloud_cover_pct": "עננות (%)",
                                "rain_mm": "גשם (מ\"מ)", "dust_event": "אירוע"}).set_index("תאריך"))

with tabs[5]:
    source("מנהל מערכת החשמל", "get_curtailment_orders")
    df = q("SELECT id, start_ts, end_ts, limit_pct, source FROM curtailment_orders ORDER BY start_ts DESC")
    st.table(df.rename(columns={"id": "הוראה", "start_ts": "מ-", "end_ts": "עד", "limit_pct": "תקרה (%)",
                                "source": "מקור"}).set_index("הוראה"))

with tabs[6]:
    source("יומן תחזוקה", "get_cleaning_history")
    df = q("SELECT id, date, scope, cost_ils, pr_before, pr_after FROM cleaning_events ORDER BY date DESC")
    st.table(df.rename(columns={"id": "ניקוי", "date": "תאריך", "scope": "היקף", "cost_ils": "עלות (₪)",
                                "pr_before": "PR לפני", "pr_after": "PR אחרי"}).set_index("ניקוי"))

with tabs[7]:
    source("הזיכרון הארגוני של המערכת (משוב טכנאים + לקחים שאדם אישר)", "get_lessons · get_incident_history")
    st.markdown("**לקחים**")
    df = q("SELECT id, pattern, lesson, based_on, status, approved_at FROM lessons ORDER BY id")
    st.table(df.rename(columns={"id": "לקח", "pattern": "דפוס", "lesson": "לקח", "based_on": "מבוסס על",
                                "status": "סטטוס", "approved_at": "אושר"}).fillna("—").set_index("לקח"))
    st.markdown("**משוב על אבחנות הסוכן**")
    df = q("SELECT id, incident_id, created_at, agent_diagnosis, was_correct, actual_cause, comment FROM feedback "
           "ORDER BY created_at DESC")
    df["was_correct"] = df.was_correct.map({1: "צדק", 0: "לא צדק"})
    st.table(df.rename(columns={"id": "משוב", "incident_id": "תקלה", "created_at": "תאריך",
                                "agent_diagnosis": "אבחנת הסוכן", "was_correct": "צדק?", "actual_cause": "בפועל",
                                "comment": "הערה"}).fillna("—").set_index("משוב"))
