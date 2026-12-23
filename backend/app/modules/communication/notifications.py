"""Notification service used by every module.

    await notify(db, user_ids=[...], type="announcement", title="...", body="...")

Rules (see Architecture.md section 9):
  * in-app: always, delivered immediately (row status "sent").
  * email: queued, sent by the background worker (or `python -m app.cli process-queue`).
  * sms: ONLY for pending fee reminders. Pass `sms_to=[phone, ...]` explicitly; never by default.

Queued rows are processed by `process_queue`. The API process runs it in a small background loop
when BACKGROUND_WORKER=true, so no Celery/Redis is needed to run locally.
"""
import asyncio
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.messaging import send_email, send_sms
from app.modules.administration.models import User
from app.modules.communication.models import Notification, NotificationPreference

log = logging.getLogger("notifications")

# types that may not be switched off completely by the user (in-app is always on anyway)
MANDATORY_EMAIL_TYPES = {"announcement", "holiday", "fee_due"}


async def _email_opt_outs(db: AsyncSession, user_ids: list[uuid.UUID], type_: str) -> set[uuid.UUID]:
    if type_ in MANDATORY_EMAIL_TYPES or not user_ids:
        return set()
    rows = await db.execute(
        select(NotificationPreference.user_id).where(
            NotificationPreference.user_id.in_(user_ids),
            NotificationPreference.notification_type == type_,
            NotificationPreference.channel == "email",
            NotificationPreference.enabled.is_(False),
        )
    )
    return set(rows.scalars())


async def notify(
    db: AsyncSession,
    user_ids: list[uuid.UUID],
    *,
    type: str,
    title: str,
    body: str,
    payload: dict | None = None,
    email: bool = True,
    sms_to: list[str] | None = None,
    extra_email_to: list[str] | None = None,
) -> int:
    """Create notification rows. Returns the number of rows created.

    user_ids      users who get an in-app notification (and an email to their account address)
    sms_to        phone numbers for SMS (fee reminders only)
    extra_email_to  email addresses of people without a login (e.g. a guardian contact)
    """
    unique_ids = list(dict.fromkeys(user_ids))
    now = datetime.now(UTC)
    count = 0
    for uid in unique_ids:
        db.add(Notification(user_id=uid, type=type, title=title, body=body, payload=payload,
                            channel="in_app", status="sent", sent_at=now))
        count += 1
    if email and unique_ids:
        opt_out = await _email_opt_outs(db, unique_ids, type)
        users = (
            await db.execute(select(User.id, User.email).where(User.id.in_(unique_ids)))
        ).all()
        for uid, addr in users:
            if addr and uid not in opt_out:
                db.add(Notification(user_id=uid, recipient=addr, type=type, title=title, body=body,
                                    payload=payload, channel="email", status="queued"))
                count += 1
    for addr in dict.fromkeys(extra_email_to or []):
        db.add(Notification(recipient=addr, type=type, title=title, body=body, payload=payload,
                            channel="email", status="queued"))
        count += 1
    for phone in dict.fromkeys(sms_to or []):
        db.add(Notification(recipient=phone, type=type, title=title, body=body, payload=payload,
                            channel="sms", status="queued"))
        count += 1
    await db.flush()
    return count


async def process_queue(db: AsyncSession, limit: int = 50) -> int:
    """Send queued email/SMS rows. Safe to call repeatedly."""
    rows = (
        await db.execute(
            select(Notification)
            .where(Notification.status == "queued", Notification.channel.in_(["email", "sms"]))
            .order_by(Notification.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    ).scalars().all()
    for n in rows:
        if not n.recipient:
            n.status, n.error = "failed", "no recipient"
            continue
        if n.channel == "email":
            ok, err = await send_email(n.recipient, n.title or "School notification", n.body or "")
        else:
            ok, err = await send_sms(n.recipient, n.body or n.title or "")
        n.status = "sent" if ok else "failed"
        n.error = err
        n.sent_at = datetime.now(UTC) if ok else None
    await db.flush()
    return len(rows)


async def worker_loop(session_factory, interval: float = 5.0) -> None:
    """Background loop started by the API process (lifespan)."""
    while True:
        try:
            async with session_factory() as db:
                from app.modules.communication.announcements import publish_due

                await publish_due(db)
                n = await process_queue(db)
                await db.commit()
            if n:
                log.info("processed %s queued notifications", n)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("notification worker error")
        await asyncio.sleep(interval)
