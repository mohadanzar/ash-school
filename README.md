# ash-school

School ERP (LKG – Grade 5)

FastAPI + PostgreSQL backend, React web app. (Flutter mobile app is built separately against the same API.)

## Run it with Docker (easiest)
```bash
docker compose up --build
```
Web app: http://localhost:8080 · API docs: http://localhost:8000/docs · caught emails: http://localhost:8025.
Sample data loads on first start; set `SEED_DEMO=false` (see `.env.docker.example`) for a real school. Data lives in Docker volumes; `docker compose down -v` wipes it.

## Run it without Docker
Requirements: Python 3.11+, Node 18+, PostgreSQL 14+ running locally.

```bash
./setup.sh     # once: dependencies, database, sample data
./start.sh     # API on :8000 (docs at /docs), web app on :5173
```
Open http://localhost:5173.

| Role | Login | Password |
|---|---|---|
| Admin / principal | admin@school.local | Admin@12345 |
| Teacher (coordinator of LKG A) | asha@demo.school.local | Teach@1234 |
| Parent | parent1@demo.school.local | Parent@123 |

Other demo logins: teachers `<name>@demo.school.local` (Asha, Bala, Chitra, Deepa, Farah, Gopal, Hema, Irfan, Jaya, Kiran, Lata, Mohan, Nila), parents `parent1` … `parent80@demo.school.local`.
Change `ADMIN_PASSWORD`, `SECRET_KEY` and `FIELD_ENCRYPTION_KEY` in `backend/.env` before any real use.

## Useful commands (run in `backend/`)
- `python -m app.cli reset-db` then `init-db`, `seed`, `seed-demo` – start over with fresh sample data
- `python -m app.cli daily-jobs` – mark overdue invoices, send pending-fee reminders (SMS is a console stub; pick a provider later)
- `python -m app.cli ai-nightly` – attendance-risk predictions and insights
- `pytest` – 83 backend tests (needs a `school_erp_test` database)
- Optional: set `ANTHROPIC_API_KEY` in `.env` for the AI assistant's language-model answers; without it the assistant uses built-in rules.
- Emails go to a local mail catcher (mailhog on port 1025) or are queued if none is running.

## Behaviour to know
- Class coordinators mark attendance; only the principal/admin can correct it outside the edit window.
- Files are served only to logged-in users (`/files/...`).
- Fees are collected offline (cash/UPI/cheque recorded by staff). SMS is sent only for pending-fee reminders.
- Login is rate-limited (10 attempts a minute per address).

## Layout
`backend/app/modules/<area>` (API) · `frontend/src/modules/<area>` (screens; a new folder with a `module.tsx` appears in the app automatically) · `docs/` (design docs).
