# Claude Code work log

What Claude Code did at each stage, where it went wrong, and how that was caught. (Material for the interview.)

## Stage 0 — project skeleton (2026-12-01)

**Done**
- Repo skeleton per SPEC §17, `.venv` with Python 3.14, dependencies: streamlit 1.67, plotly 7.2, pandas 3.1, pydantic 2.14, mcp 2.3.
- `config.py` with all SPEC §4 parameters marked as assumptions.
- Streamlit "Hello" page in RTL.
- Installed two external skills for the build: `mcp-builder` (Anthropic, for stage 3) and `developing-with-streamlit` (Streamlit, for the UI).

**Caught / changed vs. SPEC**
- **`agent_runtime/` moved outside the repo.** Claude Code loads `CLAUDE.md` from the working directory *and its parents*, so an empty folder inside the repo would still load the builder's `CLAUDE.md` into the investigation agent. Now `config.AGENT_RUNTIME_DIR` points to `%LOCALAPPDATA%/solar-om-agent/agent_runtime`.
- **`claude` is not on PATH** on this machine (only the VS Code extension's bundled binary). `config.CLAUDE_BIN` finds it automatically (env var → PATH → extension bundle).
- **mcp 2.x installed** (not 1.x): the FastMCP API needs to be checked against the current SDK in stage 3.
- **Open for stage 3:** user-level skills and `~/.claude/CLAUDE.md` may also load into `claude -p`. Need to verify which flags isolate the agent (e.g. disallowing the `Skill` tool, setting-sources).
  **User requirement:** inspect the stream's `init` event for loaded skills / plugins / memory, and verify the builder skills are NOT loaded into the agent.

## Stage 1 — synthetic data generator (2026-12-01)

**Done**
- Physics-based generator (`generator/`): sun position + clear-sky irradiance, clouds in spring, haze and extra heat in early July, heat wave 14–17.7, dust storm 28.6, soiling with cleanings 10.5 / 14.6, model B degrading faster than spec. Deterministic (seed 42), builds in ~7 s: 211,200 readings.
- Seeded history: 14 incidents with Hebrew technician notes, 10 feedback rows (6/10 correct — all 4 misses fall into two patterns: "soiling that was cooling", "inverters that were a sensor"), lesson L-01, 7 curtailment orders, manual (12 sections), audit history with two validator rejections.
- Scenario injection from `scenarios.yaml` into a fresh `working.db`.
- 13 tests that lock in the story.

**Calibration (first run was off — caught by the numbers, not by eye)**
- Soiling loss since 14.6 crossed the 35,000 ₪ cleaning cost on 18.7 (only 6 days after the report). User decided to keep the cost and slow the soiling instead → now crosses on 22.7 (cumulative ~20.5k on 12.7).
- Month-to-date gap from plan was 4.1% (target 2–3%) — curtailments and haze were too strong → now 2.4%, mostly weather and curtailment.
- Scenario 3 crossed 500 ₪ already on 16.7 with a 12% drop → lowered to 7.5% → 223 / 384 / 531 ₪.

**Decisions**
- Peer comparison uses the median of **same-model** inverters. Model B sits ~4% below model A (older degradation), so a site-wide median would flag healthy B inverters.
- Annual plan is re-baselined to each inverter's level on 1.1.2026 and assumes 1% normal soiling.
- INV-07 has two cooling incidents before the weekly report (INC-0024 May, INC-0033 June); scenario 3 is the third.
- Added two small things beyond the SPEC schema: `production_plan_daily` (for the cumulative chart) and `incidents.error_code` / `briefing_json`.

## Between stages — recovering lost context (2026-12-01)

- The previous session ran with cwd `C:\Users\shmoa`, so its memory (reply in Hebrew, stage overviews, etc.) was saved under that folder and **did not load** when the user reopened the project folder. Symptom: this session answered in English. Caught by the user, who asked to re-read the old transcript and diff it against SPEC / CLAUDE.md / log / memory.
- Fixed: memory copied to the project's memory folder (+ two preferences that were never saved: "do operational steps yourself", "use the uploaded skills"); CLAUDE.md now says push after each stage; SPEC records the stage 0–1 decisions and closes open items 4, 5, 6, 9.

## Stage 2 — scanner, filter, rules, urgency, watchlist (2026-12-01)

**Done**
- `core/scanner.py`, `filters.py`, `rules.py`, `urgency.py`, `watchlist.py`, `audit.py`, and `pipeline.py` (one demo step: scan → filter → rules → urgency → watchlist; every stage written to `audit_log`). The pipeline never runs an agent; it returns `agent_requests` for stage 3.
- Results on the scenarios: 1 → R1, E-031 is a safety code → `now`, briefing request. 2 → R2, all tiles grey, no agent, 27.9 MWh ≈ 5,000 ₪ not produced. 3 → watchlist 233 / 391 / 539 ₪, investigation triggered only on 17.7 with floor `planned_visit`.
- 7 new tests (20 total).

**Caught / changed vs. SPEC**
- **Peer comparison is blind to curtailment.** A 60% cap hits all 22 inverters equally, so every inverter matches its peers. Added a second reference: a site model = clear-sky irradiance × each inverter's recent performance factor (7-day median). That follows SPEC §4 ("or an irradiance model at site level").
- **First version raised 15 false "site fault" (R4) alarms on cloudy spring days.** Caught by sweeping the pipeline hourly over 12.4–30.6 on baseline data, not by the scenario tests (which are all clear July days). Cause: a "clouds" test of measured / clear-sky irradiance < 85% missed thin clouds that still cost > 5%. Fix: if output still matches the model fed the *measured* irradiance, it is weather. After the fix the sweep had zero false alarms; only the injected historical faults and the 4 curtailment orders were detected.
- **Data visibility:** a reading stamped `ts` is visible at `now` when `ts <= now`, so the 13:00 checkpoint already shows the curtailment that starts at 13:00.
- **Site-wide events use the latest reading only** (no 1-hour duration). The duration rule is there to filter single-inverter noise; 80% of the site dropping together is not noise.
- **Dead inverter without a safety code → at least `next_business_day`** (SPEC §7.5's "dead at 17:00" example). Added as an explicit floor.
- **R5 (soiling) is not in the live pipeline:** all inverters get equally dirty, so the peer scanner cannot see it. It is measured site-wide in the weekly metrics (stage 6), as SPEC §7.3 already says ("goes to the weekly report").
- **Watchlist is recomputed from a 7-day scan on every step** rather than accumulated, so it is deterministic and the demo can jump between checkpoints. A full day without the pattern ends the episode (SPEC §7.4).
- The watchlist tags the symptom `hot_hours_drop` when the drop appears only with module temperature ≥ 55°C. Stage 3 hands that tag to the agent as a structured field.

## Stage 3 — agent engine (in progress, 2026-12-01)

**Flag / SDK check before any code (user rule: stop and report before working around anything)**
- `mcp 2.3`: `from mcp.server.fastmcp import FastMCP` fails. FastMCP was renamed to `MCPServer` (`mcp.server.mcpserver`). Same decorator API. The user chose `MCPServer` over pinning `mcp<2`.
- `claude 2.1.333`: `--append-system-prompt-file` is not in `--help` (it parses, so it's a hidden flag). The user chose the documented `--append-system-prompt <text>`; Python reads the prompt file and passes its text.
- The CLI warned that the subscription sign-in expires between 4.12 and 7.12. The interview is on 3.12.

**Minimal end-to-end run** (MCP server with one tool `get_inverter_info`, `claude -p` stream-json from the empty `agent_runtime`, flags exactly as SPEC §3): it works. The agent called the tool and returned valid JSON (wrapped in a ```json fence, so extraction must strip it). `session_id` is in the events. The project `CLAUDE.md` was not loaded; auto-memory pointed to an empty per-runtime folder.

**But the `init` event showed the SPEC flags do NOT isolate the agent.** Caught only because the user asked to inspect `init`:

| init field | SPEC flags (before) | + `--tools ""` `--disable-slash-commands` `--strict-mcp-config` + clean env (after) |
|---|---|---|
| tools | 65: Glob, Grep, NotebookEdit, Skill, Cron*, SendMessage, … + 30 Gmail tools + 7 Docs tools + ours | **1**: `mcp__solar__get_inverter_info` |
| skills | 46: every user skill, incl. the builder skills `mcp-builder`, `developing-with-streamlit` | **0** |
| slash_commands | 82 | **0** |
| mcp_servers | `solar` + **claude.ai Gmail + claude.ai Claude Docs** (the developer's connectors, including `send_message`, `trash_message`) | **1**: `solar` |
| entrypoint | `claude-vscode` (inherited ~30 `CLAUDE_*` / `VSCODE_*` env vars, including the parent session's messaging socket and token) | env stripped; no inherited session vars |
| plugins | 5 built-in Claude Code plugins (telemetry, privacy, …) | same (built-in, not user content) |
| run | 3 turns (needed ToolSearch to load the deferred MCP tool), ~10 s startup | 2 turns, ~6 s startup, ~1/8 of the context cost |

- `--disallowedTools` is a deny-list, so it can't keep up with tools that are added later. `--tools ""` is an allow-list: no built-in tools at all, only the MCP server's. That makes "agents only have read-only tools" a structural guarantee, not a hope that `dontAsk` denies the call.
- `--strict-mcp-config` also removes the account-level claude.ai connectors. Without it, a "read-only" demo agent could see the developer's real mailbox.
- Interview point: the sandbox isn't the folder. It's the flags plus the environment, verified from the `init` event on every run.

### Stage 3 — rest of the stage (after the isolation check)

**Done**
- `mcp_server/server.py`: 8 read-only tools (`get_inverter_info`, `get_readings`, `get_incident_history`, `search_manual`, `get_cleaning_history`, `get_weather`, `get_curtailment_orders`, `get_lessons`). DB opened `mode=ro`, all tools marked `readOnlyHint`, and no tool returns data after `DEMO_NOW`. Incidents closed after "now" come back as still open; weather after "today" is labelled forecast (up to 14 days ahead).
- `agents/runner.py` (`AgentRunner`): isolation flags + clean env. The **`init` event is checked on every run**, and the agent is killed if anything beyond `mcp__solar__*` is loaded. Also: Hebrew step texts (SPEC §9.3) plus a one-line summary of each tool result, a 180 s timeout, `runs/<label>_<ts>.jsonl`, `--resume`, and audit rows (agent_start, isolation_check, one `mcp` row per tool call, agent_finished).
- `agents/investigator.py`: base input from code (anomaly written with metric keys, metrics list, urgency floor + the code's reasons) → agent → validator → one `--resume` retry with the error list → metric substitution → `runs/<run_id>.result.json`. CLI: `python -m agents.investigator scenario_3` (stage-3 done criterion).
- `core/metrics.py`, `agents/schemas.py` (investigation + weekly), `agents/prompts/investigator.md` (Hebrew).
- **Live results:** scenario 3 → `cooling`, confidence high, cites INC-0024 / INC-0033 / L-01 / A-THERMAL, raises `planned_visit` → `next_business_day` (recurring + heat wave), validated on the 1st attempt, ~30 s. Scenario 1 → `insulation`, `now`, "don't reset / reconnect", megger string by string, warranty note, validated.

**Caught / decided**
- **The agent caught a bug in my metrics.** In the scenario 1 briefing it wrote that the outage-duration and loss-so-far metrics looked too low for the readings it saw. It was right: the pipeline's agent request didn't carry the outage start (`since`), so the duration counted from "now", and the loss rate averaged in a pre-outage reading. Fixed; the scenario 1 numbers are now 30 min / 316 ₪ / 427 ₪ per hour. Interview point: the agent reads raw data independently, so it acts as a cross-check on the code's numbers.
- **`--json-schema` works with stream-json, but through an extra built-in tool `StructuredOutput`**, which the isolation check rejects. → **Pending the developer's decision** (see "Where we stopped"). Meanwhile the SPEC default is used: a JSON block in the final message → extract → Pydantic.
- First live run stayed at the floor (`planned_visit`), with cost reasoning, while SPEC §13 expects a raise. Added general guidance to the prompt on when to raise (recurring fault, conditions that will worsen it, warranty). The prompt doesn't force the outcome, and the agent explains its choice either way. Small decision.
- In both scenarios the agent first wrote the warranty end date without citing the inverter record → validator rejected → the retry fixed it (+15–25 s). Rather than relaxing the rule, the date is now a metric (`{warranty_end_date}`). Scenario 3 then validated on the 1st attempt.
- `get_weekly_metrics` is deferred to stage 6, where the weekly metrics are computed.

## Stage 4 — validator (2026-12-01)

**Done**
- `core/validator.py`: the 6 investigation checks of SPEC §10 (structure + mode/inverter match the request; entities; citation dates; urgency floor; `get_incident_history` called; numbers). Weekly checks: 5 distinct sections, metric keys, no free digits, and each proposed lesson rests on ≥ 2 existing incidents whose feedback corrected the agent to the same actual cause. Plus `render()` / `substitute()` (metric values into text) and the retry message.
- Numbers rule (SPEC §15 open item 3, decided): allowed are `{metric_key}` (must exist), identifiers, model names, dates of cited records, and values that appear **verbatim in a cited manual section** (e.g. "50°C" only when A-THERMAL is evidence).
- The retry flow is wired into the investigator, and the live runs exercised it (rejection → `--resume` → accepted). A second failure → status `unverified` (label for the UI in stage 5).
- Tests: `tests/test_validator.py` (12, all four SPEC §14 criteria + citations, manual literals, required tool, substitution, weekly lessons) and `tests/test_runner.py` (6: the isolation check against the **real** before/after `init` events saved in `tests/fixtures/`, JSON extraction, env cleaning, Hebrew summaries). **38 tests total, all passing.**

## Where we stopped (איפה עצרנו) — 2026-12-01, end of day

**Done:** stages 0–4. Stage 3 and stage 4 done criteria met (live investigator runs on scenarios 1 and 3 return validated JSON, steps printed; validator tests pass).

**Left:** stage 5 (UI — the developer wants to be present), stage 6 (weekly metrics + weekly agent + `get_weekly_metrics` + charts + HTML download), stage 7 (polish, README, rehearsal).

**Decisions waiting for the developer**
1. **`--json-schema` + `StructuredOutput`:** allow this one built-in output-only tool as an exception in the isolation check (gain: schema-guaranteed output, no JSON extraction), or keep the strict check with JSON-block extraction (works today; the validator catches malformed JSON anyway)? Recommendation: keep strict. It works, and "only our tools" stays an absolute rule that's easy to explain.
2. **Sign-in expiry:** the CLI warns that the subscription sign-in ends between 4.12 and 7.12. The interview is on 3.12, so this is fine, but don't log out before then.

**First step tomorrow:** decide item 1, then start stage 5 together: the demo tab with the 3 scenarios (pipeline `step()` drives tiles / alerts / watchlist; `investigate()` with `on_step` drives the live `st.status`), plus the architecture tab. Note for stage 5: in scenario 3, show INV-07 against the model median with a shaded area so the 7.5% dip is obvious (SPEC §12).
