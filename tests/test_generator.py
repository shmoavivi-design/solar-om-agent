"""Stage 1 tests: the generated data tells the SPEC's story."""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from generator import physics  # noqa: E402
from generator.build import build  # noqa: E402
from generator.scenarios import prepare_working_db  # noqa: E402


@pytest.fixture(scope="session")
def baseline():
    if not config.BASELINE_DB.exists():
        build()
    return config.BASELINE_DB


def q(db, sql):
    with sqlite3.connect(db) as c:
        return pd.read_sql(sql, c)


def scenario_db(tmp_path, key):
    return prepare_working_db(key, tmp_path / f"{key}.db")


def watch_loss_ils(db, inv, start, until):
    """Loss the watchlist would accumulate: >=5% below same-model peer median, irradiance >=300,
    sustained >= 1 hour. (Reference implementation; the real scanner comes in stage 2.)"""
    peers = config.MODEL_A_IDS if inv in config.MODEL_A_IDS else config.MODEL_B_IDS
    ids = ",".join(f"'{p}'" for p in peers)
    r = q(db, f"SELECT ts, inverter_id, ac_kw FROM readings WHERE ts >= '{start}' AND ts < '{until}' AND inverter_id IN ({ids})")
    irr = q(db, f"SELECT ts, irradiance_wm2 FROM site_sensors WHERE ts >= '{start}' AND ts < '{until}'").set_index("ts").irradiance_wm2
    p = r.pivot(index="ts", columns="inverter_id", values="ac_kw")
    med = p.drop(columns=inv).median(axis=1)
    flag = ((med - p[inv]) / med >= config.DEVIATION_THRESHOLD) & (irr.reindex(p.index) >= config.MIN_IRRADIANCE_WM2)
    run = flag.groupby((flag != flag.shift()).cumsum()).transform("sum")
    flag &= run >= config.MIN_DEVIATION_MINUTES // 15
    return float(((med - p[inv]).clip(lower=0) * 0.25 * config.PRICE_ILS_PER_KWH)[flag].sum())


# ---------------- basic shape ----------------

def test_22_inverters_two_models(baseline):
    inv = q(baseline, "SELECT model, COUNT(*) n FROM inverters GROUP BY model").set_index("model").n
    assert inv["A"] == 12 and inv["B"] == 10


def test_full_period_every_15_minutes(baseline):
    r = q(baseline, "SELECT MIN(ts) a, MAX(ts) b, COUNT(*) n FROM readings")
    assert r.a[0] == "2026-04-12 00:00" and r.b[0] == "2026-07-20 23:45"
    assert r.n[0] == 22 * 100 * 96


def test_normal_day_is_plausible(baseline):
    d = q(baseline, "SELECT r.ts, r.ac_kw, s.irradiance_wm2 irr FROM readings r JOIN site_sensors s USING(ts) "
                    "WHERE r.inverter_id='INV-03' AND r.ts LIKE '2026-07-05%'")
    assert d.ac_kw.max() <= config.INVERTER_AC_KW and d.ac_kw.max() > 2200   # near rating at noon
    assert (d[d.irr == 0].ac_kw == 0).all()                                    # nothing at night
    noon = d[d.ts.str[11:16].between("11:30", "13:30")].ac_kw.mean()
    morning = d[d.ts.str[11:16].between("07:00", "08:00")].ac_kw.mean()
    assert noon > 2 * morning


def test_history_needed_by_scenarios(baseline):
    ids = set(q(baseline, "SELECT id FROM incidents").id)
    assert {"INC-0003", "INC-0011", "INC-0024", "INC-0027", "INC-0030", "INC-0033", "INC-0041"} <= ids
    assert q(baseline, "SELECT status FROM lessons WHERE id='L-01'").status[0] == "active"
    assert len(q(baseline, "SELECT * FROM manual_sections WHERE id IN ('A-E031','B-E031','A-THERMAL','B-WARRANTY')")) == 4
    rejected = q(baseline, "SELECT * FROM audit_log WHERE component='validator' AND action='rejected'")
    assert len(rejected) == 2


# ---------------- story calibration ----------------

