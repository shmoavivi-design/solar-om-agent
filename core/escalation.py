"""Escalation of slow handling (SPEC §7.5א) — code, not the agent.

An incident that is still not handled (no technician dispatched, not closed) past the time its urgency
level allows raises an alert to the department head. Escalation is an alert, not a status: the incident
stays 'open'. The project manager's note (manager_notes, e.g. why no technician was sent) travels with it.
  now                — not handled by the end of the day it was detected
  next_business_day  — open more than ESCALATION_NBD_BUSINESS_DAYS business days (Israel: Sun–Thu)
  planned_visit      — not escalated
Thresholds are assumptions (config.py / params).
"""
from __future__ import annotations

import pandas as pd

import config
from core import scanner

BUSINESS_WEEKDAYS = {6, 0, 1, 2, 3}          # pandas weekday(): Sun=6, Mon=0 … Thu=3


def business_days_after(start: str, end: str) -> int:
    """Business days strictly after `start`'s date, up to and including `end`'s date."""
    days = pd.date_range(pd.Timestamp(start).normalize() + pd.Timedelta(days=1), pd.Timestamp(end).normalize())
    return int(sum(d.weekday() in BUSINESS_WEEKDAYS for d in days))


def overdue(urgency: str, detected_at: str, now: str) -> bool:
    if urgency == "now":
        return pd.Timestamp(now).normalize() > pd.Timestamp(detected_at).normalize()
    if urgency == "next_business_day":
        return business_days_after(detected_at, now) > config.ESCALATION_NBD_BUSINESS_DAYS
    return False


def loss_since(conn, inverter_id: str, since: str, now: str) -> float:
    """₪ lost by the inverter vs. its same-model peer median while it deviated, since `since` (code-computed)."""
    days = (pd.Timestamp(now).normalize() - pd.Timestamp(since).normalize()).days + 1
    sc = scanner.scan(conn, now, lookback_days=days)
    f = sc.frame[(sc.frame.inverter_id == inverter_id) & (sc.frame.ts >= since[:10]) & (sc.frame.sustained | sc.frame.zero)]
    return float(f.loss_ils.sum())


def find(conn, now: str) -> list[dict]:
    """Open, never-dispatched incidents that are overdue for their urgency level, at simulated time `now`."""
    rows = conn.execute("SELECT id, inverter_id, detected_at, urgency, fault_type, symptom, manager_notes FROM incidents "
                        "WHERE status != 'closed' AND dispatched_at IS NULL AND detected_at <= ? "
                        "AND inverter_id IS NOT NULL ORDER BY detected_at", (now,)).fetchall()
    out = []
    for r in rows:
        if not overdue(r["urgency"], r["detected_at"], now):
            continue
        out.append(dict(id=r["id"], inverter_id=r["inverter_id"], urgency=r["urgency"], detected_at=r["detected_at"],
                        fault_type=r["fault_type"], symptom=r["symptom"], manager_notes=r["manager_notes"],
                        days_open=(pd.Timestamp(now).normalize() - pd.Timestamp(r["detected_at"]).normalize()).days,
                        business_days_open=business_days_after(r["detected_at"], now),
                        loss_ils=round(loss_since(conn, r["inverter_id"], r["detected_at"], now))))
    return out
