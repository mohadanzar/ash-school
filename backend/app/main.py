import asyncio
import importlib
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.exceptions import register_exception_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# (module path, attribute) pairs. Modules that are not built yet are skipped, so the app always starts.
ROUTER_MODULES = [
    "app.modules.administration.auth",
    "app.modules.administration.setup",
    "app.modules.administration.people",
    "app.modules.students.router",
    "app.modules.teachers.router",
    "app.modules.academics.router",
    "app.modules.communication.router",
    "app.modules.activities.router",
    "app.modules.finance.router",
    "app.modules.ai.router",
    "app.modules.dashboard.router",
]


async def _ensure_schema() -> None:
    from app.core.database import engine

    async with engine.begin() as conn:
        await conn.exec_driver_sql(
            "ALTER TABLE school_profile ADD COLUMN IF NOT EXISTS ui_themes JSONB"
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Runs the email/SMS queue worker inside the API process (no Celery needed locally)."""
    await _ensure_schema()
    task = None
    if settings.background_worker:
        from app.core.database import SessionLocal
        from app.modules.communication.notifications import worker_loop

        task = asyncio.create_task(worker_loop(SessionLocal))
    yield
    if task:
        task.cancel()


def create_app() -> FastAPI:
    app = FastAPI(
        lifespan=lifespan,
        title="School Management System API",
        version="1.0.0",
        description="Primary school (LKG to Grade 5) ERP backend",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    from app.core.ratelimit import SecurityMiddleware

    app.add_middleware(SecurityMiddleware)

    api = APIRouter(prefix="/api/v1")
    for path in ROUTER_MODULES:
        try:
            module = importlib.import_module(path)
        except ModuleNotFoundError as exc:
            if exc.name and (path == exc.name or path.startswith(exc.name + ".")):
                continue  # this module has not been built yet
            raise
        api.include_router(module.router)
    app.include_router(api)

    # Uploaded files are served by an authenticated route (/files/...). Production should use a private S3 bucket.
    from app.core.storage import storage_root
    from app.modules.dashboard.router import files_router

    storage_root()
    app.include_router(files_router)

    @app.get("/", tags=["system"])
    async def root():
        return {
            "service": "School ERP API",
            "docs": "/docs",
            "health": "/health",
            "api": "/api/v1",
        }

    @app.get("/health", tags=["system"])
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
