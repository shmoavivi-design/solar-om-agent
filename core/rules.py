"""Known-pattern rules (SPEC §7.3). Each case says whether an agent is needed and in which mode.

| rule | diagnosis       | agent                              |
| R1   | inverter_trip   | yes — 'briefing' (cause known; prepare the technician) |
| R2   | curtailment     | no                                 |
| R3   | clouds          | no                                 |
| R4   | site_level      | yes — 'briefing'                   |
| R5   | soiling         | no — the peer scanner cannot see it (all inverters are equally dirty);
|      |                 | it is measured site-wide in the weekly metrics (stage 6) |
| —    | unknown         | yes — 'investigation', only after the watchlist loss threshold |
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.filters import FilterResult


@dataclass
class Case:
    rule: str                     # 'R1'..'R4' or 'WATCH'
    diagnosis: str
    inverter_id: str | None
    agent_mode: str | None        # 'briefing' | 'investigation' | None
    error_code: str | None = None
    since: str | None = None
    loss_ils_per_hour: float = 0.0
    details: dict = field(default_factory=dict)


def apply(fr: FilterResult) -> list[Case]:
    if fr.site_cause == "curtailment":
        return [Case("R2", "curtailment", None, None, details=dict(order=fr.curtailment_order))]
    if fr.site_cause == "clouds":
        return [Case("R3", "clouds", None, None)]
    if fr.site_cause == "site_level":
        return [Case("R4", "site_level", None, "briefing")]
    if fr.sensor_cluster:
        return [Case("L-02", "sensor", None, None, details=dict(inverters=fr.sensor_cluster))]

    cases = [Case("R1", "inverter_trip", t["inverter_id"], "briefing", error_code=t["error_code"],
                  since=t["since"], loss_ils_per_hour=t["loss_ils_per_hour"]) for t in fr.trips]
    # Partial drop on a single inverter: no rule matches → watchlist (agent only past the loss threshold).
    cases += [Case("WATCH", "unknown", inv, None) for inv in fr.partial]
    return cases
