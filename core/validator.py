"""Validator (SPEC §10): automatic checks on an agent's answer BEFORE it reaches the project manager.

It checks that the report is well-formed and invents nothing. Whether it is right is the human's call.

Investigation checks:
  1. structure     — Pydantic parses; enum values legal; mode / inverter match the request
  2. entities      — inverter exists; every source_id exists in its table; lessons_used are active lessons
  3. citations     — a date in an evidence text matches that evidence's record
  4. urgency floor — recommended >= floor (the agent may raise, never lower)
  5. required tool — get_incident_history was called
  6. numbers       — no free digits: only {metric_key} (must exist), identifiers, model names, dates of
                     cited records, and values copied verbatim from a cited manual section
  7. tech brief    — 3–5 items (the technician's first-time-fix brief stays short and specific)
Weekly checks: structure (5 distinct sections), metric keys exist, no free digits, every proposed lesson
rests on >= 2 existing incidents whose feedback corrected the agent to the same actual cause.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from agents.schemas import (BOTTOM_LINE_POINTS, BRIEF_MAX, BRIEF_MIN, MAX_POINT_WORDS, MAX_SUMMARY_WORDS,
                            SECTION_POINTS, InvestigationResult, WeeklyReport)
from core import metrics as metrics_mod
from core import urgency

PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_]+)\}")
IDENTIFIER = re.compile(r"\b(?:INV|INC|L|E|CLN|CUR|FB)-\d+\b|\b(?:A|B|GEN)-[A-Z][A-Z0-9]+\b")
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DOT_DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\b")
MONTH_DATE = re.compile(r"\b(\d{1,2})/(\d{4})\b")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
DEFAULT_YEAR = "2026"


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    checks: dict[str, bool] = field(default_factory=dict)   # check name → passed

    def to_dict(self) -> dict:
        return {"ok": self.ok, "errors": self.errors, "checks": self.checks}


# ----------------------------------------------------------------------------- helpers
def _dates_in(text: str) -> list[str]:
    """Dates mentioned in text, normalised to 'YYYY-MM-DD' (day) or 'YYYY-MM' (month only)."""
    out = [f"{y}-{m}-{d}" for y, m, d in ISO_DATE.findall(text)]
    rest = ISO_DATE.sub(" ", text)
    for d, m, y in DOT_DATE.findall(rest):
        if 1 <= int(d) <= 31 and 1 <= int(m) <= 12:
            y = DEFAULT_YEAR if not y else (y if len(y) == 4 else "20" + y)
            out.append(f"{y}-{int(m):02d}-{int(d):02d}")
    for m, y in MONTH_DATE.findall(rest):
        if 1 <= int(m) <= 12:
            out.append(f"{y}-{int(m):02d}")
    return out


def _strip_dates(text: str) -> str:
    return MONTH_DATE.sub(" ", DOT_DATE.sub(" ", ISO_DATE.sub(" ", text)))


def _record_dates(conn, source_type: str, source_id: str) -> set[str] | None:
    """Dates belonging to a cited record; None if the record doesn't exist."""
    one = lambda sql: conn.execute(sql, (source_id,)).fetchone()  # noqa: E731
    if source_type == "incident":
        r = one("SELECT detected_at, dispatched_at, closed_at FROM incidents WHERE id = ?")
        return None if r is None else {v[:10] for v in r if v}
    if source_type == "manual":
        return None if one("SELECT 1 FROM manual_sections WHERE id = ?") is None else set()
    if source_type == "lesson":
        r = one("SELECT created_at, approved_at FROM lessons WHERE id = ?")
        return None if r is None else {v[:10] for v in r if v}
    if source_type == "cleaning":
        r = conn.execute("SELECT date FROM cleaning_events WHERE id = ? OR date = ?", (source_id, source_id)).fetchone()
        return None if r is None else {r[0]}
    if source_type == "curtailment":
        r = one("SELECT start_ts, end_ts FROM curtailment_orders WHERE id = ?")
        return None if r is None else {v[:10] for v in r}
    if source_type == "weather":
        # Weather evidence naturally spans days ("heat wave 14–17, cooler forecast from 18"): any day the
        # weather service has a record for is a legitimate date for it.
        if one("SELECT date FROM weather_daily WHERE date = ?") is None:
            return None
        return {row[0] for row in conn.execute("SELECT date FROM weather_daily")}
    if source_type in ("readings", "inverter_info"):
        inv = source_id.split()[0]
        r = conn.execute("SELECT install_date, warranty_end FROM inverters WHERE id = ?", (inv,)).fetchone()
        if r is None:
            return None
        if source_type == "inverter_info":
            return {r[0], r[1]}
        return {row[0] for row in conn.execute("SELECT date FROM weather_daily")}   # any day of data
    return None


