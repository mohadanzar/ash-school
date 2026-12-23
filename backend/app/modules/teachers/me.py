"""Teacher home endpoints: /teachers/me/classes, /teachers/me/timetable, /teachers/me/coordinator-section."""
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import Forbidden, NotFound
from app.core.permissions import CurrentUser, get_current_user
from app.core.year import current_year_id
from app.modules.academics.models import (
    AttendanceRecord,
    AttendanceSubmission,
    Period,
    ReportCard,
    TimetableEntry,
    TimetableSubstitution,
)
from app.modules.administration.models import AcademicYear, Grade, GradeSubject, Section, Staff, Subject
from app.modules.students.models import Enrollment, Student
from app.modules.teachers.models import Teacher, TeachingAssignment

router = APIRouter(tags=["teachers"])


def require_teacher(cu: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if cu.teacher_id is None:
        raise Forbidden("This endpoint is for teachers")
    return cu


async def _strengths(db: AsyncSession, section_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not section_ids:
        return {}
    rows = (
        await db.execute(
            select(Enrollment.section_id, func.count())
            .where(Enrollment.section_id.in_(section_ids), Enrollment.status == "active")
            .group_by(Enrollment.section_id)
        )
    ).all()
    return dict(rows)


@router.get("/teachers/me/classes")
async def my_classes(
    academic_year_id: uuid.UUID | None = None,
    cu: CurrentUser = Depends(require_teacher),
    db: AsyncSession = Depends(get_db),
):
    year_id = academic_year_id or await current_year_id(db)
    rows = (
        await db.execute(
            select(TeachingAssignment, Section, Grade, Subject, GradeSubject.periods_per_week)
            .join(Section, Section.id == TeachingAssignment.section_id)
            .join(Grade, Grade.id == Section.grade_id)
            .join(Subject, Subject.id == TeachingAssignment.subject_id)
            .outerjoin(
                GradeSubject,
                (GradeSubject.grade_id == Section.grade_id) & (GradeSubject.subject_id == Subject.id),
            )
            .where(TeachingAssignment.teacher_id == cu.teacher_id, TeachingAssignment.academic_year_id == year_id)
            .order_by(Grade.level_order, Section.name, Subject.name)
        )
    ).all()
    coordinated = (
        await db.execute(
            select(Section, Grade)
            .join(Grade, Grade.id == Section.grade_id)
            .where(Section.academic_year_id == year_id, Section.coordinator_teacher_id == cu.teacher_id)
        )
    ).all()
    coord_ids = {s.id for s, _ in coordinated}
    strengths = await _strengths(db, list({r[1].id for r in rows} | coord_ids))
    items = [
        {
            "assignment_id": ta.id,
            "section_id": sec.id,
            "section": sec.name,
            "grade_id": g.id,
            "grade": g.name,
            "subject_id": sub.id,
            "subject": sub.name,
            "periods_per_week": ppw,
            "student_count": strengths.get(sec.id, 0),
            "is_coordinator": sec.id in coord_ids,
        }
        for ta, sec, g, sub, ppw in rows
    ]
    taught = {i["section_id"] for i in items}
    for sec, g in coordinated:  # coordinated section where the teacher takes no subject
        if sec.id not in taught:
            items.append(
                {
                    "assignment_id": None, "section_id": sec.id, "section": sec.name, "grade_id": g.id,
                    "grade": g.name, "subject_id": None, "subject": None, "periods_per_week": None,
                    "student_count": strengths.get(sec.id, 0), "is_coordinator": True,
                }
            )
    return {"academic_year_id": year_id, "items": items}


async def _year_for(db: AsyncSession, day: date) -> uuid.UUID:
    yid = (
        await db.execute(
            select(AcademicYear.id).where(AcademicYear.start_date <= day, AcademicYear.end_date >= day)
        )
    ).scalars().first()
    return yid or await current_year_id(db)


@router.get("/teachers/me/timetable")
async def my_timetable(
    week: date | None = None,
    cu: CurrentUser = Depends(require_teacher),
    db: AsyncSession = Depends(get_db),
):
    today = date.today()
    anchor = week or today
    monday = anchor - timedelta(days=anchor.weekday())
    sunday = monday + timedelta(days=6)
    year_id = await _year_for(db, anchor)

    base = (
        select(TimetableEntry, Period, Subject, Section, Grade)
        .join(Period, Period.id == TimetableEntry.period_id)
        .join(Subject, Subject.id == TimetableEntry.subject_id)
        .join(Section, Section.id == TimetableEntry.section_id)
        .join(Grade, Grade.id == Section.grade_id)
        .where(TimetableEntry.academic_year_id == year_id)
    )
    mine = (await db.execute(base.where(TimetableEntry.teacher_id == cu.teacher_id))).all()
    subs = (
        await db.execute(
            select(TimetableSubstitution)
            .where(TimetableSubstitution.substitution_date.between(monday, sunday))
        )
    ).scalars().all()
    sub_by_entry = {(s.timetable_entry_id, s.substitution_date): s for s in subs}
    covering = [s for s in subs if s.substitute_teacher_id == cu.teacher_id]

    names: dict[uuid.UUID, str] = {}
    tids = {s.substitute_teacher_id for s in subs}
    if tids:
        for tid, first, last in (
            await db.execute(
                select(Teacher.id, Staff.first_name, Staff.last_name)
                .join(Staff, Staff.id == Teacher.staff_id).where(Teacher.id.in_(tids))
            )
        ).all():
            names[tid] = f"{first} {last}"

    def item(entry, period, subject, section, grade, day: date, substitution=None) -> dict:
        return {
            "entry_id": entry.id,
            "date": day,
            "day_of_week": entry.day_of_week,
            "period_id": period.id,
            "period": period.name,
            "start_time": period.start_time,
            "end_time": period.end_time,
            "sort_order": period.sort_order,
            "subject_id": subject.id,
            "subject": subject.name,
            "section_id": section.id,
            "section": section.name,
            "grade": grade.name,
            "room": entry.room,
            "is_today": day == today,
            "substitution": substitution,
        }

    entries: list[dict] = []
    for entry, period, subject, section, grade in mine:
        day = monday + timedelta(days=entry.day_of_week - 1)
        sub = sub_by_entry.get((entry.id, day))
        marker = None
        if sub:
            marker = {
                "type": "substituted_out", "teacher_id": sub.substitute_teacher_id,
                "teacher_name": names.get(sub.substitute_teacher_id), "reason": sub.reason,
            }
        entries.append(item(entry, period, subject, section, grade, day, marker))
    if covering:
        cover_ids = {s.timetable_entry_id for s in covering}
        cover_rows = (await db.execute(base.where(TimetableEntry.id.in_(cover_ids)))).all()
        by_id = {r[0].id: r for r in cover_rows}
        for s in covering:
            if s.timetable_entry_id in by_id:
                entry, period, subject, section, grade = by_id[s.timetable_entry_id]
                entries.append(
                    item(entry, period, subject, section, grade, s.substitution_date,
                         {"type": "covering", "reason": s.reason})
                )
    entries.sort(key=lambda e: (e["date"], e["sort_order"]))
    days = [
        {
            "date": monday + timedelta(days=i),
            "day_of_week": i + 1,
            "periods": [e for e in entries if e["date"] == monday + timedelta(days=i)],
        }
        for i in range(6)
    ]
    return {
        "week_start": monday,
        "week_end": sunday,
        "academic_year_id": year_id,
        "today": today,
        "days": days,
        "today_periods": [e for e in entries if e["is_today"]],
    }


@router.get("/teachers/me/coordinator-section")
async def my_coordinator_section(
    cu: CurrentUser = Depends(require_teacher),
    db: AsyncSession = Depends(get_db),
):
    year_id = await current_year_id(db)
    row = (
        await db.execute(
            select(Section, Grade)
            .join(Grade, Grade.id == Section.grade_id)
            .where(Section.academic_year_id == year_id, Section.coordinator_teacher_id == cu.teacher_id)
        )
    ).first()
    if row is None:
        raise NotFound("You are not the coordinator of any section")
    sec, grade = row
    today = date.today()
    students = (
        await db.execute(
            select(Enrollment, Student)
            .join(Student, Student.id == Enrollment.student_id)
            .where(Enrollment.section_id == sec.id, Enrollment.status == "active", Student.deleted_at.is_(None))
            .order_by(Enrollment.roll_number, Student.first_name)
        )
    ).all()
    enr_ids = [e.id for e, _ in students]
    counts = dict(
        (
            await db.execute(
                select(AttendanceRecord.status, func.count())
                .where(AttendanceRecord.enrollment_id.in_(enr_ids or [uuid.uuid4()]),
                       AttendanceRecord.attendance_date == today)
                .group_by(AttendanceRecord.status)
            )
        ).all()
    )
    submitted = (
        await db.execute(
            select(AttendanceSubmission.id).where(
                AttendanceSubmission.section_id == sec.id, AttendanceSubmission.attendance_date == today
            )
        )
    ).first() is not None
    marked = sum(counts.values())
    missing_remarks = (
        await db.execute(
            select(func.count()).select_from(ReportCard).where(
                ReportCard.enrollment_id.in_(enr_ids or [uuid.uuid4()]),
                ReportCard.status != "published",
                func.coalesce(func.trim(ReportCard.coordinator_remarks), "") == "",
            )
        )
    ).scalar_one()
    return {
        "section": {
            "id": sec.id, "name": sec.name, "grade_id": grade.id, "grade": grade.name,
            "capacity": sec.capacity, "room": sec.room, "student_count": len(students),
        },
        "students": [
            {
                "student_id": s.id, "enrollment_id": e.id, "roll_number": e.roll_number,
                "admission_number": s.admission_number, "first_name": s.first_name,
                "last_name": s.last_name, "gender": s.gender, "photo_url": s.photo_url,
            }
            for e, s in students
        ],
        "attendance_today": {
            "date": today,
            "submitted": submitted,
            "marked": marked,
            "unmarked": max(len(students) - marked, 0),
            "by_status": counts,
        },
        "report_cards_missing_remarks": missing_remarks,
    }
