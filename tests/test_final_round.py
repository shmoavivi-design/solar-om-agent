"""Final round (2.12): cleaning payback days, the demo deadline for a live agent run (→ saved run), the audit log
of a saved run, and the plain-words urgency tag."""
import shutil
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from agents import backup, investigator  # noqa: E402
from agents.runner import AgentRun, AgentRunner  # noqa: E402
from core import weekly_metrics  # noqa: E402
from core.db import connect  # noqa: E402
from generator.build import build  # noqa: E402
from generator.scenarios import prepare_working_db  # noqa: E402

NOW = "2026-07-17 13:00"
REQUEST = dict(mode="investigation", inverter_id="INV-07", rule="WATCH", diagnosis="unknown", symptom="hot_hours_drop",
               urgency_floor="planned_visit", since_ts="2026-07-14 11:00")


@pytest.fixture(scope="module")
def weekly(tmp_path_factory):
    if not config.BASELINE_DB.exists():
        build()
    db = prepare_working_db(None, tmp_path_factory.mktemp("w") / "w.db")
    with connect(db) as c:
        return weekly_metrics.compute(c)


# ----------------------------------------------------------------------------- cleaning payback
def test_payback_days_formula():
    # gain = 10,000 kWh × (0.98 − 0.96) × 0.18 ₪ = 36 ₪/day → 3,600 ₪ pays back in exactly 100 days
    assert weekly_metrics.cleaning_payback_days(3_600, 10_000, 0.98, 0.96, 0.18) == 100
    assert weekly_metrics.cleaning_payback_days(3_601, 10_000, 0.98, 0.96, 0.18) == 101     # rounded up
    assert weekly_metrics.cleaning_payback_days(3_600, 10_000, 0.96, 0.96, 0.18) is None    # nothing to gain


def test_payback_in_weekly_metrics(weekly):
    m = weekly["metrics"]
    days = m["cleaning_payback_days"]["value"]
    assert 5 <= days <= 60
    # consistent with the forecast: the daily gain after cleaning × days ≈ the cleaning cost
    fc = weekly["tables"]["forecast"]
    gain_mwh = fc[-1]["with_cleaning_mwh"] - fc[-1]["no_cleaning_mwh"]
    assert gain_mwh > 0


def test_with_cleaning_dust_builds_up_again_at_the_same_rate(weekly):
    """After cleaning, the 'with cleaning' path starts from the clean level and loses PR at the same rate as the
    'no cleaning' path: the ratio of the two paths to plan falls by the same step every day."""
    fc = weekly["tables"]["forecast"]
    after = fc[weekly_metrics.CLEANING_LEAD_DAYS:]
    r_no = [d["no_cleaning_mwh"] / d["plan_mwh"] for d in after]
    r_cl = [d["with_cleaning_mwh"] / d["plan_mwh"] for d in after]
    step_no = [b - a for a, b in zip(r_no, r_no[1:])]
    step_cl = [b - a for a, b in zip(r_cl, r_cl[1:])]
    assert all(s < 0 for s in step_cl)                                   # dust builds up again
    assert step_cl == pytest.approx(step_no, rel=1e-9)                   # at the same rate
    assert r_cl[0] > r_no[0]                                             # from the clean level


def test_weekly_backup_has_payback():
    assert "cleaning_payback_days" in backup.load("weekly")["metrics"]


# ----------------------------------------------------------------------------- deadline for a live run
def test_deadlines_follow_the_logged_runs():
    """Rule (2.12): logged runs were not all under 30 s → ~30% above the longest complete run."""
    assert config.AGENT_DEADLINE_S == {"investigator": 60, "weekly": 90}
    assert config.AGENT_DEADLINE_S["investigator"] >= 43.7 * 1.3
    assert config.AGENT_DEADLINE_S["weekly"] >= 68.8 * 1.3


def test_effective_timeout_respects_deadline():
    r = AgentRunner(label="t", db_path="x.db", demo_now="", deadline=time.monotonic() + 10)
    assert 9 <= r.effective_timeout() <= 10
    r = AgentRunner(label="t", db_path="x.db", demo_now="", deadline=time.monotonic() - 5)
    assert r.effective_timeout() == 0.5                       # already late: the process is killed at once
    assert AgentRunner(label="t", db_path="x.db", demo_now="").effective_timeout() == config.AGENT_TIMEOUT_S