def test_scenario3_crosses_500_only_on_day_3(baseline, tmp_path):
    db = scenario_db(tmp_path, "scenario_3")
    start = "2026-07-14 00:00"
    l1 = watch_loss_ils(db, "INV-07", start, "2026-07-15 13:00")
    l2 = watch_loss_ils(db, "INV-07", start, "2026-07-16 13:00")
    l3 = watch_loss_ils(db, "INV-07", start, "2026-07-17 13:00")
    assert 150 < l1 < 300
    assert 300 < l2 < 470
    assert 500 <= l3 < 650


def test_scenario3_no_deviation_before_fault(baseline):
    assert watch_loss_ils(baseline, "INV-07", "2026-07-11 00:00", "2026-07-17 13:00") < 50


def test_scenario1_trip(baseline, tmp_path):
    db = scenario_db(tmp_path, "scenario_1")
    r = q(db, "SELECT ts, ac_kw, status, error_code FROM readings WHERE inverter_id='INV-14' AND ts LIKE '2026-07-14%'")
    before, after = r[r.ts < "2026-07-14 11:20"], r[r.ts >= "2026-07-14 11:20"]
    assert (after.ac_kw == 0).all() and (after.error_code == "E-031").all()
    assert before.ac_kw.max() > 2000


def test_scenario2_curtailment(baseline, tmp_path):
    db = scenario_db(tmp_path, "scenario_2")
    r = q(db, "SELECT ts, MAX(ac_kw) mx, SUM(status='curtailed') n FROM readings "
              "WHERE ts >= '2026-07-15 13:00' AND ts < '2026-07-15 14:30' GROUP BY ts")
    assert (r.mx <= 1500).all() and (r.n == 22).all()
    assert len(q(db, "SELECT * FROM curtailment_orders WHERE start_ts='2026-07-15 13:00'")) == 1


def test_baseline_clean_after_week(baseline):
    """No faults in baseline on the live-scenario days — each scenario injects its own."""
    r = q(baseline, "SELECT COUNT(*) n FROM readings WHERE ts >= '2026-07-12' AND status != 'ok'")
    assert r.n[0] == 0


def test_soiling_approaching_cleaning_cost(baseline):
    """On 12.7 the loss since the last cleaning is below the cost, and crosses it ~10 days later."""
    site = q(baseline, "SELECT date, SUM(expected_kwh) e FROM daily_summary GROUP BY date").set_index("date").e
    days = pd.date_range("2026-06-15", "2026-07-31")
    soil = pd.Series(physics.soiling_factor(days), index=days.strftime("%Y-%m-%d"))
    exp = site.reindex(soil.index).fillna(site.loc["2026-07-06":"2026-07-12"].mean())
    cum = (exp * (1 - soil) * config.PRICE_ILS_PER_KWH).cumsum()
    assert cum["2026-07-12"] < 0.75 * config.CLEANING_COST_ILS
    crossing = cum[cum >= config.CLEANING_COST_ILS].index[0]
    assert "2026-07-19" <= crossing <= "2026-07-25"


def test_month_to_date_gap_from_plan(baseline):
    plan = q(baseline, "SELECT SUM(planned_mwh) p FROM production_plan_daily WHERE date BETWEEN '2026-07-01' AND '2026-07-11'").p[0]
    act = q(baseline, "SELECT SUM(actual_kwh)/1000 a FROM daily_summary WHERE date BETWEEN '2026-07-01' AND '2026-07-11'").a[0]
    gap = 1 - act / plan
    assert 0.015 < gap < 0.035


def test_model_b_degrades_faster(baseline):
    ds = q(baseline, "SELECT d.date, i.model, SUM(actual_kwh)/SUM(expected_kwh) pr FROM daily_summary d "
                     "JOIN inverters i ON i.id = d.inverter_id GROUP BY d.date, i.model")
    p = ds.pivot(index="date", columns="model", values="pr")
    ratio = p.B / p.A
    assert ratio.iloc[:14].mean() - ratio.iloc[-14:].mean() > 0.003


def test_cleaning_resets_pr(baseline):
    c = q(baseline, "SELECT * FROM cleaning_events")
    assert len(c) == 2 and (c.pr_after > c.pr_before + 0.03).all()