def _date_ok(date: str, allowed: set[str]) -> bool:
    return date in allowed or (len(date) == 7 and any(a.startswith(date) for a in allowed))


def _free_numbers(text: str, metric_keys: set[str], allowed_dates: set[str], allowed_literals: set[str],
                  model_names: list[str]) -> list[str]:
    """Problems in one text field (unknown placeholders, unsupported dates, free numbers)."""
    problems = []
    for key in PLACEHOLDER.findall(text):
        if key not in metric_keys:
            problems.append(f"מדד לא קיים: {{{key}}}")
    t = PLACEHOLDER.sub(" ", text)
    for name in model_names:
        t = t.replace(name, " ")
    t = IDENTIFIER.sub(" ", t)
    for d in _dates_in(t):
        if not _date_ok(d, allowed_dates):
            problems.append(f"תאריך שלא מופיע ברשומה שצוטטה: {d}")
    t = _strip_dates(t)
    for lit in sorted(allowed_literals, key=len, reverse=True):
        t = t.replace(lit, " ")
    for num in NUMBER.findall(t):
        i = t.find(num)
        problems.append(f"מספר חופשי '{num}' ב: \"…{t[max(0, i - 25): i + 25].strip()}…\"")
    return problems


def _texts(r: InvestigationResult) -> list[tuple[str, str]]:
    items = [("alert_headline", r.alert_headline), ("probable_cause", r.probable_cause),
             ("urgency_reason", r.urgency_reason), ("summary_for_manager", r.summary_for_manager)]
    items += [(f"evidence[{i}].text", e.text) for i, e in enumerate(r.evidence)]
    items += [(f"technician_brief[{i}]", b.text) for i, b in enumerate(r.technician_brief)]
    if r.warranty_note:
        items.append(("warranty_note", r.warranty_note))
    return items


def _words(text: str) -> int:
    """Word count; a {metric_key} placeholder counts as one word."""
    return len(PLACEHOLDER.sub("X", text).split())


def _pydantic_errors(e: ValidationError) -> list[str]:
    return [f"מבנה: {'.'.join(str(p) for p in err['loc'])} — {err['msg']}" for err in e.errors()[:10]]


