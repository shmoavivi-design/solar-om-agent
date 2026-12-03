# Solar O&M Agent Demo

> **בעברית:** אתרים סולאריים כבר מנוטרים. הבעיה מתחילה **אחרי** שמתגלה חריגה: האם זו תקלה אמיתית או הגבלת רשת? מה הסיבה? מה הטכנאי צריך להביא? כדאי לנקות עכשיו? הפרויקט הזה הוא שכבת סוכני AI שעובדת **מעל** מערכת הניטור הקיימת ועונה על השאלות האלה. קוד מטפל במה שאפשר להגדיר מראש; סוכן מטפל במה שכתוב בשפה אנושית ובמה שאף כלל לא צפה. לסוכנים יש רק כלים שקוראים מידע, הם לא כותבים מספרים בעצמם, קוד בודק כל תשובה לפני שהיא מוצגת, ואדם מאשר כל פעולה. **סימולציה:** האתר בדיוני, הנתונים והמחברים מדומים — הסוכנים רצים חי על Claude.

An AI-agent layer that sits **on top of** an existing solar monitoring platform and handles what happens *after* an anomaly is detected: filtering false alarms, applying known rules, investigating the cases no rule explains, briefing the technician, and writing the weekly O&M report.

> **Status:** complete demo: four scenarios end to end, four tabs (live demo, data sources, the process: from need to solution, working with AI), backup mode with a deadline for live runs, 109 tests.

## Screenshots

Every step of every scenario (backup mode) and every tab is in [`docs/screenshots/`](docs/screenshots/). A selection:

