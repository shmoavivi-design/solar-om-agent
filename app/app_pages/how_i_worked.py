"""'How I worked' tab: one page, no scrolling at 1500×860, large type. Top: the work process and how the time was
split. Middle: what I learned from earlier projects. Bottom: the questions that changed the direction."""
import html

import streamlit as st

from app.theme import current

t = current()
PROCESS = ["אפיון לפני קוד", "בנייה בשלבים", "בדיקה ושיפור בסבבים"]
TIME = [("צרכים ותכנון", "⅓"), ("מימוש", "⅓"), ("בדיקות", "⅓")]
LEARNED = [
    ("פרויקט השחמט", "הלכנו עם הרעיונות של ה-AI בלי תכנון", "כאן אפיון מלא לפני קוד"),
    ("סוכן חיפוש עבודה", "הוראות ארוכות מפזרות את הסוכן", "כאן גבולות ברורים והנחיות קצרות"),
]
QUESTIONS = [
    ("יש להם כבר ניטור. איפה סוכן עוזר יותר?", "המיקוד עבר מהתראות לחקירת שורש התקלה."),
    ("קוד לא יכול להחליף את הסוכן?", "בגרסה הראשונה הסוכן סיווג אירועים, וקוד היה עושה את זה טוב יותר. "
                                     "הסיווג עבר לקוד."),
    ("מתי מפעילים חקירה?", "לפי הפסד מצטבר, לא על כל סטייה. המחיר האמיתי הוא הקשב של מנהל הפרויקט, "
                           "לא עלות הסוכן."),
]


def esc(s: str) -> str:
    return html.escape(s)


arrow = '<span class="hw-arrow">←</span>'
process = arrow.join(f'<span class="hw-step"><span class="hw-n">{i}</span>{esc(p)}</span>'
                     for i, p in enumerate(PROCESS, start=1))
time_split = "".join(f'<span class="hw-time">{esc(a)} <b>{b}</b></span>' for a, b in TIME)
learned = "".join(f'<div class="hw-card"><div class="hw-ct">{esc(n)}</div><div class="hw-then">{esc(a)}</div>'
                  f'<div class="hw-now">{arrow} {esc(b)}</div></div>' for n, a, b in LEARNED)
questions = "".join(f'<div class="hw-card"><div class="hw-q">"{esc(q)}"</div><div class="hw-now">{arrow} {esc(a)}</div>'
                    f'</div>' for q, a in QUESTIONS)

st.markdown(":material/route: **איך עבדתי**")   # same head line as every tab

st.html(f"""<style>
.hw {{direction:rtl; color:{t['text']}; font-family:inherit;}}
.hw-sec {{font-size:1.3rem; font-weight:800; margin:26px 0 12px; color:{t['text']};}}
.hw-box {{background:{t['card']}; border:1px solid {t['border']}; border-radius:16px; padding:20px 22px;}}
.hw-flow {{display:flex; align-items:center; flex-wrap:wrap; gap:12px;}}
.hw-step {{display:inline-flex; align-items:center; gap:10px; background:{t['card2']}; border:1px solid {t['border']};
  border-radius:12px; padding:10px 18px; font-weight:700; font-size:1.25rem;}}
.hw-n {{display:inline-flex; width:30px; height:30px; border-radius:50%; background:{t['muted']}; color:#04121a;
  font-size:1rem; align-items:center; justify-content:center;}}
.hw-arrow {{color:{t['muted']}; font-size:1.3rem;}}
.hw-times {{display:flex; gap:10px; margin-top:16px; flex-wrap:wrap; align-items:center; font-size:1.1rem;}}
.hw-time {{border:1px solid {t['border']}; border-radius:999px; padding:5px 16px; font-size:1.1rem; min-width:150px;
  text-align:center;}}
.hw-time b {{margin-inline-start:6px;}}
.hw-small {{font-size:1rem; color:{t['muted']}; margin-top:14px;}}
.hw-grid2 {{display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:16px;}}
.hw-grid3 {{display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:16px;}}
.hw-card {{background:{t['card']}; border:1px solid {t['border']}; border-radius:16px; padding:20px 22px;}}
.hw-ct {{font-weight:800; font-size:1.3rem; margin-bottom:6px;}}
.hw-then {{font-size:1.2rem; color:{t['muted']};}}
.hw-q {{font-weight:700; font-size:1.25rem; margin-bottom:8px; line-height:1.4;}}
.hw-now {{font-size:1.2rem; margin-top:6px; line-height:1.5;}}
</style>
<div class="hw">
<div class="hw-box">
  <div class="hw-flow">{process}</div>
  <div class="hw-times"><span>כיומיים בסך הכול:</span>{time_split}</div>
  <div class="hw-small">האפליקציה נבנתה עם Claude Code לפי אפיון מלא.</div>
</div>
<div class="hw-sec">מה למדתי מפרויקטים קודמים</div>
<div class="hw-grid2">{learned}</div>
<div class="hw-sec">שאלות ששינו את הכיוון</div>
<div class="hw-grid3">{questions}</div>
</div>""")
