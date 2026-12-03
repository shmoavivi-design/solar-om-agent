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

## Stage 6 — the non-UI part (2026-12-01, evening, developer away)

**Done**
- `core/weekly_metrics.py`: 54 metrics in 5 sections + tables (week incidents, recurring faults, validator rejections, lesson candidates, end-of-month forecast rows). Method:
  - **Gap from plan** month-to-date = curtailment (site model during orders) + faults (peer loss while deviating) + soiling (PR below its post-cleaning level, beyond the 1% the plan assumes) + weather (the rest).
  - **Soiling rate** = slope of the "clean" site PR (faults and curtailment added back) since the last cleaning. It drives the break-even and the end-of-month forecasts.
  - **Degradation** = slope of the B/A PR ratio. Soiling and weather hit both models equally, so they cancel out.
- Story check (`tests/test_weekly_metrics.py`, 6 tests): gap **2.4%**, **70%** not ours (curtailment 1.1, weather 0.5, faults 0.4, soiling 0.4); soiling loss 18.5k ₪, crosses 35k in **10 days** (21.7), no rain forecast; end of month 1.9% without cleaning vs 0.8% with; model B ~2.5%/yr vs 0.5% spec, 4.4% below A; INV-07 has 2 cooling incidents 35 days apart; lesson candidate = INC-0030 + INC-0041 (sensor); 2 validator rejections; agent accuracy 60%.
- `get_weekly_metrics` MCP tool (computes on read, read-only connection). `agents/weekly.py` + `prompts/weekly.md`: same guard rails as the investigator (validator + one retry + substitution).
- **Live weekly run: validated on the 1st attempt, 41 s, 13 tool calls.** It took a stance ("the site performs well; most of the gap is not ours"). It noted that the cleaning benefit up to month end (29k) alone is below the cleaning cost, so the case rests on benefits after month end. It proposed L-02 from INC-0030 + INC-0041. Unprompted, it connected the forecast heat wave from 14.7 to INV-07's cooling and recommended cleaning its filters before then.
- **Backups:** `demo_backup/{scenario_1,scenario_3,weekly}/` hold one validated live run each (result + event stream). They're committed and **sanitized** for the public repo: account rate-limit events removed, `init` trimmed to the isolation fields, home paths replaced with `~`. Replay rebuilds the Hebrew steps from the saved events.
- `docs/sample_reports.md`: the three backup reports rendered as a project manager would read them.

**Consistency check (task 2): 3 live runs × 2 scenarios**

| Scenario | Run | fault_type | urgency | confidence | Validator | Attempts | Time |
|---|---|---|---|---|---|---|---|
| 1 | 1 | insulation | now | high | ✓ | 1 | 25 s |
| 1 | 2 | insulation | now | high | ✓ | 1 | 23 s |
| 1 | 3 | insulation | now | high | ✓ | 1 | 24 s |
| 3 | 1 | cooling | next_business_day | high | ✓ | 2 | 43 s |
| 3 | 2 | cooling | next_business_day | high | ✓ | 1 | 30 s |
| 3 | 3 | cooling | next_business_day | high | ✓ | 1 | 30 s |

The conclusions were identical in all 6 runs, so the prompt didn't need strengthening. Scenario 3 always raised urgency above the floor and always used L-01. The one retry (scenario 3, run 1) was a weather piece of evidence that cited 14.7 and also mentioned the 18.7 forecast. Small decision: weather evidence may mention any date the weather service has a record for, since weather is one continuous source.

**Backup mode (task 3)**, `tests/test_backup.py` (11 tests): claude not installed, wrong path, a binary that exits with an error, **a real claude killed by a 1 s timeout**, an exception in the live path, and the weekly agent all fall back to the saved run without crashing. Each fallback is logged as `fallback_to_backup`. "Unverified" is not a fallback, and the forced backup mode never starts the live agent. To make this possible, `AgentRunner` now returns an error run instead of raising when claude can't start, and reads the timeout at call time.

