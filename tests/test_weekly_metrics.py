"""Stage 6 (no UI): the weekly metrics tell the SPEC §13 scenario-4 story."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from core import weekly_metrics  # noqa: E402
from core.db import connect  # noqa: E402
from generator.build import build  # noqa: E402


@pytest.fixture(scope="module")
def w():
    if not config.BASELINE_DB.exists():
        build()
    return weekly_metrics.compute(connect(config.BASELINE_DB, read_only=True))


def v(w, key):
    return w["metrics"][key]["value"]


def test_gap_from_plan_mostly_not_ours(w):
    assert 2.0 < v(w, "gap_total_pct") < 3.0
    assert v(w, "gap_uncontrollable_share_pct") > 50                     # most of the gap: weather + curtailment
    parts = sum(v(w, k) for k in ("gap_weather_pct", "gap_curtailment_pct", "gap_faults_pct", "gap_soiling_pct"))
    assert parts == pytest.approx(v(w, "gap_total_pct"), abs=0.01)


def test_cleaning_approaching_the_limit(w):
    assert v(w, "soiling_loss_since_cleaning_ils") < v(w, "cleaning_cost_ils")   # not past it yet
    assert 7 <= v(w, "days_to_breakeven") <= 14                                  # "about 10 days"
    assert v(w, "rain_forecast_mm") == 0
    assert v(w, "eom_gap_with_cleaning_pct") < v(w, "eom_gap_no_cleaning_pct")


def test_model_b_degrades_faster(w):
    assert v(w, "degradation_b_estimated_pct_per_year") > 2 * v(w, "degradation_spec_pct_per_year")
    assert 3 < v(w, "degradation_b_vs_a_gap_pct") < 6


def test_inv07_recurring_cooling(w):
    rec = {(r["inverter_id"], r["fault_type"]): r for r in w["tables"]["recurring"]}
    assert rec[("INV-07", "cooling")]["n"] == 2


def test_lesson_candidate_L02_from_two_sensor_cases(w):
    (c,) = w["tables"]["lesson_candidates"]
    assert c["incidents"] == ["INC-0030", "INC-0041"] and c["actual_cause"] == "sensor"


def test_system_metrics(w):
    assert v(w, "validator_rejections_week") == 2
    assert v(w, "agent_accuracy_pct") == pytest.approx(60)
    assert v(w, "lessons_active") == 1


# ---------------- escalation (SPEC §7.5א) ----------------
from core import escalation  # noqa: E402


def test_business_days_israel():
    # Sun 5.7 → Thu 9.7: Mon, Tue, Wed, Thu = 4; Fri/Sat don't count; Sun 12.7 counts again
    assert escalation.business_days_after("2026-07-05 12:00", "2026-07-09 10:00") == 4
    assert escalation.business_days_after("2026-07-09 10:00", "2026-07-11 10:00") == 0
    assert escalation.business_days_after("2026-07-05 12:00", "2026-07-12 08:00") == 5


def test_escalation_thresholds():
    assert escalation.overdue("next_business_day", "2026-07-05 12:00", "2026-07-08 23:00") is False   # 3 days
    assert escalation.overdue("next_business_day", "2026-07-05 12:00", "2026-07-09 08:00") is True    # 4 days
    assert escalation.overdue("now", "2026-07-05 12:00", "2026-07-05 23:00") is False
    assert escalation.overdue("now", "2026-07-05 12:00", "2026-07-06 08:00") is True
    assert escalation.overdue("planned_visit", "2026-06-01 12:00", "2026-07-12 08:00") is False


def test_weekly_escalates_inc0037(w):
    (e,) = w["tables"]["escalations"]
    assert e["id"] == "INC-0037" and e["inverter_id"] == "INV-16"
    assert e["days_open"] == 7 and e["business_days_open"] == 5
    assert 1500 < e["loss_ils"] < 5000
    assert v(w, "escalations_count") == 1
