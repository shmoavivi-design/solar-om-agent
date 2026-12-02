"""Demo backup (SPEC §3, §12): saved agent runs that replay when the live agent can't run.

`demo_backup/<kind>/` (committed to the repo) holds one validated run per kind — 'scenario_1',
'scenario_3', 'weekly': the result JSON and the raw event streams. Replay rebuilds the live steps from
the saved events and plays them with short pauses, clearly marked as a saved run.

`run_with_fallback()` is what the UI calls: try live; if claude is missing, times out, breaks
isolation, or errors → log it and replay the backup. A run the validator rejected twice is NOT a
crash: it is shown live with the "לא אומת" label, as SPEC §10 says.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Callable

import config
from agents.runner import AgentRun, AgentRunner
from core import audit, validator
from core.db import connect

BACKUP_DIR = config.ROOT / "demo_backup"
REPLAY_DELAY_S = 1.2


def save(kind: str, result_path: Path | str) -> Path:
    """Copy a run's result + event files into demo_backup/<kind>/ (replacing what was there)."""
    result_path = Path(result_path)
    data = json.loads(result_path.read_text(encoding="utf-8"))
    if data.get("status") != "validated":
        raise ValueError(f"only validated runs are kept as backup ({result_path.name}: {data.get('status')})")
    target = BACKUP_DIR / kind
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    events = []
    for i, name in enumerate(data["events"], start=1):
        lines = (config.RUNS_DIR / name).read_text(encoding="utf-8").splitlines()
        clean = [c for c in (_sanitize(l) for l in lines) if c]
        (target / f"events_{i}.jsonl").write_text("\n".join(clean) + "\n", encoding="utf-8")
        events.append(f"events_{i}.jsonl")
    data["events"], data["source_run"] = events, result_path.name
    (target / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


INIT_KEEP = ("type", "subtype", "session_id", "tools", "skills", "slash_commands", "mcp_servers", "plugins", "model",
             "permissionMode", "claude_code_version")


def _sanitize(line: str) -> str | None:
    """Backups are committed to a public repo: drop account usage events, trim the init event to the
    isolation-relevant fields, and replace local home paths."""
    try:
        ev = json.loads(line)
    except json.JSONDecodeError:
        return None
    if ev.get("type") == "rate_limit_event":
        return None
    if ev.get("type") == "system" and ev.get("subtype") == "init":
        ev = {k: ev[k] for k in INIT_KEEP if k in ev}
    elif ev.get("type") == "system":
        return None
    text = json.dumps(ev, ensure_ascii=False)
    home = str(Path.home())
    for form in (json.dumps(home)[1:-1], home, home.replace("\\", "/")):
        text = text.replace(form, "~")
    return text


def available(kind: str) -> bool:
    return (BACKUP_DIR / kind / "result.json").exists()


def load(kind: str) -> dict:
    """Saved run as a view dict (same shape as `view()` of a live outcome) + the replayable steps."""
    folder = BACKUP_DIR / kind
    data = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    steps = []
    for i, name in enumerate(data["events"]):
        steps += _steps_from_events(folder / name)
        attempt = data["attempts"][i] if i < len(data["attempts"]) else {}
        if "validation" in attempt:
            ok = attempt["validation"]["ok"]
            steps.append(dict(kind="validator", ok=ok, attempt=i + 1, errors=attempt["validation"]["errors"],
                              text="הבודק: ✓ אומת" if ok else f"הבודק דחה ({len(attempt['validation']['errors'])} בעיות) — ניסיון חוזר"))
    rendered = validator.render(data["result"], data["metrics"]) if data.get("result") else None
    return dict(kind=kind, source="backup", status=data["status"], result=data.get("result"), rendered=rendered,
                metrics=data["metrics"], tables=data.get("tables"), request=data.get("request"),
                attempts=data["attempts"], now=data.get("now"), steps=steps, saved_from=data.get("source_run"))


def _steps_from_events(path: Path) -> list[dict]:
    """Re-run the live stream handler over saved events, collecting the same step lines the UI saw."""
    collected: list[dict] = []
    r = AgentRunner(label="replay", db_path=path, demo_now="", on_step=collected.append)
    run, pending = AgentRun(run_id="replay", label="replay"), {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            r._handle(json.loads(line), run, pending, proc=None)
        except json.JSONDecodeError:
            continue
    return collected


def replay(kind: str, on_step: Callable[[dict], None] | None = None, delay_s: float = REPLAY_DELAY_S,
           announce: bool = True) -> dict:
    view_ = load(kind)
    if on_step and announce:
        on_step(dict(kind="info", text="▶ ריצה שמורה (מצב גיבוי) — לא ריצה חיה"))
        for s in view_["steps"]:
            time.sleep(delay_s)
            on_step(s)
    return view_


def view(outcome, kind: str) -> dict:
    """Live outcome (InvestigationOutcome / WeeklyOutcome) → the same view dict the backup produces."""
    return dict(kind=kind, source="live", status=outcome.status, result=outcome.result, rendered=outcome.rendered,
                metrics=outcome.metrics, tables=getattr(outcome, "tables", None),
                request=getattr(outcome, "request", None), attempts=outcome.attempts,
                steps=[s for r in outcome.runs for s in r.steps],
                result_path=str(outcome.result_path) if outcome.result_path else None)


def audit_replay(conn, demo_now: str, v: dict) -> None:
    """Write the saved run's steps to the audit log the way a live run writes them (agent start, each tool
    call, the validator's verdict, the result), each marked source='backup' — so the log is not empty when the
    demo plays a saved run."""
    component = "weekly" if v["kind"] == "weekly" else "investigator"
    mark = dict(source="backup", saved_from=v.get("saved_from"))
    audit.log(conn, demo_now, component, "agent_start", dict(**mark, run_id=v.get("saved_from")))
    attempt = 0
    for s in v["steps"]:
        if s["kind"] == "tool":
            audit.log(conn, demo_now, "mcp", s["tool"], dict(args=s.get("input") or {}, agent=component, **mark))
        elif s["kind"] == "validator":
            attempt += 1
            audit.log(conn, demo_now, "validator", "accepted" if s["ok"] else "rejected",
                      dict(attempt=attempt, ok=s["ok"], errors=s.get("errors", []), **mark))
    r = v.get("rendered") or {}
    final = f"report_{v['status']}" if component == "weekly" else f"investigation_{v['status']}"
    audit.log(conn, demo_now, component, final, dict(**mark, fault_type=r.get("fault_type"),
                                                     urgency=r.get("recommended_urgency")))


def run_with_fallback(kind: str, live: Callable[[], object], *, audit_db: Path | str | None = None,
                      demo_now: str = "", on_step: Callable[[dict], None] | None = None,
                      force_backup: bool = False, delay_s: float = REPLAY_DELAY_S, announce: bool = True,
                      on_fallback: Callable[[str], None] | None = None) -> dict:
    """Run live; on any failure to run (timeout, crash — not a validator rejection) replay the saved run instead.
    announce=False keeps the switch to the saved run out of the step list (the demo UI shows its own small
    note through on_fallback, called only when a live run was tried and failed). Always audited."""
    reason = "backup mode selected" if force_backup else None
    if not force_backup:
        try:
            out = live()
            if out.status != "failed":
                return view(out, kind)
            reason = next((a.get("error") for a in out.attempts if a.get("error")), "agent run failed")
        except Exception as e:  # noqa: BLE001 — the demo must not crash in front of the interviewer
            reason = f"{type(e).__name__}: {e}"
    if not available(kind):
        raise RuntimeError(f"live agent failed ({reason}) and no backup saved for '{kind}'")
    if audit_db:
        with connect(audit_db) as conn:
            audit.log(conn, demo_now, "investigator" if kind != "weekly" else "weekly", "fallback_to_backup",
                      dict(kind=kind, reason=reason))
    if on_step and announce and not force_backup:
        on_step(dict(kind="info", text=f"הסוכן החי לא זמין ({reason[:80]}) — עובר לריצה השמורה"))
    if on_fallback and not force_backup:
        on_fallback(reason)
    v = replay(kind, on_step, delay_s, announce=announce)
    v["fallback_reason"] = reason
    if audit_db:
        with connect(audit_db) as conn:
            audit_replay(conn, demo_now, v)
    return v
