"""'How I worked' tab (final round, 2.12): one page. Top: the work process and how the time was split. Middle:
what I learned from earlier projects. Bottom: the questions that set the project's direction."""
import html

import streamlit as st

from app.theme import current

t = current()
PROCESS = ["אפיון לפני קוד", "בנייה בשלבים", "בדיקה בעיניים ובטסטים", "שיפור לפי משוב"]
TIME = [("יום", "צרכים ותכנון"), ("יום", "מימוש"), ("חצי יום", "בדיקות")]
LEARNED = [
    ("פרויקט השחמט", "הלכנו עם הרעיונות של ה-AI בלי תכנון", "כאן אפיון מלא לפני קוד"),
    ("סוכן חיפוש עבודה", "הוראות ארוכות מפזרות את הסוכן", "כאן תפקיד מוגדר והוראות קצרות"),
]
DECISIONS = [
    ("יש להם כבר ניטור. איפה סוכן עוזר יותר?", "המיקוד עבר מהתראות לחקירת שורש התקלה."),
    ("קוד לא יכול להחליף את הסוכן?", "קודם כללים בקוד, וסוכן רק איפה שיש טקסט והצלבה."),
    ("מתי מפעילים חקירה?", "לפי הפסד מצטבר, לא על כל סטייה. המחיר האמיתי הוא הקשב של מנהל הפרויקט, "
                           "לא עלות הסוכן."),
]


def esc(s: str) -> str:
    return html.escape(s)


arrow = '<span class="hw-arrow">←</span>'
process = arrow.join(f'<span class="hw-step"><span class="hw-n">{i}</span>{esc(p)}</span>'
                     for i, p in enumerate(PROCESS, start=1))
time_split = "".join(f'<div class="hw-time"><b>{esc(a)}</b>{esc(b)}</div>' for a, b in TIME)
learned = "".join(f'<div class="hw-card"><div class="hw-ct">{esc(n)}</div><div class="hw-then">{esc(a)}</div>'
                  f'<div class="hw-now">{arrow} {esc(b)}</div></div>' for n, a, b in LEARNED)
decisions = "".join(f'<div class="hw-card"><div class="hw-q">"{esc(q)}"</div><div class="hw-now">{arrow} {esc(a)}</div>'
                    f'</div>' for q, a in DECISIONS)

st.html(f"""<style>
.hw {{direction:rtl; color:{t['text']}; font-family:inherit;}}
.hw-title {{font-size:1.25rem; font-weight:800; margin:0 0 10px;}}
.hw-sec {{font-size:.95rem; font-weight:800; margin:16px 0 8px; color:{t['text']};}}
.hw-box {{background:{t['card']}; border:1px solid {t['border']}; border-radius:14px; padding:12px 14px;}}
.hw-flow {{display:flex; align-items:center; flex-wrap:wrap; gap:8px;}}
.hw-step {{display:inline-flex; align-items:center; gap:7px; background:{t['card2']}; border:1px solid {t['border']};
  border-radius:10px; padding:6px 12px; font-weight:700; font-size:.95rem;}}
.hw-n {{display:inline-flex; width:22px; height:22px; border-radius:50%; background:{t['accent']}; color:#04121a;
  font-size:.8rem; align-items:center; justify-content:center;}}
.hw-arrow {{color:{t['muted']}; font-size:1.1rem;}}
.hw-times {{display:flex; gap:8px; margin-top:10px; flex-wrap:wrap; align-items:center;}}
.hw-time {{border:1px solid {t['border']}; border-radius:999px; padding:3px 12px; font-size:.85rem;}}
.hw-time b {{color:{t['accent']}; margin-inline-end:6px;}}
.hw-small {{font-size:.8rem; color:{t['muted']}; margin-top:9px;}}
.hw-grid2 {{display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:12px;}}
.hw-grid3 {{display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:12px;}}
.hw-card {{background:{t['card']}; border:1px solid {t['border']}; border-radius:14px; padding:11px 14px;}}
.hw-ct {{font-weight:800; font-size:.95rem; margin-bottom:4px;}}
.hw-then {{font-size:.88rem; color:{t['muted']};}}
.hw-q {{font-weight:700; font-size:.92rem; margin-bottom:5px;}}
.hw-now {{font-size:.88rem; margin-top:3px;}}
</style>
<div class="hw">
<div class="hw-title">איך עבדתי</div>
<div class="hw-box">
  <div class="hw-flow">{process}</div>
  <div class="hw-times"><span class="hw-then">חלוקת הזמן:</span>{time_split}</div>
  <div class="hw-small">האפליקציה נבנתה עם Claude Code לפי אפיון מלא.</div>
</div>
<div class="hw-sec">מה למדתי מפרויקטים קודמים</div>
<div class="hw-grid2">{learned}</div>
<div class="hw-sec">החלטות שהובילו את הפרויקט</div>
<div class="hw-grid3">{decisions}</div>
</div>""")
