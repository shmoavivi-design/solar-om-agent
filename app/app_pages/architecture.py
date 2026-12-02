"""Architecture tab (SPEC §12, stage 7): one simple flow diagram — data → scanner → filters & rules →
investigation agent → validator → human approves → audit & feedback → weekly agent → lessons, and back to the
investigation agent — then the four principles. Custom HTML: a plain right-to-left flow, coloured by who acts
(data / code / AI / human)."""
import streamlit as st

from app.theme import current

t = current()
KIND = {  # who acts at each step: colour + legend word
    "data": ("#8ea0bd", "נתונים"),
    "code": ("#338ced", "קוד"),
    "ai": ("#a78bfa", "AI"),
    "human": (t["accent"], "אדם"),
}
STEPS = [
    ("data", "נתונים", "ייצור, חיישנים, מזג אוויר, היסטוריה"),
    ("code", "סורק", "כל ממיר מול חציון הדגם שלו"),
    ("code", "סינון וכללים", "הגבלת רשת, עננים, ממיר נפל"),
    ("ai", "סוכן חקירה", "רק מה שהקוד לא מסביר"),
    ("code", "בודק", "מספרים, מקורות, מבנה"),
    ("human", "אדם מאשר", "כל שליחת טכנאי"),
    ("code", "יומן ומשוב", "כל צעד נרשם; הטכנאי: צדק?"),
    ("ai", "סוכן שבועי", "מפרש מדדים שהקוד חישב"),
    ("human", "לקחים", "אדם מאשר כל לקח"),
]

boxes = []
for i, (kind, title, sub) in enumerate(STEPS):
    color = KIND[kind][0]
    boxes.append(f'<div class="ar-box" style="grid-column:{2 * i + 1}; border-color:{color}">'
                 f'<div class="ar-kind" style="color:{color}">{KIND[kind][1]}</div>'
                 f'<div class="ar-title">{title}</div><div class="ar-sub">{sub}</div></div>')
    if i < len(STEPS) - 1:
        boxes.append(f'<div class="ar-arrow" style="grid-column:{2 * i + 2}">←</div>')
agent_col, lessons_col = 2 * 3 + 1, 2 * 8 + 1
legend = " ".join(f'<span class="ar-leg"><i style="background:{c}"></i>{w}</span>' for c, w in KIND.values())

st.html(f"""<style>
.ar-wrap {{direction:rtl; font-family:inherit; color:{t['text']};}}
.ar-grid {{display:grid; grid-template-columns:repeat(8, minmax(0,1fr) 22px) minmax(0,1fr); row-gap:0; align-items:stretch;}}
.ar-box {{background:{t['card']}; border:1.5px solid; border-radius:12px; padding:9px 8px; text-align:center;
  display:flex; flex-direction:column; justify-content:center; min-height:96px;}}
.ar-kind {{font-size:.7rem; font-weight:700; letter-spacing:.3px;}}
.ar-title {{font-size:1rem; font-weight:800; margin:2px 0;}}
.ar-sub {{font-size:.74rem; color:{t['muted']}; line-height:1.25;}}
.ar-arrow {{display:flex; align-items:center; justify-content:center; color:{t['muted']}; font-size:1.1rem;}}
.ar-loop {{grid-row:2; grid-column:{agent_col} / {lessons_col + 1}; height:30px; margin:0 12% ; position:relative;
  border:2px dashed {KIND['human'][0]}; border-top:none; border-radius:0 0 12px 12px;}}
.ar-loop::before {{content:"▲"; position:absolute; top:-9px; right:-8px; color:{KIND['human'][0]}; font-size:.8rem;}}
.ar-loop span {{position:absolute; bottom:-11px; left:50%; transform:translateX(-50%); background:{t['bg']};
  padding:0 8px; font-size:.78rem; color:{KIND['human'][0]}; white-space:nowrap;}}
.ar-legend {{margin-top:22px; font-size:.8rem; color:{t['muted']};}}
.ar-leg {{margin-inline-end:14px;}} .ar-leg i {{display:inline-block; width:10px; height:10px; border-radius:3px;
  margin-inline-end:5px; vertical-align:middle;}}
</style>
<div class="ar-wrap"><div class="ar-grid">{''.join(boxes)}
<div class="ar-loop"><span>לקח שאושר חוזר לסוכן החקירה — בחקירות הבאות</span></div></div>
<div class="ar-legend">מי פועל בכל שלב: {legend}</div></div>""")

st.subheader(":material/rule: ארבעה עקרונות")
PRINCIPLES = [
    (":material/memory:", "קוד מול AI",
     "הקוד מזהה, מסנן, מחשב כל מספר וקובע רצפת דחיפות. ה-AI מופעל רק כשהקוד לא מסביר — לחקירה ולפרשנות."),
    (":material/data_object:", "הסוכן לא כותב מספרים",
     "הסוכן כותב רק `{metric_key}`, והקוד מציב את הערך. הבודק דוחה מספר חופשי, מקור שלא קיים או מבנה שגוי."),
    (":material/lock:", "כלים לקריאה בלבד, אדם מאשר",
     "לסוכנים יש רק כלי קריאה. כל שליחת טכנאי וכל לקח — רק אחרי אישור של אדם. כל צעד נרשם ביומן."),
    (":material/school:", "המערכת לומדת",
     "משוב הטכנאי (\"הסוכן צדק?\") וטעות שחוזרת פעמיים → הסוכן השבועי מציע לקח → אדם מאשר → החקירות הבאות קוראות אותו."),
]
row = st.container(horizontal=True)
for icon, title, body in PRINCIPLES:
    with row.container(border=True):
        st.markdown(f"**{icon} {title}**")
        st.caption(body)

st.caption(":material/science: סימולציה – אתר בדיוני, נתונים מדומים, מחברים מדומים. הסוכנים רצים חי על Claude.")