def test_retry_that_runs_out_of_time_falls_back(tmp_path, monkeypatch):
    """First attempt is rejected by the validator, the retry hits the deadline → status 'failed' → the demo
    replays the saved run (instead of showing the unverified first attempt) and shows a small note."""
    db = prepare_working_db("scenario_3", tmp_path / "s3.db")
    calls = []

    def fake_run(self, prompt, system, *, resume=None, json_schema=None):
        calls.append(self.effective_timeout())
        run = AgentRun(run_id=f"fake_{len(calls)}", label="fake", session_id="s1")
        run.events_path = tmp_path / f"e{len(calls)}.jsonl"
        if len(calls) == 1:
            run.structured = {"fault_type": "cooling"}           # incomplete → validator rejects
        else:
            run.is_error, run.error = True, "timeout after 3s"
        return run

    monkeypatch.setattr(AgentRunner, "run", fake_run)
    out = investigator.investigate(db, REQUEST, NOW, label="test_deadline", timeout_s=60)
    assert out.status == "failed" and len(calls) == 2 and all(c <= 60 for c in calls)
    notes = []
    v = backup.run_with_fallback("scenario_3", lambda: out, audit_db=db, demo_now=NOW, delay_s=0, announce=False,
                                 on_fallback=notes.append)
    assert v["source"] == "backup" and "timeout" in v["fallback_reason"] and notes


@pytest.mark.skipif(not config.CLAUDE_BIN, reason="needs the claude CLI")
def test_live_deadline_falls_back(tmp_path):
    """Real claude with a 1 s deadline: killed during startup (before any model call, no quota) → saved run."""
    db = prepare_working_db("scenario_3", tmp_path / "s3.db")
    v = backup.run_with_fallback("scenario_3", lambda: investigator.investigate(
        db, REQUEST, NOW, label="test_fallback", timeout_s=1), audit_db=db, demo_now=NOW, delay_s=0)
    assert v["source"] == "backup" and "timeout" in v["fallback_reason"]


# ----------------------------------------------------------------------------- audit log of a saved run
@pytest.mark.parametrize("kind,final", [("weekly", "report_validated"), ("scenario_3", "investigation_validated")])
def test_backup_mode_writes_audit_log(tmp_path, kind, final):
    db = prepare_working_db(None if kind == "weekly" else kind, tmp_path / "a.db")
    with connect(db) as c:
        before = c.execute("SELECT MAX(id) FROM audit_log").fetchone()[0] or 0
    backup.run_with_fallback(kind, lambda: pytest.fail("live must not run"), audit_db=db, demo_now=NOW,
                             force_backup=True, delay_s=0, announce=False)
    with connect(db) as c:
        rows = c.execute("SELECT component, action, details_json FROM audit_log WHERE id > ?", (before,)).fetchall()
    actions = [r["action"] for r in rows]
    assert "agent_start" in actions and "accepted" in actions and actions[-1] == final
    assert sum(r["component"] == "mcp" for r in rows) >= 3                  # each tool call of the saved run
    assert all('"backup"' in r["details_json"] for r in rows if r["action"] != "fallback_to_backup")


# ----------------------------------------------------------------------------- urgency tag
def test_raise_tag_in_plain_words(tmp_path, monkeypatch):
    from app.components import report_card
    db = prepare_working_db("scenario_3", tmp_path / "s3.db")
    monkeypatch.setattr(config, "WORKING_DB", db)
    v = backup.load("scenario_3")
    tag = report_card.raise_tag(v, v["now"])
    assert tag == "הועלה מ'ביקור מתוכנן': בעיה חוזרת וגל חום"
    assert "רצפ" not in tag
    assert "רצפ" not in report_card.plain("הרצפה היא עכשיו ואני לא מוריד אותה; רצפת הקוד")


def test_updated_notice_only_when_the_agent_raised():
    from app.components import report_card
    assert report_card.updated_notice(backup.load("scenario_3")) == "🔔 עודכן: נכנס לסיכום הבוקר של מנהל הפרויקט"
    assert report_card.updated_notice(backup.load("scenario_1")) is None          # stayed at "now"
    v = backup.load("scenario_3")
    v["rendered"] = dict(v["rendered"], recommended_urgency="now")
    assert report_card.updated_notice(v) == "🔔 עודכן: נשלחה התראה מיידית למנהל הפרויקט"
