"""SQLite schema and connection helpers (SPEC §5)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS site (id TEXT PRIMARY KEY, name TEXT, lat REAL, lon REAL, ac_mw REAL);

CREATE TABLE IF NOT EXISTS inverters (
  id TEXT PRIMARY KEY, model TEXT, model_name TEXT, manufacturer TEXT,
  ac_kw REAL, dc_kwp REAL, install_date TEXT, warranty_end TEXT,
  expected_degradation_pct_per_year REAL
);

CREATE TABLE IF NOT EXISTS readings (
  ts TEXT, inverter_id TEXT, ac_kw REAL, status TEXT, error_code TEXT,
  PRIMARY KEY (ts, inverter_id)
);
CREATE INDEX IF NOT EXISTS idx_readings_inv_ts ON readings (inverter_id, ts);

CREATE TABLE IF NOT EXISTS site_sensors (
  ts TEXT PRIMARY KEY, irradiance_wm2 REAL, ambient_temp_c REAL, module_temp_c REAL
);

CREATE TABLE IF NOT EXISTS daily_summary (
  date TEXT, inverter_id TEXT, actual_kwh REAL, expected_kwh REAL, pr REAL, availability REAL,
  PRIMARY KEY (date, inverter_id)
);

CREATE TABLE IF NOT EXISTS weather_daily (
  date TEXT PRIMARY KEY, max_temp_c REAL, cloud_cover_pct REAL, rain_mm REAL,
  dust_event INTEGER, is_forecast INTEGER
);

CREATE TABLE IF NOT EXISTS production_plan (
  month TEXT PRIMARY KEY, planned_mwh REAL, assumed_irradiation_kwh_m2 REAL
);
-- Daily breakdown of the monthly plan (for the cumulative plan-vs-actual chart).
CREATE TABLE IF NOT EXISTS production_plan_daily (date TEXT PRIMARY KEY, planned_mwh REAL);

CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY, inverter_id TEXT, detected_at TEXT, detected_by TEXT,
  symptom TEXT, fault_type TEXT, urgency TEXT, status TEXT,
  dispatched_at TEXT, closed_at TEXT, technician_notes TEXT, root_cause_actual TEXT,
  loss_ils REAL, error_code TEXT, briefing_json TEXT,
  manager_notes TEXT            -- the project manager's note on the event (e.g. why it is delayed)
);

CREATE TABLE IF NOT EXISTS cleaning_events (
  id TEXT PRIMARY KEY, date TEXT, scope TEXT, cost_ils REAL, pr_before REAL, pr_after REAL
);

CREATE TABLE IF NOT EXISTS curtailment_orders (
  id TEXT PRIMARY KEY, start_ts TEXT, end_ts TEXT, limit_pct REAL, source TEXT
);

CREATE TABLE IF NOT EXISTS manual_sections (
  id TEXT PRIMARY KEY, model TEXT, title TEXT, keywords TEXT, body TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, wall_ts TEXT, component TEXT, action TEXT,
  incident_id TEXT, details_json TEXT, duration_ms INTEGER
);

CREATE TABLE IF NOT EXISTS feedback (
  id TEXT PRIMARY KEY, incident_id TEXT, created_at TEXT,
  agent_diagnosis TEXT, was_correct INTEGER, actual_cause TEXT, comment TEXT
);

CREATE TABLE IF NOT EXISTS lessons (
  id TEXT PRIMARY KEY, pattern TEXT, lesson TEXT, based_on TEXT, status TEXT,
  created_at TEXT, approved_at TEXT
);

CREATE TABLE IF NOT EXISTS params (key TEXT PRIMARY KEY, value TEXT, description TEXT, is_assumption INTEGER);

CREATE TABLE IF NOT EXISTS watchlist (
  inverter_id TEXT PRIMARY KEY, symptom TEXT, since_ts TEXT, days_seen INTEGER,
  cumulative_loss_ils REAL, last_seen_ts TEXT, state TEXT
);
"""


def connect(path: Path | str, read_only: bool = False) -> sqlite3.Connection:
    if read_only:
        conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    else:
        conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
