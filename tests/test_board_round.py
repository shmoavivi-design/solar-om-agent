"""Event-board round (2.12, late): the stage bar names who acted (code, agent, human), the INV-12 incident is
'in progress' without triggering an unplanned escalation, and the current event starts collapsed."""
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from app.components import event_board  # noqa: E402
from core import escalation  # noqa: E402
from core.db import connect  # noqa: E402
from generator.build import build  # noqa: E402


@pytest.fixture()
def conn(tmp_path):
    if not config.BASELINE_DB.exists():
        build()
    db = tmp_path / "t.db"
    shutil.copyfile(config.BASELINE_DB, db)
    c = connect(db)
    yield c
    c.close()


def test_stage_bar_says_who_acted():
    assert event_board.STAGES[:4] == ["זוהה", "הקוד החליט", "הסוכן חקר", "אדם אישר"]
    s = lambda **kw: SimpleNamespace(**{"agent": None, "incident_id": None, "feedback_id": None, **kw})  # noqa: E731
    assert event_board.stage_of(s()) == 1                          # code decided; next: the agent
    assert event_board.stage_of(s(agent={"x": 1})) == 2            # agent done; 'human approved' is highlighted
    assert event_board.stage_of(s(agent={"x": 1}, incident_id="INC-1")) == 4    # approved + technician sent ✓
    assert event_board.stage_of(s(agent={"x": 1}, incident_id="INC-1", feedback_id="FB-1")) == 5


def test_inv12_in_progress_and_no_unplanned_escalation(conn):
    r = conn.execute("SELECT status, dispatched_at, closed_at FROM incidents WHERE id='INC-0040'").fetchone()
    assert r["status"] == "dispatched" and r["dispatched_at"] and r["closed_at"] is None
    assert [e["id"] for e in escalation.find(conn, "2026-07-12 08:00")] == ["INC-0037"]   # the planned one only
    for now in ("2026-07-14 12:00", "2026-07-15 14:30", "2026-07-17 13:00"):
        assert "INC-0040" not in [e["id"] for e in escalation.find(conn, now)]


def test_row_has_square_urgency_text_then_date():
    html = event_board.row_html("in_progress", "planned_visit", "2026-07-10 09:00", "INV-12", "תקשורת")
    assert html.index("ev-sq") < html.index("ביקור מתוכנן") < html.index("10.07.2026")
    assert "ev-urg" in html and "#facc15" in html                  # yellow square, urgency as text


def test_handled_row_shows_done_not_urgency():
    html = event_board.row_html("done", "now", "2026-07-09 11:30", "INV-05", "רשת")
    assert "ev-urg-done" in html and "טופל" in html and "עכשיו" not in html
    assert "יום העבודה הבא" in event_board.row_html("open", "next_business_day", "2026-07-05 09:00", "INV-16", "x")


def test_current_event_starts_closed():
    src = (Path(__file__).resolve().parent.parent / "app" / "demo_state.py").read_text(encoding="utf-8")
    assert "event_open=False" in src


def test_notify_strip_follows_the_code_urgency():
    assert event_board.notify_text("now") == "🔔 נשלחה התראה מיידית למנהל הפרויקט"
    assert event_board.notify_text("next_business_day") == "🔔 נכנס לסיכום הבוקר של מנהל הפרויקט"
    assert event_board.notify_text("planned_visit") == "🔔 נכנס לדוח השבועי"
    assert event_board.notify_text(None, closed_by_code=True) == "לא נשלחה התראה: הקוד זיהה הגבלת רשת"
    assert event_board.notify_text(None) is None              # watching, no urgency set yet: no strip
