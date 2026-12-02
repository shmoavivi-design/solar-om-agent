"""Weekly agent (SPEC §9.2): always runs (on "הפק דוח"). Code computes all metrics first; the agent
interprets them in five sections and may propose a lesson. Same guard rails as the investigator:
read-only tools, numbers only as {metric_key}, validator + one --resume retry, metric substitution.

Manual run:  python -m agents.weekly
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
from core import audit, validator, weekly_metrics
from core import metrics as metrics_mod
from core.db import connect

SYSTEM_PROMPT_FILE = config.PROMPTS_DIR / "weekly.md"
DEMO_NOW = f"{config.WEEKLY_REPORT_DATE} 08:00"
SECTION_TITLES = {"plan": "ייצור מול תכנון", "faults": "תקלות", "cleaning": "ניקיון",
                  "degradation": "בלאי", "system": "אמינות המערכת ולקחים"}


@dataclass
class WeeklyOutcome:
    status: str                         # 'validated' | 'unverified' | 'failed'
    metrics: dict
    tables: dict
    result: dict | None = None
    rendered: dict | None = None
    attempts: list[dict] = field(default_factory=list)
    runs: list[AgentRun] = field(default_factory=list)
    result_path: Path | None = None


def build_prompt(data: dict) -> str:
    by_section: dict[str, list[str]] = {}
    for k, v in data["metrics"].items():
        by_section.setdefault(v["section"], []).append(f"- `{k}` = {metrics_mod.fmt(v)} — {v['description']}")
    blocks = "\n\n".join(f"### {SECTION_TITLES[s]} (`{s}`)\n" + "\n".join(lines) for s, lines in by_section.items())
    notes = "".join(f"\n- {e['id']} ({e['inverter_id']}) — הערת הפרויקטור: \"{e.get('manager_notes') or 'אין הערה'}\""
                    for e in data["tables"].get("escalations") or [])
    esc = f"\n\n## תקלות שחורגות מזמן הטיפול{notes}" if notes else ""
    return f"""דוח שבועי לשבוע {data['week_start']} עד {data['week_end']}. היום {data['report_date']} (יום ראשון).

## המדדים שהקוד חישב (אפשר להפנות רק בצורה {{key}})
{blocks}{esc}

הטבלאות המלאות (תקלות השבוע, תקלות חוזרות, הסלמות, דחיות הבודק, מועמדים ללקח) — בכלי `get_weekly_metrics`.
התחל לעבוד עם הכלים, ובסוף החזר את בלוק ה-JSON.
"""


def generate(db_path: Path | str, *, label: str = "weekly", on_step: Callable[[dict], None] | None = None,
             week_start: str = config.WEEKLY_WEEK_START, timeout_s: float | None = None) -> WeeklyOutcome:
    """timeout_s: deadline for the whole run (both attempts) — the demo passes config.AGENT_DEADLINE_S."""
    deadline = time.monotonic() + timeout_s if timeout_s else None
    db_path = Path(db_path)
    with connect(db_path) as conn:
        data = weekly_metrics.compute(conn, week_start)
        audit.log(conn, DEMO_NOW, "weekly", "metrics_computed", dict(week_start=week_start, n=len(data["metrics"])))
    metrics = data["metrics"]
    runner = AgentRunner(label=label, db_path=db_path, demo_now=DEMO_NOW, audit_component="weekly",
                         audit_db=db_path, on_step=on_step, deadline=deadline)
    system = SYSTEM_PROMPT_FILE.read_text(encoding="utf-8")
    out = WeeklyOutcome(status="failed", metrics=metrics, tables=data["tables"])

    message, resume = build_prompt(data), None
    for attempt in range(1 + config.AGENT_MAX_RETRIES):
        run = runner.run(message, system, resume=resume)
        out.runs.append(run)
        if run.is_error:
            out.attempts.append(dict(run_id=run.run_id, error=run.error))
            out.status = "failed"            # incl. a retry that ran out of time → the caller falls back
            break
        with connect(db_path) as conn:
            vr, model = validator.validate_weekly(conn, run.structured, metrics=metrics)
            audit.log(conn, DEMO_NOW, "validator", "accepted" if vr.ok else "rejected",
                      dict(agent="weekly", attempt=attempt + 1, run_id=run.run_id, **vr.to_dict()))
        out.attempts.append(dict(run_id=run.run_id, duration_s=run.duration_s, tools=run.tool_calls,
                                 validation=vr.to_dict(), raw=run.structured))
        if on_step:
            on_step(dict(kind="validator", ok=vr.ok, attempt=attempt + 1, errors=vr.errors,
                         text="הבודק: ✓ אומת" if vr.ok else f"הבודק דחה ({len(vr.errors)} בעיות) — "
                         + ("ניסיון חוזר" if attempt < config.AGENT_MAX_RETRIES else "לא אומת")))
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
        status=out.status, kind="weekly", now=DEMO_NOW, week_start=week_start, metrics=metrics, tables=data["tables"],
        attempts=out.attempts, result=out.result, rendered=out.rendered,
        events=[str(r.events_path.name) for r in out.runs]), ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    with connect(db_path) as conn:
        audit.log(conn, DEMO_NOW, "weekly", f"report_{out.status}", dict(result_file=out.result_path.name))
    return out


def weekly_db() -> Path:
    """The weekly report runs on fixed history (SPEC §13 scenario 4), not on the live scenarios."""
    from generator.scenarios import prepare_working_db
    return prepare_working_db(None, config.DATA_DIR / "weekly.db")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    o = generate(weekly_db(), on_step=lambda s: print(f"  [{s['kind']}] {s['text']}"))
    print("\nstatus:", o.status, "| file:", o.result_path)
    for a in o.attempts:
        print(" attempt:", a.get("run_id"), a.get("duration_s"), a.get("error") or a["validation"]["errors"])
    print(json.dumps(o.rendered, ensure_ascii=False, indent=1))