# ----------------------------------------------------------------------------- investigation
def validate_investigation(conn, raw: dict | None, *, request: dict, metrics: dict, floor: str,
                           tool_calls: list[str]) -> tuple[ValidationResult, InvestigationResult | None]:
    checks: dict[str, bool] = {}
    if raw is None:
        return ValidationResult(False, ["מבנה: לא נמצא בלוק JSON בתשובה הסופית"], {"structure": False}), None
    try:
        r = InvestigationResult.model_validate(raw)
    except ValidationError as e:
        return ValidationResult(False, _pydantic_errors(e), {"structure": False}), None

    errors: list[str] = []
    # 1. structure (beyond the schema)
    s_err = []
    if r.mode != request["mode"]:
        s_err.append(f"מבנה: mode='{r.mode}' אבל התבקש '{request['mode']}'")
    if r.inverter_id != request["inverter_id"]:
        s_err.append(f"מבנה: inverter_id='{r.inverter_id}' אבל החקירה על {request['inverter_id']}")
    checks["structure"] = not s_err
    errors += s_err

    # 2. entities + 3. citations
    e_err, c_err, allowed_dates, manual_literals = [], [], set(), set()
    if conn.execute("SELECT 1 FROM inverters WHERE id = ?", (r.inverter_id,)).fetchone() is None:
        e_err.append(f"ישות: ממיר {r.inverter_id} לא קיים")
    for i, ev in enumerate(r.evidence):
        dates = _record_dates(conn, ev.source_type, ev.source_id)
        if dates is None:
            e_err.append(f"ישות: ראיה {i}: {ev.source_type} '{ev.source_id}' לא קיים במאגר")
            continue
        allowed_dates |= dates
        for d in _dates_in(PLACEHOLDER.sub(" ", ev.text)):
            if not _date_ok(d, dates):
                c_err.append(f"ציטוט: ראיה {i} מזכירה {d}, אבל לרשומה {ev.source_id} אין תאריך כזה "
                             f"({', '.join(sorted(dates)) or 'אין תאריכים'})")
        if ev.source_type == "manual":
            body = conn.execute("SELECT body FROM manual_sections WHERE id = ?", (ev.source_id,)).fetchone()[0]
            manual_literals |= set(re.findall(r"\d+(?:[.,]\d+)?\s?°C|\d+(?:[.,]\d+)?", body))
    for lid in r.lessons_used:
        row = conn.execute("SELECT status FROM lessons WHERE id = ?", (lid,)).fetchone()
        if row is None or row["status"] != "active":
            e_err.append(f"ישות: לקח {lid} לא קיים או לא פעיל")
    checks["entities"], checks["citations"] = not e_err, not c_err
    errors += e_err + c_err

    # 4. urgency floor
    floor_ok = urgency.at_least(r.recommended_urgency, floor)
    checks["urgency_floor"] = floor_ok
    if not floor_ok:
        errors.append(f"דחיפות: '{r.recommended_urgency}' נמוכה מהרצפה '{floor}' — מותר להעלות, אסור להוריד")

    # 5. required tool
    used = "get_incident_history" in tool_calls
    checks["required_tool"] = used
    if not used:
        errors.append("כלי חובה: get_incident_history לא נקרא לפני האבחנה")

    # 7. technician brief: 3–5 items (first-time fix: specific, not a generic checklist)
    n = len(r.technician_brief)
    checks["technician_brief"] = BRIEF_MIN <= n <= BRIEF_MAX
    if not checks["technician_brief"]:
        errors.append(f"תדריך לטכנאי: {n} נקודות — נדרשות {BRIEF_MIN} עד {BRIEF_MAX}, רק מה שספציפי לתקלה הזו")

    # 6. numbers
    model_names = [row[0] for row in conn.execute("SELECT DISTINCT model_name FROM inverters")]
    n_err = []
    for name, text in _texts(r):
        n_err += [f"{name}: {p}" for p in _free_numbers(text, set(metrics), allowed_dates, manual_literals,
                                                         model_names)]
    checks["numbers"] = not n_err
    errors += n_err
    return ValidationResult(not errors, errors, checks), r


