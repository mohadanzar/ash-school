"""Daily attendance: marking (class coordinator), roster, history, monthly register, reports."""
import calendar
import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.permissions import (
    CurrentUser,
    assert_section_access,
    assert_student_visible,
    require_permission,
    teacher_section_ids,
)
from app.core.year import current_year_id
from app.modules.academics.models import AttendanceRecord, AttendanceSubmission
from app.modules.administration.models import AcademicYear, Grade, Section
from app.modules.communication.models import Holiday
from app.modules.communication.notifications import notify
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian

router = APIRouter(tags=["attendance"])

STATUSES = "^(present|absent|late|half_day|excused)$"
ATTENDED = case(
    (AttendanceRecord.status.in_(["present", "late"]), 1.0),
    (AttendanceRecord.status == "half_day", 0.5),
    else_=0.0,
)


def pct(attended: float, total: int) -> float | None:
    return round(attended * 100 / total, 2) if total else None


class AttendanceItem(BaseModel):
    enrollment_id: uuid.UUID
    status: str = Field(pattern=STATUSES)
    remarks: str | None = Field(default=None, max_length=255)


class MarkIn(BaseModel):
    date: date
    records: list[AttendanceItem] = Field(min_length=1)


class RecordPatch(BaseModel):
    status: str | None = Field(default=None, pattern=STATUSES)
    remarks: str | None = Field(default=None, max_length=255)
    reason: str = Field(min_length=3, max_length=255, description="Why the record is being corrected")


def _require_staff_view(cu: CurrentUser) -> None:
    """Section-level attendance is for staff. Parents use the per-student endpoint."""
    if not (cu.has_admin_scope or cu.is_teacher):
        raise Forbidden("Section attendance is only available to staff")


async def _get_section(db: AsyncSession, section_id: uuid.UUID) -> Section:
    s = await db.get(Section, section_id)
    if s is None:
        raise NotFound("Section not found")
    return s


async def _active_enrollments(db: AsyncSession, section_id: uuid.UUID):
    return (
        await db.execute(
            select(Enrollment, Student)
            .join(Student, Student.id == Enrollment.student_id)
            .where(
                Enrollment.section_id == section_id,
                Enrollment.status == "active",
                Student.deleted_at.is_(None),
            )
            .order_by(Enrollment.roll_number, Student.first_name)
        )
    ).all()


# ------------------------------------------------------------------ roster


@router.get("/attendance/sections/{section_id}")
async def section_roster(
    section_id: uuid.UUID,
    date: date = Query(...),
    cu: CurrentUser = Depends(require_permission("attendance:read")),
    db: AsyncSession = Depends(get_db),
):
    _require_staff_view(cu)
    section = await _get_section(db, section_id)
    await assert_section_access(db, cu, section_id)
    rows = await _active_enrollments(db, section_id)
    marked = {
        r.enrollment_id: r
        for r in (
            await db.execute(
                select(AttendanceRecord).where(
                    AttendanceRecord.attendance_date == date,
                    AttendanceRecord.enrollment_id.in_([e.id for e, _ in rows] or [uuid.uuid4()]),
                )
            )
        ).scalars()
    }
    submission = (
        await db.execute(
            select(AttendanceSubmission).where(
                AttendanceSubmission.section_id == section_id, AttendanceSubmission.attendance_date == date
            )
        )
    ).scalar_one_or_none()
    holiday = await _holiday_on(db, section.academic_year_id, date)
    return {
        "section_id": section_id,
        "date": date,
        "submitted": submission is not None,
        "submitted_at": submission.submitted_at if submission else None,
        "is_holiday": holiday is not None,
        "holiday_name": holiday.name if holiday else None,
        "can_mark": section_id in cu.coordinator_section_ids or cu.has_admin_scope,
        "items": [
            {
                "enrollment_id": e.id,
                "student_id": s.id,
                "roll_number": e.roll_number,
                "name": f"{s.first_name} {s.last_name}",
                "photo_url": s.photo_url,
                "record_id": marked[e.id].id if e.id in marked else None,
                "status": marked[e.id].status if e.id in marked else None,
                "remarks": marked[e.id].remarks if e.id in marked else None,
            }
            for e, s in rows
        ],
    }


async def _holiday_on(db: AsyncSession, year_id: uuid.UUID, day: date) -> Holiday | None:
    return (
        await db.execute(
            select(Holiday).where(
                Holiday.academic_year_id == year_id, Holiday.start_date <= day, Holiday.end_date >= day
            )
        )
    ).scalars().first()


# ------------------------------------------------------------------ marking


