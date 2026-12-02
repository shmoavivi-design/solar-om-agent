"""Metrics handed to the investigation agent (SPEC §9.1). The agent never writes numbers:
it writes {metric_key}, and code substitutes the value after validation (SPEC §1.3, §10).

Every metric = {value, unit, description}. Computed from the pipeline's agent request + the scan.
"""
from __future__ import annotations

import pandas as pd

import config
from core import scanner, urgency

UNIT_FORMATS = {
    "₪": lambda v: f"{v:,.0f} ₪",
    "₪/שעה": lambda v: f"{v:,.0f} ₪ לשעה",
    "₪/יום": lambda v: f"{v:,.0f} ₪ ליום",
    "%": lambda v: f"{v:.1f}%",
    "kW": lambda v: f"{v:,.0f} kW",
    "°C": lambda v: f"{v:.0f}°C",
    "שעות": lambda v: f"{v:.1f} שעות",
    "ימים": lambda v: f"{v:.0f} ימים",
    "ימי עבודה": lambda v: f"{v:.0f} ימי עבודה",
    "דקות": lambda v: f"{v:.0f} דקות",
    "MWh": lambda v: f"{v:,.1f} MWh",
    "מ\"מ": lambda v: f"{v:.0f} מ\"מ",
    "×": lambda v: f"פי {v:.1f}",
}
COUNT_UNITS = {"תקלות", "מקרים", "הוראות", "דחיות", "חקירות", "לקחים", "דפוסים", "ממירים"}


def fmt(metric: dict) -> str:
    """Display form of a metric value (what replaces {metric_key} in agent text)."""
    if isinstance(metric["value"], str):          # times ('12:00'), dates ('2026-07-14'), ids ('INC-0037')
        return metric["value"]
    if metric["unit"] in COUNT_UNITS:
        return f"{metric['value']:.0f} {metric['unit']}"
    return UNIT_FORMATS.get(metric["unit"], lambda v: f"{v:,.2f} {metric['unit']}")(metric["value"])


def _m(value: float, unit: str, description: str) -> dict:
    return {"value": round(float(value), 2), "unit": unit, "description": description}


def build(conn, request: dict, now: str) -> dict[str, dict]:
    sc = scanner.scan(conn, now)
    f = sc.frame[sc.frame.inverter_id == request["inverter_id"]]
    m: dict[str, dict] = {}
    m["trigger_threshold_ils"] = _m(config.WATCHLIST_AGENT_TRIGGER_ILS, "₪", "סף ההפסד המצטבר להפעלת חקירה")
    m["deviation_threshold_pct"] = _m(config.DEVIATION_THRESHOLD * 100, "%", "סף חריגה מחציון הדגם")
    m["sun_hours_left"] = _m(urgency.sun_hours_left(now), "שעות", "שעות שמש שנותרו היום")
    m["price_ils_per_kwh"] = _m(config.PRICE_ILS_PER_KWH, "₪/קוט\"ש", "מחיר חשמל (הנחה)")
    m["tech_visit_cost_ils"] = _m(config.TECH_VISIT_COST_ILS, "₪", "עלות ביקור טכנאי (הנחה)")
    inv = conn.execute("SELECT warranty_end FROM inverters WHERE id = ?", (request["inverter_id"],)).fetchone()
    m["warranty_end_date"] = {"value": inv["warranty_end"], "unit": "תאריך", "description": "סוף תקופת האחריות של הממיר"}

    if request["mode"] == "briefing":
        down = f[f.ts >= request.get("since", now)]
        latest = f.iloc[-1]
        minutes = (pd.Timestamp(now) - pd.Timestamp(down.ts.min())).total_seconds() / 60 if len(down) else 0
        m["outage_minutes"] = _m(minutes, "דקות", "משך ההשבתה עד עכשיו (מהקריאה הראשונה באפס)")
        m["loss_so_far_ils"] = _m(down.loss_ils.sum(), "₪", "הפסד מתחילת ההשבתה")
        m["loss_ils_per_hour"] = _m(latest.peer_median * config.PRICE_ILS_PER_KWH, "₪/שעה",
                                    "קצב ההפסד עכשיו (מה שממירים מאותו דגם מייצרים × מחיר)")
        m["peer_median_kw"] = _m(latest.peer_median, "kW", "ייצור עכשיו של ממיר טיפוסי מאותו דגם")
        m["loss_rest_of_day_ils"] = _m(m["loss_ils_per_hour"]["value"] * m["sun_hours_left"]["value"], "₪",
                                       "הפסד צפוי עד סוף היום אם לא יטופל (קצב נוכחי × שעות שמש)")
    else:
        ep = f[f.sustained & (f.ts >= request["since_ts"])]
        days = max(1, ep.ts.str[:10].nunique())
        m["cumulative_loss_ils"] = _m(ep.loss_ils.sum(), "₪", "הפסד מצטבר מאז תחילת הדפוס")
        m["days_seen"] = _m(days, "ימים", "מספר הימים שבהם נראה הדפוס")
        m["loss_per_day_ils"] = _m(ep.loss_ils.sum() / days, "₪/יום", "הפסד ממוצע ליום")
        m["deviation_pct"] = _m(ep.dev_peer.median() * 100, "%", "ירידה טיפוסית מול חציון הדגם בזמן הדפוס")
        m["min_module_temp_when_drop_c"] = _m(ep.module.min(), "°C", "טמפ' הפאנל הנמוכה ביותר שבה נראתה הירידה")
        daylight = f[f.irr >= config.MIN_IRRADIANCE_WM2]
        cool = daylight[daylight.module < ep.module.min()]
        m["deviation_when_cool_pct"] = _m(cool.dev_peer.median() * 100 if len(cool) else 0, "%",
                                          "ירידה מול חציון הדגם בשעות שבהן הפאנל קריר יותר")
        hot_hours = ep.ts.str[11:16]
        m["drop_first_hour"] = {"value": hot_hours.min(), "unit": "שעה", "description": "השעה המוקדמת ביותר עם ירידה"}
        m["drop_last_hour"] = {"value": hot_hours.max(), "unit": "שעה", "description": "השעה המאוחרת ביותר עם ירידה"}
        m["since_date"] = {"value": request["since_ts"][:10], "unit": "תאריך", "description": "תחילת הדפוס"}
    return m
