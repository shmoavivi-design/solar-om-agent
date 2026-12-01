"""Scenario injection (SPEC §6.4): copy baseline.db → working.db and apply one scenario."""
from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import yaml

import config
from core.db import connect
from generator.history import CURTAILMENT_SOURCE

SCENARIOS_FILE = Path(__file__).with_name("scenarios.yaml")


def load_scenarios() -> dict:
    return yaml.safe_load(SCENARIOS_FILE.read_text(encoding="utf-8"))


def _trip(conn: sqlite3.Connection, sc: dict) -> None:
    f = sc["fault"]
    start = f"{sc['date']} {f['start']}"
    conn.execute(
        "UPDATE readings SET ac_kw = 0, status = 'fault', error_code = ? "
        "WHERE inverter_id = ? AND ts >= ? AND ts <= ?",
        (f["error_code"], sc["inverter"], start, f"{config.DATA_END} 23:45"),
    )


def _curtailment(conn: sqlite3.Connection, sc: dict) -> None:
    c = sc["curtailment"]
    start, end = f"{sc['date']} {c['start']}", f"{sc['date']} {c['end']}"
    cap = config.INVERTER_AC_KW * c["limit_pct"] / 100
    conn.execute(
        "INSERT INTO curtailment_orders VALUES (?, ?, ?, ?, ?)",
        ("CUR-LIVE", start, end, c["limit_pct"], CURTAILMENT_SOURCE),
    )
    # Interval [start, end): readings stamped at `end` are already back to normal.
    conn.execute(
        "UPDATE readings SET ac_kw = MIN(ac_kw, ?), status = CASE WHEN ac_kw > ? THEN 'curtailed' ELSE status END "
        "WHERE ts >= ? AND ts < ?",
        (cap, cap, start, end),
    )


def _thermal_derating(conn: sqlite3.Connection, sc: dict) -> None:
    f = sc["fault"]
    factor = 1 - f["drop_pct"] / 100
    conn.execute(
        "UPDATE readings SET ac_kw = ROUND(ac_kw * ?, 1), status = 'derating' "
        "WHERE inverter_id = ? AND ts >= ? AND ts IN "
        "(SELECT ts FROM site_sensors WHERE module_temp_c > ?)",
        (factor, sc["inverter"], f"{sc['start_date']} 00:00", f["threshold_module_temp_c"]),
    )


INJECTORS = {"trip": _trip, "thermal_derating": _thermal_derating}


def inject(conn: sqlite3.Connection, sc: dict) -> None:
    if "fault" in sc:
        INJECTORS[sc["fault"]["type"]](conn, sc)
    if "curtailment" in sc:
        _curtailment(conn, sc)


def prepare_working_db(scenario_key: str | None, target: Path = config.WORKING_DB) -> Path:
    """Reset working.db from baseline and inject the given scenario (None = baseline only)."""
    if not config.BASELINE_DB.exists():
        raise FileNotFoundError("baseline.db missing — run: python -m generator.build")
    shutil.copyfile(config.BASELINE_DB, target)
    if scenario_key:
        sc = load_scenarios()[scenario_key]
        with connect(target) as conn:
            inject(conn, sc)
    return target
