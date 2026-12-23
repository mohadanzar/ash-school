import os

# Use the test database for the whole test run (must be set before app modules are imported)
# TEST_DB_NAME lets parallel workers use separate databases
os.environ["DATABASE_URL"] = (
    f"postgresql+asyncpg://school:school@localhost:5432/{os.environ.get('TEST_DB_NAME', 'school_erp_test')}"
)
os.environ["ENVIRONMENT"] = "test"
os.environ["BACKGROUND_WORKER"] = "false"
os.environ["EMAIL_ENABLED"] = "false"
os.environ["SMS_PROVIDER"] = "console"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["RATE_LIMIT_ENABLED"] = "false"

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed_reference_data, seed_super_admin  # noqa: E402


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def _schema():
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP OWNED BY CURRENT_USER CASCADE")
        await conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS citext")
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def client(_schema):
    """Fresh data for every test: truncate everything, then reseed reference data + admin."""
    import itertools

    from tests import factories

    factories._counter = itertools.count(1)  # deterministic factory emails per test
    async with engine.begin() as conn:
        names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
        await conn.exec_driver_sql(f"TRUNCATE {names} RESTART IDENTITY CASCADE")
    async with SessionLocal() as db:
        await seed_reference_data(db)
        await seed_super_admin(db)
        await db.commit()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def login(client: AsyncClient, identifier: str, password: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture(loop_scope="session")
async def admin(client):
    data = await login(client, "admin@school.local", "Admin@12345")
    return auth(data["access_token"])
