"""Investigation agent (SPEC §9.1): one agent, two modes ('briefing' for a known rule diagnosis,
'investigation' when no rule matched). Flow:

  code builds the base input (anomaly + metrics + urgency floor)
  → agent digs with read-only tools → final JSON
  → validator (SPEC §10) → on failure one --resume retry with the error list
  → metric values substituted → saved to runs/<run_id>.result.json and audit_log

Manual run (stage 3 done-criterion):
  python -m agents.investigator scenario_3
"""
from __future__ import annotations

import json
import time
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import config
from agents.runner import AgentRun, AgentRunner
from core import audit, urgency, validator
from core import metrics as metrics_mod
from core.db import connect

SYSTEM_PROMPT_FILE = config.PROMPTS_DIR / "investigator.md"


@dataclass
class InvestigationOutcome:
    status: str                         # 'validated' | 'unverified' | 'failed'
    request: dict
    metrics: dict
    result: dict | None = None          # validated JSON, still with {metric_key}
    rendered: dict | None = None        # same, with values substituted (what the UI shows)
    attempts: list[dict] = field(default_factory=list)   # per attempt: run_id, validation, error
    runs: list[AgentRun] = field(default_factory=list)
    result_path: Path | None = None


def _anomaly_text(request: dict) -> str:
    if request["mode"] == "briefing":
        code = f", קוד תקלה {request['error_code']}" if request.get("error_code") else ", בלי קוד תקלה"
        return (f"כלל {request['rule']} זיהה: {request['inverter_id']} הפסיק לייצר (ייצור 0, השכנים מאותו דגם תקינים, "
                f"קרינה גבוהה{code}). משך ההשבתה עד עכשיו {{outage_minutes}}, קצב הפסד {{loss_ils_per_hour}}.")
    tag = {"hot_hours_drop": "רק כשהפאנלים חמים", "partial_drop": "ירידה חלקית"}.get(request.get("symptom"), "")
    return (f"אף כלל לא מסביר: {request['inverter_id']} מייצר {{deviation_pct}} פחות מחציון הממירים מאותו דגם, "
            f"{tag} (תגית תסמין: {request.get('symptom')}). הדפוס נראה {{days_seen}} ימים, בין {{drop_first_hour}} "
            f"ל-{{drop_last_hour}}, והצטבר הפסד של {{cumulative_loss_ils}} — מעל סף החקירה {{trigger_threshold_ils}}.")


def build_prompt(conn, request: dict, metrics: dict, floor: str, floor_reasons: list[str], now: str) -> str:
    inv = dict(conn.execute("SELECT * FROM inverters WHERE id = ?", (request["inverter_id"],)).fetchone())
    metric_lines = "\n".join(f"- `{k}` = {metrics_mod.fmt(v)} — {v['description']}" for k, v in metrics.items())
    return f"""מצב: `{request['mode']}`
זמן נוכחי: {now}

## הממיר
{inv['id']}: {inv['model_name']} (דגם {inv['model']}), הותקן {inv['install_date']}, אחריות עד {inv['warranty_end']}.

## החריגה (בניסוח עם מפתחות מדדים)
{_anomaly_text(request)}

## רצפת דחיפות מהקוד: `{floor}`
נימוקי הקוד: {'; '.join(floor_reasons)}

## מדדים שמותר להפנות אליהם (רק בצורה {{key}})
{metric_lines}

התחל בחקירה עם הכלים, ובסוף החזר בלוק JSON יחיד לפי הסכמה:
{json.dumps(_schema_hint(), ensure_ascii=False)}
"""


def _schema_hint() -> dict:
    return {"mode": "briefing|investigation", "inverter_id": "INV-..", "alert_headline": "…", "probable_cause": "…",
            "fault_type": "insulation|cooling|soiling|sensor|grid|comms|hardware|unknown",
            "confidence": "low|medium|high",
            "evidence": [{"text": "…", "source_type": "incident|manual|weather|cleaning|lesson|readings|"
                                                      "inverter_info|curtailment", "source_id": "…"}],
            "recommended_urgency": "now|next_business_day|planned_visit", "urgency_reason": "…",
            "warranty_note": "… or null", "lessons_used": ["L-.."], "summary_for_manager": "…",
            "technician_brief": [{"kind": "bring|check", "text": "…"}]}


