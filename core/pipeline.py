"""One demo step: scan → filter → rules → urgency → watchlist, with every stage written to audit_log.

The UI calls `step(conn, now, prev_now)` at each checkpoint and renders the StepResult.
Agents are NOT run here: the result lists `agent_requests`, and the caller runs the agent (stage 3).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import pandas as pd

import config
from core import audit, filters, rules, scanner, urgency, watchlist

TRIGGER = config.WATCHLIST_AGENT_TRIGGER_ILS


@dataclass
class StepResult:
    now: str
    tiles: dict[str, dict]                       # inverter_id → {state: ok|watch|fault|curtailed, label}
    alerts: list[dict] = field(default_factory=list)          # {level: red|blue|yellow|gray|green, text}
    cases: list[dict] = field(default_factory=list)           # rule cases with urgency floor
    watchlist: list[dict] = field(default_factory=list)
    agent_requests: list[dict] = field(default_factory=list)  # {mode, inverter_id, rule, floor, ...}
    summaries: list[dict] = field(default_factory=list)       # e.g. ended curtailment: lost MWh / ₪


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def step(conn, now: str, prev_now: str | None = None) -> StepResult:
    t0 = time.perf_counter()
    sc = scanner.scan(conn, now)
    latest = sc.frame[sc.frame.ts == sc.latest_ts]
    audit.log(conn, now, "scanner", "scan", dict(
        window_start=sc.frame.ts.min(), window_end=sc.latest_ts,
        irradiance_wm2=float(latest.irr.iloc[0]),
        site_fraction_below_model=round(float(sc.site.loc[sc.latest_ts].frac_site_dev), 3),
        zero_output=sorted(latest[latest.zero].inverter_id),
        partial_last_hour=sorted(set(scanner.last_hour(sc).query("sustained").inverter_id)),
    ), duration_ms=_ms(t0))

    t0 = time.perf_counter()
    fr = filters.classify(conn, sc)
    audit.log(conn, now, "filter", fr.site_cause or ("sensor_cluster" if fr.sensor_cluster else "per_inverter"),
              dict(reasoning=fr.reasoning, order=fr.curtailment_order), duration_ms=_ms(t0))

    cases = rules.apply(fr)
    res = StepResult(now=now, tiles={inv: dict(state="ok", label="") for inv in sorted(sc.frame.inverter_id.unique())})

    for c in cases:
        if c.rule == "WATCH":
            continue
        lvl, why = urgency.floor(conn, c, now) if c.agent_mode or c.rule == "R1" else (None, [])
        audit.log(conn, now, "rules", c.rule, dict(diagnosis=c.diagnosis, inverter_id=c.inverter_id,
                                                   error_code=c.error_code, agent_mode=c.agent_mode,
                                                   agent=bool(c.agent_mode)))
        if lvl:
            audit.log(conn, now, "urgency", "floor", dict(inverter_id=c.inverter_id, floor=lvl, reasons=why))
        res.cases.append(dict(rule=c.rule, diagnosis=c.diagnosis, inverter_id=c.inverter_id,
                              error_code=c.error_code, since=c.since, urgency_floor=lvl, urgency_reasons=why,
                              loss_ils_per_hour=c.loss_ils_per_hour, agent_mode=c.agent_mode))
        if c.agent_mode:
            res.agent_requests.append(dict(mode=c.agent_mode, inverter_id=c.inverter_id, rule=c.rule,
                                           diagnosis=c.diagnosis, error_code=c.error_code, urgency_floor=lvl,
                                           since=c.since))
        _present_case(res, c, lvl)

    # Watchlist: partial drops no rule explains (rule 'WATCH'), plus re-evaluation of existing entries.
    t0 = time.perf_counter()
    events = watchlist.update(conn, sc, [c.inverter_id for c in cases if c.rule == "WATCH"])
    for e in events:
        audit.log(conn, now, "watchlist", e["event"], e, duration_ms=_ms(t0))
        if e["event"] == "entered":
            res.alerts.append(dict(level="yellow", text=f"{e['inverter_id']} נכנס למעקב: ירידה חלקית של כ-"
                                   f"{e['deviation_pct']:.0f}% מול ממירים מאותו דגם. אף כלל לא מסביר אותה."))
        if e["event"] == "triggered":
            case = rules.Case("WATCH", "unknown", e["inverter_id"], "investigation")
            lvl, why = urgency.floor(conn, case, now)
            audit.log(conn, now, "urgency", "floor", dict(inverter_id=e["inverter_id"], floor=lvl, reasons=why))
            res.agent_requests.append(dict(mode="investigation", inverter_id=e["inverter_id"], rule="WATCH",
                                           diagnosis="unknown", symptom=e["symptom"], urgency_floor=lvl,
                                           cumulative_loss_ils=e["cumulative_loss_ils"], since_ts=e["since_ts"],
                                           days_seen=e["days_seen"]))
            res.alerts.append(dict(level="yellow", text=f"{e['inverter_id']}: ההפסד המצטבר עבר את סף החקירה "
                                   f"({TRIGGER:,} ₪) — מופעל סוכן חקירה."))
    res.watchlist = watchlist.rows(conn)
    for w in res.watchlist:
        if res.tiles[w["inverter_id"]]["state"] == "ok":
            res.tiles[w["inverter_id"]] = dict(state="watch",
                                               label=f"הפסד {w['cumulative_loss_ils']:,.0f}/{TRIGGER:,} ₪")

    # Curtailment orders that ended since the previous step → energy not produced (for the weekly report).
    after = prev_now or (pd.Timestamp(now) - pd.Timedelta(hours=1)).strftime(scanner.TS_FMT)
    for order in filters.orders_ended(conn, after, now):
        s = filters.order_summary(conn, sc, order)
        audit.log(conn, now, "rules", "curtailment_ended", s)
        res.summaries.append(s)
        res.alerts.append(dict(level="green", text=f"ההגבלה הסתיימה. אנרגיה שלא יוצרה: {s['lost_mwh']:.1f} MWh "
                               f"≈ {s['lost_ils']:,.0f} ₪ — נרשם לדוח השבועי."))
    conn.commit()
    return res


def _present_case(res: StepResult, c: rules.Case, lvl: str | None) -> None:
    if c.rule == "R1":
        res.tiles[c.inverter_id] = dict(state="fault", label=c.error_code or "ייצור 0")
        code = f" (קוד {c.error_code})" if c.error_code else ""
        res.alerts.append(dict(level="red", text=f"{urgency.LABELS_HE[lvl]}: {c.inverter_id} הפסיק לייצר "
                               f"מ-{c.since[11:]}{code}. כלל R1 — ממיר נפל."))
    elif c.rule == "R2":
        o = c.details["order"]
        for t in res.tiles.values():
            t.update(state="curtailed", label="הגבלה")
        res.alerts.append(dict(level="blue", text=f"הגבלת רשת פעילה {o['start_ts'][11:]}–{o['end_ts'][11:]} "
                               f"(תקרה {o['limit_pct']:.0f}%). לא תקלה — הסוכן לא הופעל."))
    elif c.rule == "R3":
        res.alerts.append(dict(level="gray", text="ירידה בכל האתר יחד עם הקרינה — מזג אוויר, לא תקלה. נרשם ביומן."))
    elif c.rule == "R4":
        for t in res.tiles.values():
            t.update(state="fault", label="אתר")
        res.alerts.append(dict(level="red", text="עכשיו: כל האתר מתחת לצפוי, הקרינה תקינה ואין הוראת הגבלה. "
                               "לבדוק שנאי/מפסק, תקלה ברשת או תקשורת."))
    elif c.rule == "L-02":
        res.alerts.append(dict(level="yellow", text=f"{', '.join(c.details['inverters'])} חורגים יחד — "
                               "לפי לקח L-02 לבדוק קודם את חיישן הקרינה."))
