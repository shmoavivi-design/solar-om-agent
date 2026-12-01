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
