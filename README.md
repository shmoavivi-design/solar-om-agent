# Solar O&M Agent Demo

> **בעברית:** הדגמה של שכבת סוכני AI שעובדת מעל מערכת ניטור של אתר סולארי: מה קורה אחרי שמתגלה חריגה. קוד מטפל במה שאפשר להגדיר מראש; סוכן מטפל במה שכתוב בשפה אנושית ובמה שאף כלל לא צפה. אדם מאשר כל פעולה. **סימולציה:** האתר בדיוני, הנתונים והמחברים מדומים; הסוכנים רצים חי על Claude.

An AI-agent layer that sits *on top of* an existing solar monitoring platform and handles what happens after an anomaly is detected: filtering false alarms, applying known rules, investigating the unknown cases, briefing the technician, and writing the weekly O&M report.

**Status:** work in progress — built stage by stage (see `SPEC.md` §14).

## Quick start

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
.venv/Scripts/streamlit run app/main.py
```

## Simulation notice

The site is fictional, all data is synthetic (physics-based generator), and the "connectors" (weather, grid operator, maintenance system) are simulated. The agents run live on Claude via Claude Code in headless mode.
