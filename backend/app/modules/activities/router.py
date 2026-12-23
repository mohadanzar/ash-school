"""Combines the activities sub-routers."""
from fastapi import APIRouter

from app.modules.activities import events, talent

router = APIRouter()
router.include_router(events.router)
router.include_router(talent.router)
