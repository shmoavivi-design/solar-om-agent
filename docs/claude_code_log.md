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
