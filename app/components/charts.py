"""Plotly charts for the demo tab (SPEC §12). Palette from the dataviz reference instance:
focus inverter = series-1 blue, same-model median = dark grey dashed, other inverters = thin light grey
(context only), loss area between median and focus = light orange (scenario 3)."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

import config
from core.db import connect

FOCUS = "#257de0"
MEDIAN = "#666666"
CONTEXT = "#d4d4d4"
LOSS_FILL = "rgba(244,114,48,0.28)"     # series-2 orange, translucent
CAP = "#8a8a8a"
GRID = "#e7e7e7"


def day_frame(start: str, now: str) -> pd.DataFrame:
    with connect(config.WORKING_DB, read_only=True) as conn:
        r = pd.read_sql("SELECT r.ts, r.inverter_id, r.ac_kw, i.model FROM readings r JOIN inverters i "
                        "ON i.id = r.inverter_id WHERE r.ts >= ? AND r.ts <= ?", conn, params=(start, now))
    r["ts"] = pd.to_datetime(r.ts)
    return r


def production_chart(now: str, focus: str | None, days: int = 1, shade_loss: bool = False,
                     cap_kw: float | None = None, cap_window: tuple[str, str] | None = None) -> go.Figure:
    """Production of every inverter today (or the last `days` days) up to `now`."""
    start = (pd.Timestamp(now).normalize() - pd.Timedelta(days=days - 1)).strftime("%Y-%m-%d 05:00")
    r = day_frame(start, now)
    r = r[(r.ts.dt.hour >= 5) & (r.ts.dt.hour < 20)]
    wide = r.pivot(index="ts", columns="inverter_id", values="ac_kw")
    fig = go.Figure()
    others = [c for c in wide.columns if c != focus]
    for i, inv in enumerate(others):
        fig.add_trace(go.Scatter(x=wide.index, y=wide[inv], mode="lines", line=dict(color=CONTEXT, width=1),
                                 name="שאר הממירים", legendgroup="others", showlegend=i == 0, hoverinfo="skip"))
    if focus:
        model = r[r.inverter_id == focus].model.iloc[0]
        peers = [c for c in wide.columns if c != focus and r[r.inverter_id == c].model.iloc[0] == model]
        med = wide[peers].median(axis=1)
        fig.add_trace(go.Scatter(x=wide.index, y=med, mode="lines", name=f"חציון דגם {model}",
                                 line=dict(color=MEDIAN, width=2, dash="dash"),
                                 hovertemplate="%{y:,.0f} kW<extra>חציון הדגם</extra>"))
        fig.add_trace(go.Scatter(x=wide.index, y=wide[focus], mode="lines", name=focus,
                                 line=dict(color=FOCUS, width=2.5),
                                 fill="tonexty" if shade_loss else None, fillcolor=LOSS_FILL,
                                 hovertemplate="%{y:,.0f} kW<extra>" + focus + "</extra>"))
    if cap_kw and cap_window:
        fig.add_trace(go.Scatter(x=[pd.Timestamp(cap_window[0]), pd.Timestamp(cap_window[1])], y=[cap_kw, cap_kw],
                                 mode="lines", name="תקרת ההגבלה", line=dict(color=CAP, width=2, dash="dot")))
    fig.add_vline(x=pd.Timestamp(now), line=dict(color="#c2c2c2", width=1, dash="dot"))
    fig.update_layout(
        height=330, margin=dict(l=10, r=10, t=10, b=10), template="plotly_white", hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        yaxis=dict(title="kW", gridcolor=GRID, rangemode="tozero"),
        xaxis=dict(gridcolor=GRID, tickformat="%H:%M\n%d.%m" if days > 1 else "%H:%M"),
    )
    return fig
