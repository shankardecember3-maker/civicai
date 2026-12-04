# CivicAI

AI-assisted residential society maintenance. Residents report problems, AI classifies them, a scoring engine
recommends the right worker, workers update progress, admins oversee everything.

Prototype built for a hackathon. All demo people, emails and IDs are fictional. It has not been
security-tested for production use.

## Run it (Windows)

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      (then put your Gemini key in .env)
streamlit run app.py
```

Open the address Streamlit prints. To open it on a phone, join the same Wi-Fi and use the "Network URL".

## Two ways to run

**Demo (default).** First start creates a few demo accounts. For a richer demo with 14 realistic complaints
(completed, overdue, rejected, duplicate, ...):

```
python -m database.demo_data        (WARNING: wipes the database and rebuilds the demo)
```

| Role | Email | Password |
|---|---|---|
| Admin | admin@civicai.demo | Admin@123 |
| Resident | priya@civicai.demo (also rahul, anita, vikram, sneha, karan, divya) | Resident@123 |
| Worker | ravi.plumber@civicai.demo (also sunil.plumber, imran.electric, deepak.electric, meena.cleaning, arjun.security, kiran.lift, mohan.civil, lakshmi.garden, faisal.water) | Worker@123 |

**Real use.** No fictional people at all:

1. In `.env` set `DEMO_MODE=0`.
2. Delete `civicai.db` if it exists.
3. Run `python -m database.seed --minimal` (asks for your admin email and password).
4. `streamlit run app.py`, log in as the admin, then in the app:
   - **Departments** tab: check or edit the default departments.
   - **Workers** tab: add your real workers with their skills and building.
   - **Residents** tab: add membership IDs (one by one, or import a CSV).
5. Residents now register themselves with their membership ID.

## How the AI is used

- **Gemini** reads the complaint text (and photo) and returns structured JSON. Every field is validated.
  If Gemini fails, a keyword-based fallback keeps the app working.
- **Priority** can only be raised by transparent safety rules (for example "sparking"), never lowered. Admin can override.
- **Worker choice is NOT AI.** Python scores workers (skills 40, workload 25, area 20, nearby work 15) and shows why.
- **Worker updates:** AI summarises them and writes a friendly message. Status changes only when the worker acts.
- **Duplicates** are flagged by wording + category + location. The admin decides. Nothing is merged automatically.

## Folder map

`docs/` is the installable app shell (GitHub Pages). `ui/remember*` handles staying signed in.


```
app.py            entry point, login, navigation
config.py         settings (categories, time limits, thresholds)
database/         schema.sql, seed.py (setup), demo_data.py
services/         all the logic (auth, complaints, ai, allocation, escalation, ...)
views/            the three dashboards (resident, worker, admin)
ui/               theme and reusable components
.streamlit/       theme colours
```

## Mobile app

CivicAI installs on a phone like an app (PWA) and keeps people signed in on their device. See **DEPLOY.md**
for the steps: deploy to Streamlit Community Cloud, host the `docs/` shell on GitHub Pages, then use
"Install app" (Android) or "Add to Home Screen" (iPhone).

## Known limits

- One server, SQLite database, files stored on disk: fine for a society, not for thousands of users.
- Notifications are in-app only (no email or SMS). Open pages check for new updates every 10 seconds.
- Duplicate detection is wording-based, not semantic.
- Videos are stored but not analysed by AI.
