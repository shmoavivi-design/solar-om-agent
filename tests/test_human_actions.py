"""Round 5 fixes: the project manager's note on an event, approving / rejecting a proposed lesson, and the note
travelling with an incident past its handling time (an alert — the incident stays 'open')."""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from core import escalation, incidents  # noqa: E402
from core.db import connect  # noqa: E402
from generator.build import build  # noqa: E402

PROPOSED = {"pattern": "אי-התאמה לחיישן", "lesson": "בדרך כלל חיישן מלוכלך", "based_on": ["INC-0030", "INC-0041"]}


@pytest.fixture()
def conn(tmp_path):
    if not config.BASELINE_DB.exists():
        build()
    db = tmp_path / "t.db"
    shutil.copyfile(config.BASELINE_DB, db)
    c = connect(db)
    yield c
    c.close()


def test_escalation_carries_note_and_stays_open(conn):
    esc = escalation.find(conn, f"{config.WEEKLY_REPORT_DATE} 08:00")
    assert [e["id"] for e in esc] == ["INC-0037"]
    assert "קבלן" in esc[0]["manager_notes"]
    assert conn.execute("SELECT status FROM incidents WHERE id='INC-0037'").fetchone()[0] == "open"


def test_note_before_and_after_dispatch(conn):
    now = "2026-07-14 12:00"
    incidents.save_note(conn, "INV-14", None, "לפני האישור", now)
    view = {"request": {"mode": "briefing", "inverter_id": "INV-14", "since": "2026-07-14 11:30"},
            "rendered": {"fault_type": "insulation", "recommended_urgency": "now"}, "metrics": {}}
    inc = incidents.approve_dispatch(conn, view, now, note="לפני האישור")
    assert conn.execute("SELECT manager_notes FROM incidents WHERE id=?", (inc,)).fetchone()[0] == "לפני האישור"
    incidents.save_note(conn, "INV-14", inc, "אחרי", now)
    assert conn.execute("SELECT manager_notes FROM incidents WHERE id=?", (inc,)).fetchone()[0] == "אחרי"
    notes = conn.execute("SELECT details_json FROM audit_log WHERE action='note'").fetchall()
    assert [json.loads(n[0])["text"] for n in notes] == ["לפני האישור", "אחרי"]


@pytest.mark.parametrize("approve,status", [(True, "active"), (False, "rejected")])
def test_lesson_decision(conn, approve, status):
    assert incidents.lesson_decision(conn, PROPOSED["based_on"]) is None
    lid = incidents.decide_lesson(conn, PROPOSED, approve, "2026-07-12 08:00")
    assert lid == "L-02"
    assert incidents.lesson_decision(conn, list(reversed(PROPOSED["based_on"]))) == ("L-02", status)
    action = "approve_lesson" if approve else "reject_lesson"
    assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action=?", (action,)).fetchone()[0] == 1
