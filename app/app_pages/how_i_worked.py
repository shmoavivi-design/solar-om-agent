"""'How I worked' tab: one page, no scrolling in an 800 px high window (1500 and 1880 wide), large type. Top: the work process and how the time was
split. Middle: what I learned from earlier projects. Bottom: the questions that changed the direction."""
import html

import streamlit as st

from app.theme import current

t = current()
PROCESS = ["אפיון לפני קוד", "בנייה בשלבים", "בדיקה ושיפור בסבבים"]
TIME = ["שליש אפיון", "שליש מימוש", "שליש בדיקות"]
LEARNED = [
    ("פרויקט השחמט", "הלכנו עם הרעיונות של ה-AI בלי תכנון", "כאן אפיון מלא לפני קוד"),
    ("סוכן חיפוש עבודה", "בלי גבולות ברורים, הסוכן לא עבד ביעילות", "כאן לכל סוכן משימה מוגדרת, כלים מוגבלים ותוצר קבוע"),
]
QUESTIONS = [
    ("יש להם כבר ניטור. איפה סוכן עוזר יותר?", "המיקוד עבר מהתראות לחקירת שורש התקלה."),
    ("קוד לא יכול להחליף את הסוכן?", "בגרסה הראשונה הסוכן סיווג אירועים. במקרים ידועים קוד אמין וזול יותר, "
                                     "אז הסיווג עבר לקוד."),
    ("מתי מפעילים חקירה?", "לפי הפסד מצטבר, לא על כל סטייה. המחיר האמיתי הוא הקשב של מנהל הפרויקט, "
                           "לא עלות הסוכן."),
]


def esc(s: str) -> str:
    return html.escape(s)


arrow = '<span class="hw-arrow">←</span>'
process = arrow.join(f'<span class="hw-step"><span class="hw-n">{i}</span>{esc(p)}</span>'
                     for i, p in enumerate(PROCESS, start=1))
time_split = "".join(f'<span class="hw-time">{esc(x)}</span>' for x in TIME)
learned = "".join(f'<div class="hw-card"><div class="hw-ct">{esc(n)}</div><div class="hw-then">{esc(a)}</div>'
                  f'<div class="hw-now">{arrow} {esc(b)}</div></div>' for n, a, b in LEARNED)
questions = "".join(f'<div class="hw-card"><div class="hw-q">"{esc(q)}"</div><div class="hw-now">{arrow} {esc(a)}</div>'
                    f'</div>' for q, a in QUESTIONS)

st.markdown(":material/route: **עבודה עם AI**")   # same head line as every tab

st.html(f"""<style>
.hw {{direction:rtl; color:{t['text']}; font-family:inherit;}}
.hw-sec {{font-size:1.12rem; font-weight:800; margin:16px 0 9px; color:{t['text']};}}
.hw-box {{background:{t['card']}; border:1px solid {t['border']}; border-radius:14px; padding:14px 18px;}}
.hw-flow {{display:flex; align-items:center; flex-wrap:wrap; gap:10px;}}
.hw-step {{display:inline-flex; align-items:center; gap:8px; background:{t['card2']}; border:1px solid {t['border']};
  border-radius:11px; padding:7px 15px; font-weight:700; font-size:1.1rem;}}
.hw-n {{display:inline-flex; width:26px; height:26px; border-radius:50%; background:{t['muted']}; color:#04121a;
  font-size:.9rem; align-items:center; justify-content:center;}}
.hw-arrow {{color:{t['muted']}; font-size:1.15rem;}}
.hw-times {{display:flex; gap:9px; margin-top:12px; flex-wrap:wrap; align-items:center; font-size:1rem;}}
.hw-time {{border:1px solid {t['border']}; border-radius:999px; padding:4px 14px; font-size:1rem; min-width:130px;
  text-align:center;}}
.hw-small {{font-size:1rem; color:{t['muted']}; margin-top:9px;}}
.hw-small b {{color:{t['text']};}}
.hw-grid2 {{display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:14px;}}
.hw-grid3 {{display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:14px;}}
.hw-card {{background:{t['card']}; border:1px solid {t['border']}; border-radius:14px; padding:13px 17px;}}
.hw-ct {{font-weight:800; font-size:1.12rem; margin-bottom:4px;}}
.hw-then {{font-size:1.02rem; color:{t['muted']};}}
.hw-q {{font-weight:700; font-size:1.08rem; margin-bottom:5px; line-height:1.4;}}
.hw-now {{font-size:1.02rem; margin-top:4px; line-height:1.45;}}
</style>
<div class="hw">
<div class="hw-box">
  <div class="hw-flow">{process}</div>
  <div class="hw-times"><span>כיומיים בסך הכול:</span>{time_split}</div>
  <div class="hw-small"><b>שליטה בתהליך, לא תוצר בבת אחת:</b> שלבים קטנים, ובדיקה אחרי כל שלב לפני שממשיכים.</div>
  <div class="hw-small"><b>הטרייד־אוף:</b> מהירות התוצר מול היכרות עם כל שורת קוד. את הפער סגרתי עם אפיון, טסטים ויומן החלטות.</div>
</div>
<div class="hw-sec">מה למדתי מפרויקטים קודמים</div>
<div class="hw-grid2">{learned}</div>
<div class="hw-sec">שאלות ששינו את הכיוון</div>
<div class="hw-grid3">{questions}</div>
</div>""")
