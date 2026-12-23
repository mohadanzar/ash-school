"""Teacher management: profiles, qualifications, grade eligibility, specializations, workload,
teaching assignments, specialists/consultants. Teacher home endpoints live in `me.py`."""
import uuid
from datetime import date, time

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit, row_to_dict
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, require_permission
from app.core.types import Email
from app.core.year import current_year_id, optional_year_id
from app.modules.academics.models import TimetableEntry
from app.modules.administration.models import AcademicYear, Grade, GradeSubject, Section, Staff, Subject
from app.modules.administration.people import StaffIn, create_staff_member
from app.modules.teachers import me
from app.modules.teachers.models import (
    ConsultantSession,
    Teacher,
    TeacherGradeEligibility,
    TeacherQualification,
    TeacherSpecialization,
    TeachingAssignment,
)

router = APIRouter(tags=["teachers"])
router.include_router(me.router)  # /teachers/me/* must be registered before /teachers/{teacher_id}

CATEGORY = "^(subject_teacher|specialist|consultant)$"


def _dump(obj, **extra) -> dict:
    d = {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
    d.update(extra)
    return d


# ------------------------------------------------------------------ schemas


class TeacherIn(StaffIn):
    """Same as staff registration, but staff_type is always forced to 'teaching'."""

    staff_type: str = "teaching"


class TeacherPatch(BaseModel):
    teacher_category: str | None = Field(default=None, pattern=CATEGORY)
    highest_qualification: str | None = Field(default=None, max_length=100)
    experience_years: float | None = Field(default=None, ge=0, le=60)
    bio: str | None = None
    max_periods_per_week: int | None = Field(default=None, ge=1, le=60)
    # staff-side fields
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    phone: str | None = Field(default=None, min_length=5, max_length=20)
    email: Email | None = None
    designation: str | None = Field(default=None, max_length=100)
    address: str | None = None


STAFF_PATCH_FIELDS = {"first_name", "last_name", "phone", "email", "designation", "address"}


class QualificationIn(BaseModel):
    degree: str = Field(min_length=1, max_length=100)
    institution: str | None = Field(default=None, max_length=150)
    year: int | None = Field(default=None, ge=1950, le=2100)
    certificate_url: str | None = None


class GradesIn(BaseModel):
    grade_ids: list[int]
    primary_grade_ids: list[int] = Field(default_factory=list)


class SpecializationIn(BaseModel):
    specialization: str = Field(min_length=1, max_length=100)
    subject_id: uuid.UUID | None = None
    is_consultant: bool = False
    consultant_fee_per_session: float | None = Field(default=None, ge=0)
    available_days: list[str] | None = None


class SpecializationsIn(BaseModel):
    items: list[SpecializationIn]


class AssignmentIn(BaseModel):
    section_id: uuid.UUID
    subject_id: uuid.UUID
    teacher_id: uuid.UUID
    academic_year_id: uuid.UUID | None = None


class SessionIn(BaseModel):
    teacher_id: uuid.UUID
    section_id: uuid.UUID | None = None
    session_date: date
    start_time: time | None = None
    end_time: time | None = None
    topic: str | None = Field(default=None, max_length=200)
    fee: float | None = Field(default=None, ge=0)
    notes: str | None = None


class SessionPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(completed|cancelled)$")
    session_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    topic: str | None = Field(default=None, max_length=200)
    fee: float | None = Field(default=None, ge=0)
    notes: str | None = None


# ------------------------------------------------------------------ helpers


async def _get_teacher(db: AsyncSession, teacher_id: uuid.UUID) -> tuple[Teacher, Staff]:
    row = (
        await db.execute(
            select(Teacher, Staff).join(Staff, Staff.id == Teacher.staff_id).where(
                Teacher.id == teacher_id, Staff.deleted_at.is_(None)
            )
        )
    ).first()
    if row is None:
        raise NotFound("Teacher not found")
    return row


def _staff_view(s: Staff) -> dict:
    return {
        "staff_id": s.id,
        "employee_code": s.employee_code,
        "first_name": s.first_name,
        "last_name": s.last_name,
        "phone": s.phone,
        "email": s.email,
        "designation": s.designation,
        "employment_type": s.employment_type,
        "joining_date": s.joining_date,
        "status": s.status,
        "photo_url": s.photo_url,
    }


def _teacher_list_item(t: Teacher, s: Staff, grade_ids: list[int], specs: list[str]) -> dict:
    return {
        "id": t.id,
        "teacher_category": t.teacher_category,
        "highest_qualification": t.highest_qualification,
        "experience_years": t.experience_years,
        "max_periods_per_week": t.max_periods_per_week,
        **_staff_view(s),
        "grade_ids": grade_ids,
        "specializations": specs,
    }


async def _grade_ids(db: AsyncSession, teacher_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[int]]:
    out: dict[uuid.UUID, list[int]] = {}
    for tid, gid in (
        await db.execute(
            select(TeacherGradeEligibility.teacher_id, TeacherGradeEligibility.grade_id)
            .where(TeacherGradeEligibility.teacher_id.in_(teacher_ids or [uuid.uuid4()]))
            .order_by(TeacherGradeEligibility.grade_id)
        )
    ).all():
        out.setdefault(tid, []).append(gid)
    return out


async def _spec_names(db: AsyncSession, teacher_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    out: dict[uuid.UUID, list[str]] = {}
    for tid, name in (
        await db.execute(
            select(TeacherSpecialization.teacher_id, TeacherSpecialization.specialization)
            .where(TeacherSpecialization.teacher_id.in_(teacher_ids or [uuid.uuid4()]))
        )
    ).all():
        out.setdefault(tid, []).append(name)
    return out


def _teacher_query(category=None, grade_id=None, specialization=None, categories=None):
    stmt = select(Teacher, Staff).join(Staff, Staff.id == Teacher.staff_id).where(Staff.deleted_at.is_(None))
    if category:
        stmt = stmt.where(Teacher.teacher_category == category)
    if categories:
        stmt = stmt.where(Teacher.teacher_category.in_(categories))
    if grade_id:
        stmt = stmt.where(
            Teacher.id.in_(select(TeacherGradeEligibility.teacher_id).where(TeacherGradeEligibility.grade_id == grade_id))
        )
    if specialization:
        stmt = stmt.where(
            Teacher.id.in_(
                select(TeacherSpecialization.teacher_id).where(
                    TeacherSpecialization.specialization.ilike(f"%{specialization}%")
                )
            )
        )
    return stmt.order_by(Staff.first_name, Staff.last_name)


async def _page_with_details(db: AsyncSession, stmt, params: PageParams) -> dict:
    page = await paginate(db, stmt, params, lambda r: (r[0], r[1]))
    ids = [t.id for t, _ in page["items"]]
    grades, specs = await _grade_ids(db, ids), await _spec_names(db, ids)
    page["items"] = [_teacher_list_item(t, s, grades.get(t.id, []), specs.get(t.id, [])) for t, s in page["items"]]
    return page


# ------------------------------------------------------------------ teachers


@router.get("/teachers")
async def list_teachers(
    category: str | None = None,
    grade_id: int | None = None,
    specialization: str | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("teachers:read")),
    db: AsyncSession = Depends(get_db),
):
    return await _page_with_details(db, _teacher_query(category, grade_id, specialization), params)


@router.post("/teachers", status_code=201)
async def create_teacher(
    body: TeacherIn,
    cu: CurrentUser = Depends(require_permission("teachers:create")),
    db: AsyncSession = Depends(get_db),
):
    body = body.model_copy(update={"staff_type": "teaching"})
    staff, teacher, login = await create_staff_member(db, cu, body)
    return {"teacher_id": teacher.id, "staff": _dump(staff), "teacher": _dump(teacher), "login": login}


@router.get("/specialists")
async def list_specialists(
    specialization: str | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("teachers:read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = _teacher_query(specialization=specialization, categories=["specialist", "consultant"])
    page = await paginate(db, stmt, params, lambda r: (r[0], r[1]))
    ids = [t.id for t, _ in page["items"]]
    specs: dict[uuid.UUID, list[dict]] = {}
    for sp in (
        await db.execute(select(TeacherSpecialization).where(TeacherSpecialization.teacher_id.in_(ids or [uuid.uuid4()])))
    ).scalars():
        specs.setdefault(sp.teacher_id, []).append(_dump(sp))
    page["items"] = [
        {**_teacher_list_item(t, s, [], []), "specializations": specs.get(t.id, [])} for t, s in page["items"]
    ]
    return page


@router.get("/teachers/{teacher_id}")
async def get_teacher(
    teacher_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("teachers:read")),
    db: AsyncSession = Depends(get_db),
):
    t, s = await _get_teacher(db, teacher_id)
    quals = (
        await db.execute(select(TeacherQualification).where(TeacherQualification.teacher_id == t.id))
    ).scalars()
    specs = (
        await db.execute(select(TeacherSpecialization).where(TeacherSpecialization.teacher_id == t.id))
    ).scalars()
    year_id = await optional_year_id(db)  # a teacher can be registered before any year is active
    assignments = await _assignment_rows(db, teacher_id=t.id, year_id=year_id) if year_id else []
    coordinated = (
        (
            await db.execute(
                select(Section.id, Section.name, Grade.name)
                .join(Grade, Grade.id == Section.grade_id)
                .where(Section.academic_year_id == year_id, Section.coordinator_teacher_id == t.id)
            )
        ).all()
        if year_id
        else []
    )
    out = {
        **_teacher_list_item(t, s, (await _grade_ids(db, [t.id])).get(t.id, []), []),
        "bio": t.bio,
        "qualifications": [_dump(q) for q in quals],
        "specializations": [_dump(sp) for sp in specs],
        "assignments": assignments,
        "coordinator_of": [{"section_id": i, "section": n, "grade": g} for i, n, g in coordinated],
    }
    if cu.can("staff:read"):  # personal and pay details only for staff administrators
        out["salary"] = s.salary
        out["date_of_birth"] = s.date_of_birth
        out["emergency_contact_name"] = s.emergency_contact_name
        out["emergency_contact_phone"] = s.emergency_contact_phone
    return out


@router.patch("/teachers/{teacher_id}")
async def update_teacher(
    teacher_id: uuid.UUID,
    body: TeacherPatch,
    cu: CurrentUser = Depends(require_permission("teachers:update")),
    db: AsyncSession = Depends(get_db),
):
    t, s = await _get_teacher(db, teacher_id)
    changes = body.model_dump(exclude_unset=True)
    for k in ("teacher_category", "first_name", "last_name", "phone"):
        if k in changes and changes[k] is None:
            raise ValidationFailed(f"{k} cannot be null")
    before = {**row_to_dict(t), **_staff_view(s)}
    for k, v in changes.items():
        setattr(s if k in STAFF_PATCH_FIELDS else t, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "teacher", t.id, before, {**row_to_dict(t), **_staff_view(s)})
    return {**_teacher_list_item(t, s, (await _grade_ids(db, [t.id])).get(t.id, []), [])}


@router.get("/teachers/{teacher_id}/qualifications")
async def list_qualifications(
    teacher_id: uuid.UUID,
    _: CurrentUser = Depends(require_permission("teachers:read")),
    db: AsyncSession = Depends(get_db),
):
    await _get_teacher(db, teacher_id)
    rows = (
        await db.execute(
            select(TeacherQualification).where(TeacherQualification.teacher_id == teacher_id)
            .order_by(TeacherQualification.year.desc().nulls_last())
        )
    ).scalars()
    return {"items": [_dump(q) for q in rows]}


@router.post("/teachers/{teacher_id}/qualifications", status_code=201)
async def add_qualification(
    teacher_id: uuid.UUID,
    body: QualificationIn,
    cu: CurrentUser = Depends(require_permission("teachers:update")),
    db: AsyncSession = Depends(get_db),
):
    await _get_teacher(db, teacher_id)
    q = TeacherQualification(teacher_id=teacher_id, **body.model_dump())
    db.add(q)
    await db.flush()
    await audit(db, cu.id, "create", "teacher_qualification", q.id, after=row_to_dict(q))
    return _dump(q)


@router.put("/teachers/{teacher_id}/grades")
async def set_grade_eligibility(
    teacher_id: uuid.UUID,
    body: GradesIn,
    cu: CurrentUser = Depends(require_permission("teachers:update")),
    db: AsyncSession = Depends(get_db),
):
    await _get_teacher(db, teacher_id)
    ids = list(dict.fromkeys(body.grade_ids))
    known = set((await db.execute(select(Grade.id).where(Grade.id.in_(ids or [-1])))).scalars())
    if known != set(ids):
        raise ValidationFailed("Unknown grade id in grade_ids")
    if not set(body.primary_grade_ids) <= set(ids):
        raise ValidationFailed("primary_grade_ids must be a subset of grade_ids")
    # cannot drop a grade the teacher currently teaches in
    year_id = await optional_year_id(db)
    teaching = set(
        (
            await db.execute(
                select(Section.grade_id)
                .join(TeachingAssignment, TeachingAssignment.section_id == Section.id)
                .where(TeachingAssignment.teacher_id == teacher_id, TeachingAssignment.academic_year_id == year_id)
            )
        ).scalars()
    ) if year_id else set()
    if teaching - set(ids):
        raise Conflict("Teacher still has teaching assignments in a grade being removed")
    before = (await _grade_ids(db, [teacher_id])).get(teacher_id, [])
    await db.execute(delete(TeacherGradeEligibility).where(TeacherGradeEligibility.teacher_id == teacher_id))
    for gid in ids:
        db.add(TeacherGradeEligibility(teacher_id=teacher_id, grade_id=gid, is_primary=gid in body.primary_grade_ids))
    await db.flush()
    await audit(db, cu.id, "update", "teacher_grades", teacher_id, {"grade_ids": before}, {"grade_ids": ids})
    return {"teacher_id": teacher_id, "grade_ids": ids, "primary_grade_ids": body.primary_grade_ids}


@router.get("/teachers/{teacher_id}/specializations")
async def list_specializations(
    teacher_id: uuid.UUID,
    _: CurrentUser = Depends(require_permission("teachers:read")),
    db: AsyncSession = Depends(get_db),
):
    await _get_teacher(db, teacher_id)
    rows = (
        await db.execute(select(TeacherSpecialization).where(TeacherSpecialization.teacher_id == teacher_id))
    ).scalars()
    return {"items": [_dump(r) for r in rows]}


@router.put("/teachers/{teacher_id}/specializations")
async def set_specializations(
    teacher_id: uuid.UUID,
    body: SpecializationsIn,
    cu: CurrentUser = Depends(require_permission("teachers:update")),
    db: AsyncSession = Depends(get_db),
):
    await _get_teacher(db, teacher_id)
    for item in body.items:
        if item.subject_id and await db.get(Subject, item.subject_id) is None:
            raise ValidationFailed("Subject not found")
        if item.consultant_fee_per_session is not None and not item.is_consultant:
            raise ValidationFailed("consultant_fee_per_session is only for consultants")
    await db.execute(delete(TeacherSpecialization).where(TeacherSpecialization.teacher_id == teacher_id))
    rows = [TeacherSpecialization(teacher_id=teacher_id, **i.model_dump()) for i in body.items]
    db.add_all(rows)
    await db.flush()
    await audit(db, cu.id, "update", "teacher_specializations", teacher_id,
                after={"items": [i.specialization for i in body.items]})
    return {"items": [_dump(r) for r in rows]}


@router.get("/teachers/{teacher_id}/workload")
async def teacher_workload(
    teacher_id: uuid.UUID,
    academic_year_id: uuid.UUID | None = None,
    _: CurrentUser = Depends(require_permission("teachers:read")),
    db: AsyncSession = Depends(get_db),
):
    t, _s = await _get_teacher(db, teacher_id)
    year_id = academic_year_id or await current_year_id(db)
    if await db.get(AcademicYear, year_id) is None:
        raise NotFound("Academic year not found")
    assignments = await _assignment_rows(db, teacher_id=teacher_id, year_id=year_id)
    timetable_periods = (
        await db.execute(
            select(func.count()).select_from(TimetableEntry).where(
                TimetableEntry.teacher_id == teacher_id, TimetableEntry.academic_year_id == year_id
            )
        )
    ).scalar_one()
    assigned_periods = sum(a["periods_per_week"] or 0 for a in assignments)
    # the timetable is the truth once it exists; before that, use the curriculum periods
    periods = timetable_periods if timetable_periods else assigned_periods
    return {
        "teacher_id": teacher_id,
        "academic_year_id": year_id,
        "periods_per_week": periods,
        "timetable_periods_per_week": timetable_periods,
        "assigned_periods_per_week": assigned_periods,
        "max_periods_per_week": t.max_periods_per_week,
        "over_limit": t.max_periods_per_week is not None and periods > t.max_periods_per_week,
        "sections_handled": len({a["section_id"] for a in assignments}),
        "subjects_handled": len({a["subject_id"] for a in assignments}),
        "assignments": assignments,
    }


# ------------------------------------------------------------------ teaching assignments


async def _assignment_rows(
    db: AsyncSession, *, teacher_id=None, section_id=None, year_id=None
) -> list[dict]:
    stmt = (
        select(TeachingAssignment, Section, Grade, Subject, Staff, GradeSubject.periods_per_week)
        .join(Section, Section.id == TeachingAssignment.section_id)
        .join(Grade, Grade.id == Section.grade_id)
        .join(Subject, Subject.id == TeachingAssignment.subject_id)
        .join(Teacher, Teacher.id == TeachingAssignment.teacher_id)
        .join(Staff, Staff.id == Teacher.staff_id)
        .outerjoin(
            GradeSubject, (GradeSubject.grade_id == Section.grade_id) & (GradeSubject.subject_id == Subject.id)
        )
        .order_by(Grade.level_order, Section.name, Subject.name)
    )
    if teacher_id:
        stmt = stmt.where(TeachingAssignment.teacher_id == teacher_id)
    if section_id:
        stmt = stmt.where(TeachingAssignment.section_id == section_id)
    if year_id:
        stmt = stmt.where(TeachingAssignment.academic_year_id == year_id)
    return [
        {
            "id": ta.id,
            "academic_year_id": ta.academic_year_id,
            "teacher_id": ta.teacher_id,
            "teacher_name": f"{st.first_name} {st.last_name}",
            "section_id": sec.id,
            "section": sec.name,
            "grade_id": g.id,
            "grade": g.name,
            "subject_id": sub.id,
            "subject": sub.name,
            "periods_per_week": ppw,
        }
        for ta, sec, g, sub, st, ppw in (await db.execute(stmt)).all()
    ]


@router.get("/teaching-assignments")
async def list_assignments(
    section_id: uuid.UUID | None = None,
    teacher_id: uuid.UUID | None = None,
    academic_year_id: uuid.UUID | None = None,
    _: CurrentUser = Depends(require_permission("teaching:read")),
    db: AsyncSession = Depends(get_db),
):
    year_id = academic_year_id
    if year_id is None and section_id is None:
        year_id = await current_year_id(db)
    return {"items": await _assignment_rows(db, teacher_id=teacher_id, section_id=section_id, year_id=year_id)}


@router.post("/teaching-assignments", status_code=201)
async def create_assignment(
    body: AssignmentIn,
    cu: CurrentUser = Depends(require_permission("teaching:assign")),
    db: AsyncSession = Depends(get_db),
):
    section = await db.get(Section, body.section_id)
    if section is None:
        raise NotFound("Section not found")
    if body.academic_year_id and body.academic_year_id != section.academic_year_id:
        raise ValidationFailed("Section does not belong to the given academic year")
    t, s = await _get_teacher(db, body.teacher_id)
    if s.status != "active":
        raise ValidationFailed(f"Teacher is {s.status}")
    subject = await db.get(Subject, body.subject_id)
    if subject is None:
        raise NotFound("Subject not found")
    if await db.get(GradeSubject, (section.grade_id, body.subject_id)) is None:
        raise ValidationFailed(f"{subject.name} is not taught in this section's grade")
    if await db.get(TeacherGradeEligibility, (t.id, section.grade_id)) is None:
        raise ValidationFailed("Teacher is not eligible to teach this grade")
    if (
        await db.execute(
            select(TeachingAssignment.id).where(
                TeachingAssignment.section_id == section.id, TeachingAssignment.subject_id == body.subject_id
            )
        )
    ).first():
        raise Conflict("This subject already has a teacher in this section")
    ta = TeachingAssignment(
        academic_year_id=section.academic_year_id, section_id=section.id,
        subject_id=body.subject_id, teacher_id=t.id,
    )
    db.add(ta)
    await db.flush()
    await audit(db, cu.id, "create", "teaching_assignment", ta.id, after=row_to_dict(ta))
    return _dump(ta)


@router.delete("/teaching-assignments/{assignment_id}", status_code=204)
async def delete_assignment(
    assignment_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("teaching:assign")),
    db: AsyncSession = Depends(get_db),
):
    ta = await db.get(TeachingAssignment, assignment_id)
    if ta is None:
        raise NotFound("Teaching assignment not found")
    before = row_to_dict(ta)
    await db.delete(ta)
    await audit(db, cu.id, "delete", "teaching_assignment", assignment_id, before)


# ------------------------------------------------------------------ consultant sessions


@router.get("/consultant-sessions")
async def list_sessions(
    teacher_id: uuid.UUID | None = None,
    status: str | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("teachers:read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ConsultantSession)
    if teacher_id:
        stmt = stmt.where(ConsultantSession.teacher_id == teacher_id)
    if status:
        stmt = stmt.where(ConsultantSession.status == status)
    stmt = stmt.order_by(ConsultantSession.session_date.desc())
    return await paginate(db, stmt, params, lambda r: _dump(r[0]))


def _check_times(start: time | None, end: time | None) -> None:
    if start and end and end <= start:
        raise ValidationFailed("end_time must be after start_time")


@router.post("/consultant-sessions", status_code=201)
async def schedule_session(
    body: SessionIn,
    cu: CurrentUser = Depends(require_permission("teachers:update")),
    db: AsyncSession = Depends(get_db),
):
    t, _s = await _get_teacher(db, body.teacher_id)
    if t.teacher_category not in ("specialist", "consultant"):
        raise ValidationFailed("Sessions can only be scheduled for specialists and consultants")
    if body.section_id and await db.get(Section, body.section_id) is None:
        raise ValidationFailed("Section not found")
    _check_times(body.start_time, body.end_time)
    data = body.model_dump()
    if data["fee"] is None:  # default to the agreed per-session fee
        data["fee"] = (
            await db.execute(
                select(TeacherSpecialization.consultant_fee_per_session).where(
                    TeacherSpecialization.teacher_id == t.id,
                    TeacherSpecialization.consultant_fee_per_session.is_not(None),
                ).limit(1)
            )
        ).scalar_one_or_none()
    cs = ConsultantSession(status="scheduled", **data)
    db.add(cs)
    await db.flush()
    await audit(db, cu.id, "create", "consultant_session", cs.id, after=row_to_dict(cs))
    return _dump(cs)


@router.patch("/consultant-sessions/{session_id}")
async def update_session(
    session_id: uuid.UUID,
    body: SessionPatch,
    cu: CurrentUser = Depends(require_permission("teachers:update")),
    db: AsyncSession = Depends(get_db),
):
    cs = await db.get(ConsultantSession, session_id)
    if cs is None:
        raise NotFound("Session not found")
    if cs.status != "scheduled":
        raise Conflict(f"A {cs.status} session can no longer be changed")
    changes = body.model_dump(exclude_unset=True)
    _check_times(changes.get("start_time", cs.start_time), changes.get("end_time", cs.end_time))
    if changes.get("session_date") is None:
        changes.pop("session_date", None)
    before = row_to_dict(cs)
    for k, v in changes.items():
        setattr(cs, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "consultant_session", cs.id, before, row_to_dict(cs))
    return _dump(cs)
