"""Stage 2 tests: scanner → filter → rules → urgency → watchlist behave as SPEC §7 and §13 describe."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from core import urgency  # noqa: E402
from core.db import connect  # noqa: E402
from core.pipeline import step  # noqa: E402
from core.rules import Case  # noqa: E402
from generator.build import build  # noqa: E402
from generator.scenarios import load_scenarios, prepare_working_db  # noqa: E402


@pytest.fixture(scope="module")
def baseline():
    if not config.BASELINE_DB.exists():
        build()
    return config.BASELINE_DB


def run_checkpoints(tmp_path, key):
    """Run every timed checkpoint of a scenario in order; return {checkpoint: StepResult} and the conn."""
    conn = connect(prepare_working_db(key, tmp_path / f"{key}.db"))
    out, prev = {}, None
    for cp in load_scenarios()[key]["checkpoints"]:
        if cp[0].isdigit():
            out[cp] = step(conn, cp, prev)
            prev = cp
    return out, conn


def states(res):
    return {inv: t["state"] for inv, t in res.tiles.items()}


# ---------------- scenario 1: inverter trip with a safety code ----------------

def test_scenario1_trip_is_R1_now_with_briefing(baseline, tmp_path):
    r, conn = run_checkpoints(tmp_path, "scenario_1")
    before, after = r["2026-07-14 10:00"], r["2026-07-14 12:00"]
    assert set(states(before).values()) == {"ok"} and not before.cases

    assert states(after)["INV-14"] == "fault"
    assert [s for s in states(after).values() if s != "ok"] == ["fault"]
    (case,) = after.cases
    assert case["rule"] == "R1" and case["error_code"] == "E-031" and case["urgency_floor"] == "now"
    assert after.agent_requests == [dict(mode="briefing", inverter_id="INV-14", rule="R1", diagnosis="inverter_trip",
                                         error_code="E-031", urgency_floor="now",
                                         since="2026-07-14 11:30")]
    assert any(a["level"] == "red" for a in after.alerts)

    comps = {row["component"] for row in conn.execute("SELECT component FROM audit_log WHERE ts = '2026-07-14 12:00'")}
    assert {"scanner", "filter", "rules", "urgency"} <= comps


# ---------------- scenario 2: curtailment, no agent ----------------

def test_scenario2_curtailment_is_R2_without_agent(baseline, tmp_path):
    r, conn = run_checkpoints(tmp_path, "scenario_2")
    assert set(states(r["2026-07-15 12:00"]).values()) == {"ok"}

    during = r["2026-07-15 13:00"]
    assert set(states(during).values()) == {"curtailed"}
    assert [c["rule"] for c in during.cases] == ["R2"]
    assert not during.agent_requests
    assert any(a["level"] == "blue" for a in during.alerts)
    f = conn.execute("SELECT action FROM audit_log WHERE component='filter' AND ts='2026-07-15 13:00'").fetchone()
    assert f["action"] == "curtailment"

    end = r["2026-07-15 14:30"]
    assert set(states(end).values()) == {"ok"} and not end.cases
    (s,) = end.summaries
    assert s["order_id"] == "CUR-LIVE" and 15 < s["lost_mwh"] < 40      # 22 × ~0.9 MW × 1.5 h


# ---------------- scenario 3: watchlist, agent only on day 3 ----------------

def test_scenario3_watchlist_then_trigger_on_day3(baseline, tmp_path):
    r, _ = run_checkpoints(tmp_path, "scenario_3")
    d1, d2, d3 = (r[k] for k in ("2026-07-15 13:00", "2026-07-16 13:00", "2026-07-17 13:00"))

    for res in (d1, d2, d3):
        assert [inv for inv, s in states(res).items() if s != "ok"] == ["INV-07"]
        assert states(res)["INV-07"] == "watch" and not res.cases

    losses = [res.watchlist[0]["cumulative_loss_ils"] for res in (d1, d2, d3)]
    assert 150 < losses[0] < 300 and 300 < losses[1] < 470 and 500 <= losses[2] < 650
    assert not d1.agent_requests and not d2.agent_requests
    assert d1.tiles["INV-07"]["label"].startswith("הפסד ") and "/500 ₪" in d1.tiles["INV-07"]["label"]

    (req,) = d3.agent_requests
    assert req["mode"] == "investigation" and req["inverter_id"] == "INV-07"
    assert req["symptom"] == "hot_hours_drop"
    assert req["urgency_floor"] == "planned_visit"      # the agent may raise it (SPEC §13), never lower


# ---------------- false alarms ----------------

def test_open_incident_inv16_until_report_day(baseline, tmp_path):
    """INC-0037: INV-16 loses all week (watchlist on 12.7) and is fixed before the live scenarios (14.7+)."""
    conn = connect(prepare_working_db(None, tmp_path / "base16.db"))
    res = step(conn, "2026-07-12 12:00")
    assert [w["inverter_id"] for w in res.watchlist] == ["INV-16"]
    res = step(conn, "2026-07-14 12:00")
    assert not res.watchlist


def test_no_alarms_on_normal_days(baseline, tmp_path):
    conn = connect(prepare_working_db(None, tmp_path / "base.db"))
    # 12.7 is no longer "normal": INC-0037 (INV-16) is still open and losing until 13.7 (scenario 4).
    for day in ("2026-07-15", "2026-07-16"):
        for h in range(6, 19):
            res = step(conn, f"{day} {h:02d}:00")
            assert not res.cases and not res.agent_requests and not res.watchlist, (day, h)


def test_cloudy_day_is_weather_not_site_fault(baseline, tmp_path):
    """27.4 is a partly cloudy spring day: the whole site drops, but with the measured sun."""
    conn = connect(prepare_working_db(None, tmp_path / "base.db"))
    res = step(conn, "2026-04-27 11:00")
    assert [c["rule"] for c in res.cases] == ["R3"]
    assert not res.agent_requests


def test_sensor_cluster_needs_lesson_L02(baseline, tmp_path):
    """INV-15..18 deviating together: per-inverter watchlist, unless lesson L-02 is active."""
    db = prepare_working_db(None, tmp_path / "cluster.db")
    with connect(db) as c:
        c.execute("UPDATE readings SET ac_kw = ac_kw * 0.88 WHERE inverter_id IN ('INV-15','INV-16','INV-17','INV-18') "
                  "AND ts BETWEEN '2026-07-14 09:00' AND '2026-07-14 13:00'")
    conn = connect(db)
    res = step(conn, "2026-07-14 12:00")
    assert sorted(w["inverter_id"] for w in res.watchlist) == ["INV-15", "INV-16", "INV-17", "INV-18"]

    shutil.copyfile(db, tmp_path / "cluster2.db")
    conn2 = connect(tmp_path / "cluster2.db")
    conn2.execute("DELETE FROM watchlist")
    conn2.execute("INSERT INTO lessons VALUES ('L-02','p','l','[]','active','2026-07-12','2026-07-12')")
    res2 = step(conn2, "2026-07-14 12:00")
    assert [c["rule"] for c in res2.cases] == ["L-02"] and not res2.watchlist


# ---------------- urgency floors ----------------

def test_urgency_floors(baseline):
    conn = connect(baseline, read_only=True)
    assert urgency.is_safety_code(conn, "INV-14", "E-031")
    assert not urgency.is_safety_code(conn, "INV-14", "E-012")

    trip_late = Case("R1", "inverter_trip", "INV-05", "briefing", error_code="E-012", loss_ils_per_hour=430)
    assert urgency.floor(conn, trip_late, "2026-07-14 17:00")[0] == "next_business_day"   # dead at 17:00
    assert urgency.floor(conn, trip_late, "2026-07-14 11:00")[0] == "now"                 # 430 ₪/h, 6 h of sun
    small = Case("WATCH", "unknown", "INV-07", "investigation", loss_ils_per_hour=30)
    assert urgency.floor(conn, small, "2026-07-14 11:00")[0] == "planned_visit"
    assert urgency.at_least("next_business_day", "planned_visit") and not urgency.at_least("planned_visit", "now")
