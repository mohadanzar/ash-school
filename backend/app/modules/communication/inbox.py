"""My notifications and channel preferences."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import NotFound, ValidationFailed
from app.core.permissions import CurrentUser, get_current_user
from app.modules.communication.models import Notification, NotificationPreference
from app.modules.communication.notifications import MANDATORY_EMAIL_TYPES

router = APIRouter(tags=["notifications"])


def _n(n: Notification) -> dict:
    return {"id": n.id, "type": n.type, "title": n.title, "body": n.body, "payload": n.payload,
            "created_at": n.created_at, "read_at": n.read_at, "is_read": n.read_at is not None}


@router.get("/notifications")
async def my_notifications(status: str | None = Query(default=None, pattern="^(unread|read)$"),
                           page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                           cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    base = select(Notification).where(Notification.user_id == cu.id, Notification.channel == "in_app")
    q = base
    if status == "unread":
        q = q.where(Notification.read_at.is_(None))
    elif status == "read":
        q = q.where(Notification.read_at.is_not(None))
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    unread = (await db.execute(select(func.count()).select_from(
        base.where(Notification.read_at.is_(None)).subquery()))).scalar_one()
    rows = (await db.execute(q.order_by(Notification.created_at.desc()).limit(page_size).offset((page - 1) * page_size))).scalars().all()
    return {"items": [_n(n) for n in rows], "total": total, "unread_count": unread, "page": page, "page_size": page_size}


@router.post("/notifications/read-all", status_code=204)
async def read_all(cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await db.execute(update(Notification).where(Notification.user_id == cu.id, Notification.channel == "in_app",
                                                Notification.read_at.is_(None)).values(read_at=datetime.now(timezone.utc)))


@router.post("/notifications/{nid}/read", status_code=204)
async def read_one(nid: uuid.UUID, cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    n = await db.get(Notification, nid)
    if n is None or n.user_id != cu.id or n.channel != "in_app":
        raise NotFound("Notification not found")
    if n.read_at is None:
        n.read_at = datetime.now(timezone.utc)


class PrefItem(BaseModel):
    notification_type: str
    channel: str
    enabled: bool


class PrefsIn(BaseModel):
    items: list[PrefItem]


@router.get("/notifications/preferences")
async def get_prefs(cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(NotificationPreference).where(NotificationPreference.user_id == cu.id))).scalars().all()
    return {"mandatory_email_types": sorted(MANDATORY_EMAIL_TYPES),
            "items": [{"notification_type": r.notification_type, "channel": r.channel, "enabled": r.enabled} for r in rows]}


@router.put("/notifications/preferences")
async def put_prefs(body: PrefsIn, cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    for it in body.items:
        if it.channel != "email":
            raise ValidationFailed("Only email preferences can be changed (in-app is always on; SMS is for fee reminders only)")
        if it.notification_type in MANDATORY_EMAIL_TYPES:
            raise ValidationFailed(f"'{it.notification_type}' emails cannot be switched off")
        row = await db.get(NotificationPreference, (cu.id, it.notification_type, it.channel))
        if row is None:
            db.add(NotificationPreference(user_id=cu.id, notification_type=it.notification_type, channel="email",
                                          enabled=it.enabled))
        else:
            row.enabled = it.enabled
    await db.flush()
    return await get_prefs(cu, db)
