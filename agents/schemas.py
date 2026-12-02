"""Structured agent outputs (SPEC §9.1, §9.2). Code validates these before anything is shown or saved."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceType = Literal["incident", "manual", "weather", "cleaning", "lesson", "readings", "inverter_info",
                     "curtailment"]
Urgency = Literal["now", "next_business_day", "planned_visit"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Strict):
    text: str = Field(description="Hebrew. Numbers only as {metric_key}.")
    source_type: SourceType
    source_id: str = Field(description="'INC-0024' / 'A-THERMAL' / '2026-07-15' / 'L-01' / 'INV-07' ...")


class BriefItem(_Strict):
    kind: Literal["bring", "check"] = Field(description="bring = equipment/part to bring; check = what to check first")
    text: str = Field(description="Specific to THIS fault: what and where. No generic safety/boilerplate.")


BRIEF_MIN, BRIEF_MAX = 3, 5


class InvestigationResult(_Strict):
    """Three audiences: the manager's alert (alert_headline), the manager's report, the technician's brief."""
    mode: Literal["briefing", "investigation"]
    inverter_id: str
    # --- project manager: alert + report
    alert_headline: str = Field(description="One short line for the phone/email alert: what happened.")
    probable_cause: str
    fault_type: Literal["insulation", "cooling", "soiling", "sensor", "grid", "comms", "hardware", "unknown"]
    confidence: Literal["low", "medium", "high"]
    evidence: list[Evidence] = Field(min_length=2, max_length=6)
    recommended_urgency: Urgency
    urgency_reason: str
    warranty_note: str | None
    lessons_used: list[str]
    summary_for_manager: str
    # --- technician: first-time fix
    technician_brief: list[BriefItem] = Field(description="3-5 items: what to bring and what to check first, where.")


# Compact weekly report (developer, 2.12): short points, no paragraphs. Lengths are checked by the validator.
BOTTOM_LINE_POINTS = 3
SECTION_POINTS = (2, 3)
MAX_POINT_WORDS = 18          # "about 15 words" + a small tolerance; {metric_key} counts as one word
MAX_SUMMARY_WORDS = 14


class Section(_Strict):
    key: Literal["plan", "faults", "cleaning", "degradation", "system"]
    summary_line: str = Field(description="One short line shown on the collapsed section.")
    points: list[str] = Field(description="2-3 short points, ~15 words each. No paragraphs.")
    based_on_metrics: list[str]


class ProposedLesson(_Strict):
    pattern: str
    lesson: str
    based_on: list[str] = Field(min_length=2)


class WeeklyReport(_Strict):
    bottom_line: list[str] = Field(description="Exactly 3 short points: the most important things this week.")
    sections: list[Section] = Field(min_length=5, max_length=5)
    proposed_lessons: list[ProposedLesson]
