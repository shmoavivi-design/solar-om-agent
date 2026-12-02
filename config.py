"""Central configuration: paths, agent settings, and demo-site parameters.

All site/economic parameters are ASSUMPTIONS for a fictional demo site.
They are also written to the `params` table (with is_assumption=1) by the generator.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

# --- Paths -------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
BASELINE_DB = DATA_DIR / "baseline.db"
WORKING_DB = DATA_DIR / "working.db"
RUNS_DIR = ROOT / "runs"
PROMPTS_DIR = ROOT / "agents" / "prompts"
MCP_CONFIG = ROOT / "mcp_server" / "mcp_config.json"

# The agent's working directory must live OUTSIDE the repo: Claude Code loads
# CLAUDE.md from the cwd *and its parent folders*, so a folder inside the repo
# would still pick up the builder's CLAUDE.md.
AGENT_RUNTIME_DIR = Path(
    os.environ.get(
        "SOLAR_AGENT_RUNTIME",
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "solar-om-agent" / "agent_runtime",
    )
)


# --- Agent engine (Claude Code headless, on the developer's subscription) ----
def _find_claude_bin() -> str | None:
    """Locate the `claude` CLI: env var, PATH, then the VS Code extension bundle."""
    if os.environ.get("CLAUDE_BIN"):
        return os.environ["CLAUDE_BIN"]
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    ext_root = Path.home() / ".vscode" / "extensions"
    candidates = sorted(ext_root.glob("anthropic.claude-code-*/resources/native-binary/claude*.exe"))
    return str(candidates[-1]) if candidates else None


CLAUDE_BIN = _find_claude_bin()
AGENT_MODEL = "sonnet"
AGENT_TIMEOUT_S = 180           # hard cap per single `claude -p` process
# Demo deadline for a whole live run (first attempt + the one --resume retry). Past it, the demo switches to the
# saved run of the same scenario. Set 2.12 from the logged runs (runs/*.result.json): the longest complete run was
# 43.7 s for the investigator (28.4 + 15.3 retry) and 68.8 s for the weekly agent (47.5 + 21.3 retry) — not all
# under 30 s, so ~30% above the longest: 43.7×1.3 ≈ 57 → 60 s, 68.8×1.3 ≈ 89 → 90 s.
AGENT_DEADLINE_S = {"investigator": 60, "weekly": 90}
AGENT_MAX_RETRIES = 1

# --- Demo site (fictional) ----------------------------------------------------
SITE_ID = "DEMO-NEGEV"
SITE_NAME = "אתר הדגמה — נגב"
SITE_LAT = 30.6
SITE_LON = 34.8
TIMEZONE = "Asia/Jerusalem"

N_INVERTERS = 22
INVERTER_AC_KW = 2500.0
INVERTER_DC_KWP = 3000.0
MODEL_A_IDS = [f"INV-{i:02d}" for i in range(1, 13)]   # SunVert A-2500
MODEL_B_IDS = [f"INV-{i:02d}" for i in range(13, 23)]  # PowerGrid B-2500

# --- Economics (assumptions) --------------------------------------------------
PRICE_ILS_PER_KWH = 0.18
CLEANING_COST_ILS = 35_000
TECH_VISIT_COST_ILS = 1_500

# --- Detection thresholds (assumptions) ---------------------------------------
DEVIATION_THRESHOLD = 0.05        # 5% below peer median
MIN_DEVIATION_MINUTES = 60        # one continuous hour
MIN_IRRADIANCE_WM2 = 300          # ignore dawn/dusk
ZERO_OUTPUT_MIN_IRRADIANCE = 200  # "zero output" check
SITE_WIDE_FRACTION = 0.80         # >=80% of inverters deviating = site-level
WATCHLIST_AGENT_TRIGGER_ILS = 500 # cumulative loss that triggers an investigation

# --- Demo timeline --------------------------------------------------------------
DATA_START = "2026-04-12"
DATA_END = "2026-07-20"
WEEKLY_REPORT_DATE = "2026-07-12"   # Sunday
WEEKLY_WEEK_START = "2026-07-05"
RANDOM_SEED = 42

# --- Stage 2: detection pipeline (assumptions) --------------------------------
SCAN_LOOKBACK_DAYS = 7            # how far back each step re-scans (watchlist episodes, calibration)
CALIBRATION_DAYS = 7              # per-inverter performance factor for the site-level model
SENSOR_CLUSTER_SIZE = (3, 6)      # adjacent inverters deviating together → suspect the sensor (lesson L-02)
URGENCY_LOSS_ILS_PER_HOUR = 300   # loss rate that raises the urgency floor
URGENCY_SUN_HOURS_NBD = 2         # ...with at least this many sun hours left → next_business_day
URGENCY_SUN_HOURS_NOW = 3         # ...with at least this many → now
HOT_MODULE_TEMP_C = 55            # watchlist symptom tag 'hot_hours_drop' when the drop only shows above this

# --- Escalation of slow handling (SPEC §7.5א, assumptions) --------------------------------------------------
ESCALATION_NBD_BUSINESS_DAYS = 3  # "next business day" incident still open after this many business days → escalate
