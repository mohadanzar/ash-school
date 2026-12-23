"""Combines the AI sub-routers."""
from fastapi import APIRouter

from app.modules.ai import assistant, insights

router = APIRouter()
router.include_router(insights.router)
router.include_router(assistant.router)
