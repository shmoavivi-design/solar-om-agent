"""Human actions on agent results (SPEC §1.5, §11): approving a dispatch opens an incident with the
briefing attached; feedback ("was the agent right?") is stored for the weekly report and future
investigations; the project manager's note on an event; approving / rejecting a lesson the weekly agent
proposed. Code writes — only after a person clicked."""
from __future__ import annotations

import json
from datetime import datetime

from core import audit


def next_id(conn) -> str:
    n = max(int(r[0].split("-")[1]) for r in conn.execute("SELECT id FROM incidents"))
    return f"INC-{n + 1:04d}"


def approve_dispatch(conn, view: dict, now: str, note: str | None = None) -> str:
    """Open an incident from a validated agent result (status 'dispatched')."""
    req, r = view["request"], view["rendered"]
    inc_id = next_id(conn)
    symptom = "zero_output" if req["mode"] == "briefing" else req.get("symptom", "partial_drop")
    conn.execute(
        "INSERT INTO incidents (id, inverter_id, detected_at, detected_by, symptom, fault_type, urgency, status, "
        "dispatched_at, error_code, loss_ils, briefing_json, manager_notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (inc_id, req["inverter_id"], req.get("since") or req.get("since_ts") or now,
         "rule" if req["mode"] == "briefing" else "agent", symptom, r["fault_type"], r["recommended_urgency"],
         "dispatched", now, req.get("error_code"), view["metrics"].get("cumulative_loss_ils", view["metrics"].get(
             "loss_so_far_ils", {})).get("value"), json.dumps(r, ensure_ascii=False), note or None))
    audit.log(conn, now, "human", "approve_dispatch", dict(
        incident_id=inc_id, inverter_id=req["inverter_id"], urgency=r["recommended_urgency"],
        floor=req.get("urgency_floor"), source=view.get("source")), incident_id=inc_id)
    conn.commit()
    return inc_id


def record_feedback(conn, incident_id: str, agent_diagnosis: str, was_correct: bool, actual_cause: str | None,
                    comment: str | None, now: str) -> str:
    fb_id = f"FB-{conn.execute('SELECT COUNT(*) FROM feedback').fetchone()[0] + 1:03d}"
    conn.execute("INSERT INTO feedback VALUES (?,?,?,?,?,?,?)",
                 (fb_id, incident_id, now[:10], agent_diagnosis, int(was_correct),
                  actual_cause or agent_diagnosis, comment))
    audit.log(conn, now, "human", "feedback", dict(feedback_id=fb_id, was_correct=was_correct,
                                                    actual_cause=actual_cause, comment=comment,
                                                    wall=datetime.now().isoformat(timespec="seconds")),
              incident_id=incident_id)
    conn.commit()
    return fb_id


def save_note(conn, inverter_id: str, incident_id: str | None, text: str, now: str) -> None:
    """The project manager's note on the current event (e.g. why it is delayed). Before a dispatch was approved
    there is no incident row yet: the note is logged now and attached to the incident when it is opened."""
    if incident_id:
        conn.execute("UPDATE incidents SET manager_notes = ? WHERE id = ?", (text, incident_id))
    audit.log(conn, now, "human", "note", dict(inverter_id=inverter_id, text=text), incident_id=incident_id)
    conn.commit()


def decide_lesson(conn, proposed: dict, approve: bool, now: str) -> str:
    """A person approved or rejected a lesson the weekly agent proposed. Approved → 'active': the next
    investigations read it (get_lessons) and code filters may use it. Rejected → kept as 'rejected'."""
    n = max(int(r[0].split("-")[1]) for r in conn.execute("SELECT id FROM lessons"))
    lesson_id = f"L-{n + 1:02d}"
    status = "active" if approve else "rejected"
    conn.execute("INSERT INTO lessons VALUES (?,?,?,?,?,?,?)",
                 (lesson_id, proposed["pattern"], proposed["lesson"], json.dumps(proposed["based_on"]), status,
                  now[:10], now[:10] if approve else None))
    audit.log(conn, now, "human", "approve_lesson" if approve else "reject_lesson",
              dict(lesson_id=lesson_id, based_on=proposed["based_on"]))
    conn.commit()
    return lesson_id


def lesson_decision(conn, based_on: list[str]) -> tuple[str, str] | None:
    """(lesson id, status) if a person already decided on a proposed lesson with these sources."""
    for r in conn.execute("SELECT id, status, based_on FROM lessons"):
        if sorted(json.loads(r["based_on"])) == sorted(based_on):
            return r["id"], r["status"]
    return None
