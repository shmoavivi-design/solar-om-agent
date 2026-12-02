"""The 22-inverter status grid. Custom HTML because Streamlit has no native status-tile grid. Full, bright
status fills (readable on a shared screen); every tile also carries a text label — colour is never the
only cue. Status colours are the same in every design set."""
from __future__ import annotations

import html

import streamlit as st

from app.theme import STATUS, current

LABEL = {"ok": "תקין", "watch": "במעקב", "fault": "תקלה", "curtailed": "הגבלה"}


def render(tiles: dict[str, dict]) -> None:
    t = current()
    css = f"""<style>
.inv-grid {{display:grid; grid-template-columns:repeat(11, minmax(0,1fr)); gap:8px; direction:rtl;}}
.inv-tile {{border-radius:12px; padding:8px 8px 7px; min-height:64px; box-shadow:0 0 0 1px {t['border']} inset;}}
.inv-tile .id {{font-weight:800; font-size:1.05rem; letter-spacing:.2px;}}
.inv-tile .model {{font-size:.72rem; font-weight:600; opacity:.75; margin-inline-start:5px;}}
.inv-tile .lbl {{font-size:.8rem; font-weight:600; margin-top:3px; white-space:nowrap; overflow:hidden;
                 text-overflow:ellipsis;}}
</style>"""
    cells = []
    for inv, tile in tiles.items():
        s = STATUS[tile["state"]]
        model = "A" if int(inv.split("-")[1]) <= 12 else "B"
        label = html.escape(tile.get("label") or LABEL[tile["state"]])
        cells.append(f'<div class="inv-tile" style="background:{s["fill"]}; color:{s["text"]}" '
                     f'title="{inv}: {label}"><span class="id">{inv[4:]}</span><span class="model">{model}</span>'
                     f'<div class="lbl">{label}</div></div>')
    st.html(css + '<div class="inv-grid">' + "".join(cells) + "</div>")
    legend = " · ".join(f":{c}-badge[{lbl}]" for c, lbl in
                        [("green", "תקין"), ("yellow", "במעקב"), ("red", "תקלה"), ("gray", "הגבלת רשת")])
    st.caption(f"מקרא: {legend} · המספר = מזהה הממיר, האות = הדגם")
