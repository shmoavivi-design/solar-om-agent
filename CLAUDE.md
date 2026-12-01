# CLAUDE.md — instructions for the builder

- Full spec: `SPEC.md` (Hebrew). Read it before any work.
- Build stage by stage (SPEC §14). Stop at the end of each stage for review; update `docs/claude_code_log.md`; commit `stage N: ...` and push to GitHub (`origin`) right after the commit.
- Do not add features that are not in the SPEC without asking.
- Code, identifiers, comments: English. UI text and reports: Hebrew (RTL).
- Python venv: `.venv/Scripts/python.exe`. Run app: `.venv/Scripts/streamlit run app/main.py`. Tests: `.venv/Scripts/python -m pytest`.
- Principles that must never be broken: agents only have read-only tools; agents never write numbers (only `{metric_key}`); every step goes to `audit_log`; a human approves every dispatch.
- Charts use Plotly (SPEC decision), even though the Streamlit skill prefers Vega/ECharts.
- The agent runtime dir is outside the repo (`config.AGENT_RUNTIME_DIR`) so this file is never loaded into the investigation agent.
- Do not name the real company in code, UI, or repo.