async def _notify_absent(
    db: AsyncSession, absent: list[tuple[Enrollment, Student]], day: date
) -> int:
    if not absent:
        return 0
    links = (
        await db.execute(
            select(StudentGuardian.student_id, Guardian.user_id, Guardian.email)
            .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
            .where(
                StudentGuardian.student_id.in_([s.id for _, s in absent]), Guardian.deleted_at.is_(None)
            )
        )
    ).all()
    by_student: dict[uuid.UUID, tuple[list, list]] = {}
    for sid, uid, email in links:
        users, emails = by_student.setdefault(sid, ([], []))
        if uid:
            users.append(uid)
        elif email:
            emails.append(email)
    sent = 0
    for e, s in absent:
        users, emails = by_student.get(s.id, ([], []))
        if not users and not emails:
            continue
        sent += await notify(
            db, users, type="absence",
            title=f"{s.first_name} was absent on {day.strftime('%d %b %Y')}",
            body=f"{s.first_name} {s.last_name} was marked absent on {day.strftime('%A, %d %B %Y')}. "
                 "Please contact the class coordinator if this is unexpected.",
            payload={"student_id": str(s.id), "date": day.isoformat()},
            extra_email_to=emails,
        )
    return sent


@router.post("/attendance/sections/{section_id}")
async def mark_attendance(
    section_id: uuid.UUID,
    body: MarkIn,
    cu: CurrentUser = Depends(require_permission("attendance:mark")),
    db: AsyncSession = Depends(get_db),
):
    section = await _get_section(db, section_id)
    await assert_section_access(db, cu, section_id, coordinator_only=True)
    today = date.today()
    day = body.date
    if day > today:
        raise ValidationFailed("Attendance cannot be marked for a future date")
    privileged = cu.can("attendance:update")
    if day < today - timedelta(days=settings.attendance_edit_window_days) and not privileged:
        raise Forbidden(
            f"Attendance older than {settings.attendance_edit_window_days} days can only be changed "
            "by a user with the attendance:update permission"
        )
    if day.isoweekday() == 7 and not privileged:
        raise Conflict("Sunday is not a school day")
    holiday = await _holiday_on(db, section.academic_year_id, day)
    if holiday and not privileged:
        raise Conflict(f"{day} is a holiday ({holiday.name})")

    roster = await _active_enrollments(db, section_id)
    by_id = {e.id: (e, s) for e, s in roster}
    seen: set[uuid.UUID] = set()
    for item in body.records:
        if item.enrollment_id in seen:
            raise ValidationFailed("A student appears twice in the attendance list")
        seen.add(item.enrollment_id)
        if item.enrollment_id not in by_id:
            raise ValidationFailed("The list contains a student who is not enrolled in this section")
    missing = set(by_id) - seen
    if missing:
        names = ", ".join(by_id[m][1].first_name for m in list(missing)[:5])
        raise ValidationFailed(f"Attendance is missing for {len(missing)} student(s): {names}")

    existing = {
        r.enrollment_id: r
        for r in (
            await db.execute(
                select(AttendanceRecord).where(
                    AttendanceRecord.attendance_date == day,
                    AttendanceRecord.enrollment_id.in_(list(by_id)),
                )
            )
        ).scalars()
    }
    changes: dict[str, dict] = {}
    newly_absent: list[tuple[Enrollment, Student]] = []
    for item in body.records:
        rec = existing.get(item.enrollment_id)
        if rec is None:
            db.add(
                AttendanceRecord(
                    enrollment_id=item.enrollment_id, attendance_date=day, status=item.status,
                    remarks=item.remarks, marked_by=cu.id,
                )
            )
            if item.status == "absent":
                newly_absent.append(by_id[item.enrollment_id])
        elif rec.status != item.status or (rec.remarks or None) != (item.remarks or None):
            changes[str(item.enrollment_id)] = {
                "before": {"status": rec.status, "remarks": rec.remarks},
                "after": {"status": item.status, "remarks": item.remarks},
            }
            if item.status == "absent" and rec.status != "absent":
                newly_absent.append(by_id[item.enrollment_id])
            rec.status, rec.remarks, rec.marked_by = item.status, item.remarks, cu.id

    submission = (
        await db.execute(
            select(AttendanceSubmission).where(
                AttendanceSubmission.section_id == section_id, AttendanceSubmission.attendance_date == day
            )
        )
    ).scalar_one_or_none()
    if submission is None:
        db.add(AttendanceSubmission(section_id=section_id, attendance_date=day, submitted_by=cu.id))
    if changes:
        await audit(
            db, cu.id, "update", "attendance", f"{section_id}:{day}",
            before={k: v["before"] for k, v in changes.items()},
            after={k: v["after"] for k, v in changes.items()},
        )
    await db.flush()
    notified = await _notify_absent(db, newly_absent, day)
    counts: dict[str, int] = {}
    for item in body.records:
        counts[item.status] = counts.get(item.status, 0) + 1
    return {
        "section_id": section_id, "date": day, "saved": len(body.records),
        "changed": len(changes), "counts": counts, "notifications_created": notified,
    }


