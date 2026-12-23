"""Bell schedule, weekly timetables (section and teacher views), substitutions, free-teacher lookup."""
import uuid
from datetime import date, time

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.permissions import CurrentUser, assert_section_access, require_permission
from app.core.year import current_year_id
from app.modules.academics.models import Period, TimetableEntry, TimetableSubstitution
from app.modules.administration.models import Grade, GradeSubject, Section, Staff, Subject
from app.modules.teachers.models import Teacher, TeacherGradeEligibility, TeachingAssignment

router = APIRouter(tags=["timetable"])

DAYS = {1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday", 5: "Friday", 6: "Saturday", 7: "Sunday"}
PERIOD_TYPES = "^(class|break|lunch|assembly)$"


# ------------------------------------------------------------------ periods (bell schedule)


class PeriodIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    start_time: time
    end_time: time
    period_type: str = Field(default="class", pattern=PERIOD_TYPES)
    sort_order: int = Field(ge=0, le=100)


class PeriodPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    start_time: time | None = None
    end_time: time | None = None
    period_type: str | None = Field(default=None, pattern=PERIOD_TYPES)
    sort_order: int | None = Field(default=None, ge=0, le=100)


def _period_out(p: Period) -> dict:
    return {
        "id": p.id, "name": p.name, "start_time": p.start_time, "end_time": p.end_time,
        "period_type": p.period_type, "sort_order": p.sort_order,
    }


async def _assert_no_overlap(db: AsyncSession, start: time, end: time, exclude_id: int | None = None) -> None:
    if end <= start:
        raise ValidationFailed("A period must end after it starts")
    for p in (await db.execute(select(Period))).scalars():
        if p.id != exclude_id and start < p.end_time and p.start_time < end:
            raise Conflict(f"Overlaps with '{p.name}' ({p.start_time:%H:%M}-{p.end_time:%H:%M})")


@router.get("/periods")
async def list_periods(
    cu: CurrentUser = Depends(require_permission("timetable:read")), db: AsyncSession = Depends(get_db)
):
    rows = (await db.execute(select(Period).order_by(Period.sort_order, Period.start_time))).scalars().all()
    return {"items": [_period_out(p) for p in rows]}


@router.post("/periods", status_code=201)
async def create_period(
    body: PeriodIn,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    await _assert_no_overlap(db, body.start_time, body.end_time)
    p = Period(**body.model_dump())
    db.add(p)
    await db.flush()
    await audit(db, cu.id, "create", "period", str(p.id), None, _period_out(p))
    return _period_out(p)


@router.patch("/periods/{period_id}")
async def update_period(
    period_id: int,
    body: PeriodPatch,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    p = await db.get(Period, period_id)
    if p is None:
        raise NotFound("Period not found")
    before = _period_out(p)
    data = body.model_dump(exclude_unset=True)
    start = data.get("start_time", p.start_time)
    end = data.get("end_time", p.end_time)
    await _assert_no_overlap(db, start, end, exclude_id=p.id)
    if data.get("period_type") and data["period_type"] != "class" and p.period_type == "class":
        used = (
            await db.execute(select(TimetableEntry.id).where(TimetableEntry.period_id == p.id).limit(1))
        ).first()
        if used:
            raise Conflict("This period has timetable entries; clear them before making it a non-class slot")
    for k, v in data.items():
        setattr(p, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "period", str(p.id), before, _period_out(p))
    return _period_out(p)


@router.delete("/periods/{period_id}", status_code=204)
async def delete_period(
    period_id: int,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    p = await db.get(Period, period_id)
    if p is None:
        raise NotFound("Period not found")
    used = (await db.execute(select(TimetableEntry.id).where(TimetableEntry.period_id == p.id).limit(1))).first()
    if used:
        raise Conflict("This period is used in a timetable and cannot be deleted")
    await audit(db, cu.id, "delete", "period", str(p.id), _period_out(p), None)
    await db.delete(p)


# ------------------------------------------------------------------ validation helpers


class EntryIn(BaseModel):
    day_of_week: int = Field(ge=1, le=7)
    period_id: int
    subject_id: uuid.UUID
    teacher_id: uuid.UUID
    room: str | None = Field(default=None, max_length=30)


class EntryCreate(EntryIn):
    section_id: uuid.UUID


class EntryPatch(BaseModel):
    subject_id: uuid.UUID | None = None
    teacher_id: uuid.UUID | None = None
    room: str | None = Field(default=None, max_length=30)


class WeekIn(BaseModel):
    entries: list[EntryIn]


async def _section(db: AsyncSession, section_id: uuid.UUID) -> Section:
    s = await db.get(Section, section_id)
    if s is None:
        raise NotFound("Section not found")
    return s


async def _validate_entry(
    db: AsyncSession, section: Section, e: EntryIn, periods: dict[int, Period],
    allowed_subjects: set[uuid.UUID], eligible: dict[uuid.UUID, set[int]],
    assigned: dict[uuid.UUID, uuid.UUID],
) -> None:
    p = periods.get(e.period_id)
    if p is None:
        raise ValidationFailed(f"Unknown period {e.period_id}")
    if p.period_type != "class":
        raise ValidationFailed(f"'{p.name}' is a {p.period_type} slot; lessons can only go in class periods")
    if e.subject_id not in allowed_subjects:
        raise ValidationFailed("This subject is not taught in the section's grade")
    teacher_grades = eligible.get(e.teacher_id)
    if teacher_grades is None:
        raise ValidationFailed("Unknown teacher")
    if section.grade_id not in teacher_grades:
        raise ValidationFailed("The teacher is not eligible to teach this grade")
    owner = assigned.get(e.subject_id)
    if owner is not None and owner != e.teacher_id:
        raise ValidationFailed("This subject is assigned to a different teacher in this section")


async def _context(db: AsyncSession, section: Section, teacher_ids: set[uuid.UUID]):
    periods = {p.id: p for p in (await db.execute(select(Period))).scalars()}
    allowed = set(
        (await db.execute(select(GradeSubject.subject_id).where(GradeSubject.grade_id == section.grade_id)))
        .scalars()
    )
    eligible: dict[uuid.UUID, set[int]] = {}
    if teacher_ids:
        for tid in (await db.execute(select(Teacher.id).where(Teacher.id.in_(teacher_ids)))).scalars():
            eligible[tid] = set()
        for tid, gid in (
            await db.execute(
                select(TeacherGradeEligibility.teacher_id, TeacherGradeEligibility.grade_id)
                .where(TeacherGradeEligibility.teacher_id.in_(teacher_ids))
            )
        ).all():
            eligible[tid].add(gid)
    assigned = {
        a.subject_id: a.teacher_id
        for a in (
            await db.execute(select(TeachingAssignment).where(TeachingAssignment.section_id == section.id))
        ).scalars()
    }
    return periods, allowed, eligible, assigned


async def _teacher_clashes(
    db: AsyncSession, year_id: uuid.UUID, section_id: uuid.UUID, entries: list[EntryIn]
) -> list[dict]:
    """Teacher already teaching a different section in the same slot."""
    clashes = []
    for e in entries:
        row = (
            await db.execute(
                select(TimetableEntry, Section.name)
                .join(Section, Section.id == TimetableEntry.section_id)
                .where(
                    TimetableEntry.academic_year_id == year_id,
                    TimetableEntry.teacher_id == e.teacher_id,
                    TimetableEntry.day_of_week == e.day_of_week,
                    TimetableEntry.period_id == e.period_id,
                    TimetableEntry.section_id != section_id,
                )
            )
        ).first()
        if row:
            clashes.append(
                {"day_of_week": e.day_of_week, "period_id": e.period_id,
                 "teacher_id": str(e.teacher_id), "teaching_section": row[1]}
            )
    return clashes


def _entry_out(e: TimetableEntry) -> dict:
    return {
        "id": e.id, "section_id": e.section_id, "day_of_week": e.day_of_week, "period_id": e.period_id,
        "subject_id": e.subject_id, "teacher_id": e.teacher_id, "room": e.room,
    }


async def _grid(db: AsyncSession, where) -> dict:
    """Group entries (with names) into days -> periods for display."""
    periods = (
        await db.execute(select(Period).order_by(Period.sort_order, Period.start_time))
    ).scalars().all()
    rows = (
        await db.execute(
            select(TimetableEntry, Subject.name, Staff.first_name, Staff.last_name, Section.name, Grade.name)
            .join(Subject, Subject.id == TimetableEntry.subject_id)
            .join(Teacher, Teacher.id == TimetableEntry.teacher_id)
            .join(Staff, Staff.id == Teacher.staff_id)
            .join(Section, Section.id == TimetableEntry.section_id)
            .join(Grade, Grade.id == Section.grade_id)
            .where(where)
        )
    ).all()
    cell = {(e.day_of_week, e.period_id): (e, sub, f"{fn} {ln}", sec, gr) for e, sub, fn, ln, sec, gr in rows}
    days = []
    for d, label in DAYS.items():
        slots = []
        for p in periods:
            hit = cell.get((d, p.id))
            slot = {
                "period_id": p.id, "period": p.name, "period_type": p.period_type,
                "start_time": p.start_time, "end_time": p.end_time, "entry": None,
            }
            if hit:
                e, sub, tname, sec, gr = hit
                slot["entry"] = {
                    "id": e.id, "subject_id": e.subject_id, "subject": sub, "teacher_id": e.teacher_id,
                    "teacher": tname, "section_id": e.section_id, "section": sec, "grade": gr, "room": e.room,
                }
            slots.append(slot)
        days.append({"day_of_week": d, "day": label, "periods": slots})
    return {"periods": [_period_out(p) for p in periods], "days": days, "total_entries": len(rows)}


# ------------------------------------------------------------------ section timetable


@router.get("/timetable/sections/{section_id}")
async def section_timetable(
    section_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("timetable:read")),
    db: AsyncSession = Depends(get_db),
):
    section = await _section(db, section_id)
    if cu.guardian_id is not None and not cu.has_admin_scope and cu.teacher_id is None:
        from app.core.exceptions import Forbidden
        from app.core.permissions import visible_student_ids
        from app.modules.students.models import Enrollment

        kids = await visible_student_ids(db, cu) or []
        mine = (
            await db.execute(
                select(Enrollment.id).where(
                    Enrollment.section_id == section_id, Enrollment.student_id.in_(kids),
                    Enrollment.status == "active",
                ).limit(1)
            )
        ).first()
        if not mine:
            raise Forbidden("This is not your child's section")
    else:
        await assert_section_access(db, cu, section_id)
    out = await _grid(db, TimetableEntry.section_id == section_id)
    out["section_id"] = section_id
    return out


@router.put("/timetable/sections/{section_id}")
async def replace_section_timetable(
    section_id: uuid.UUID,
    body: WeekIn,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    section = await _section(db, section_id)
    seen: set[tuple[int, int]] = set()
    for e in body.entries:
        key = (e.day_of_week, e.period_id)
        if key in seen:
            raise ValidationFailed(f"Two lessons given for {DAYS[e.day_of_week]} period {e.period_id}")
        seen.add(key)
    periods, allowed, eligible, assigned = await _context(db, section, {e.teacher_id for e in body.entries})
    for e in body.entries:
        await _validate_entry(db, section, e, periods, allowed, eligible, assigned)
    clashes = await _teacher_clashes(db, section.academic_year_id, section_id, body.entries)
    if clashes:
        raise Conflict("Some teachers are already teaching another section in those slots", clashes)
    await db.execute(delete(TimetableEntry).where(TimetableEntry.section_id == section_id))
    await db.flush()
    for e in body.entries:
        db.add(TimetableEntry(academic_year_id=section.academic_year_id, section_id=section_id, **e.model_dump()))
    await db.flush()
    await audit(db, cu.id, "replace", "timetable", str(section_id), None, {"entries": len(body.entries)})
    out = await _grid(db, TimetableEntry.section_id == section_id)
    out["section_id"] = section_id
    return out


# ------------------------------------------------------------------ single entries


@router.post("/timetable/entries", status_code=201)
async def add_entry(
    body: EntryCreate,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    section = await _section(db, body.section_id)
    periods, allowed, eligible, assigned = await _context(db, section, {body.teacher_id})
    inner = EntryIn(**body.model_dump(exclude={"section_id"}))
    await _validate_entry(db, section, inner, periods, allowed, eligible, assigned)
    taken = (
        await db.execute(
            select(TimetableEntry.id).where(
                TimetableEntry.section_id == section.id,
                TimetableEntry.day_of_week == body.day_of_week,
                TimetableEntry.period_id == body.period_id,
            )
        )
    ).first()
    if taken:
        raise Conflict("The section already has a lesson in that slot")
    clashes = await _teacher_clashes(db, section.academic_year_id, section.id, [inner])
    if clashes:
        raise Conflict("The teacher is already teaching another section in that slot", clashes)
    e = TimetableEntry(academic_year_id=section.academic_year_id, **body.model_dump())
    db.add(e)
    await db.flush()
    await audit(db, cu.id, "create", "timetable_entry", str(e.id), None, _entry_out(e))
    return _entry_out(e)


@router.patch("/timetable/entries/{entry_id}")
async def update_entry(
    entry_id: uuid.UUID,
    body: EntryPatch,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    e = await db.get(TimetableEntry, entry_id)
    if e is None:
        raise NotFound("Timetable entry not found")
    before = _entry_out(e)
    data = body.model_dump(exclude_unset=True)
    merged = EntryIn(
        day_of_week=e.day_of_week, period_id=e.period_id,
        subject_id=data.get("subject_id", e.subject_id),
        teacher_id=data.get("teacher_id", e.teacher_id), room=data.get("room", e.room),
    )
    section = await _section(db, e.section_id)
    periods, allowed, eligible, assigned = await _context(db, section, {merged.teacher_id})
    await _validate_entry(db, section, merged, periods, allowed, eligible, assigned)
    if merged.teacher_id != e.teacher_id:
        clashes = await _teacher_clashes(db, section.academic_year_id, section.id, [merged])
        if clashes:
            raise Conflict("The teacher is already teaching another section in that slot", clashes)
    for k, v in data.items():
        setattr(e, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "timetable_entry", str(e.id), before, _entry_out(e))
    return _entry_out(e)


@router.delete("/timetable/entries/{entry_id}", status_code=204)
async def delete_entry(
    entry_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    e = await db.get(TimetableEntry, entry_id)
    if e is None:
        raise NotFound("Timetable entry not found")
    await db.execute(delete(TimetableSubstitution).where(TimetableSubstitution.timetable_entry_id == e.id))
    await audit(db, cu.id, "delete", "timetable_entry", str(e.id), _entry_out(e), None)
    await db.delete(e)


# ------------------------------------------------------------------ teacher timetable


@router.get("/timetable/teachers/{teacher_id}")
async def teacher_timetable(
    teacher_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("timetable:read")),
    db: AsyncSession = Depends(get_db),
):
    if await db.get(Teacher, teacher_id) is None:
        raise NotFound("Teacher not found")
    # teachers may only see their own grid; staff with admin scope see anyone's
    if not cu.has_admin_scope and cu.teacher_id != teacher_id:
        from app.core.exceptions import Forbidden

        raise Forbidden("You can only view your own timetable")
    year_id = await current_year_id(db)
    out = await _grid(db, (TimetableEntry.teacher_id == teacher_id) & (TimetableEntry.academic_year_id == year_id))
    out["teacher_id"] = teacher_id
    return out


# ------------------------------------------------------------------ substitutions


class SubstitutionIn(BaseModel):
    timetable_entry_id: uuid.UUID
    date: date
    substitute_teacher_id: uuid.UUID
    reason: str | None = Field(default=None, max_length=255)


async def _busy_teachers(db: AsyncSession, day: date, period_id: int) -> set[uuid.UUID]:
    """Teachers occupied in this slot: teaching it (and not substituted out) or covering for someone."""
    dow = day.isoweekday()
    busy: set[uuid.UUID] = set()
    if dow > 6:
        return busy
    year_id = await current_year_id(db)
    entries = (
        await db.execute(
            select(TimetableEntry).where(
                TimetableEntry.academic_year_id == year_id,
                TimetableEntry.day_of_week == dow,
                TimetableEntry.period_id == period_id,
            )
        )
    ).scalars().all()
    subs = {
        s.timetable_entry_id: s
        for s in (
            await db.execute(select(TimetableSubstitution).where(TimetableSubstitution.substitution_date == day))
        ).scalars()
    }
    for e in entries:
        s = subs.get(e.id)
        busy.add(s.substitute_teacher_id if s else e.teacher_id)
    return busy


@router.post("/timetable/substitutions", status_code=201)
async def create_substitution(
    body: SubstitutionIn,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    entry = await db.get(TimetableEntry, body.timetable_entry_id)
    if entry is None:
        raise NotFound("Timetable entry not found")
    if body.date.isoweekday() != entry.day_of_week:
        raise ValidationFailed(f"{body.date} is not a {DAYS[entry.day_of_week]}")
    if body.substitute_teacher_id == entry.teacher_id:
        raise ValidationFailed("The substitute must be a different teacher")
    section = await _section(db, entry.section_id)
    eligible = set(
        (
            await db.execute(
                select(TeacherGradeEligibility.grade_id).where(
                    TeacherGradeEligibility.teacher_id == body.substitute_teacher_id
                )
            )
        ).scalars()
    )
    if await db.get(Teacher, body.substitute_teacher_id) is None:
        raise ValidationFailed("Unknown substitute teacher")
    if section.grade_id not in eligible:
        raise ValidationFailed("The substitute is not eligible to teach this grade")
    if body.substitute_teacher_id in await _busy_teachers(db, body.date, entry.period_id):
        raise Conflict("The substitute is already teaching in that period")
    existing = (
        await db.execute(
            select(TimetableSubstitution).where(
                TimetableSubstitution.timetable_entry_id == entry.id,
                TimetableSubstitution.substitution_date == body.date,
            )
        )
    ).scalar_one_or_none()
    if existing:
        before = {"substitute_teacher_id": existing.substitute_teacher_id, "reason": existing.reason}
        existing.substitute_teacher_id = body.substitute_teacher_id
        existing.reason = body.reason
        sub = existing
        await audit(db, cu.id, "update", "substitution", str(sub.id), before,
                    {"substitute_teacher_id": sub.substitute_teacher_id, "reason": sub.reason})
    else:
        sub = TimetableSubstitution(
            timetable_entry_id=entry.id, substitution_date=body.date,
            substitute_teacher_id=body.substitute_teacher_id, reason=body.reason,
        )
        db.add(sub)
        try:
            await db.flush()
        except IntegrityError as exc:  # pragma: no cover - raced duplicate
            raise Conflict("A substitution already exists for this lesson and date") from exc
        await audit(db, cu.id, "create", "substitution", str(sub.id), None,
                    {"entry": str(entry.id), "date": str(body.date),
                     "substitute_teacher_id": str(sub.substitute_teacher_id)})
    await db.flush()
    return {
        "id": sub.id, "timetable_entry_id": entry.id, "date": sub.substitution_date,
        "original_teacher_id": entry.teacher_id, "substitute_teacher_id": sub.substitute_teacher_id,
        "reason": sub.reason,
    }


@router.delete("/timetable/substitutions/{sub_id}", status_code=204)
async def delete_substitution(
    sub_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("timetable:manage")),
    db: AsyncSession = Depends(get_db),
):
    sub = await db.get(TimetableSubstitution, sub_id)
    if sub is None:
        raise NotFound("Substitution not found")
    await audit(db, cu.id, "delete", "substitution", str(sub.id), None, None)
    await db.delete(sub)


@router.get("/timetable/free-teachers")
async def free_teachers(
    date_: date = Query(alias="date"),
    period_id: int = Query(),
    grade_id: int | None = None,
    cu: CurrentUser = Depends(require_permission("timetable:read")),
    db: AsyncSession = Depends(get_db),
):
    if await db.get(Period, period_id) is None:
        raise NotFound("Period not found")
    busy = await _busy_teachers(db, date_, period_id)
    q = (
        select(Teacher.id, Teacher.teacher_category, Staff.first_name, Staff.last_name)
        .join(Staff, Staff.id == Teacher.staff_id)
        .where(Staff.status == "active")
        .order_by(Staff.first_name)
    )
    if grade_id is not None:
        q = q.where(
            Teacher.id.in_(select(TeacherGradeEligibility.teacher_id).where(TeacherGradeEligibility.grade_id == grade_id))
        )
    rows = (await db.execute(q)).all()
    return {
        "date": date_, "period_id": period_id,
        "items": [
            {"teacher_id": tid, "name": f"{fn} {ln}", "category": cat}
            for tid, cat, fn, ln in rows if tid not in busy
        ],
    }
