import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationFailed
from app.modules.administration.models import AcademicYear


async def current_year_id(db: AsyncSession) -> uuid.UUID:
    """Id of the current academic year, or a clear error if none is activated yet."""
    yid = (
        await db.execute(select(AcademicYear.id).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    if yid is None:
        raise ValidationFailed("No current academic year is set. Create and activate one first.")
    return yid


async def optional_year_id(db: AsyncSession) -> uuid.UUID | None:
    """Current academic year id, or None when none is active (for screens that work without one)."""
    return (
        await db.execute(select(AcademicYear.id).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
