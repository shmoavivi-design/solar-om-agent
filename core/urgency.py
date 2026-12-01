"""Urgency floors (SPEC §7.5). Code sets the minimum; an agent may raise it, never lower it."""
from __future__ import annotations

import pandas as pd

import config
from core.rules import Case
from generator import physics

LEVELS = ["planned_visit", "next_business_day", "now"]          # ascending
LABELS_HE = {"now": "עכשיו", "next_business_day": "יום העבודה הבא", "planned_visit": "ביקור מתוכנן"}


def rank(level: str) -> int:
    return LEVELS.index(level)


def at_least(level: str, floor: str) -> bool:
    return rank(level) >= rank(floor)


def is_safety_code(conn, inverter_id: str, error_code: str | None) -> bool:
    """A fault code is a safety code if its manual section for this model is tagged 'safety'."""
    if not error_code:
        return False
    row = conn.execute(
        "SELECT 1 FROM manual_sections m JOIN inverters i ON i.model = m.model "
        "WHERE i.id = ? AND (' ' || m.keywords || ' ') LIKE ? AND (' ' || m.keywords || ' ') LIKE '% safety %'",
        (inverter_id, f"% {error_code} %")).fetchone()
    return row is not None


def sun_hours_left(now: str) -> float:
    """Productive sun hours left today (clear-sky irradiance >= the scanner's minimum)."""
    ts = pd.date_range(now, f"{now[:10]} 23:45", freq="15min")
    return float((physics.clear_sky_ghi(ts) >= config.MIN_IRRADIANCE_WM2).sum() / 4)


def floor(conn, case: Case, now: str) -> tuple[str, list[str]]:
    """Return (floor level, Hebrew reasons)."""
    reasons: list[str] = []
    level = "planned_visit"

    def raise_to(new: str, why: str) -> None:
        nonlocal level
        reasons.append(why)
        if rank(new) > rank(level):
            level = new

    if case.inverter_id and is_safety_code(conn, case.inverter_id, case.error_code):
        raise_to("now", f"קוד {case.error_code} מסומן במדריך כבטיחותי")
    if case.diagnosis == "site_level":
        raise_to("now", "כל האתר מתחת לצפוי בלי הסבר")
    if case.diagnosis == "inverter_trip":
        raise_to("next_business_day", "ממיר מושבת — ימשיך להפסיד גם מחר")

    hours = sun_hours_left(now)
    if case.loss_ils_per_hour >= config.URGENCY_LOSS_ILS_PER_HOUR:
        if hours >= config.URGENCY_SUN_HOURS_NOW:
            raise_to("now", f"הפסד {case.loss_ils_per_hour:,.0f} ₪/שעה ונשארו {hours:.1f} שעות שמש")
        elif hours >= config.URGENCY_SUN_HOURS_NBD:
            raise_to("next_business_day", f"הפסד {case.loss_ils_per_hour:,.0f} ₪/שעה ונשארו {hours:.1f} שעות שמש")
        else:
            reasons.append(f"הפסד {case.loss_ils_per_hour:,.0f} ₪/שעה אבל נשארו רק {hours:.1f} שעות שמש")
    if not reasons:
        reasons.append("אין סיבת בטיחות או הפסד גבוה — לביקור הקבוע הבא")
    return level, reasons
