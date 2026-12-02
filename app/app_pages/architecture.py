"""'Architecture and order of work' tab (final round, 2.12): one page, no scrolling. Four cards, right to left with
arrows — understanding needs → mapping → infrastructure → building the app — each with a title, short tags and
an "in this project" line; under them a small flow (data → code → agent → validator → human) next to a box with
the app's two agents, and the simulation line. Custom HTML: a compact fixed layout Streamlit has no element for."""
import html

import streamlit as st

from app.theme import current

t = current()
# grey = code, turquoise = AI — the same colour language as the demo
AI, CODE, DATA, HUMAN = t["accent"], "#9ca3af", "#64748b", "#a78bfa"

STAGES = [
    ("1", "הבנת צרכים", [
        ("צרכנים", ["מנהל פרויקט · שגרה", "ראש מחלקה · בקרה", "טכנאי · ביצוע"]),
        ("צרכים", ["זיהוי", "הבחנה תקלה/לא-תקלה", "חקירה", "תעדוף", "תדריך לטכנאי", "ניקוי", "בלאי ואחריות",
                   "מעקב מול תכנון", "הסלמה", "דיווח"]),
    ], "כל צרכן מקבל תוצר משלו: התראה ודוח לפרויקטור, התראת חריגה ודוח שבועי לראש המחלקה, תדריך לטכנאי.", []),
    ("2", "מיפוי", [
        ("מערכות", ["ניטור", "CMMS", "נכסים"]),
        ("מידע חיצוני", ["מזג אוויר", "רשת"]),
    ], "ייצור, תקלות והערות טכנאים, מדריך יצרן, ניקויים, פרטי ממיר ואחריות, מזג אוויר, הוראות הגבלה, לקחים.", []),
    ("3", "תשתית", [
        ("", ["MCP", "כלים מוגדרים לקריאה בלבד", "ייתכן שקיים מחבר", "ייתכן שצריך לבנות אותו"]),
    ], "שרת MCP אחד עם 9 כלי קריאה. לסוכן אין דרך לכתוב, לשנות או לשלוח.", []),
    ("4", "בניית האפליקציה", [
        ("", ["קוד מול סוכן", "בודק אחרי הסוכן", "מה מותר לבד ומה דורש אישור אדם", "יומן ביקורת", "לקחים"]),
    ], "הקוד מזהה ומחשב כל מספר, הסוכן חוקר וכותב, הבודק מאמת, ואדם מאשר כל שליחת טכנאי וכל לקח.",
     ["סוכן רק איפה שהדרך לתשובה לא ידועה מראש, וצריך להצליב מקורות וטקסט חופשי. כל השאר בקוד."]),
]
FLOW = [("נתונים", DATA), ("קוד", CODE), ("סוכן", AI), ("בודק", CODE), ("אדם", HUMAN)]
AGENTS = [
    ("סוכן חקירה", "מקבל אירוע חשוד, מצליב נתונים, היסטוריית תקלות ומדריך יצרן",
     "מחזיר אבחנה, דחיפות ותדריך לטכנאי"),
    ("סוכן שבועי", "מקבל מדדים מחושבים", "כותב דוח למנהל ומציע לקחים"),
]


def esc(s: str) -> str:
    return html.escape(s)


def stage_card(num: str, title: str, groups, here: str, notes) -> str:
    rows = []
    for label, tags in groups:
        chips = "".join(f'<span class="aw-tag">{esc(x)}</span>' for x in tags)
        lab = f'<div class="aw-glabel">{esc(label)}</div>' if label else ""
        rows.append(f'<div class="aw-group">{lab}<div class="aw-tags">{chips}</div></div>')
    note = "".join(f'<div class="aw-note">{esc(n)}</div>' for n in notes)
    return (f'<div class="aw-card"><div class="aw-head"><span class="aw-num">{num}</span>{esc(title)}</div>'
            f'{"".join(rows)}{note}<div class="aw-here"><b>בפרויקט הזה:</b> {esc(here)}</div></div>')


