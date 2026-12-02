"""Stage 4 tests: the validator rejects what SPEC §10 says it must, and accepts a clean answer."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from core import metrics as metrics_mod  # noqa: E402
from core import validator  # noqa: E402
from core.db import connect  # noqa: E402
from generator.build import build  # noqa: E402
from generator.scenarios import prepare_working_db  # noqa: E402

NOW = "2026-07-17 13:00"
REQUEST = dict(mode="investigation", inverter_id="INV-07", rule="WATCH", diagnosis="unknown", symptom="hot_hours_drop",
               urgency_floor="planned_visit", since_ts="2026-07-14 11:00", days_seen=4, cumulative_loss_ils=539)
TOOLS = ["get_incident_history", "get_lessons", "search_manual", "get_readings"]

GOOD = {
    "mode": "investigation",
    "inverter_id": "INV-07",
    "probable_cause": "פגיעה חוזרת בקירור: מסננים ופתחי אוורור סתומים או מאוורר תקול.",
    "fault_type": "cooling",
    "confidence": "high",
    "evidence": [
        {"text": "ירידה של {deviation_pct} מול חציון הדגם, רק כשהפאנל מעל {min_module_temp_when_drop_c}.",
         "source_type": "readings", "source_id": "INV-07"},
        {"text": "ב-2026-06-22 נמצאו מסננים ופתחי אוורור סתומים שוב.", "source_type": "incident",
         "source_id": "INC-0033"},
        {"text": "המדריך: הממיר מוריד הספק מעל 50°C; ירידה בשעות החמות בלבד = קירור.", "source_type": "manual",
         "source_id": "A-THERMAL"},
        {"text": "לקח: ירידה בשעות החמות בדגם A היא בדרך כלל קירור, לא אבק.", "source_type": "lesson",
         "source_id": "L-01"},
    ],
    "recommended_urgency": "next_business_day",
    "urgency_reason": "בעיה חוזרת (INC-0024, INC-0033) בזמן גל חום — מעלה מהרצפה.",
    "alert_headline": "INV-07 מאבד הספק בשעות החמות — כנראה קירור חוזר",
    "technician_brief": [
        {"kind": "bring", "text": "מאוורר חלופי ומסננים לדגם SunVert A-2500"},
        {"kind": "check", "text": "פתחי האוורור והמסננים של INV-07 — סתומים שוב כמו ב-INC-0033?"},
        {"kind": "check", "text": "סיבובי המאוורר שהוחלף ב-INC-0024, בשעות החמות"},
    ],
    "warranty_note": "הממיר באחריות — לפתוח פנייה ל-SunVert A-2500 במקביל.",
    "lessons_used": ["L-01"],
    "summary_for_manager": "INV-07 מאבד {cumulative_loss_ils} בגלל קירור חוזר. מומלץ ביקור ביום העבודה הבא.",
}


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    if not config.BASELINE_DB.exists():
        build()
    db = prepare_working_db("scenario_3", tmp_path_factory.mktemp("v") / "s3.db")
    conn = connect(db)
    return conn, metrics_mod.build(conn, REQUEST, NOW)


def check(ctx, raw, tools=TOOLS, floor="planned_visit"):
    conn, metrics = ctx
    return validator.validate_investigation(conn, raw, request=REQUEST, metrics=metrics, floor=floor,
                                            tool_calls=tools)[0]


def mutate(**changes):
    r = copy.deepcopy(GOOD)
    for path, value in changes.items():
        obj, *keys = path.split("__")
        target = r
        for k in [obj] + keys[:-1]:
            target = target[int(k)] if isinstance(target, list) else target[k]
        last = keys[-1] if keys else obj
        if keys:
            target[int(last) if isinstance(target, list) else last] = value
        else:
            r[obj] = value
    return r


def test_clean_answer_passes(ctx):
    v = check(ctx, GOOD)
    assert v.ok, v.errors


# ---- SPEC §14 stage-4 criteria -------------------------------------------------------------

def test_broken_json_rejected(ctx):
    assert not check(ctx, None).ok                                       # no JSON block at all
    assert not check(ctx, {"mode": "investigation"}).ok                  # missing fields
    bad_enum = mutate(fault_type="aliens")
    v = check(ctx, bad_enum)
    assert not v.ok and any("fault_type" in e for e in v.errors)
    too_few = mutate(evidence=GOOD["evidence"][:1])
    assert not check(ctx, too_few).ok                                    # < 2 evidence items


def test_unknown_source_id_rejected(ctx):
    for st, sid in [("incident", "INC-9999"), ("manual", "A-NOPE"), ("lesson", "L-77"), ("weather", "2031-01-01"),
                    ("cleaning", "CLN-999"), ("curtailment", "CUR-999"), ("readings", "INV-99")]:
        r = mutate(evidence__1={"text": "ראיה", "source_type": st, "source_id": sid})
        v = check(ctx, r)
        assert not v.ok and not v.checks["entities"], (st, sid, v.errors)
    v = check(ctx, mutate(lessons_used=["L-02"]))                        # proposed lesson does not exist yet
    assert not v.ok and not v.checks["entities"]


def test_urgency_below_floor_rejected(ctx):
    v = check(ctx, mutate(recommended_urgency="planned_visit"), floor="next_business_day")
    assert not v.ok and not v.checks["urgency_floor"]
    assert check(ctx, mutate(recommended_urgency="now")).ok             # raising is allowed


def test_free_number_rejected(ctx):
    for field, text in [("probable_cause", "ירידה של 7% בשעות החמות"), ("summary_for_manager", "הפסד של כ-540 ₪"),
                        ("urgency_reason", "נשארו 6 שעות שמש"), ("alert_headline", "ירידה של 7% ב-INV-07")]:
        v = check(ctx, mutate(**{field: text}))
        assert not v.ok and not v.checks["numbers"], (field, v.errors)


# ---- other checks ------------------------------------------------------------------------------

def test_unknown_metric_key_rejected(ctx):
    v = check(ctx, mutate(probable_cause="ירידה של {made_up_metric}"))
    assert not v.ok and any("made_up_metric" in e for e in v.errors)


def test_wrong_citation_date_rejected(ctx):
    r = mutate(evidence__1={"text": "ב-2026-06-25 נמצאו מסננים סתומים.", "source_type": "incident",
                            "source_id": "INC-0033"})
    v = check(ctx, r)
    assert not v.ok and not v.checks["citations"]


def test_manual_value_allowed_only_when_section_cited(ctx):
    assert check(ctx, GOOD).ok                                           # 50°C is quoted from cited A-THERMAL
    no_manual = mutate(evidence__2={"text": "ירידה בשעות החמות בלבד מעידה לרוב על קירור.",
                                    "source_type": "lesson", "source_id": "L-01"},
                       probable_cause="הממיר מוריד הספק מעל 50°C")
    v = check(ctx, no_manual)
    assert not v.ok and not v.checks["numbers"]


def test_required_tool(ctx):
    v = check(ctx, GOOD, tools=["get_lessons", "search_manual"])
    assert not v.ok and not v.checks["required_tool"]


def test_wrong_inverter_or_mode_rejected(ctx):
    assert not check(ctx, mutate(inverter_id="INV-08")).ok
    assert not check(ctx, mutate(mode="briefing")).ok


def test_substitution(ctx):
    conn, metrics = ctx
    _, model = validator.validate_investigation(conn, GOOD, request=REQUEST, metrics=metrics,
                                                floor="planned_visit", tool_calls=TOOLS)
    out = validator.render(model, metrics)
    assert "{" not in out["summary_for_manager"] and "₪" in out["summary_for_manager"]
    assert out["evidence"][0]["source_id"] == "INV-07"
    assert "%" in out["evidence"][0]["text"]


# ---- weekly ------------------------------------------------------------------------------------

def weekly(lessons):
    secs = [{"key": k, "summary_line": "שורה קצרה עם {cumulative_loss_ils}",
             "points": ["נקודה קצרה עם {cumulative_loss_ils}", "עוד נקודה קצרה"],
             "based_on_metrics": ["cumulative_loss_ils"]} for k in ("plan", "faults", "cleaning", "degradation", "system")]
    return {"bottom_line": ["אחת", "שתיים", "שלוש"], "sections": secs, "proposed_lessons": lessons}


def test_weekly(ctx):
    conn, metrics = ctx
    ok_lesson = {"pattern": "כמה ממירים סמוכים חורגים יחד", "lesson": "לבדוק קודם חיישן", "based_on": ["INC-0030", "INC-0041"]}
    v, _ = validator.validate_weekly(conn, weekly([ok_lesson]), metrics=metrics)
    assert v.ok, v.errors
    mixed = dict(ok_lesson, based_on=["INC-0030", "INC-0003"])          # sensor + cooling: not the same fix
    assert not validator.validate_weekly(conn, weekly([mixed]), metrics=metrics)[0].ok
    agent_right = dict(ok_lesson, based_on=["INC-0024", "INC-0033"])    # agent was right there: no correction
    assert not validator.validate_weekly(conn, weekly([agent_right]), metrics=metrics)[0].ok
    four = weekly([])
    four["sections"] = four["sections"][:4]
    assert not validator.validate_weekly(conn, four, metrics=metrics)[0].ok
    free = weekly([])
    free["bottom_line"][0] = "הפסדנו 12,000 ₪"
    assert not validator.validate_weekly(conn, free, metrics=metrics)[0].ok


def test_weekly_length(ctx):
    conn, metrics = ctx
    two = weekly([])
    two["bottom_line"] = two["bottom_line"][:2]
    v, _ = validator.validate_weekly(conn, two, metrics=metrics)
    assert not v.checks["length"]
    para = weekly([])
    para["sections"][0]["points"][0] = " ".join(["מילה"] * 25)
    v, _ = validator.validate_weekly(conn, para, metrics=metrics)
    assert not v.checks["length"] and any("פסקה" in e for e in v.errors)
    four = weekly([])
    four["sections"][1]["points"] = ["א", "ב", "ג", "ד"]
    assert not validator.validate_weekly(conn, four, metrics=metrics)[0].checks["length"]


def test_substitution_drops_repeated_unit():
    m = {"d": {"value": 10, "unit": "ימים"}, "p": {"value": 2.4, "unit": "%"}, "x": {"value": 5, "unit": "×"},
         "i": {"value": 18478, "unit": "₪"}}
    assert validator.substitute("בעוד {d} ימים", m) == "בעוד 10 ימים"
    assert validator.substitute("פער {p}%", m) == "פער 2.4%"
    assert validator.substitute("פי {x} מהמפרט", m) == "פי 5.0 מהמפרט"
    assert validator.substitute("הפסד {i} ₪.", m) == "הפסד 18,478 ₪."


def test_technician_brief_length(ctx):
    one = mutate(technician_brief=GOOD["technician_brief"][:1])
    v = check(ctx, one)
    assert not v.ok and not v.checks["technician_brief"]
    six = mutate(technician_brief=GOOD["technician_brief"] * 2)
    assert not check(ctx, six).checks["technician_brief"]
    v = check(ctx, mutate(technician_brief=[{"kind": "bring", "text": "להביא 3 מסננים"}] * 3))
    assert not v.checks["numbers"]                                   # numbers rule covers the brief too
