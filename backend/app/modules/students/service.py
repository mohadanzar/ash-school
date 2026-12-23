"""Shared student-module helpers: masking, enrollment capacity rules, guardian reuse."""
import uuid
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.security import decrypt_field
from app.modules.administration.models import Grade, Section
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian

RELATIONSHIPS = "^(mother|father|guardian|grandparent|other)$"


def dump(obj, **extra) -> dict:
    d = {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
    d.update(extra)
    return d


def mask_aadhaar(stored: str | None) -> str | None:
    """Return only the last 4 digits (e.g. XXXXXXXX1234). The raw value is never returned."""
    raw = decrypt_field(stored)
    if not raw:
        return None
    digits = "".join(ch for ch in raw if ch.isdigit()) or raw
    return "X" * max(len(digits) - 4, 0) + digits[-4:]


def student_dict(s: Student, **extra) -> dict:
    d = dump(s)
    d.pop("aadhaar_number", None)
    d["aadhaar_masked"] = mask_aadhaar(s.aadhaar_number)
    d.pop("deleted_at", None)
    d.update(extra)
    return d


async def get_student(db: AsyncSession, student_id: uuid.UUID) -> Student:
    s = await db.get(Student, student_id)
    if s is None or s.deleted_at is not None:
        raise NotFound("Student not found")
    return s


async def get_section(db: AsyncSession, section_id: uuid.UUID, lock: bool = False) -> Section:
    stmt = select(Section).where(Section.id == section_id)
    if lock:
        stmt = stmt.with_for_update()
    section = (await db.execute(stmt)).scalar_one_or_none()
    if section is None:
        raise NotFound("Section not found")
    return section


async def active_count(db: AsyncSession, section_id: uuid.UUID) -> int:
    return (
        await db.execute(
            select(func.count()).select_from(Enrollment).where(
                Enrollment.section_id == section_id, Enrollment.status == "active"
            )
        )
    ).scalar_one()


async def next_roll(db: AsyncSession, section_id: uuid.UUID) -> int:
    top = (
        await db.execute(select(func.max(Enrollment.roll_number)).where(Enrollment.section_id == section_id))
    ).scalar_one()
    return (top or 0) + 1


async def create_enrollment(
    db: AsyncSession,
    student: Student,
    section: Section,
    *,
    roll_number: int | None = None,
    enrolled_on: date | None = None,
) -> Enrollment:
    """Enroll a student in a section for the section's academic year.
    Enforces: one enrollment per student per year, section capacity, unique roll number."""
    if (
        await db.execute(
            select(Enrollment.id).where(
                Enrollment.student_id == student.id, Enrollment.academic_year_id == section.academic_year_id
            )
        )
    ).first():
        raise Conflict("Student is already enrolled for this academic year")
    # lock the section row so two concurrent allocations cannot overfill it
    await get_section(db, section.id, lock=True)
    if await active_count(db, section.id) >= section.capacity:
        raise Conflict(f"Section is full (capacity {section.capacity})")
    if roll_number is not None:
        if (
            await db.execute(
                select(Enrollment.id).where(
                    Enrollment.section_id == section.id, Enrollment.roll_number == roll_number
                )
            )
        ).first():
            raise Conflict(f"Roll number {roll_number} is already used in this section")
    else:
        roll_number = await next_roll(db, section.id)
    enr = Enrollment(
        student_id=student.id,
        academic_year_id=section.academic_year_id,
        section_id=section.id,
        roll_number=roll_number,
        enrolled_on=enrolled_on or date.today(),
        status="active",
    )
    db.add(enr)
    await db.flush()
    return enr


async def find_or_create_guardian(
    db: AsyncSession,
    *,
    first_name: str,
    last_name: str,
    phone: str,
    email: str | None = None,
    **extra,
) -> tuple[Guardian, bool]:
    """Siblings share a guardian: reuse an existing guardian with the same phone number."""
    existing = (
        await db.execute(
            select(Guardian).where(Guardian.phone == phone, Guardian.deleted_at.is_(None)).limit(1)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, False
    g = Guardian(first_name=first_name, last_name=last_name, phone=phone, email=email, **extra)
    db.add(g)
    await db.flush()
    return g, True


async def link_guardian(
    db: AsyncSession,
    student_id: uuid.UUID,
    guardian_id: uuid.UUID,
    *,
    relationship: str = "guardian",
    is_primary: bool = False,
    is_emergency_contact: bool = False,
    can_pickup: bool = True,
    has_fee_responsibility: bool = False,
) -> StudentGuardian:
    if (
        await db.execute(
            select(StudentGuardian).where(
                StudentGuardian.student_id == student_id, StudentGuardian.guardian_id == guardian_id
            )
        )
    ).first():
        raise Conflict("Guardian is already linked to this student")
    if is_primary:
        await clear_primary(db, student_id)
    link = StudentGuardian(
        student_id=student_id,
        guardian_id=guardian_id,
        relationship=relationship,
        is_primary=is_primary,
        is_emergency_contact=is_emergency_contact,
        can_pickup=can_pickup,
        has_fee_responsibility=has_fee_responsibility,
    )
    db.add(link)
    await db.flush()
    return link


async def clear_primary(db: AsyncSession, student_id: uuid.UUID) -> None:
    rows = (
        await db.execute(
            select(StudentGuardian).where(
                StudentGuardian.student_id == student_id, StudentGuardian.is_primary.is_(True)
            )
        )
    ).scalars()
    for r in rows:
        r.is_primary = False
    await db.flush()


async def current_enrollment(db: AsyncSession, student_id: uuid.UUID, year_id: uuid.UUID):
    """(Enrollment, Section, Grade) of the student in a year, or None."""
    return (
        await db.execute(
            select(Enrollment, Section, Grade)
            .join(Section, Section.id == Enrollment.section_id)
            .join(Grade, Grade.id == Section.grade_id)
            .where(Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id)
        )
    ).first()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationFailed(message)
