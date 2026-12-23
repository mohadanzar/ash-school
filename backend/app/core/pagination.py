from typing import Any

from fastapi import Query
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession


class PageParams:
    def __init__(
        self,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100),
    ):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


async def paginate(
    db: AsyncSession, stmt: Select, params: PageParams, mapper=None
) -> dict[str, Any]:
    """Run a SELECT with pagination. `mapper` converts each row to a dict/schema."""
    total = (await db.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (await db.execute(stmt.limit(params.page_size).offset(params.offset))).all()
    items = [mapper(r) if mapper else r for r in rows]
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}
