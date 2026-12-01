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


class InvestigationResult(_Strict):
    mode: Literal["briefing", "investigation"]
    inverter_id: str
    probable_cause: str
    fault_type: Literal["insulation", "cooling", "soiling", "sensor", "grid", "comms", "hardware", "unknown"]
    confidence: Literal["low", "medium", "high"]
    evidence: list[Evidence] = Field(min_length=2, max_length=6)
    recommended_urgency: Urgency
    urgency_reason: str
    field_checklist: list[str]
    warranty_note: str | None
    lessons_used: list[str]
    summary_for_manager: str


class Section(_Strict):
    key: Literal["plan", "faults", "cleaning", "degradation", "system"]
    assessment: str
    recommendations: list[str]
    based_on_metrics: list[str]


class ProposedLesson(_Strict):
    pattern: str
    lesson: str
    based_on: list[str] = Field(min_length=2)


class WeeklyReport(_Strict):
    headline: str
    sections: list[Section] = Field(min_length=5, max_length=5)
    proposed_lessons: list[ProposedLesson]
