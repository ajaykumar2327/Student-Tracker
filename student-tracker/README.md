# Student Tracker
## Run
    pip install -r requirements.txt
    python app.py
Open http://127.0.0.1:5000 — login: admin / admin123 (change after first login; set SECRET_KEY env var in production).
## Files
app.py (backend + API), templates/index.html, static/style.css, static/app.js, static/images/logo.svg, ROADMAP.md, PROMPT.md

## Absence alerts (SMS / WhatsApp)
When today's attendance is saved, every absent student's parent gets a Hindi message at once (each student gets at most one message per day per channel; re-saving retries only failed ones).
The parent phone is the "Phone" saved on the student (10-digit Indian numbers get +91 automatically).
Without setup, alerts are recorded as `not_configured` in the "Recent parent alerts" table and nothing is sent.
1. Create a Twilio account and set the variables in `.env.example` as environment variables.
2. For SMS to Indian numbers you must complete Twilio's India registration (DLT) first.
3. For WhatsApp, try the Twilio sandbox; for real use you need an approved WhatsApp sender and message template.
