"""Shared finance helpers."""
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.finance.models import FeeInvoice
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian

MONEY = 2


def d(v) -> float:
    return round(float(v or 0), 2)


def balance(inv: FeeInvoice) -> float:
    return d(inv.total_amount) - d(inv.paid_amount)


def refresh_status(inv: FeeInvoice, today: date | None = None) -> None:
    """Recompute pending/partial/paid/overdue from amounts and due date. Cancelled stays cancelled."""
    if inv.status == "cancelled":
        return
    today = today or date.today()
    if balance(inv) <= 0:
        inv.status = "paid"
    elif inv.due_date < today:
        inv.status = "overdue"
    elif d(inv.paid_amount) > 0:
        inv.status = "partial"
    else:
        inv.status = "pending"


async def guardian_contacts(db: AsyncSession, student_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict]]:
    """Guardians per student: user_id, email, phone, is_primary, name."""
    rows = (await db.execute(
        select(StudentGuardian.student_id, StudentGuardian.is_primary, Guardian.id, Guardian.user_id, Guardian.email,
               Guardian.phone, Guardian.first_name, Guardian.last_name)
        .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(StudentGuardian.student_id.in_(student_ids), Guardian.deleted_at.is_(None))
        .order_by(StudentGuardian.is_primary.desc()))).all()
    out: dict[uuid.UUID, list[dict]] = {}
    for sid, prim, gid, uid, email, phone, fn, ln in rows:
        out.setdefault(sid, []).append({"guardian_id": gid, "user_id": uid, "email": email, "phone": phone,
                                        "is_primary": prim, "name": f"{fn} {ln}"})
    return out


async def student_for_enrollment(db: AsyncSession, enrollment_id: uuid.UUID) -> tuple[Enrollment, Student]:
    enr = await db.get(Enrollment, enrollment_id)
    return enr, await db.get(Student, enr.student_id)
