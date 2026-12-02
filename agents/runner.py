"""AgentRunner (SPEC §3): runs an agent through Claude Code headless (`claude -p`) on the developer's
subscription, streams its steps, enforces isolation, saves the run, and supports one `--resume`.

Isolation (verified in stage 3 from the stream's `init` event — see docs/claude_code_log.md):
  --tools ""                  no built-in tools at all; only our MCP server's read-only tools
  --strict-mcp-config         only our MCP server (no account-level claude.ai connectors)
  --disable-slash-commands    no skills / commands
  clean environment           no CLAUDE_* / VSCODE_* variables inherited from the builder's editor
  cwd = AGENT_RUNTIME_DIR     empty folder outside the repo (no CLAUDE.md in it or its parents)
Every run checks the `init` event and aborts if anything beyond our tools is loaded.

Engine-agnostic on purpose: the rest of the app only sees AgentRun. Swapping to the Claude API /
Agent SDK later means a new runner with the same run() signature.
"""
from __future__ import annotations

import json
import os
import sys
import re
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import config
from core import audit
from core.db import connect

MCP_PREFIX = "mcp__solar__"
ENV_DROP_PREFIXES = ("CLAUDE", "VSCODE", "ELECTRON", "MCP_")
ENV_DROP = {"GIT_EDITOR", "NODEDEFAULTCURRENTDIRECTORYINEXEPATH"}

# SPEC §9.3 — live step text per tool
STEP_TEXT = {
    "get_inverter_info": "בודק פרטי ממיר ואחריות…",
    "get_readings": "בוחן נתוני ייצור מול השכנים…",
    "get_incident_history": "שולף היסטוריית תקלות והערות טכנאים…",
    "search_manual": "מחפש במדריך היצרן: '{query}'…",
    "get_cleaning_history": "בודק מתי נוקה לאחרונה…",
    "get_weather": "בודק מזג אוויר…",
    "get_curtailment_orders": "בודק הוראות הגבלה מהרשת…",
    "get_lessons": "מחפש לקחים ממקרים קודמים…",
    "get_weekly_metrics": "קורא את מדדי השבוע…",
}


class IsolationError(RuntimeError):
    """The agent session loaded something beyond our read-only tools."""


@dataclass
class AgentRun:
    run_id: str
    label: str
    session_id: str | None = None
    steps: list[dict] = field(default_factory=list)        # {kind: tool|result|thought, text, tool?, input?}
    tool_calls: list[str] = field(default_factory=list)    # short tool names, in order
    result_text: str | None = None
    structured: dict | None = None                         # parsed final JSON (or structured_output)
    is_error: bool = False
    error: str | None = None
    duration_s: float = 0.0
    events_path: Path | None = None
    init: dict | None = None


def clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items()
            if not k.upper().startswith(ENV_DROP_PREFIXES) and k.upper() not in ENV_DROP}


def check_isolation(init: dict) -> list[str]:
    """Problems with the agent's loaded context; empty list = isolated."""
    problems = []
    extra = [t for t in init.get("tools", []) if not t.startswith(MCP_PREFIX)]
    if extra:
        problems.append(f"built-in or foreign tools loaded: {extra[:10]}")
    if init.get("skills"):
        problems.append(f"skills loaded: {init['skills'][:10]}")
    if init.get("slash_commands"):
        problems.append(f"slash commands loaded: {init['slash_commands'][:10]}")
    servers = [s.get("name") for s in init.get("mcp_servers", [])]
    if servers != ["solar"]:
        problems.append(f"MCP servers: {servers} (expected only 'solar')")
    elif init["mcp_servers"][0].get("status") != "connected":
        problems.append(f"MCP server 'solar' not connected: {init['mcp_servers'][0].get('status')}")
    return problems


def extract_json(text: str | None) -> dict | None:
    """The final JSON block from the agent's last message (fenced or bare)."""
    if not text:
        return None
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidates = fenced[::-1] + [text[text.find("{"): text.rfind("}") + 1]] if "{" in text else fenced[::-1]
    for c in candidates:
        try:
            v = json.loads(c)
            if isinstance(v, dict):
                return v
        except json.JSONDecodeError:
            continue
    return None