# ----------------------------------------------------------------------------- weekly
def validate_weekly(conn, raw: dict | None, *, metrics: dict) -> tuple[ValidationResult, WeeklyReport | None]:
    if raw is None:
        return ValidationResult(False, ["מבנה: לא נמצא בלוק JSON בתשובה הסופית"], {"structure": False}), None
    try:
        r = WeeklyReport.model_validate(raw)
    except ValidationError as e:
        return ValidationResult(False, _pydantic_errors(e), {"structure": False}), None
    errors, checks = [], {}

    keys = [s.key for s in r.sections]
    checks["structure"] = len(set(keys)) == 5
    if not checks["structure"]:
        errors.append(f"מבנה: נדרשות 5 רובריקות שונות, התקבלו {keys}")

    known_dates = {row[0][:10] for row in conn.execute(
        "SELECT detected_at FROM incidents UNION SELECT closed_at FROM incidents WHERE closed_at IS NOT NULL "
        "UNION SELECT date FROM cleaning_events UNION SELECT date FROM weather_daily "
        "UNION SELECT start_ts FROM curtailment_orders")}
    model_names = [row[0] for row in conn.execute("SELECT DISTINCT model_name FROM inverters")]
    texts = [(f"bottom_line[{i}]", t) for i, t in enumerate(r.bottom_line)]
    for s in r.sections:
        texts += [(f"{s.key}.summary_line", s.summary_line)] + [(f"{s.key}.points[{i}]", t)
                                                                for i, t in enumerate(s.points)]
        errors += [f"{s.key}.based_on_metrics: מדד לא קיים {k}" for k in s.based_on_metrics if k not in metrics]
    for i, pl in enumerate(r.proposed_lessons):
        texts += [(f"proposed_lessons[{i}].pattern", pl.pattern), (f"proposed_lessons[{i}].lesson", pl.lesson)]
    n_err = []
    for name, text in texts:
        n_err += [f"{name}: {p}" for p in _free_numbers(text, set(metrics), known_dates, set(), model_names)]
    checks["numbers"] = not n_err
    errors += n_err

    # length: the report must stay compact (developer, 2.12)
    len_err = []
    if len(r.bottom_line) != BOTTOM_LINE_POINTS:
        len_err.append(f"אורך: השורה התחתונה צריכה {BOTTOM_LINE_POINTS} נקודות, התקבלו {len(r.bottom_line)}")
    lo, hi = SECTION_POINTS
    for s in r.sections:
        if not lo <= len(s.points) <= hi:
            len_err.append(f"אורך: ברובריקה {s.key} {len(s.points)} נקודות — נדרשות {lo} עד {hi}")
        if _words(s.summary_line) > MAX_SUMMARY_WORDS:
            len_err.append(f"אורך: שורת הסיכום של {s.key} ארוכה מדי ({_words(s.summary_line)} מילים, עד {MAX_SUMMARY_WORDS})")
    for name, text in texts:
        if ".summary_line" not in name and _words(text) > MAX_POINT_WORDS:
            len_err.append(f"אורך: {name} — {_words(text)} מילים (עד {MAX_POINT_WORDS}). נקודה קצרה, לא פסקה")
    checks["length"] = not len_err
    errors += len_err

    l_err = []
    for i, pl in enumerate(r.proposed_lessons):
        causes = []
        for inc in pl.based_on:
            fb = conn.execute("SELECT was_correct, actual_cause FROM feedback WHERE incident_id = ?", (inc,)).fetchone()
            if conn.execute("SELECT 1 FROM incidents WHERE id = ?", (inc,)).fetchone() is None:
                l_err.append(f"לקח מוצע {i}: התקלה {inc} לא קיימת")
            elif fb is None or fb["was_correct"] != 0:
                l_err.append(f"לקח מוצע {i}: ל-{inc} אין משוב מתקן (הסוכן לא טעה שם)")
            else:
                causes.append(fb["actual_cause"])
        if len(set(causes)) > 1:
            l_err.append(f"לקח מוצע {i}: התיקונים לא מאותו סוג ({', '.join(sorted(set(causes)))})")
    checks["lessons"] = not l_err
    errors += l_err
    return ValidationResult(not errors, errors, checks), r


# ----------------------------------------------------------------------------- after validation
_SUFFIX = re.compile(r"([^\d\s.,]+)$")      # unit at the end of a formatted value: 'ימים', '₪', '%', 'MWh'
_PREFIX = re.compile(r"^([^\d\s.,]+)\s")    # unit word before the number: 'פי 5.0'


