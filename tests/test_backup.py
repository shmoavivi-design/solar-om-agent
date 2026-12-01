"""Backup mode (SPEC §3, §12): when claude is unavailable, times out, or errors, the demo replays the
saved run instead of crashing. A validator rejection is NOT a fallback (it shows as 'unverified')."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from agents import backup  # noqa: E402
from core import validator  # noqa: E402
from agents.investigator import investigate  # noqa: E402
from agents.weekly import generate  # noqa: E402
from core.db import connect  # noqa: E402
from generator.build import build  # noqa: E402
from generator.scenarios import prepare_working_db  # noqa: E402

NOW = "2026-07-17 13:00"
REQUEST = dict(mode="investigation", inverter_id="INV-07", rule="WATCH", diagnosis="unknown", symptom="hot_hours_drop",
               urgency_floor="planned_visit", since_ts="2026-07-14 11:00")


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    if not config.BASELINE_DB.exists():
        build()
    return prepare_working_db("scenario_3", tmp_path_factory.mktemp("b") / "s3.db")


def live_investigation(db):
    return lambda: investigate(db, REQUEST, NOW, label="test_fallback")


def fallback_rows(db):
    with connect(db) as c:
        return c.execute("SELECT details_json FROM audit_log WHERE action = 'fallback_to_backup'").fetchall()


@pytest.mark.parametrize("kind", ["scenario_1", "scenario_3", "weekly"])
def test_backups_exist_and_replay(kind):
    steps = []
    v = backup.replay(kind, steps.append, delay_s=0)
    assert v["status"] == "validated" and v["source"] == "backup"
    assert any(s["kind"] == "tool" for s in steps) and steps[-1]["kind"] == "validator"
    assert not validator.PLACEHOLDER.search(json.dumps(v["rendered"], ensure_ascii=False))   # values substituted


@pytest.mark.parametrize("claude_bin", [None, r"C:\nope\claude.exe", sys.executable])
def test_claude_unavailable_or_broken_falls_back(db, monkeypatch, claude_bin):
    """None = not installed; bad path = Popen fails; python = runs but exits with an error."""
    monkeypatch.setattr(config, "CLAUDE_BIN", claude_bin)
    before = len(fallback_rows(db))
    steps = []
    v = backup.run_with_fallback("scenario_3", live_investigation(db), audit_db=db, demo_now=NOW,
                                 on_step=steps.append, delay_s=0)
    assert v["source"] == "backup" and v["status"] == "validated" and v["rendered"]["fault_type"] == "cooling"
    assert v["fallback_reason"]
    assert any("ריצה השמורה" in s["text"] for s in steps)
    assert len(fallback_rows(db)) == before + 1


@pytest.mark.skipif(not config.CLAUDE_BIN, reason="needs the claude CLI")
def test_timeout_falls_back(db, monkeypatch):
    """Real claude, 1 s timeout: it is killed during startup (before any model call) → backup."""
    monkeypatch.setattr(config, "AGENT_TIMEOUT_S", 1)
    v = backup.run_with_fallback("scenario_3", live_investigation(db), audit_db=db, demo_now=NOW, delay_s=0)
    assert v["source"] == "backup" and "timeout" in v["fallback_reason"]


def test_exception_in_live_path_falls_back(db):
    def boom():
        raise RuntimeError("unexpected")
    v = backup.run_with_fallback("scenario_1", boom, audit_db=db, demo_now=NOW, delay_s=0)
    assert v["source"] == "backup" and "unexpected" in v["fallback_reason"]


def test_weekly_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_BIN", None)
    wdb = prepare_working_db(None, tmp_path / "w.db")
    v = backup.run_with_fallback("weekly", lambda: generate(wdb, label="test_weekly"), audit_db=wdb, delay_s=0)
    assert v["source"] == "backup" and len(v["rendered"]["sections"]) == 5


def test_unverified_is_not_a_fallback():
    fake = SimpleNamespace(status="unverified", result={"x": 1}, rendered={"x": 1}, metrics={}, attempts=[], runs=[],
                           result_path=None, request=REQUEST)
    v = backup.run_with_fallback("scenario_3", lambda: fake, delay_s=0)
    assert v["source"] == "live" and v["status"] == "unverified"


def test_force_backup_mode():
    v = backup.run_with_fallback("scenario_1", lambda: pytest.fail("live must not run"), force_backup=True, delay_s=0)
    assert v["source"] == "backup"
