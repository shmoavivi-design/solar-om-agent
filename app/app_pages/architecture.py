"""'Architecture and order of work' tab: one page, no scrolling in an 800 px high window (1500 and 1880 wide). Four cards, right to left with arrows —
understanding needs → mapping → infrastructure → building the app — in large type, and the simulation line at the
bottom. Custom HTML: a compact fixed layout Streamlit has no element for."""
import html

import streamlit as st

from app.theme import current

t = current()
AI = t["accent"]          # turquoise = AI, the same colour language as the demo

# Each card: number, title, optional lead line, optional people (name, question), optional tag groups,
# optional rows (bold title, text), optional highlighted line, optional "in this project" line.
CARDS = [
    dict(num="1", title="הבנת צרכים",
         lead=("הנחה:", "הניטור וההתראות קיימים. הצורך מתחיל אחרי ההתראה."),
         subtitle="מה כואב?",
         people=[("מנהל הפרויקט", "למה זה קרה, ומה עושים?"),
                 ("ראש המחלקה", "הכול מטופל? אנחנו בתוכנית?"),
                 ("הטכנאי", "מה לבדוק ומה להביא?")]),
    dict(num="2", title="מיפוי",
         groups=[("מערכות", ["ניטור", "מערכת תחזוקה (CMMS)", "ציוד ואחריות"]),
                 ("מידע חיצוני", ["מזג אוויר", "רשת"])],
         here="ייצור, תקלות והערות טכנאים, מדריך יצרן, ניקויים, פרטי ממיר ואחריות, מזג אוויר, הוראות הגבלה, לקחים."),
    dict(num="3", title="תשתית",
         groups=[("", ["MCP", "כלים מוגדרים לקריאה בלבד", "מחבר קיים / לבנות חדש"])],
         rows=[("אבטחת מידע", "גישה מינימלית · קריאה בלבד · בידוד · כל קריאה נרשמת")],
         here="שרת MCP אחד עם 9 כלי קריאה. לסוכן אין דרך לכתוב, לשנות או לשלוח."),
    dict(num="4", title="בניית האפליקציה",
         rows=[("איפה סוכן ואיפה קוד", "סוכן כשהדרך לא ידועה מראש ומצליבים טקסט"),
               ("שמירה על הסוכן", "בודק אחרי כל תשובה · אדם מאשר כל פעולה · יומן ביקורת"),
               ("מערכת לומדת", "משוב מהשטח · לקחים באישור אדם")],
         note="המערכת מכינה את ההחלטה, והאדם מקבל אותה."),
]


def esc(s: str) -> str:
    return html.escape(s)


def card(c: dict) -> str:
    parts = [f'<div class="aw-head"><span class="aw-num">{c["num"]}</span>{esc(c["title"])}</div>']
    if c.get("lead"):
        bold, text = c["lead"]
        parts.append(f'<div class="aw-lead"><b>{esc(bold)}</b> {esc(text)}</div>')
    if c.get("subtitle"):
        parts.append(f'<div class="aw-glabel">{esc(c["subtitle"])}</div>')
    for name, question in c.get("people", []):
        parts.append(f'<div class="aw-person"><b>{esc(name)}</b><span>"{esc(question)}"</span></div>')
    for label, tags in c.get("groups", []):
        chips = "".join(f'<span class="aw-tag">{esc(x)}</span>' for x in tags)
        lab = f'<div class="aw-glabel">{esc(label)}</div>' if label else ""
        parts.append(f'<div class="aw-group">{lab}<div class="aw-tags">{chips}</div></div>')
    for title, text in c.get("rows", []):
        parts.append(f'<div class="aw-line"><b>{esc(title)}</b><span>{esc(text)}</span></div>')
    if c.get("note"):
        parts.append(f'<div class="aw-note">{esc(c["note"])}</div>')
    if c.get("here"):
        parts.append(f'<div class="aw-here"><b>בפרויקט הזה:</b> {esc(c["here"])}</div>')
    return f'<div class="aw-card">{"".join(parts)}</div>'


cards = '<div class="aw-arrow">←</div>'.join(card(c) for c in CARDS)

st.markdown(":material/account_tree: **ארכיטקטורה וסדר עבודה**")   # same head line as every tab

st.html(f"""<style>
.aw {{direction:rtl; color:{t['text']}; font-family:inherit;}}
.aw-row {{display:grid; grid-template-columns:repeat(3, minmax(0,1fr) 24px) minmax(0,1fr); align-items:stretch;}}
.aw-card {{background:{t['card']}; border:1px solid {t['border']}; border-radius:14px; padding:14px 15px 12px;
  display:flex; flex-direction:column; gap:10px;}}
.aw-head {{font-size:1.3rem; font-weight:800; display:flex; align-items:center; gap:9px;}}
.aw-num {{display:inline-flex; width:28px; height:28px; border-radius:50%; background:{t['muted']}; color:#04121a;
  font-size:.95rem; align-items:center; justify-content:center; flex:none;}}
.aw-lead {{font-size:1rem; line-height:1.45;}}
.aw-person {{display:flex; flex-direction:column; gap:1px; font-size:1rem; line-height:1.4;
  border-inline-start:3px solid {t['border']}; padding-inline-start:9px;}}
.aw-person span {{color:{t['muted']};}}
.aw-glabel {{font-size:.88rem; color:{t['muted']}; font-weight:700; margin-bottom:4px;}}
.aw-tags {{display:flex; flex-wrap:wrap; gap:6px;}}
.aw-tag {{background:{t['card2']}; border:1px solid {t['border']}; border-radius:999px; padding:3px 11px;
  font-size:.97rem; line-height:1.4;}}
.aw-line {{display:flex; flex-direction:column; gap:1px; font-size:1rem; line-height:1.4;}}
.aw-line span {{color:{t['muted']};}}
.aw-note {{font-size:1rem; font-weight:700; border-inline-start:4px solid {AI}; padding:7px 11px;
  background:rgba(34,211,238,.08); border-radius:6px; line-height:1.4;}}
.aw-here {{margin-top:auto; font-size:.94rem; color:{t['muted']}; line-height:1.45; border-top:1px solid {t['border']};
  padding-top:8px;}}
.aw-here b {{color:{t['text']};}}
.aw-arrow {{display:flex; align-items:center; justify-content:center; color:{t['muted']}; font-size:1.35rem;}}
.aw-sim {{margin-top:10px; font-size:.9rem; color:{t['muted']};}}
</style>
<div class="aw">
<div class="aw-row">{cards}</div>
<div class="aw-sim">סימולציה – אתר בדיוני, נתונים מדומים, מחברים מדומים. הסוכנים רצים חי על Claude.</div>
</div>""")