def substitute(text: str, metrics: dict) -> str:
    """Replace every {metric_key} with its formatted value (SPEC §10 'הצבת מספרים').
    The formatted value carries its unit, so a unit the agent repeated next to the key is dropped
    ('{days_to_breakeven} ימים' → '10 ימים', not '10 ימים ימים')."""
    out, pos = [], 0
    for m in PLACEHOLDER.finditer(text):
        if m.group(1) not in metrics:
            continue
        val = metrics_mod.fmt(metrics[m.group(1)])
        before, end = text[pos:m.start()], m.end()
        pre = _PREFIX.match(val)
        if pre:
            stripped = re.sub(r"\s*" + re.escape(pre.group(1)) + r"\s*$", "", before)
            if stripped != before:
                before = stripped + (" " if stripped and not stripped.endswith((" ", "(", "-")) else "")
        phrase = val.split(" ", 1)[1] if " " in val and val[0].isdigit() else None
        whole = re.match(r"\s*" + re.escape(phrase) + r"(?![\w%])", text[end:]) if phrase else None
        suf = _SUFFIX.search(val)
        if whole:                                   # multi-word unit repeated: "{x} ימי עבודה"
            end += whole.end()
        elif suf:
            dup = re.match(r"\s*" + re.escape(suf.group(1)) + r"(?![\w%])", text[end:])
            if dup:
                end += dup.end()
        out += [before, val]
        pos = end
    out.append(text[pos:])
    return "".join(out)


URGENCY_CODE = re.compile(r"[`'\"]?(?<![A-Za-z_])(now|next_business_day|planned_visit)(?![A-Za-z_])[`'\"]?")
URGENCY_HE = {"now": "עכשיו", "next_business_day": "יום העבודה הבא", "planned_visit": "ביקור מתוכנן"}


CODE_HE = {"sensor_mismatch": "אי-התאמה לחיישן", "hot_hours_drop": "ירידה בשעות החמות",
           "gradual_drop": "ירידה הדרגתית", "zero_output": "ייצור 0", "partial_drop": "ירידה חלקית",
           "insulation": "בידוד", "cooling": "קירור", "soiling": "אבק", "hardware": "חומרה", "comms": "תקשורת",
           "overtemp": "התחממות", "sensor": "חיישן", "grid": "רשת"}
CODE_RE = re.compile(r"(?<![A-Za-z_])(" + "|".join(sorted(CODE_HE, key=len, reverse=True)) + r")(?![A-Za-z_])")


def hebrew_urgency(text: str) -> str:
    """User-facing text always names urgency levels and fault/symptom codes in Hebrew, even if the agent
    wrote the code ('now', 'cooling', 'sensor_mismatch')."""
    text = URGENCY_CODE.sub(lambda m: URGENCY_HE[m.group(1)], text)
    return CODE_RE.sub(lambda m: CODE_HE[m.group(1)], text)


def render(obj, metrics: dict):
    """Deep-copy a validated result (pydantic model / dict / list / str) with metric values substituted
    and urgency codes in free text shown in Hebrew."""
    if hasattr(obj, "model_dump"):
        obj = obj.model_dump()
    if isinstance(obj, str):
        return hebrew_urgency(substitute(obj, metrics))
    if isinstance(obj, list):
        return [render(x, metrics) for x in obj]
    if isinstance(obj, dict):
        keep = ("source_id", "source_type", "key", "recommended_urgency", "mode", "fault_type", "confidence", "kind")
        return {k: (v if k in keep else render(v, metrics)) for k, v in obj.items()}
    return obj


def retry_message(errors: list[str]) -> str:
    return ("הבודק האוטומטי דחה את התשובה. תקן את כל הבעיות הבאות, ואז החזר את בלוק ה-JSON המלא מחדש "
            "(רק JSON):\n" + "\n".join(f"- {e}" for e in errors) +
            "\nתזכורת: מספרים רק כ-{metric_key} מתוך רשימת המדדים; תאריכים רק של רשומות שציטטת.")


def dumps(v: ValidationResult) -> str:
    return json.dumps(v.to_dict(), ensure_ascii=False)