@router.patch("/attendance/{record_id}")
async def correct_record(
    record_id: uuid.UUID,
    body: RecordPatch,
    cu: CurrentUser = Depends(require_permission("attendance:update")),
    db: AsyncSession = Depends(get_db),
):
    rec = await db.get(AttendanceRecord, record_id)
    if rec is None:
        raise NotFound("Attendance record not found")
    before = {"status": rec.status, "remarks": rec.remarks}
    if body.status is not None:
        rec.status = body.status
    if body.remarks is not None:
        rec.remarks = body.remarks
    rec.marked_by = cu.id
    await db.flush()
    await audit(
        db, cu.id, "update", "attendance_record", rec.id, before,
        {"status": rec.status, "remarks": rec.remarks, "reason": body.reason},
    )
    return {"id": rec.id, "enrollment_id": rec.enrollment_id, "date": rec.attendance_date,
            "status": rec.status, "remarks": rec.remarks}


# ------------------------------------------------------------------ student history


@router.get("/attendance/students/{student_id}")
async def student_attendance(
    student_id: uuid.UUID,
    from_: date | None = Query(default=None, alias="from"),
    to: date | None = None,
    cu: CurrentUser = Depends(require_permission("attendance:read")),
    db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)
    year = (
        await db.execute(select(AcademicYear).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    start = from_ or (year.start_date if year else date.today() - timedelta(days=365))
    end = to or date.today()
    if end < start:
        raise ValidationFailed("'to' must not be before 'from'")
    rows = (
        await db.execute(
            select(AttendanceRecord)
            .join(Enrollment, Enrollment.id == AttendanceRecord.enrollment_id)
            .where(
                Enrollment.student_id == student_id,
                AttendanceRecord.attendance_date.between(start, end),
            )
            .order_by(AttendanceRecord.attendance_date)
        )
    ).scalars().all()
    counts: dict[str, int] = {}
    attended = 0.0
    for r in rows:
        counts[r.status] = counts.get(r.status, 0) + 1
        attended += 1.0 if r.status in ("present", "late") else 0.5 if r.status == "half_day" else 0.0
    return {
        "student_id": student_id, "from": start, "to": end, "days_marked": len(rows),
        "counts": counts, "percentage": pct(attended, len(rows)),
        "items": [
            {"id": r.id, "date": r.attendance_date, "status": r.status, "remarks": r.remarks} for r in rows
        ],
    }


# ------------------------------------------------------------------ monthly register


@router.get("/attendance/sections/{section_id}/summary")
async def monthly_register(
    section_id: uuid.UUID,
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM"),
    cu: CurrentUser = Depends(require_permission("attendance:read")),
    db: AsyncSession = Depends(get_db),
):
    _require_staff_view(cu)
    await _get_section(db, section_id)
    await assert_section_access(db, cu, section_id)
    y, m = int(month[:4]), int(month[5:])
    first, last = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    roster = await _active_enrollments(db, section_id)
    recs = (
        await db.execute(
            select(AttendanceRecord).where(
                AttendanceRecord.attendance_date.between(first, last),
                AttendanceRecord.enrollment_id.in_([e.id for e, _ in roster] or [uuid.uuid4()]),
            )
        )
    ).scalars().all()
    per: dict[uuid.UUID, dict[str, str]] = {}
    for r in recs:
        per.setdefault(r.enrollment_id, {})[r.attendance_date.isoformat()] = r.status
    school_days = sorted({r.attendance_date for r in recs})
    items = []
    for e, s in roster:
        days = per.get(e.id, {})
        attended = sum(1.0 if v in ("present", "late") else 0.5 if v == "half_day" else 0.0 for v in days.values())
        items.append(
            {
                "enrollment_id": e.id, "student_id": s.id, "roll_number": e.roll_number,
                "name": f"{s.first_name} {s.last_name}", "days": days,
                "present": sum(1 for v in days.values() if v in ("present", "late")),
                "absent": sum(1 for v in days.values() if v == "absent"),
                "half_day": sum(1 for v in days.values() if v == "half_day"),
                "excused": sum(1 for v in days.values() if v == "excused"),
                "percentage": pct(attended, len(days)),
            }
        )
    return {"section_id": section_id, "month": month,
            "school_days": [d.isoformat() for d in school_days], "items": items}


# ------------------------------------------------------------------ reports


@router.get("/attendance/reports/daily")
async def daily_report(
    date: date = Query(...),
    cu: CurrentUser = Depends(require_permission("attendance:report")),
    db: AsyncSession = Depends(get_db),
):
    year_id = await current_year_id(db)
    scope = None if cu.has_admin_scope else await teacher_section_ids(db, cu)
    sec_stmt = (
        select(Section, Grade.name)
        .join(Grade, Grade.id == Section.grade_id)
        .where(Section.academic_year_id == year_id)
        .order_by(Grade.level_order, Section.name)
    )
    if scope is not None:
        sec_stmt = sec_stmt.where(Section.id.in_(scope or [uuid.uuid4()]))
    sections = (await db.execute(sec_stmt)).all()
    submitted = set(
        (
            await db.execute(
                select(AttendanceSubmission.section_id).where(AttendanceSubmission.attendance_date == date)
            )
        ).scalars()
    )
    counts = (
        await db.execute(
            select(Enrollment.section_id, AttendanceRecord.status, func.count())
            .join(Enrollment, Enrollment.id == AttendanceRecord.enrollment_id)
            .where(AttendanceRecord.attendance_date == date)
            .group_by(Enrollment.section_id, AttendanceRecord.status)
        )
    ).all()
    per: dict[uuid.UUID, dict[str, int]] = {}
    for sid, status, n in counts:
        per.setdefault(sid, {})[status] = n
    items, total_present, total_marked = [], 0, 0
    for sec, grade_name in sections:
        c = per.get(sec.id, {})
        marked = sum(c.values())
        present = c.get("present", 0) + c.get("late", 0)
        total_present += present
        total_marked += marked
        items.append(
            {
                "section_id": sec.id, "section": f"{grade_name} {sec.name}", "submitted": sec.id in submitted,
                "present": present, "absent": c.get("absent", 0), "half_day": c.get("half_day", 0),
                "excused": c.get("excused", 0), "marked": marked,
            }
        )
    return {
        "date": date,
        "sections_total": len(items),
        "sections_submitted": sum(1 for i in items if i["submitted"]),
        "unmarked_sections": [i["section"] for i in items if not i["submitted"]],
        "present_percentage": pct(total_present, total_marked),
        "items": items,
    }


@router.get("/attendance/reports/defaulters")
async def defaulters(
    threshold: float = Query(75, ge=0, le=100),
    from_: date | None = Query(default=None, alias="from"),
    to: date | None = None,
    section_id: uuid.UUID | None = None,
    min_days: int = Query(5, ge=1, description="Ignore students with fewer marked days"),
    cu: CurrentUser = Depends(require_permission("attendance:report")),
    db: AsyncSession = Depends(get_db),
):
    year = (
        await db.execute(select(AcademicYear).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    if year is None:
        raise ValidationFailed("No current academic year is set. Create and activate one first.")
    start, end = from_ or year.start_date, to or date.today()
    attended = func.sum(ATTENDED)
    total = func.count(AttendanceRecord.id)
    stmt = (
        select(Enrollment.id, Student, Section, Grade.name, attended.label("attended"), total.label("total"))
        .join(AttendanceRecord, AttendanceRecord.enrollment_id == Enrollment.id)
        .join(Student, Student.id == Enrollment.student_id)
        .join(Section, Section.id == Enrollment.section_id)
        .join(Grade, Grade.id == Section.grade_id)
        .where(
            Enrollment.academic_year_id == year.id,
            Enrollment.status == "active",
            AttendanceRecord.attendance_date.between(start, end),
        )
        .group_by(Enrollment.id, Student.id, Section.id, Grade.name)
        .having(total >= min_days)
        .having(attended * 100.0 / total < threshold)
        .order_by((attended * 100.0 / total))
    )
    if not cu.has_admin_scope:
        stmt = stmt.where(Section.id.in_(await teacher_section_ids(db, cu) or [uuid.uuid4()]))
    if section_id:
        stmt = stmt.where(Section.id == section_id)
    rows = (await db.execute(stmt)).all()
    return {
        "threshold": threshold, "from": start, "to": end,
        "items": [
            {
                "enrollment_id": eid, "student_id": s.id, "name": f"{s.first_name} {s.last_name}",
                "section_id": sec.id, "section": f"{gname} {sec.name}",
                "days_marked": int(t), "percentage": pct(float(a or 0), int(t)),
            }
            for eid, s, sec, gname, a, t in rows
        ],
    }
