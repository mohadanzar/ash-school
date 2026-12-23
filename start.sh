#!/usr/bin/env bash
# Runs the API (http://localhost:8000) and the web app (http://localhost:5173). Ctrl+C stops both.
cd "$(dirname "$0")"
(cd backend && BACKGROUND_WORKER=true .venv/bin/uvicorn app.main:app --port 8000) &
API=$!
trap "kill $API 2>/dev/null" EXIT
cd frontend && npm run dev -- --port 5173
