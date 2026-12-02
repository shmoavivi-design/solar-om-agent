"""The 22-inverter status grid. Custom HTML because Streamlit has no native status-tile grid; every
state carries a text label as well as a colour (colour is never the only cue)."""
from __future__ import annotations

import html

import streamlit as st

# Status palette (dataviz reference): good / warning / critical, plus neutral grey for curtailment.
STYLE = {
    "ok":        ("#0aac23", "#eaf7ec", "תקין"),
    "watch":     ("#d28e05", "#fff6dc", "במעקב"),
    "fault":     ("#dc3c3d", "#fdeaea", "תקלה"),
    "curtailed": ("#8a8a8a", "#efefef", "הגבלה"),
}

CSS = """
<style>
.inv-grid {display:grid; grid-template-columns:repeat(11, minmax(0,1fr)); gap:6px; direction:rtl;}
.inv-tile {border-radius:6px; border:1px solid; border-inline-start-width:5px; padding:6px 6px 5px;
           font-size:0.78rem; line-height:1.25; min-height:58px;}
.inv-tile .id {font-weight:700; font-size:0.86rem; color:#191919;}
.inv-tile .model {color:#666; font-size:0.7rem; margin-inline-start:4px;}
.inv-tile .lbl {color:#191919; margin-top:3px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;}
</style>
"""


def render(tiles: dict[str, dict]) -> None:
    cells = []
    for inv, t in tiles.items():
        color, bg, default_label = STYLE[t["state"]]
        model = "A" if int(inv.split("-")[1]) <= 12 else "B"
        label = html.escape(t.get("label") or default_label)
        cells.append(f'<div class="inv-tile" style="border-color:{color}; background:{bg}" title="{inv}: {label}">'
                     f'<span class="id">{inv[4:]}</span><span class="model">{model}</span>'
                     f'<div class="lbl">{label}</div></div>')
    st.html(CSS + '<div class="inv-grid">' + "".join(cells) + "</div>")
    legend = " · ".join(f":{c}-badge[{lbl}]" for c, lbl in
                        [("green", "תקין"), ("orange", "במעקב"), ("red", "תקלה"), ("gray", "הגבלת רשת")])
    st.caption(f"מקרא: {legend} · המספר = מזהה הממיר, האות = הדגם")
