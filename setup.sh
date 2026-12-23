#!/usr/bin/env bash
# One-time setup: installs backend + frontend dependencies, creates the database and loads sample data.
set -e
cd "$(dirname "$0")"

echo "==> Backend dependencies"
cd backend
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
cd ..

echo "==> Database (PostgreSQL must be running; creates role/db 'school' if you have a local postgres superuser)"
(sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='school'" | grep -q 1 || sudo -u postgres psql -c "CREATE ROLE school LOGIN PASSWORD 'school' CREATEDB") 2>/dev/null || echo "   (skipped role creation - create it yourself if the next step fails)"
(sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='school_erp'" | grep -q 1 || sudo -u postgres createdb -O school school_erp) 2>/dev/null || true
cd backend
.venv/bin/python -m app.cli init-db
.venv/bin/python -m app.cli seed
.venv/bin/python -m app.cli seed-demo
cd ..

echo "==> Frontend dependencies"
cd frontend && npm install --silent
echo "Done. Start with ./start.sh"
