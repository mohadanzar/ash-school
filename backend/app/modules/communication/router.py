"""Combines the communication sub-routers."""
from fastapi import APIRouter

from app.modules.communication import announcements, calendar_api, inbox, messages

router = APIRouter()
for _m in (announcements, messages, inbox, calendar_api):
    router.include_router(_m.router)