def investigate(db_path: Path | str, request: dict, now: str, *, label: str,
                on_step: Callable[[dict], None] | None = None, timeout_s: float | None = None) -> InvestigationOutcome:
    """timeout_s: deadline for the whole run (both attempts) — the demo passes config.AGENT_DEADLINE_S."""
    deadline = time.monotonic() + timeout_s if timeout_s else None
    db_path = Path(db_path)
    with connect(db_path) as conn:
        metrics = metrics_mod.build(conn, request, now)
        floor, floor_reasons = urgency.floor(conn, _case(request), now)
        floor = request.get("urgency_floor") or floor
        prompt = build_prompt(conn, request, metrics, floor, floor_reasons, now)
    system = SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")
    runner = AgentRunner(label=label, db_path=db_path, demo_now=now, audit_component="investigator",
                         audit_db=db_path, on_step=on_step, deadline=deadline)
    out = InvestigationOutcome(status="failed", request=request, metrics=metrics)

    message, resume, tool_calls = prompt, None, []
    for attempt in range(1 + config.AGENT_MAX_RETRIES):
        run = runner.run(message, system, resume=resume)
        out.runs.append(run)
        tool_calls += run.tool_calls
        if run.is_error:
            out.attempts.append(dict(run_id=run.run_id, error=run.error))
            _audit(db_path, now, "agent_error", dict(run_id=run.run_id, error=run.error), request)
            out.status = "failed"            # incl. a retry that ran out of time → the caller falls back
            break
        with connect(db_path) as conn:
            vr, model = validator.validate_investigation(conn, run.structured, request=request, metrics=metrics,
                                                         floor=floor, tool_calls=tool_calls)
        out.attempts.append(dict(run_id=run.run_id, duration_s=run.duration_s, tools=run.tool_calls,
                                validation=vr.to_dict(), raw=run.structured))
        _audit(db_path, now, "accepted" if vr.ok else "rejected", dict(attempt=attempt + 1, run_id=run.run_id,
               **vr.to_dict()), request, component="validator")
        if on_step:
            on_step(dict(kind="validator", ok=vr.ok, attempt=attempt + 1,
                         text="הבודק: ✓ אומת" if vr.ok else f"הבודק דחה ({len(vr.errors)} בעיות) — "
                         + ("ניסיון חוזר" if attempt < config.AGENT_MAX_RETRIES else "לא אומת"),
                         errors=vr.errors))
        if model is not None:
            out.result = model.model_dump()
            out.rendered = validator.render(model, metrics)
        if vr.ok:
            out.status = "validated"
            break
        out.status = "unverified" if model is not None else "failed"
        if not run.session_id:
            break
        message, resume = validator.retry_message(vr.errors), run.session_id

    out.result_path = config.RUNS_DIR / f"{out.runs[0].run_id}.result.json"
    out.result_path.write_text(json.dumps(dict(
        status=out.status, request=request, now=now, metrics=metrics, floor=floor, attempts=out.attempts,
        result=out.result, rendered=out.rendered, events=[str(r.events_path.name) for r in out.runs],
    ), ensure_ascii=False, indent=2), encoding="utf-8")
    _audit(db_path, now, f"investigation_{out.status}", dict(result_file=out.result_path.name,
           fault_type=(out.result or {}).get("fault_type"), urgency=(out.result or {}).get("recommended_urgency"),
           floor=floor), request)
    return out


def _case(request: dict):
    from core.rules import Case
    return Case(request.get("rule", "WATCH"), request.get("diagnosis", "unknown"), request["inverter_id"],
                request["mode"], error_code=request.get("error_code"))


def _audit(db_path, now, action, details, request, component="investigator"):
    with connect(db_path) as conn:
        audit.log(conn, now, component, action, dict(details, inverter_id=request["inverter_id"],
                                                     mode=request["mode"]))


# ----------------------------------------------------------------------------- CLI (stage 3 criterion)
def run_scenario(key: str) -> InvestigationOutcome:
    """Replay a scenario's checkpoints through the pipeline, then run the agent it requests."""
    from core.pipeline import step
    from generator.scenarios import load_scenarios, prepare_working_db

    sc = load_scenarios()[key]
    db = prepare_working_db(key)
    prev, request, now = None, None, None
    with connect(db) as conn:
        for cp in sc["checkpoints"]:
            if not cp[0].isdigit():
                continue
            res = step(conn, cp, prev)
            prev = cp
            if res.agent_requests and request is None:
                request, now = res.agent_requests[0], cp
    if request is None:
        raise SystemExit(f"{key}: the pipeline did not request an agent")
    print(f"agent request at {now}: {request}")
    return investigate(db, request, now, label=f"{key}_investigator",
                       on_step=lambda s: print(f"  [{s['kind']}] {s['text']}"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    o = run_scenario(sys.argv[1] if len(sys.argv) > 1 else "scenario_3")
    print("\nstatus:", o.status, "| file:", o.result_path)
    for a in o.attempts:
        print(" attempt:", a.get("run_id"), a.get("error") or a["validation"]["checks"], a.get("validation", {}).get("errors"))
    print(json.dumps(o.rendered, ensure_ascii=False, indent=1))