| | |
|---|---|
| **Scenario 1, inverter trip:** a thin status strip, rule R1, the agent's technician briefing, the project manager's alert and the dispatch approval; the event board is one list with status squares | ![Scenario 1](docs/screenshots/s1_4_agent_briefing.png) |
| **Scenario 2, grid curtailment:** all 22 inverters capped, the grid order matched by code, no agent | ![Scenario 2](docs/screenshots/s2_3_curtailment_ended.png) |
| **Scenario 3, hot-hours drop:** INV-07 (strong line) vs. its model median (dashed) and every other inverter (faint); the watchlist ₪ counter crosses 500 ₪ and the agent investigates | ![Scenario 3](docs/screenshots/s3_4_agent_investigation.png) |
| **Scenario 4, weekly report:** the sent alert to the department head (with the project manager's note) and the report notice; the report itself opens from one collapsed row | ![Weekly report](docs/screenshots/s4_3_report_open.png) |
| **Data sources:** every store the agents read, the real system it stands for, and the tool that reads it | ![Data sources](docs/screenshots/tab_2_data_sources.png) |
| **The process: from need to solution:** understanding needs (three people and their questions) → mapping → infrastructure → building the app | ![Architecture](docs/screenshots/tab_3_architecture_1500x800.png) |
| **Working with AI:** the process, the time split, lessons from earlier projects, and the questions that changed the direction | ![How I worked](docs/screenshots/tab_4_how_i_worked_1500x800.png) |

---

## The problem

A utility-scale PV site already has monitoring that raises alarms. What it doesn't do is the work that follows. An O&M project manager spends that time on questions like these:

- **Is it real?** A whole-site drop at noon is often a grid-operator curtailment order, not a fault. Several neighbouring inverters "failing" together is often a dirty irradiance sensor.
- **What is it?** The answer is spread over free-text technician notes, the manufacturer's manual, past incidents, warranty terms and the weather.
- **How urgent?** An insulation fault is a safety issue: dispatch now. An inverter that dies at 17:00 loses almost nothing until morning.
- **What's the lever?** Most of a month's gap from plan may be weather. The part we control is mostly soiling, and the cleaning decision is a money calculation.

## Design principles

1. **Code where possible, AI only where needed.** Thresholds, peer comparison, curtailment matching, urgency floors and every metric are plain code. The agent reads free text (technician notes, manual), connects clues no rule anticipated, and writes the explanation for a human.
2. **The model decides, the code writes.** Agents return structured JSON. Code validates it *before* anything is shown or saved.
3. **Agents never write numbers.** Every number in agent text is a reference, `{metric_key}`, to a value the code computed. The code substitutes it after validation, so an invented number can't get through.
4. **Read-only tools, human in the loop.** Agents can only read. Every dispatch needs a human's approval.
5. **Audit everything.** Every step of every component is written to an append-only audit log, with what it was based on.
6. **The system learns, the model doesn't.** "Learning" = organizational memory: feedback on past diagnoses, plus lessons a human approves.

## Architecture

```mermaid
flowchart LR
    D[(Readings<br/>15-min, 22 inverters)] --> S[Scanner<br/>peer median + site model]
    S --> F{False-alarm filter}
    F -- "whole site + grid order" --> R2[R2 curtailment<br/>no agent]
    F -- "whole site, sun dropped" --> R3[R3 weather<br/>log only]
    F -- "one inverter" --> R[Rules]
    R -- "R1 dead inverter" --> U[Urgency floor]
    R -- "partial drop, no rule" --> W[Watchlist<br/>₪ loss counter]
    W -- "loss ≥ 500 ₪" --> U
    U --> A[Investigation agent<br/>read-only MCP tools]
    A --> V[Validator]
    V -- "rejected: errors → retry once" --> A
    V --> H[Project manager<br/>approves dispatch]
    H --> FB[(Feedback)]
    FB --> WK[Weekly agent]
    WK --> L[(Lessons<br/>human-approved)]
    L --> A
    S & F & R & U & W & A & V & H -.-> LOG[(Audit log)]
```

| Layer | What it does | Where |
|---|---|---|
| Synthetic site | 22 central inverters (2 models), 100 days of 15-min physics-based data, seeded history (incidents with Hebrew technician notes, feedback, lessons, manual, cleanings, curtailments) | `generator/` |
| Detection (code) | Scanner (same-model peer median + clear-sky site model), false-alarm filter, rules R1–R4, urgency floors, watchlist | `core/` |
| Tools | MCP server with 9 read-only tools: inverter info, readings vs. peers, incident history + notes + feedback, manual search, cleanings, weather, grid orders, lessons, weekly metrics. Tools never return data from after the demo clock | `mcp_server/server.py` |
| Agents | Investigation agent (two modes: *briefing* when a rule already knows the fault, *investigation* when none does) and the weekly report agent | `agents/` |
| Validator | Structure, entities exist, citation dates match, urgency ≥ floor, required tool used, **no free numbers** | `core/validator.py` |
| Backup mode | A saved, validated run per scenario replays automatically if the live agent can't run | `agents/backup.py`, `demo_backup/` |
| UI | Streamlit, Hebrew RTL, Plotly charts: architecture, live demo, data sources | `app/` |

### The agent engine

The agents run on **Claude Code in headless mode** (`claude -p --output-format stream-json`), using the developer's existing subscription. Everything goes through one `AgentRunner`, so moving to the Claude API / Agent SDK later is a single class swap.

**Isolation is verified, not assumed.** The first run's `init` event showed that a headless session by default loads the user's skills, built-in file tools, and account-level connectors (including a real mailbox). The runner now launches with `--tools ""` (no built-in tools), `--strict-mcp-config` (only our server), `--disable-slash-commands` (no skills) and a clean environment. It **checks the `init` event on every run** and kills the agent if anything beyond `mcp__solar__*` is loaded.

## Demo scenarios

| # | Scenario | What the system shows |
|---|---|---|
| 1 | **Inverter trip, insulation fault** (INV-14, E-031) | Rule R1. E-031 is tagged *safety* in the manual → urgency **now**. The agent prepares the technician briefing: don't reset or reconnect, megger string by string, open a warranty claim in parallel |
| 2 | **Grid curtailment, not a fault** | All 22 inverters capped at 60%. The filter finds the active grid order → rule R2, **no agent**. Energy not produced is logged for the weekly report |
| 3 | **Drop only in the hot hours, cooling** (INV-07) | No rule matches → watchlist: 233 → 391 → 539 ₪. At 500 ₪ the agent runs. It finds two earlier cooling repairs, lesson L-01 ("we thought soiling, it was cooling") and the manual's derating section, and **raises** urgency above the code's floor because the problem is recurring and there's a heat wave |
| 4 | **Weekly report** | Code computes every metric: gap from plan (2.7%, ~62% of it not ours), cleaning break-even in ~10 days, model B degrading ~3× its datasheet, INV-07 recurring. Code also flags INC-0037 (INV-16): open 7 days, past the handling time of its urgency level, an alert to the department head. The incident stays *open*. The agent reads the project manager's note (no technician available at the contractor) and recommends an alternative contractor instead of "send a technician now". It proposes lesson L-02 from two corrected diagnoses; a person approves or rejects it |

## Running it

Requires Python 3.11+ and, for live agents, the [Claude Code](https://claude.com/claude-code) CLI signed in. (Without it, the demo falls back to the saved runs.)

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # Windows (use .venv/bin/ on macOS/Linux)

.venv/Scripts/python -m generator.build                       # build data/baseline.db (~7 s, deterministic)
.venv/Scripts/python -m pytest                                # 109 tests

# live agent runs from the command line
.venv/Scripts/python -m agents.investigator scenario_3        # replays the scenario, then runs the agent
.venv/Scripts/python -m agents.investigator scenario_1
.venv/Scripts/python -m agents.weekly

.venv/Scripts/streamlit run app/main.py                       # UI
```

The `claude` binary is found automatically (env `CLAUDE_BIN` → `PATH` → VS Code extension bundle). Each run is saved to `runs/` (event stream + validated result).

## What is there only for the presentation

The sidebar, the scenario picker, and **"next / previous step"** stand in for the clock. A real deployment would have the scanner run continuously on live time.

The **"run the investigation agent"** button exists only to make the moment visible in a demo. In a real deployment the agent runs automatically as soon as the code decides an investigation or briefing is needed (`agent_requests` from `core/pipeline.py`). The backup-mode toggle is also a presentation aid.

The genuine human actions are **approving a technician dispatch**, **giving feedback**, **writing a note on an event** (e.g. why it is delayed; the weekly agent reads it) and **approving or rejecting a proposed lesson**.

## Simulation notice

This is a **simulation** built for a demo:

- The site ("Demo site, Negev") is **fictional**. All data is synthetic, from a simple physics model (sun position, clear-sky irradiance, temperature, soiling, degradation).
- The "connectors" (weather service, grid operator, maintenance system, manufacturer manual) are **simulated**: tables behind MCP tools. In a real deployment those tools would call the monitoring platform, the CMMS and the grid operator.
- All economic parameters and thresholds (electricity price, cleaning cost, 5% deviation, 500 ₪ trigger) are **assumptions**, listed in `config.py`.
- The **agents are real**: they run live on Claude and their answers are not scripted.

## Repository layout

```
config.py            parameters & assumptions
generator/           synthetic site, seeded history, manual, scenario injection
core/                scanner, filters, rules, urgency, watchlist, pipeline, metrics, weekly_metrics, validator, audit
mcp_server/          read-only MCP tools
agents/              runner (claude -p), investigator, weekly, backup, prompts/, schemas
demo_backup/         saved validated runs for backup mode
app/                 Streamlit UI
tests/               109 tests
docs/claude_code_log.md   how this was built with Claude Code: what went wrong and how it was caught
SPEC.md              full specification (Hebrew)
```