**Other small decisions**
- **Repeated units:** the agent sometimes writes the unit after a key ("{days} ימים"), and the formatted value already carries it, which gave "10 ימים ימים". `substitute()` now drops the repeated unit (and a repeated "פי" before ×). Tested.
- Count units display as integers ("4 תקלות", not "4.00").
- README draft (English + Hebrew opening): problem, principles, architecture (mermaid), scenarios, how to run, simulation notice. Screenshots tomorrow.

**Known limitation (honest, for the interview):** the "no free numbers" rule checks digits. A number written as a word ("אפס", "פעמיים") isn't caught. In practice the agent uses words only for small counts and qualitative claims. Closing that gap fully would need a Hebrew number-word list, which is out of scope.

**Tests: 56, all passing.**

## Where we stopped (איפה עצרנו) — 2026-12-01, end of day

**Done:** stages 0–4, plus everything in stage 6 that has no UI: weekly metrics, weekly agent, validator checks, a live run, backups. Also the consistency check (6/6 identical), backup mode with automatic fallback, and the README draft.

**Left:**
- **Stage 5:** UI. The developer wants to be present. Building blocks ready: `core.pipeline.step()`, `agents.backup.run_with_fallback()` + `investigate()` / `generate()` with `on_step` for the live `st.status`.
- **Stage 6, UI part:** the 5 Plotly charts (SPEC §9.2; data in `weekly_metrics` tables + `site_daily`), the weekly tab, "approve lesson", HTML download.
- **Stage 7:** polish, screenshots in the README, full rehearsal ×2.

**Decisions waiting for the developer**
1. **`--json-schema` / `StructuredOutput`:** allow the one extra output-only tool in the isolation check, or keep it strict? Recommendation: keep strict (works today; the validator catches malformed JSON anyway).
2. **Numbers written as words** (known limitation above): accept and mention it in the interview (recommended), or add a basic Hebrew number-word check?
3. **The degradation estimate** says model B is "×5 the datasheet" (2.5%/yr). The synthetic truth is 2.0%/yr (×4); 3 months of data is a short window. Keep it as an estimate with the caveat the agent already writes, or fit on a longer window / show a range?
4. FYI: the claude sign-in expires 4–7.12. The interview is 3.12, so don't log out before then.

**First step tomorrow:** show the developer the three reports (`docs/sample_reports.md`, in readable Hebrew), settle decisions 1–3, then build stage 5 together: the demo tab (3 scenarios, tiles, day chart with INV-07 vs. model median shaded, alerts, live agent panel, report card, approve/feedback, audit panel, backup toggle) + the architecture tab.

## Decisions (developer, 2026-12-02 morning)
1. `--json-schema` / `StructuredOutput`: **not used**. Isolation stays strict (only `mcp__solar__*`).
2. Numbers written as words: **accepted as a known limitation**, documented in SPEC §10.
3. Model-B degradation: **kept as an estimate** with the agent's caveat (SPEC §9.2).

## Stage 5 — UI, part 1: demo tab with scenario 1 (2026-12-02)