def summarize_result(tool: str, payload: dict) -> str | None:
    """Short Hebrew line of what a tool returned (SPEC §9.3)."""
    if "error" in payload:
        return f"שגיאה מהכלי: {payload['error'][:80]}"
    if tool == "get_incident_history":
        ids = ", ".join(i["id"] for i in payload.get("incidents", [])[:5])
        return f"נמצאו {payload.get('count', 0)} תקלות קודמות" + (f": {ids}" if ids else "")
    if tool == "search_manual":
        return "סעיפים: " + (", ".join(s["id"] for s in payload.get("sections", [])) or "לא נמצא")
    if tool == "get_lessons":
        return f"נמצאו {payload.get('count', 0)} לקחים" + (
            ": " + ", ".join(l["id"] for l in payload["lessons"]) if payload.get("lessons") else "")
    if tool == "get_readings":
        return f"{len(payload.get('rows', []))} שורות נתונים ({payload.get('start', '')[:10]} – {payload.get('end', '')[:10]})"
    if tool == "get_weather":
        hot = [d["date"] for d in payload.get("days", []) if d.get("max_temp_c", 0) >= 40]
        return f"{len(payload.get('days', []))} ימים" + (f", חם במיוחד: {', '.join(hot)}" if hot else "")
    if tool == "get_cleaning_history":
        c = payload.get("cleanings", [])
        return f"ניקוי אחרון: {c[0]['date']}" if c else "אין ניקויים"
    if tool == "get_curtailment_orders":
        return f"{payload.get('count', 0)} הוראות הגבלה"
    if tool == "get_inverter_info":
        return f"{payload.get('model_name')}, " + ("באחריות" if payload.get("in_warranty") else "מחוץ לאחריות")
    return None


