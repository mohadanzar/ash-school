#!/bin/sh
# Waits for the database, creates tables, seeds roles/admin (safe to repeat), optionally loads demo data, then starts the API.
set -e
python - <<'PY'
import asyncio, os, sys, time
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
async def main():
    e = create_async_engine(os.environ["DATABASE_URL"])
    for i in range(40):
        try:
            async with e.connect() as c: await c.execute(text("select 1"))
            return
        except Exception:
            time.sleep(1.5)
    sys.exit("database not reachable")
asyncio.run(main())
PY
python -m app.cli init-db
python -m app.cli seed
if [ "$SEED_DEMO" = "true" ]; then python -m app.cli seed-demo; fi
exec "$@"