**Done**
- `app/main.py` (`st.navigation`, top position), `app/app_pages/demo.py`, `app/demo_state.py` (scenario → checkpoints → `pipeline.step()` / agent run / human approval, all in `st.session_state`), components: `tiles` (22-tile grid, HTML because Streamlit has no native status grid; each tile carries a text label, not just colour), `charts` (Plotly; dataviz palette: focus inverter blue, same-model median dashed grey, other inverters light grey, optional shaded loss area + curtailment cap line for scenarios 2–3), `agent_panel` (live `st.status` filled from `on_step`), `report_card` ("פרשנות AI" badge, verified/unverified/saved-run badges, urgency with "raised from the code's floor"), `audit_panel` (this scenario's rows; select a row → full JSON). `core/incidents.py`: approve → incident with the briefing attached (`human` audit row); feedback → `feedback` table.
- Checked through Streamlit's agent API, in the real running app:
  - 10:00 all green.
  - 12:00: red INV-14 tile, red alert, R1 floor "now" with the code's three reasons.
  - "Run agent": a **live** run inside the app (~30 s), with the steps streaming into the status box, then "validator ✓", then the card.
  - Approve → INC-0042.
  - Backup-mode toggle → the saved run replays, labelled as such.
  - No exceptions.
- Only scenario 1 is enabled (`ENABLED_SCENARIOS`). Scenarios 2–3 come after the developer approves the general look.

**Caught:** Streamlit didn't reload an edited helper module (`app/demo_state.py`) on a running server, which caused an `AttributeError` on new session state. Restarting fixed it. Remember this during the live demo rehearsal: restart after code changes.

### Stage 5 — developer review of scenario 1 (2026-12-02)

**Part A: three audiences after the agent (developer's call)**
- Schema: `field_checklist` → `technician_brief: list[{kind: bring|check, text}]` + `alert_headline`. The manager part and the technician part are now separate.
- Prompt: the brief's goal is a **first-time fix** (arrive with the right equipment and parts). 3–5 items, specific to this fault, no generic safety boilerplate. **Validator check 7:** a brief with fewer than 3 or more than 5 items is rejected. The numbers rule covers the brief too.
- UI:
  1. A simulated phone/email notification card ("simulated — real sending is the next step").
  2. A collapsed "report for the project manager" with a **code-computed** chart of the inverter vs. its model median over the relevant period.
  3. A collapsed "technician brief".
- Live re-runs: scenario 1 → insulation / now / 5 items, and scenario 3 → cooling / next_business_day / 5 items. **Both validated on the 1st attempt.** The briefs were specific: megger per B-E031, "don't reconnect", INC-0027 not related; the INC-0024 fan, the INC-0033 filters, a spare fan for SunVert A-2500. Backups were regenerated in the new format.

**Part B: dark design sets** (time-boxed at 20 min)
- `.streamlit/config.toml` gives the shared dark base. `app/theme.py` has 3 sets (graphite·violet, midnight·cyan, charcoal·pink) as a CSS layer, because Streamlit can't switch config themes at runtime and the developer asked to compare them live. There's a temporary switch in the sidebar.
- Tiles use full bright status fills (green / yellow / red / grey, same in every set) with dark or white text and a text label. No accent colour is a status colour.
- KPI cards on top: healthy, faults, watching, site output now.
- Charts on the dark surface: transparent background, the set's gridlines, dark-step palette; multi-day charts skip the nights.

### Stage 5 — round 2 of the developer's review (2026-12-02)
- Design: the developer chose **midnight · cyan**. Applied in `config.toml` + `app/theme.py`, and the switch was removed. Streamlit's Deploy button and main menu are hidden (`toolbarMode = "minimal"` + CSS) so the screen looks like a product.
- Scenario 1 fixes:
  - The alert card says "התראה לפרויקטור" with a small grey "בהדגמה ההודעה לא נשלחת בפועל". The same card is reused for the weekly escalations.
  - Backup mode is invisible on screen (only the sidebar toggle). `run_with_fallback(announce=False)` replays without announcing, and the fallback is still written to the audit log.
  - The rule card is titled "מה הקוד החליט (לפני הסוכן)", with the rule shown small.
  - The focus inverter is no longer in the chart legend (it's named on hover).
- Sidebar:
  - Scenario 4 (weekly report) is in the scenario list, so the whole presentation runs from the sidebar and no separate weekly tab is needed.
  - "הצעד הקודם" restores the snapshot taken before the last step. The agent result is cached per scenario, so stepping back and forward shows the saved result and never runs the agent twice.
  - Bullet descriptions per scenario.
  - **RTL bug** (text spilling onto the main area when the sidebar is collapsed): RTL is now scoped to the sidebar *content*, and the content is hidden when the sidebar is `aria-expanded="false"`.
- Event board:
  - The current event is one thread with a status timeline (detected → code decided → agent investigated → awaiting approval → technician sent → feedback), a status dot (red open / yellow in progress / green done), the code's decision, the agent's live steps, the alert, the collapsed manager report, the collapsed technician brief, approval and feedback. Approval only records an incident + audit row.
  - A curtailment is a neutral info event: "נרשם, לא תקלה".
  - Below the thread, a static history of past incidents.
- Checked via the agent API on all 4 scenarios (backup mode): no exceptions, and back → forward doesn't rerun the agent.

### Stage 5 — round 3 fixes + part D (2026-12-02)
- **First real look at the UI:** headless Chrome via Playwright (a scratch venv; `?s=<n>&steps=<k>` URL hook opens a scenario after k steps in backup mode with instant replay — also for README screenshots). Before that every check was structural (agent API), and these screenshots caught things the structural checks could not:
  1. A component file with a broken string (a literal newline inserted by a scripted edit) — the whole page showed a SyntaxError while all 57 tests passed. Fix + new `tests/test_app.py` that compiles/imports every UI module.
  2. "MW 53.3": RTL reorders number + unit → the unit moved to the card label.
  3. The watch tile label was cut off → shorter label ("539/500 ₪") that may wrap.
  4. Scenario 3's 7.5% dip was hidden by the grey context lines → for scenario 3 the chart shows only INV-07 vs. the model-A median, daytime 9–17, y axis not from 0, loss area shaded.
  5. The loss fill smeared triangles across the night gaps → drawn as one closed shape per day.
- Developer's round-3 notes: RTL everywhere (`app/rtl.css`: headings, markdown, captions, widget labels, selects, toggles, feedback, tables); the audit log is now an HTML table (`st.table`, RTL) + a selectbox for a row's full JSON (the canvas `st.dataframe` can't be RTL); one uniform card surface; sidebar scenario bullets in a box; history = last 5 rows in a box; compact "what the code decided"; smaller text in the report's metric cards so nothing truncates; no vertical line when the sidebar is collapsed.
- Urgency codes in displayed text are always Hebrew: `validator.render()` → `hebrew_urgency()` (display-only, so no prompt change, no re-run, backups unchanged). Pitfall: a scripted edit turned `\b` into a backspace character in the regex; the new test caught it.
- Documented in SPEC + README: sidebar / next-previous / scenario picker stand in for the clock; "run agent" is only for the demo (real system: automatic); backup toggle is a presentation aid; the real human actions are approval and feedback.
- **Part D:** scenarios 2 and 3 verified against SPEC §13 on screenshots: scenario 2 — all tiles grey, cap line, blue alert, grey info event "נרשם, לא תקלה", 14:30 summary 27.9 MWh ≈ 5,014 ₪; healthy-inverters KPI counts curtailed inverters as healthy. Scenario 3 — yellow tile 233 → 391 → 539/500 ₪, zoomed shaded dip, agent only on 17.7, manager report "floor: planned visit → agent raised to next business day".
- Tests: 79 (+22 UI compile/import, Hebrew urgency).

### Stage 5 — round 4, part 1 (2026-12-02)
- Event board is **one list**: the current event (open, full detail) on top, then the last 5 past incidents as static one-line rows (date, inverter, description, status dot), all in one card. Alerts now use the same card surface as every other rectangle.
- Flow: after the agent, the sidebar button shows a **disabled "שליחת טכנאי"** (it only shows the stage). Approval happens only on the board. After approval the status is "טכנאי נשלח" and the button becomes **"הטכנאי סיים"**, which opens an `st.dialog` ("the technician is back — was the agent right?", right/wrong + actual cause). Feedback goes to the DB and the audit log, and the status becomes "טופל".
- **Duplicate audit rows fixed:** each checkpoint's pipeline result is cached per scenario (`step_cache`), so back → forward never re-runs a step. Verified: one scanner row for 14.7 12:00 after back + forward.
- Audit log: collapsed `st.expander`, Hebrew component/action names, checkbox on the right (one row at a time) to show the full JSON, and backup-mode rows hidden (they stay in the DB).
- Sidebar scenario bullets in small text. Scenario 3 chart: the other inverters are back as faint thin lines behind INV-07, the median and a more opaque loss area. The disabled primary button now looks disabled.

### Stage 5 — round 4, part 2: "Data sources" tab (2026-12-02)
- New page `app/app_pages/data_sources.py` (`/data`) with one sub-tab per store and a plain RTL table in each: production readings (a sample around the INV-14 trip; the count of all readings is shown), incidents + technician notes, assets & warranty, manufacturer manual, weather, grid curtailment orders, cleanings, feedback & lessons. Each tab has a one-line caption naming the real system it stands for (monitoring platform, CMMS, asset registry, manufacturer documents, weather API, grid operator, maintenance log, the system's organizational memory) and the agent tool that reads it.

### Round 4, part 3 = part E: scenario 4, escalation, compact weekly report (2026-12-02)
- **Data:** INC-0037 is a blown string fuse on INV-16 (model B, the same pattern as INV-21 the week before), opened Sun 5.7 at "next business day" and never dispatched. The ~12% drop lasts until 13.7 06:00, so it never enters scenarios 1–3. A new test locks this in (watchlist on 12.7, clean on 14.7). The "normal days" test moved to 15–16.7.
- **`core/escalation.py`** (code, not the agent): business days are Sun–Thu; "now" escalates if not handled by the end of the day; "next business day" escalates after > 3 business days; "planned visit" never escalates. The threshold is in `config` + `params`. Result on 12.7: INC-0037, 7 days open, 5 business days, 2,868 ₪ lost (peer loss since opening). INC-0040 ("planned visit") is not escalated. Tests cover business days, every threshold, and the scenario.
- **Compact weekly report:** new schema (3-point bottom line; per section a summary line + 2–3 points), and the validator now checks length. **On the live run the length check fired:** a 21-word point was rejected and fixed on the `--resume` retry. The prompt was rewritten for brevity and for naming the escalation; the agent put INC-0037 first in the bottom line.
- **Caught on screenshots:** the cumulative-vs-plan chart hid the story (1% of 14,600 MWh) → it's now drawn as the cumulative difference from plan, where the paths visibly fan out.
- **Caught in the numbers:** the new INV-16 fault inflated model B's degradation to 4.3%/yr. The estimate used the model's summed production, so one faulty inverter looked like the whole model wearing out. Switching to the median, then to the mean of healthy inverters, showed the daily-slope estimator itself was too noisy (0.5–1.2%/yr). Fix: healthy inverters only + first-two-weeks vs last-two-weeks → B ≈ 1.5%/yr (×3 spec). The earlier "×5" was inflated by INV-21's drop at the end of the window. The synthetic truth is ×4, so the estimate is now conservative instead of inflated.
- Display: fault/symptom codes the agent wrote (cooling, sensor_mismatch…) are shown in Hebrew; a multi-word unit the agent repeats ("{x} ימי עבודה") is de-duplicated.
- Weekly backup regenerated from a validated live run. Screenshots of all scenarios and the data tab are in `docs/screenshots/`.
- Tests: 86.

### Round 5 (browser review) + stage 7: final polish (2026-12-02)
- **Event board:** the current event collapses to its title line (inverter, what happened, status, date) with a chevron button. It opens again on every step, and it is forced open while the agent runs inside it.
- **Lesson approval:** "אשר לקח" / "דחה" on the proposed lesson. Approve → `lessons` row `L-02`, status `active` (shows in the data-sources tab; `get_lessons` and the L-02 sensor filter read it). Reject → `rejected`. Both go to the audit log. The card's state is derived from the DB (not session state), so reset and back/forward stay consistent.
- **Notes field (`incidents.manager_notes`, new column):** a text field on the current event. A note written before approval is logged at once and attached to the incident when the dispatch is approved. INC-0037 is seeded with "אין טכנאי פנוי עד 14.7, הקבלן בעומס." The note travels in `escalation.find()`, `week_incidents`, `get_incident_history`, and the weekly prompt. It is shown on the department-head alert and in the faults section.
- **Escalation is an alert, not a status:** INC-0037 stays "open". The UI tag is now factual ("פתוחה 7 ימים · חורגת מזמן הטיפול"), and "· הסלמה אחת" was removed from the report notice. The weekly prompt no longer says "escalated to the department head" (the report already goes there) and no longer recommends "send a technician now" by default. Instead it reads the note and addresses the reason. A new metric, `escalated_incident_loss_per_day_ils`, gives "every day costs X".
- **Live weekly run (1 retry for line length):** "INV-16 (INC-0037) חורגת מזמן הטיפול: 7 ימים בלי טכנאי, עוד 410 ₪ ליום; לשקול קבלן חלופי" and "העיכוב: אין טכנאי פנוי והקבלן בעומס; לשקול קבלן חלופי או טכנאי יצרן". So the note changed the recommendation.
- **Display:** sent cards look like real notifications (site name first and bold, inverter/incident small, small grey line with the delivery channel instead of "not really sent in the demo"); compact page head (site + clock in one line); weekly title "דוח שבועי · אתר הדגמה — נגב · שבוע 5–11.7"; scenario 3 chart without the other inverters; weekly cards labelled "of what" (e.g. "מתוך הפער: לא בשליטתנו (מזג אוויר והגבלות)"). The metric cards were tall because of Streamlit's 15px inner padding, found by measuring the DOM with Playwright: 93 → 67 px.
- **Stage 7:** "ארכיטקטורה" tab is first (default page; the demo moved to `/demo`, so the screenshot hook is now `/demo?s=3&steps=3`). It holds an HTML flow coloured by who acts (data / code / AI / human) with the lessons loop back to the investigation agent, plus the 4 principles and the simulation line. README: screenshots table, scenario 4 text, counts.
- **Fresh backups:** live runs of scenario 1 (insulation, now), scenario 3 (cooling, raised to next business day, L-01) and the weekly report, all validated and saved (3 runs; scenario 2 has no agent).
- **Two full rehearsals** through the Streamlit agent API (backup mode, one session, scenarios 1→4: steps, approve, note, collapse/expand, technician done + feedback, report, approve lesson): no exceptions. Note: the agent API needs `page` on the creating call only; it cannot be combined with widget writes.
- Known: in backup mode scenario 4's audit log is empty (only the replayed result; `metrics_computed` is logged by a live run). This was already true before.
- Tests: 91 (+ note before/after dispatch, lesson approve/reject, escalation carries the note and stays open).

### Final round before the interview (2026-12-02, evening)
- **Demo head:** one thin strip (healthy · faults · watch · site MW + the code's alerts inline) replaces the 4 KPI cards and the alert boxes; less space under the top tabs (padding 3.6 → 2.6 rem). Caught on a screenshot: `p { margin: 0 }` inside the strip collapsed Streamlit's markdown (it relies on a −1rem container margin) to 5 px — removed.
- **Event board:** one continuous list; every row = status square on the right (red/yellow/green), date, inverter, description; one legend at the top. The current event uses the same row, opens on arrival, collapses with the chevron. No "previous events" caption.
- **Urgency tag:** shown only when the agent raised the level, built by code in plain words ("הועלה מ'ביקור מתוכנן': בעיה חוזרת וגל חום": past incident in the evidence → recurring; a ≥40°C day in the period → heat wave). "רצפה" is gone from the UI, including in agent text shown on screen.
- **Scenario 3 chart:** all inverters faint, model median dashed, INV-07 strong (3.5 px, in the legend), no shaded area; the 7.5% dip is clearly visible on the screenshot (≈2,300 vs ≈2,480 kW at noon).
- **Weekly report collapsed:** after generation only the sent cards, then one collapsed row "הדוח השבועי · … · שבוע 5–11.7" (a toggle button, since the sections are expanders and Streamlit does not nest them).
- **Cleaning card:** "הניקוי מחזיר את עצמו תוך כ-22 ימים (בהנחה שאין גשם)", new metric `cleaning_payback_days` (cost ÷ constant daily gain between the with/without-cleaning paths). Checked: in the with-cleaning forecast the dust builds up again from zero at the same rate — no fix needed. The metric was added to the saved weekly run's metrics (code-computed; all other saved metrics are identical to a fresh computation; agent text unchanged).
- **Tabs:** הדגמה חיה (default) · מקורות נתונים · ארכיטקטורה וסדר עבודה · איך עבדתי — both new pages fit 1500×860 without scrolling (measured).
- **Deadline for a live run:** logged runs — investigator up to 31.1 s per attempt, 43.7 s with retry; weekly up to 47.5 s per attempt, 68.8 s with retry. Not all under 30 s → ~30% above the longest complete run: investigator 60 s, weekly 90 s (`config.AGENT_DEADLINE_S`), for the whole run incl. the retry (`AgentRunner(deadline=…)`). A run error on the retry now makes the run "failed" → saved run, with a small "עובר להרצה שמורה" in the status box. The spinner status box is the waiting indicator.
- **Audit log in backup mode:** fixed (simple, no logic change): the replay writes agent start, every tool call, the validator verdict and the result to the audit log, each marked `source=backup`. Scenario 4 in backup mode now shows 10 rows.
- No live agent runs in this round. Screenshots of every step + the three tabs in `docs/screenshots/` (old ones replaced). Full click-through rehearsal (scenarios 1→4, backup mode): no problems.
- Tests: 103 (+ payback formula, same soiling rate after cleaning, deadline rule, deadline across attempts, retry timeout → fallback, live 1 s deadline, backup audit rows, plain urgency tag).

### Event-board round (2026-12-02, late)
- **Head:** the tabs bar is opaque (app background, hairline + soft shadow) — content no longer shows through when scrolling (checked on a scrolled scenario-4 screenshot). Top padding 2.6 → 4 rem: with the opaque bar 3.1 rem hid half of the site line (caught on a screenshot), 4 rem leaves a small gap under the bar. All four tabs open with the same head line (`st.markdown` icon + bold title, same size/weight/position as the demo's site line; the data tab dropped `st.title`, the two HTML pages dropped their own title).
- **Event list:** the current event starts closed and opens on click (it still opens when the agent runs inside it, so the live steps are visible); it sits tight against the history rows (one container, small gap). Status squares are 14 px HTML squares in the status colours (≈2× the old glyph), legend too. Every row: square · urgency as text (outlined, not coloured) · date · inverter · description; the current event shows the final urgency (the agent's once it has run, before that the code's).
- **Open event = two boxes:** grey "ניתוח ראשוני (קוד)" (detected, rule, loss, the code's urgency and what the code did next) and turquoise "לאחר חקירה (סוכן)" (status of the run, diagnosis · confidence · urgency with the raise tag next to it, probable cause, report + brief collapsed). Scenario 2: the code box only, ending "הסוכן לא הופעל: הקוד סגר את המקרה". Before the agent: no agent box (the code box says the code asked the agent); while it runs the box shows "הסוכן חוקר…". Grey = code, turquoise = AI everywhere: the "פרשנות AI" badges are now turquoise (were violet), and the architecture page colours code grey, AI turquoise, human violet.
- **Stage bar:** "ממתין לאישור" → "אדם אישר": highlighted while waiting, ✓ after approval.
- **INV-12 (INC-0040):** now in progress — technician came 10.7 14:00, comms modem on order. It is "planned visit" and dispatched, so the escalation rule never flags it (test); weekly metrics unchanged (all values identical to the saved run).
- Checked: full click-through rehearsal 1→4 in backup mode (incl. approving the lesson from the collapsed report), timeout/fallback and backup-audit tests, cleaning card on screenshot. Screenshots of every step replaced. Caught: rapid screenshots share one working.db and can collide ("malformed") — retaken singly; noted in the handoff.
- Tests: 107.

### Tabs round (2026-12-02, night)
- **Demo:** a handled row (green) shows a dim grey "טופל" tag instead of its urgency; open / in-progress rows keep the urgency. The original urgency stays inside the event (code and agent boxes).
- **Architecture and order of work:** the two bottom boxes (flow, the app's agents) are gone; the four cards use the freed height with larger type (titles 1.55 rem, tags/lines ≈1.1–1.15 rem). "הבנת צרכים": lead line + three people, each with their question; no tags, no "in this project" line. "בניית האפליקציה": three bold-titled lines + the highlighted "המערכת מכינה את ההחלטה, והאדם מקבל אותה."; no "in this project" line. Terms: "מערכת תחזוקה (CMMS)", "ציוד ואחריות" (also in the data-sources tab).
- **How I worked:** three steps (… ← בדיקה ושיפור בסבבים), "כיומיים בסך הכול:" with three equal ⅓ tags, new arrow line for the job-search agent, "שאלות ששינו את הכיוון" with the new middle answer; type ≈1.2–1.3 rem.
- **No scrolling:** the architecture page measured 906 px at 1500×860 — Streamlit's 10 rem bottom padding, not the content. Bottom padding is now 2 rem on every page; both tabs measure 860/860.
- Screenshot script: tab pages now wait for their content (the data tab's first table renders late on a cold session; a 4 s wait caught an empty skeleton).
- Checked: two full rehearsals 1→4 in backup mode (34 steps each, no problems); all screenshots retaken. Tests: 108 (+ handled row shows "טופל").

### Last tabs round (2026-12-02, night)
- Target: both tabs fit an 800 px high window. Removed the cards' fixed 600 px minimum height and tightened type and spacing (card titles 1.3 rem, body ≈1 rem). Measured with Playwright: architecture ends at y≈460, how-I-worked at y≈593, no scrolling at 1500×800 and 1880×800. Screenshots at both sizes in `docs/screenshots/tab_3_architecture_*`, `tab_4_how_i_worked_*`.
- Architecture: "הנחה:" (bold) lead + small heading "מה כואב?" over the three people; infrastructure tags merged into "מחבר קיים / לבנות חדש" + a line "אבטחת מידע: גישה מינימלית · קריאה בלבד · בידוד · כל קריאה נרשמת"; building the app: audit log moved into "שמירה על הסוכן", third line "מערכת לומדת: משוב מהשטח · לקחים באישור אדם".
- How I worked: "שליש אפיון · שליש מימוש · שליש בדיקות"; job-search card and the middle question card reworded.
- Checked: rehearsal 1→4 in backup mode (no problems), 108 tests.

### Last round before the interview (2026-12-03)
- Open event: a thin grey strip (a code action) between the code box and the agent box, by the urgency the code set: now → "🔔 נשלחה התראה מיידית למנהל הפרויקט", next business day → "🔔 נכנס לסיכום הבוקר של מנהל הפרויקט", planned visit → "🔔 נכנס לדוח השבועי"; closed by code (scenario 2) → "לא נשלחה התראה: הקוד זיהה הגבלת רשת". Shown with the code box, before the agent. A watch without an urgency yet (scenario 3, days 1–2) has no strip.
- Tabs renamed: "התהליך: מהצורך לפתרון", "עבודה עם AI" (titles and page heads; URLs unchanged). "עבודה עם AI": the Claude Code line replaced by two bold-titled lines; still fits 1500×800 (ends y≈629).
- Checked on a separate server (8503 — the user runs 8501): rehearsal 1→4 in backup mode, screenshots of the open event in scenarios 1–3 and both tabs at 1500×800 / 1880×800. Tests: 109.
- Follow-up (3.12): when the agent raises the urgency, the agent box shows under the urgency "🔔 עודכן: נכנס לסיכום הבוקר של מנהל הפרויקט" (next business day) or "🔔 עודכן: נשלחה התראה מיידית למנהל הפרויקט" (now); nothing when unchanged (scenario 1). The code's grey strip is unchanged. Checked on port 8503 in backup mode; tests: 110.
