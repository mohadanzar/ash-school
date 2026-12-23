import datetime as dt
import decimal
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.administration.models import AuditLog


def to_jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set):
        return [to_jsonable(v) for v in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return float(value)
    return value


def row_to_dict(obj: Any, exclude: tuple[str, ...] = ("password_hash",)) -> dict:
    return {
        c.name: to_jsonable(getattr(obj, c.name))
        for c in obj.__table__.columns
        if c.name not in exclude
    }


async def audit(
    db: AsyncSession,
    user_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: Any = None,
    before: dict | None = None,
    after: dict | None = None,
    ip: str | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            before_data=to_jsonable(before) if before else None,
            after_data=to_jsonable(after) if after else None,
            ip_address=ip,
        )
    )
