"""Watchlist (SPEC §7.4): partial drops that no rule explains, tracked until they cost enough to investigate.

Recomputed from the scan on every step (deterministic, no hidden state):
- an episode = consecutive calendar days with a sustained partial drop; a whole day without it ends the episode;
- if the last episode ended more than a day ago → reset (it was noise);
- cumulative loss >= WATCHLIST_AGENT_TRIGGER_ILS → 'triggered' (once) → the investigation agent runs.
"""
from __future__ import annotations

import pandas as pd

import config
from core.scanner import Scan


def _episode(rows: pd.DataFrame, now: str) -> pd.DataFrame | None:
    """Flagged rows of the latest episode, or None if it already ended (reset)."""
    if rows.empty:
        return None
    days = pd.to_datetime(sorted(set(rows.ts.str[:10])))
    if (pd.Timestamp(now[:10]) - days[-1]).days > 1:
        return None
    start = days[-1]
    for d in reversed(days[:-1]):
        if (start - d).days > 1:
            break
        start = d
    return rows[rows.ts >= start.strftime("%Y-%m-%d")]


def update(conn, scan: Scan, candidates: list[str]) -> list[dict]:
    """Update the watchlist table. `candidates` = inverters the rules sent to the watchlist this step.
    Returns events: {'event': 'entered'|'updated'|'triggered'|'reset', ...row}."""
    f = scan.frame
    existing = {r["inverter_id"]: dict(r) for r in conn.execute("SELECT * FROM watchlist")}
    events = []
    for inv in sorted(set(candidates) | set(existing)):
        ep = _episode(f[(f.inverter_id == inv) & f.sustained], scan.now)
        prev = existing.get(inv)
        if ep is None:
            if prev:
                conn.execute("DELETE FROM watchlist WHERE inverter_id = ?", (inv,))
                events.append(dict(event="reset", **prev))
            continue
        loss = float(ep.loss_ils.sum())
        state = "triggered" if (prev and prev["state"] == "triggered") or loss >= config.WATCHLIST_AGENT_TRIGGER_ILS \
            else "watching"
        row = dict(inverter_id=inv, symptom="hot_hours_drop" if _hot_hours_only(ep) else "partial_drop",
                   since_ts=ep.ts.min(), days_seen=int(ep.ts.str[:10].nunique()),
                   cumulative_loss_ils=round(loss, 1), last_seen_ts=ep.ts.max(), state=state)
        conn.execute("INSERT OR REPLACE INTO watchlist VALUES (:inverter_id,:symptom,:since_ts,:days_seen,"
                     ":cumulative_loss_ils,:last_seen_ts,:state)", row)
        if not prev:
            event = "triggered" if state == "triggered" else "entered"
        else:
            event = "triggered" if state == "triggered" and prev["state"] != "triggered" else "updated"
        row["deviation_pct"] = float(ep.dev_peer.median() * 100)
        events.append(dict(event=event, **row))
    return events


def _hot_hours_only(ep: pd.DataFrame) -> bool:
    """Structured symptom tag: the drop only shows when modules are hot (SPEC §5.2 'hot_hours_drop')."""
    return bool(ep.module.min() >= config.HOT_MODULE_TEMP_C)


def rows(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM watchlist ORDER BY cumulative_loss_ils DESC")]
