"""Management commands.

  python -m app.cli init-db      create tables (local quick start; use Alembic in production)
  python -m app.cli seed         reference data + first super admin
  python -m app.cli seed-demo    sample school data (year, sections, teachers, students, fees)
  python -m app.cli daily-jobs   overdue update + pending-fee reminders (run daily at 07:00)
  python -m app.cli ai-nightly   attendance risk predictions + insight generation (run nightly)
  python -m app.cli process-queue send queued email/SMS now
  python -m app.cli reset-db     DROP everything and recreate (local only)
"""
import asyncio
import sys

import app.models  # noqa: F401
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine


async def _patch_schema(conn) -> None:
    await conn.exec_driver_sql(
        "ALTER TABLE school_profile ADD COLUMN IF NOT EXISTS ui_themes JSONB"
    )


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS citext")
        await conn.run_sync(Base.metadata.create_all)
        await _patch_schema(conn)
    print("Tables created.")


async def reset_db() -> None:
    if settings.environment not in ("local", "test"):
        raise SystemExit("reset-db is only allowed when ENVIRONMENT=local")
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP OWNED BY CURRENT_USER CASCADE")
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS citext")
        await conn.run_sync(Base.metadata.create_all)
    print("Database reset.")


async def seed() -> None:
    from app.seed import seed_reference_data, seed_super_admin

    async with SessionLocal() as db:
        await seed_reference_data(db)
        user = await seed_super_admin(db)
        await db.commit()
    print(f"Seeded. Admin login: {user.email} / {settings.admin_password}")


async def seed_demo() -> None:
    from app.demo import seed_demo_data

    async with SessionLocal() as db:
        summary = await seed_demo_data(db)
        await db.commit()
    for line in summary:
        print(line)


async def daily_jobs() -> None:
    from app.modules.finance.jobs import run_daily_finance_jobs

    async with SessionLocal() as db:
        result = await run_daily_finance_jobs(db)
        await db.commit()
    print(result)


async def process_queue_cmd() -> None:
    from app.modules.communication.notifications import process_queue

    async with SessionLocal() as db:
        n = await process_queue(db, limit=500)
        await db.commit()
    print(f"Processed {n} queued notifications")


async def ai_nightly() -> None:
    from app.modules.ai.insights import generate_insights, run_predictions

    async with SessionLocal() as db:
        preds = await run_predictions(db)
        ins = await generate_insights(db)
        await db.commit()
    print({"predictions": preds, "insights": ins})


COMMANDS = {
    "ai-nightly": ai_nightly,
    "process-queue": process_queue_cmd,
    "init-db": init_db,
    "reset-db": reset_db,
    "seed": seed,
    "seed-demo": seed_demo,
    "daily-jobs": daily_jobs,
}

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in COMMANDS:
        print(__doc__)
        raise SystemExit(1)
    asyncio.run(COMMANDS[cmd]())