class AgentRunner:
    def __init__(self, *, label: str, db_path: Path | str, demo_now: str, audit_component: str = "investigator",
                 audit_db: Path | str | None = None, on_step: Callable[[dict], None] | None = None,
                 timeout_s: int | None = None, model: str | None = None, deadline: float | None = None):
        self.label, self.db_path, self.demo_now = label, Path(db_path), demo_now
        self.component, self.audit_db = audit_component, audit_db
        self.on_step = on_step
        self.timeout_s = timeout_s or config.AGENT_TIMEOUT_S   # read at call time (tests patch it)
        self.deadline = deadline          # time.monotonic() by which the whole run (all attempts) must end
        self.model = model or config.AGENT_MODEL

    def effective_timeout(self) -> float:
        """Seconds this process may run: the per-process cap, or less if the run's deadline comes first."""
        if self.deadline is None:
            return self.timeout_s
        return max(0.5, min(self.timeout_s, self.deadline - time.monotonic()))

    # ---------------------------------------------------------------- command
    def _mcp_config(self, run_id: str) -> Path:
        cfg_dir = config.AGENT_RUNTIME_DIR.parent / "mcp_configs"   # NOT inside the runtime dir: keep it empty
        cfg_dir.mkdir(parents=True, exist_ok=True)
        path = cfg_dir / f"{run_id}.json"
        path.write_text(json.dumps({"mcpServers": {"solar": {
            "command": sys.executable,
            "args": [str(config.ROOT / "mcp_server" / "server.py")],
            "env": {"SOLAR_DB": str(self.db_path.resolve()), "DEMO_NOW": self.demo_now},
        }}}, indent=2), encoding="utf-8")
        return path

    def _cmd(self, prompt: str, system_prompt: str, mcp_cfg: Path, resume: str | None,
             json_schema: dict | None) -> list[str]:
        cmd = [config.CLAUDE_BIN, "-p", prompt,
               "--output-format", "stream-json", "--verbose",
               "--model", self.model,
               "--mcp-config", str(mcp_cfg), "--strict-mcp-config",
               "--tools", "",
               "--allowedTools", f"{MCP_PREFIX}*",
               "--disable-slash-commands",
               "--permission-mode", "dontAsk",
               "--append-system-prompt", system_prompt]
        if json_schema:
            cmd += ["--json-schema", json.dumps(json_schema, ensure_ascii=False)]
        if resume:
            cmd += ["--resume", resume]
        return cmd

    # ---------------------------------------------------------------- run
    def run(self, prompt: str, system_prompt: str, *, resume: str | None = None,
            json_schema: dict | None = None) -> AgentRun:
        config.AGENT_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        config.RUNS_DIR.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run = AgentRun(run_id=f"{self.label}_{stamp}_{uuid.uuid4().hex[:4]}", label=self.label)
        run.events_path = config.RUNS_DIR / f"{run.run_id}.jsonl"
        mcp_cfg = self._mcp_config(run.run_id)
        self._audit("agent_start", dict(run_id=run.run_id, resume=resume, model=self.model, demo_now=self.demo_now))

        t0 = time.time()
        try:
            if not config.CLAUDE_BIN:
                raise FileNotFoundError("claude CLI not found (set CLAUDE_BIN)")
            proc = subprocess.Popen(self._cmd(prompt, system_prompt, mcp_cfg, resume, json_schema),
                                    cwd=config.AGENT_RUNTIME_DIR, env=clean_env(), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        except OSError as e:                      # claude missing / not executable → caller falls back
            mcp_cfg.unlink(missing_ok=True)
            run.is_error, run.error = True, f"claude unavailable: {e}"
            self._audit("agent_unavailable", dict(run_id=run.run_id, error=run.error))
            return run
        timed_out = threading.Event()

        def _kill():
            timed_out.set()
            proc.kill()

        limit = self.effective_timeout()
        timer = threading.Timer(limit, _kill)
        timer.start()
        pending: dict[str, str] = {}      # tool_use_id → short tool name
        try:
            with open(run.events_path, "w", encoding="utf-8") as log:
                for line in proc.stdout:
                    log.write(line)
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    self._handle(ev, run, pending, proc)
        except IsolationError as e:
            run.is_error, run.error = True, f"isolation: {e}"
        finally:
            timer.cancel()
            proc.wait()
            mcp_cfg.unlink(missing_ok=True)
        run.duration_s = round(time.time() - t0, 1)
        if timed_out.is_set():
            run.is_error, run.error = True, f"timeout after {limit:.0f}s"
        elif proc.returncode and not run.error:
            run.is_error, run.error = True, f"exit {proc.returncode}: {proc.stderr.read()[:500]}"
        if run.structured is None and not run.is_error:
            run.structured = extract_json(run.result_text)
        self._audit("agent_finished", dict(run_id=run.run_id, session_id=run.session_id, error=run.error,
                                           tools=run.tool_calls, duration_s=run.duration_s,
                                           events=str(run.events_path.name)), int(run.duration_s * 1000))
        return run

    def _handle(self, ev: dict, run: AgentRun, pending: dict, proc: subprocess.Popen) -> None:
        t = ev.get("type")
        if t == "system" and ev.get("subtype") == "init":
            run.init, run.session_id = ev, ev.get("session_id")
            problems = check_isolation(ev)
            self._audit("isolation_check", dict(ok=not problems, problems=problems,
                                                tools=ev.get("tools"), mcp_servers=ev.get("mcp_servers")))
            if problems:
                proc.kill()
                raise IsolationError("; ".join(problems))
            self._step(run, dict(kind="info", text="הסוכן הופעל (בידוד אומת: כלי קריאה בלבד)"))
        elif t == "assistant":
            for c in ev["message"].get("content", []):
                if c.get("type") == "tool_use":
                    name = c["name"].removeprefix(MCP_PREFIX)
                    pending[c["id"]] = name
                    run.tool_calls.append(name)
                    text = STEP_TEXT.get(name, name).format(**{k: v for k, v in c["input"].items()}
                                                             if name == "search_manual" else {})
                    self._audit_tool(name, c["input"])
                    self._step(run, dict(kind="tool", tool=name, input=c["input"], text=text))
                elif c.get("type") == "text" and c["text"].strip() and "{" not in c["text"][:20]:
                    self._step(run, dict(kind="thought", text=c["text"].strip()[:200]))
        elif t == "user":
            for c in ev["message"].get("content", []):
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in pending:
                    name = pending.pop(c["tool_use_id"])
                    summary = self._result_summary(name, c.get("content"))
                    if summary:
                        self._step(run, dict(kind="result", tool=name, text=summary))
        elif t == "result":
            run.session_id = ev.get("session_id", run.session_id)
            run.result_text = ev.get("result")
            if ev.get("structured_output") is not None:
                run.structured = ev["structured_output"]
            if ev.get("is_error"):
                run.is_error, run.error = True, f"agent error: {ev.get('subtype')} {str(ev.get('result'))[:300]}"

    @staticmethod
    def _result_summary(tool: str, content) -> str | None:
        text = content if isinstance(content, str) else " ".join(
            x.get("text", "") for x in (content or []) if isinstance(x, dict))
        try:
            return summarize_result(tool, json.loads(text))
        except (json.JSONDecodeError, TypeError, KeyError):
            return None

    def _step(self, run: AgentRun, step: dict) -> None:
        run.steps.append(step)
        if self.on_step:
            self.on_step(step)

    # ---------------------------------------------------------------- audit
    def _audit(self, action: str, details: dict, duration_ms: int | None = None) -> None:
        if self.audit_db:
            with connect(self.audit_db) as conn:
                audit.log(conn, self.demo_now, self.component, action, details, duration_ms=duration_ms)

    def _audit_tool(self, name: str, args: dict) -> None:
        if self.audit_db:
            with connect(self.audit_db) as conn:
                audit.log(conn, self.demo_now, "mcp", name, dict(args=args, agent=self.component))
