"""Append-only audit log (SPEC §11). Every pipeline step writes here."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime


def log(conn: sqlite3.Connection, ts: str, component: str, action: str,
        details: dict | None = None, incident_id: str | None = None, duration_ms: int | None = None) -> None:
    """`ts` is the simulated demo clock; `wall_ts` is real time."""
    conn.execute(
        "INSERT INTO audit_log (ts, wall_ts, component, action, incident_id, details_json, duration_ms) "
        "VALUES (?,?,?,?,?,?,?)",
        (ts, datetime.now().isoformat(timespec="seconds"), component, action, incident_id,
         json.dumps(details or {}, ensure_ascii=False, default=str), duration_ms),
    )


def recent(conn: sqlite3.Connection, limit: int = 50) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
