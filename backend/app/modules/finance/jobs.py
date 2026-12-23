"""Daily finance job: mark overdue invoices and send pending-fee reminders."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.finance.common import refresh_status
from app.modules.finance.invoices import send_reminders
from app.modules.finance.models import FeeInvoice


async def run_daily_finance_jobs(db: AsyncSession, send: bool = True) -> dict:
    today = date.today()
    marked = 0
    for inv in (await db.execute(select(FeeInvoice).where(FeeInvoice.status.in_(["pending", "partial"]),
                                                          FeeInvoice.due_date < today))).scalars():
        refresh_status(inv, today)
        marked += 1
    await db.flush()
    result = {"marked_overdue": marked}
    if send:
        result["reminders"] = await send_reminders(db, None, None, None, settings.fee_reminder_min_days_overdue)
    return result
