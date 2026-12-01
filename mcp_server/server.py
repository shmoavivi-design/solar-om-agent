"""Solar O&M MCP server (SPEC §8): read-only tools over the demo database, served over stdio.

Started by Claude Code via the generated MCP config. Environment:
  SOLAR_DB   path to the SQLite database (opened read-only)
  DEMO_NOW   simulated "now"; tools never return data from after it
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402  (mcp 2.x: FastMCP was renamed MCPServer)
from mcp.types import ToolAnnotations  # noqa: E402

import config  # noqa: E402
from core.db import connect  # noqa: E402

DB_PATH = os.environ.get("SOLAR_DB", str(config.WORKING_DB))
DEMO_NOW = os.environ.get("DEMO_NOW", "")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

server = MCPServer("solar", instructions="Read-only connectors to the demo solar site's systems.")


def _db():
    return connect(DB_PATH, read_only=True)


@server.tool(annotations=READ_ONLY)
def get_inverter_info(inverter_id: str) -> dict:
    """Inverter details: model, manufacturer, install date, warranty end, expected degradation.

    Args:
        inverter_id: e.g. 'INV-07'
    """
    with _db() as conn:
        row = conn.execute("SELECT * FROM inverters WHERE id = ?", (inverter_id,)).fetchone()
    if row is None:
        return {"error": f"Unknown inverter '{inverter_id}'. Valid ids: INV-01 … INV-22."}
    info = dict(row)
    if DEMO_NOW:
        info["in_warranty"] = DEMO_NOW[:10] <= info["warranty_end"]
    return info


if __name__ == "__main__":
    server.run("stdio")
