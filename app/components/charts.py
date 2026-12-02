"""Plotly charts for the demo tab (SPEC §12), on the dark surface of the active design set.
Palette from the dataviz reference (dark steps): focus inverter = series-1 blue, same-model median =
light grey dashed, other inverters = thin dim grey (context), loss area = translucent orange."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

import config
from app.theme import current
from core.db import connect

FOCUS = "#338ced"
MEDIAN = "#b5b5c0"
CONTEXT = "rgba(142,160,189,0.16)"     # faint, behind everything
LOSS_FILL = "rgba(231,102,36,0.62)"
CAP = "#9ca3af"


def day_frame(start: str, now: str) -> pd.DataFrame:
    with connect(config.WORKING_DB, read_only=True) as conn:
        r = pd.read_sql("SELECT r.ts, r.inverter_id, r.ac_kw, i.model FROM readings r JOIN inverters i "
                        "ON i.id = r.inverter_id WHERE r.ts >= ? AND r.ts <= ?", conn, params=(start, now))
    r["ts"] = pd.to_datetime(r.ts)
    return r


def production_chart(now: str, focus: str | None, days: int = 1, shade_loss: bool = False, context: bool = True,
                     cap_kw: float | None = None, cap_window: tuple[str, str] | None = None,
                     height: int = 330, hours: tuple[int, int] = (5, 20), zoom: bool = False) -> go.Figure:
    """Production of every inverter today (or the last `days` days) up to `now`.
    zoom=True: y axis does not start at 0, so a few-percent dip (scenario 3) is visible."""
    t = current()
    start = (pd.Timestamp(now).normalize() - pd.Timedelta(days=days - 1)).strftime("%Y-%m-%d 05:00")
    r = day_frame(start, now)
    r = r[(r.ts.dt.hour >= hours[0]) & (r.ts.dt.hour < hours[1])]
    wide = r.pivot(index="ts", columns="inverter_id", values="ac_kw")
    if days > 1:                       # break the line overnight instead of drawing across it
        full = pd.date_range(wide.index.min(), wide.index.max(), freq="15min")
        wide = wide.reindex(full)
    fig = go.Figure()
    if context:
        others = [c for c in wide.columns if c != focus]
        for i, inv in enumerate(others):
            fig.add_trace(go.Scatter(x=wide.index, y=wide[inv], mode="lines", line=dict(color=CONTEXT, width=0.8),
                                     name="שאר הממירים", legendgroup="others", showlegend=i == 0, hoverinfo="skip"))
    if focus:
        model = r[r.inverter_id == focus].model.iloc[0]
        peers = [c for c in wide.columns if c != focus and r[r.inverter_id == c].model.iloc[0] == model]
        med = wide[peers].median(axis=1, skipna=False)
        if shade_loss:
            # Loss area = where the focus inverter is below its model median, drawn as one closed shape per
            # day — a single fill across the night gaps would smear triangles between days.
            gap = pd.DataFrame({"med": med, "inv": wide[focus]}).dropna()
            for i, (_, day) in enumerate(gap.groupby(gap.index.date)):
                low = day[["med", "inv"]].min(axis=1)
                fig.add_trace(go.Scatter(x=list(day.index) + list(day.index[::-1]),
                                         y=list(day.med) + list(low[::-1]), fill="toself", fillcolor=LOSS_FILL,
                                         line=dict(width=0), mode="lines", hoverinfo="skip",
                                         name="הפסד מול החציון", legendgroup="loss", showlegend=i == 0))
        fig.add_trace(go.Scatter(x=wide.index, y=med, mode="lines", name=f"חציון דגם {model}",
                                 line=dict(color=MEDIAN, width=2, dash="dash"), connectgaps=False,
                                 hovertemplate="%{y:,.0f} kW<extra>חציון הדגם</extra>"))
        fig.add_trace(go.Scatter(x=wide.index, y=wide[focus], mode="lines", name=focus, connectgaps=False,
                                 showlegend=False,      # named on hover; the colour already sets it apart
                                 line=dict(color=FOCUS, width=2.5),
                                 hovertemplate="%{y:,.0f} kW<extra>" + focus + "</extra>"))
    if cap_kw and cap_window:
        fig.add_trace(go.Scatter(x=[pd.Timestamp(cap_window[0]), pd.Timestamp(cap_window[1])], y=[cap_kw, cap_kw],
                                 mode="lines", name="תקרת ההגבלה", line=dict(color=CAP, width=2, dash="dot")))
    fig.add_vline(x=pd.Timestamp(now), line=dict(color=t["muted"], width=1, dash="dot"))
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=10, b=10), template="plotly_dark", hovermode="x unified",
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color=t["muted"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, font=dict(color=t["text"])),
        yaxis=dict(title="kW", gridcolor=t["border"], zerolinecolor=t["border"],
                   rangemode="normal" if zoom else "tozero"),
        xaxis=dict(gridcolor=t["border"], tickformat="%H:%M\n%d.%m" if days > 1 else "%H:%M",
                   rangebreaks=[dict(bounds=[hours[1], hours[0]], pattern="hour")] if days > 1 else None),
        hoverlabel=dict(bgcolor=t["card2"], bordercolor=t["border"], font=dict(color=t["text"])),
    )
    return fig