cards = []
for i, s in enumerate(STAGES):
    cards.append(stage_card(*s))
    if i < len(STAGES) - 1:
        cards.append('<div class="aw-arrow">←</div>')
flow = '<span class="aw-farrow">←</span>'.join(
    f'<span class="aw-fstep" style="border-color:{c}; color:{c}">{w}</span>' for w, c in FLOW)
agents = "".join(f'<div class="aw-agent"><b>{esc(n)}:</b> {esc(a)} <span class="aw-farrow">←</span> {esc(b)}</div>'
                 for n, a, b in AGENTS)

st.markdown(":material/account_tree: **ארכיטקטורה וסדר עבודה**")   # same head line as every tab

st.html(f"""<style>
.aw {{direction:rtl; color:{t['text']}; font-family:inherit;}}
.aw-row {{display:grid; grid-template-columns:repeat(3, minmax(0,1fr) 26px) minmax(0,1fr); align-items:stretch;}}
.aw-card {{background:{t['card']}; border:1px solid {t['border']}; border-radius:14px; padding:12px 13px 11px;
  display:flex; flex-direction:column; gap:8px;}}
.aw-head {{font-size:1.08rem; font-weight:800; display:flex; align-items:center; gap:8px;}}
.aw-num {{display:inline-flex; width:24px; height:24px; border-radius:50%; background:{t['muted']}; color:#04121a;
  font-size:.85rem; align-items:center; justify-content:center;}}
.aw-glabel {{font-size:.72rem; color:{t['muted']}; font-weight:700; margin-bottom:3px;}}
.aw-tags {{display:flex; flex-wrap:wrap; gap:4px;}}
.aw-tag {{background:{t['card2']}; border:1px solid {t['border']}; border-radius:999px; padding:2px 9px;
  font-size:.78rem; line-height:1.35;}}
.aw-note {{font-size:.8rem; border-inline-start:3px solid {AI}; padding:3px 8px; background:rgba(34,211,238,.07);
  border-radius:4px; line-height:1.35;}}
.aw-here {{margin-top:auto; font-size:.8rem; color:{t['muted']}; line-height:1.4; border-top:1px solid {t['border']};
  padding-top:7px;}}
.aw-here b {{color:{t['text']};}}
.aw-arrow {{display:flex; align-items:center; justify-content:center; color:{t['muted']}; font-size:1.3rem;}}
.aw-bottom {{display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.6fr); gap:14px; margin-top:14px;}}
.aw-box {{background:{t['card']}; border:1px solid {t['border']}; border-radius:14px; padding:11px 14px;}}
.aw-box h4 {{margin:0 0 8px; font-size:.95rem; font-weight:800; padding:0;}}
.aw-flow {{display:flex; align-items:center; flex-wrap:wrap; gap:6px;}}
.aw-fstep {{border:1.5px solid; border-radius:9px; padding:3px 11px; font-weight:700; font-size:.88rem;}}
.aw-farrow {{color:{t['muted']};}}
.aw-agent {{font-size:.86rem; line-height:1.45; margin-bottom:4px;}}
.aw-agent b {{color:{AI};}}
.aw-common {{font-size:.8rem; color:{t['muted']}; border-top:1px solid {t['border']}; padding-top:6px; margin-top:6px;}}
.aw-sim {{margin-top:12px; font-size:.8rem; color:{t['muted']};}}
</style>
<div class="aw">
<div class="aw-row">{''.join(cards)}</div>
<div class="aw-bottom">
  <div class="aw-box"><h4>הזרימה בכל אירוע</h4><div class="aw-flow">{flow}</div></div>
  <div class="aw-box"><h4>הסוכנים באפליקציה</h4>{agents}
    <div class="aw-common">Claude, כלי קריאה בלבד (MCP), תוצאה במבנה קבוע <span class="aw-farrow">←</span> בודק
    <span class="aw-farrow">←</span> אדם.</div></div>
</div>
<div class="aw-sim">סימולציה – אתר בדיוני, נתונים מדומים, מחברים מדומים. הסוכנים רצים חי על Claude.</div>
</div>""")
