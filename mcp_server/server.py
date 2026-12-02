"""Solar O&M MCP server (SPEC §8): read-only tools over the demo database, served over stdio.

Started by Claude Code via a per-run MCP config written by agents/runner.py. Environment:
  SOLAR_DB   path to the SQLite database (opened read-only: mode=ro)
  DEMO_NOW   simulated "now" ('YYYY-MM-DD HH:MM'); no tool returns data from after it

The server has no write path at all. Tool calls are written to audit_log by the app, from the
agent's event stream (SPEC §15 open item 2, decided in stage 3).
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402  (mcp 2.x: FastMCP was renamed MCPServer)
from mcp.types import ToolAnnotations  # noqa: E402

import config  # noqa: E402
from core.db import connect  # noqa: E402
from core.scanner import peer_medians  # noqa: E402

DB_PATH = os.environ.get("SOLAR_DB", str(config.WORKING_DB))
DEMO_NOW = os.environ.get("DEMO_NOW") or f"{config.DATA_END} 23:45"
TODAY = DEMO_NOW[:10]
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
MAX_HOURLY_DAYS = 7
MAX_15MIN_DAYS = 2

server = MCPServer(
    "solar",
    instructions="Read-only connectors to the demo solar site's systems (monitoring, maintenance log, "
                 "manufacturer manual, weather API, grid operator). Data is limited to the current demo time.",
)


def _db():
    return connect(DB_PATH, read_only=True)


def _rows(sql: str, params: tuple = ()) -> list[dict]:
    with _db() as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def _clamp_end(end: str) -> str:
    return min(end, DEMO_NOW)


def _model_of(inverter_id: str) -> str | None:
    r = _rows("SELECT model FROM inverters WHERE id = ?", (inverter_id,))
    return r[0]["model"] if r else None


def _unknown_inverter(inverter_id: str) -> dict:
    return {"error": f"Unknown inverter '{inverter_id}'. Valid ids: INV-01 … INV-22 "
                     "(model A: INV-01…INV-12, model B: INV-13…INV-22)."}


@server.tool(annotations=READ_ONLY)
def get_inverter_info(inverter_id: str) -> dict:
    """Inverter master data: model, manufacturer, install date, warranty end, whether it is in warranty
    today, expected degradation per year.

    Args:
        inverter_id: e.g. 'INV-07'
    """
    r = _rows("SELECT * FROM inverters WHERE id = ?", (inverter_id,))
    if not r:
        return _unknown_inverter(inverter_id)
    info = r[0]
    info["in_warranty"] = TODAY <= info["warranty_end"]
    info["today"] = TODAY
    return info


@server.tool(annotations=READ_ONLY)
def get_readings(inverter_id: str, start: str, end: str, resolution: str = "hour",
                 include_peer_median: bool = True) -> dict:
    """Production of one inverter vs. the median of the OTHER inverters of the same model, with site
    irradiance and module temperature. Daylight rows only (irradiance >= 50 W/m²).

    Args:
        inverter_id: e.g. 'INV-07'
        start: 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM'
        end: same format; clipped to the current demo time
        resolution: 'hour' (max 7 days) or '15min' (max 2 days)
        include_peer_median: add peer_median_kw and deviation_pct (positive = below peers)
    """
    model = _model_of(inverter_id)
    if model is None:
        return _unknown_inverter(inverter_id)
    if resolution not in ("hour", "15min"):
        return {"error": "resolution must be 'hour' or '15min'."}
    start = start if len(start) > 10 else f"{start} 00:00"
    end = _clamp_end(end if len(end) > 10 else f"{end} 23:45")
    days = (pd.Timestamp(end) - pd.Timestamp(start)).total_seconds() / 86400
    limit = MAX_HOURLY_DAYS if resolution == "hour" else MAX_15MIN_DAYS
    if days > limit:
        return {"error": f"Range too long for resolution '{resolution}': max {limit} days. Narrow start/end."}
    if start > end:
        return {"error": f"No data: start is after the current demo time ({DEMO_NOW})."}

    with _db() as conn:
        r = pd.read_sql("SELECT r.ts, r.inverter_id, r.ac_kw, r.status, r.error_code, i.model FROM readings r "
                        "JOIN inverters i ON i.id = r.inverter_id WHERE i.model = ? AND r.ts BETWEEN ? AND ?",
                        conn, params=(model, start, end))
        s = pd.read_sql("SELECT ts, irradiance_wm2, module_temp_c FROM site_sensors WHERE ts BETWEEN ? AND ?",
                        conn, params=(start, end))
    d = r[r.inverter_id == inverter_id].merge(s, on="ts")
    if include_peer_median:
        d = d.merge(peer_medians(r)[lambda x: x.inverter_id == inverter_id], on=["ts", "inverter_id"])
    d = d[d.irradiance_wm2 >= 50]
    if resolution == "hour":
        d["ts"] = d.ts.str[:13] + ":00"
        agg = {"ac_kw": "mean", "irradiance_wm2": "mean", "module_temp_c": "max",
               "error_code": lambda x: next((v for v in x if v), None)}
        if include_peer_median:
            agg["peer_median"] = "mean"
        d = d.groupby("ts", as_index=False).agg(agg)
    out = d.rename(columns={"irradiance_wm2": "irradiance_wm2", "peer_median": "peer_median_kw"})
    if include_peer_median:
        out["deviation_pct"] = ((out.peer_median_kw - out.ac_kw) / out.peer_median_kw * 100).where(
            out.peer_median_kw > 0)
    cols = ["ts", "ac_kw"] + (["peer_median_kw", "deviation_pct"] if include_peer_median else []) + \
           ["irradiance_wm2", "module_temp_c", "error_code"]
    out = out[cols].round(1)
    return {"inverter_id": inverter_id, "model": model, "start": start, "end": end, "resolution": resolution,
            "rows": json.loads(out.to_json(orient="records", force_ascii=False))}


@server.tool(annotations=READ_ONLY)
def get_incident_history(inverter_id: str | None = None, model: str | None = None, symptom: str | None = None,
                         since: str | None = None, limit: int = 20) -> dict:
    """Past incidents with the technicians' free-text notes, the project manager's note (manager_notes, e.g. why
    a technician was not sent yet), what the cause actually was, and feedback on
    earlier agent diagnoses (was the agent right?). Newest first.

    Args:
        inverter_id: filter by inverter, e.g. 'INV-07'
        model: filter by inverter model 'A' or 'B' (site-level incidents are always included)
        symptom: 'zero_output' | 'hot_hours_drop' | 'gradual_drop' | 'site_wide_drop' | 'sensor_mismatch'
        since: 'YYYY-MM-DD'
        limit: max incidents (default 20)
    """
    sql = ("SELECT inc.id, inc.inverter_id, i.model, inc.detected_at, inc.detected_by, inc.symptom, inc.fault_type, "
           "inc.error_code, inc.urgency, inc.status, inc.dispatched_at, inc.closed_at, inc.technician_notes, inc.manager_notes, "
           "inc.root_cause_actual, f.agent_diagnosis AS feedback_agent_diagnosis, "
           "f.was_correct AS feedback_agent_was_correct, f.actual_cause AS feedback_actual_cause, "
           "f.comment AS feedback_comment "
           "FROM incidents inc LEFT JOIN inverters i ON i.id = inc.inverter_id "
           "LEFT JOIN feedback f ON f.incident_id = inc.id WHERE inc.detected_at <= ?")
    params: list = [DEMO_NOW]
    if inverter_id:
        sql += " AND inc.inverter_id = ?"
        params.append(inverter_id)
    if model:
        sql += " AND (i.model = ? OR inc.inverter_id IS NULL)"
        params.append(model)
    if symptom:
        sql += " AND inc.symptom = ?"
        params.append(symptom)
    if since:
        sql += " AND inc.detected_at >= ?"
        params.append(since)
    sql += " ORDER BY inc.detected_at DESC LIMIT ?"
    params.append(max(1, min(int(limit), 50)))
    rows = _rows(sql, tuple(params))
    for r in rows:   # a closure that happens after "now" is not known yet
        if r["closed_at"] and r["closed_at"] > DEMO_NOW:
            r.update(status="dispatched", closed_at=None, root_cause_actual=None)
    return {"count": len(rows), "incidents": rows}


_WORD = re.compile(r"[\w\-°]+", re.UNICODE)


@server.tool(annotations=READ_ONLY)
def search_manual(model: str, query: str) -> dict:
    """Keyword search in the manufacturer manual (free text, Hebrew). Returns the best matching sections
    with their full text. Search by fault code ('E-031'), component ('מאוורר'), or topic ('אחריות', 'חום').

    Args:
        model: 'A' or 'B' (general sections are always searched too)
        query: one or more keywords
    """
    words = [w.lower() for w in _WORD.findall(query) if len(w) > 1]
    if not words:
        return {"error": "Empty query. Give one or more keywords, e.g. 'E-031' or 'מאוורר'."}
    sections = _rows("SELECT * FROM manual_sections WHERE model IN (?, 'ALL')", (model.upper(),))
    scored = []
    for s in sections:
        kw, title, body = s["keywords"].lower(), s["title"].lower(), s["body"].lower()
        score = sum(3 * (w in kw) + 2 * (w in title) + (w in body) for w in words)
        if score:
            scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    hits = [{"id": s["id"], "model": s["model"], "title": s["title"], "body": s["body"]} for _, s in scored[:3]]
    return {"query": query, "count": len(hits), "sections": hits}


@server.tool(annotations=READ_ONLY)
def get_cleaning_history(limit: int = 5) -> dict:
    """Recent panel cleanings: date, scope, cost, site performance ratio before and after. Newest first.

    Args:
        limit: max cleanings (default 5)
    """
    rows = _rows("SELECT * FROM cleaning_events WHERE date <= ? ORDER BY date DESC LIMIT ?",
                 (TODAY, max(1, min(int(limit), 20))))
    return {"count": len(rows), "cleanings": rows}


@server.tool(annotations=READ_ONLY)
def get_weather(start: str, end: str) -> dict:
    """Daily weather from the external weather service: max temperature, cloud cover, rain, dust storms.
    Days after today come from the forecast (is_forecast = 1).

    Args:
        start: 'YYYY-MM-DD'
        end: 'YYYY-MM-DD' (up to 14 days ahead of today)
    """
    horizon = (pd.Timestamp(TODAY) + pd.Timedelta(days=14)).strftime("%Y-%m-%d")
    rows = _rows("SELECT date, max_temp_c, cloud_cover_pct, rain_mm, dust_event FROM weather_daily "
                 "WHERE date BETWEEN ? AND ? ORDER BY date", (start[:10], min(end[:10], horizon)))
    for r in rows:
        r["is_forecast"] = int(r["date"] > TODAY)
    return {"source": "שירות מזג אוויר (מחבר מדומה)", "today": TODAY, "days": rows}


@server.tool(annotations=READ_ONLY)
def get_curtailment_orders(start: str, end: str) -> dict:
    """Curtailment orders from the grid operator (the site was told to cap output). Not a fault.

    Args:
        start: 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM'
        end: same format
    """
    end = _clamp_end(end if len(end) > 10 else f"{end} 23:59")
    rows = _rows("SELECT * FROM curtailment_orders WHERE start_ts <= ? AND end_ts >= ? AND start_ts <= ? "
                 "ORDER BY start_ts", (end, start, DEMO_NOW))
    return {"count": len(rows), "orders": rows}


@server.tool(annotations=READ_ONLY)
def get_lessons(query: str | None = None, model: str | None = None) -> dict:
    """Active lessons: organizational knowledge distilled from repeated corrected diagnoses
    (pattern → what it usually turns out to be). Read these before digging into history.

    Args:
        query: optional keyword filter on the pattern/lesson text
        model: optional 'A' or 'B'; lessons about another model are left out
    """
    rows = _rows("SELECT id, pattern, lesson, based_on, created_at, approved_at FROM lessons "
                 "WHERE status = 'active' AND approved_at <= ?", (TODAY,))
    out = []
    for r in rows:
        text = f"{r['pattern']} {r['lesson']}"
        if model and re.search(r"דגם\s+[AB]", text) and f"דגם {model.upper()}" not in text:
            continue
        if query and not any(w.lower() in text.lower() for w in _WORD.findall(query)):
            continue
        r["based_on"] = json.loads(r["based_on"])
        out.append(r)
    return {"count": len(out), "lessons": out}


@server.tool(annotations=READ_ONLY)
def get_weekly_metrics(week_start: str = config.WEEKLY_WEEK_START) -> dict:
    """All metrics the code computed for the weekly report (production vs plan and its breakdown,
    faults, cleaning economics, degradation by model, system reliability), plus supporting tables:
    this week's incidents, recurring faults, validator rejections, and lesson candidates.
    Refer to any number only by its key, as {key}.

    Args:
        week_start: 'YYYY-MM-DD' (Sunday the week starts)
    """
    from core import weekly_metrics
    report_date = (pd.Timestamp(week_start) + pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    if report_date > TODAY:
        return {"error": f"The week starting {week_start} is not over yet (today is {TODAY})."}
    with _db() as conn:
        return weekly_metrics.compute(conn, week_start, report_date)


if __name__ == "__main__":
    server.run("stdio")
