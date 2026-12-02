"""UI safety net: every app module compiles and imports (a broken string in a component once took the whole
page down while all other tests passed), and user-facing text names urgency levels in Hebrew."""
import importlib
import py_compile
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.validator import hebrew_urgency  # noqa: E402

APP_FILES = sorted((ROOT / "app").rglob("*.py"))


@pytest.mark.parametrize("path", APP_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_app_file_compiles(path):
    py_compile.compile(str(path), doraise=True)


@pytest.mark.parametrize("mod", ["app.theme", "app.demo_state", "app.components.tiles", "app.components.charts",
                                 "app.components.report_card", "app.components.event_board",
                                 "app.components.agent_panel", "app.components.audit_panel",
                                 "app.components.weekly_view"])
def test_app_module_imports(mod):
    importlib.import_module(mod)


def test_urgency_codes_shown_in_hebrew():
    assert hebrew_urgency("נשארתי ב-'now' כי") == "נשארתי ב-עכשיו כי"
    assert hebrew_urgency("רצפה `planned_visit` → next_business_day") == "רצפה ביקור מתוכנן → יום העבודה הבא"
    assert hebrew_urgency("known issue") == "known issue"      # 'now' only as a whole word


def test_fault_codes_shown_in_hebrew():
    assert hebrew_urgency("תקלת cooling חוזרת") == "תקלת קירור חוזרת"
    assert hebrew_urgency("sensor_mismatch: פער") == "אי-התאמה לחיישן: פער"
    assert hebrew_urgency("INV-07 E-031 A-THERMAL") == "INV-07 E-031 A-THERMAL"   # identifiers untouched
