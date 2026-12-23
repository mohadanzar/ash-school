"""Exam types, grading schemes, exams, marks entry, publishing, results."""
import uuid
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, assert_student_visible, require_permission, visible_student_ids
from app.core.year import current_year_id
from app.modules.academics.models import (
    Exam,
    ExamMark,
    ExamSubject,
    ExamType,
    GradingScheme,
    GradingSchemeBand,
)
from app.modules.administration.models import Grade, GradeSubject, Section, Subject
from app.modules.communication.notifications import notify
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.teachers.models import TeachingAssignment

router = APIRouter(tags=["exams"])


# ------------------------------------------------------------------ exam types


class ExamTypeIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    weightage: float | None = Field(default=None, ge=0, le=100)
    sort_order: int = 0


class ExamTypePatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=60)
    weightage: float | None = Field(default=None, ge=0, le=100)
    sort_order: int | None = None


def _et(t: ExamType) -> dict:
    return {"id": t.id, "name": t.name, "weightage": t.weightage, "sort_order": t.sort_order}


@router.get("/exam-types")
async def list_exam_types(
    cu: CurrentUser = Depends(require_permission("exams:read")), db: AsyncSession = Depends(get_db)
):
    rows = (await db.execute(select(ExamType).order_by(ExamType.sort_order, ExamType.name))).scalars().all()
    return {"items": [_et(t) for t in rows]}


@router.post("/exam-types", status_code=201)
async def create_exam_type(
    body: ExamTypeIn, cu: CurrentUser = Depends(require_permission("exams:manage")),
    db: AsyncSession = Depends(get_db),
):
    if (await db.execute(select(ExamType.id).where(ExamType.name == body.name))).first():
        raise Conflict("An exam type with this name already exists")
    t = ExamType(**body.model_dump())
    db.add(t)
    await db.flush()
    return _et(t)


@router.patch("/exam-types/{type_id}")
async def update_exam_type(
    type_id: int, body: ExamTypePatch, cu: CurrentUser = Depends(require_permission("exams:manage")),
    db: AsyncSession = Depends(get_db),
):
    t = await db.get(ExamType, type_id)
    if t is None:
        raise NotFound("Exam type not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(t, k, v)
    await db.flush()
    return _et(t)


# ------------------------------------------------------------------ grading schemes


class BandIn(BaseModel):
    grade_code: str = Field(min_length=1, max_length=5)
    min_percent: float = Field(ge=0, le=100)
    max_percent: float = Field(ge=0, le=100)
    grade_point: float | None = None
    description: str | None = Field(default=None, max_length=100)


class SchemeIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    is_default: bool = False
    bands: list[BandIn] = Field(min_length=1)


class SchemePatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    is_default: bool | None = None
    bands: list[BandIn] | None = None


def _check_bands(bands: list[BandIn]) -> None:
    ordered = sorted(bands, key=lambda b: b.min_percent)
    if ordered[0].min_percent != 0:
        raise ValidationFailed("Bands must start at 0%")
    if len({b.grade_code for b in bands}) != len(bands):
        raise ValidationFailed("Grade codes must be unique")
    for b in ordered:
        if b.max_percent < b.min_percent:
            raise ValidationFailed(f"Band {b.grade_code}: max is below min")
    for prev, nxt in zip(ordered, ordered[1:]):
        if nxt.min_percent <= prev.max_percent:
            raise ValidationFailed(f"Bands {prev.grade_code} and {nxt.grade_code} overlap")
    if ordered[-1].max_percent != 100:
        raise ValidationFailed("Bands must reach 100%")


async def _scheme_out(db: AsyncSession, s: GradingScheme) -> dict:
    bands = (
        await db.execute(
            select(GradingSchemeBand).where(GradingSchemeBand.grading_scheme_id == s.id)
            .order_by(GradingSchemeBand.min_percent.desc())
        )
    ).scalars().all()
    return {
        "id": s.id, "name": s.name, "is_default": s.is_default,
        "bands": [
            {"grade_code": b.grade_code, "min_percent": b.min_percent, "max_percent": b.max_percent,
             "grade_point": b.grade_point, "description": b.description}
            for b in bands
        ],
    }


async def _set_bands(db: AsyncSession, scheme_id: int, bands: list[BandIn]) -> None:
    _check_bands(bands)
    await db.execute(delete(GradingSchemeBand).where(GradingSchemeBand.grading_scheme_id == scheme_id))
    for b in bands:
        db.add(GradingSchemeBand(grading_scheme_id=scheme_id, **b.model_dump()))
    await db.flush()


async def _make_default(db: AsyncSession, scheme: GradingScheme) -> None:
    for s in (await db.execute(select(GradingScheme).where(GradingScheme.is_default.is_(True)))).scalars():
        s.is_default = False
    scheme.is_default = True


@router.get("/grading-schemes")
async def list_schemes(
    cu: CurrentUser = Depends(require_permission("exams:read")), db: AsyncSession = Depends(get_db)
):
    rows = (await db.execute(select(GradingScheme).order_by(GradingScheme.id))).scalars().all()
    return {"items": [await _scheme_out(db, s) for s in rows]}


@router.post("/grading-schemes", status_code=201)
async def create_scheme(
    body: SchemeIn, cu: CurrentUser = Depends(require_permission("grading:manage")),
    db: AsyncSession = Depends(get_db),
):
    _check_bands(body.bands)
    s = GradingScheme(name=body.name, is_default=False)
    db.add(s)
    await db.flush()
    await _set_bands(db, s.id, body.bands)
    if body.is_default:
        await _make_default(db, s)
    await db.flush()
    return await _scheme_out(db, s)


@router.patch("/grading-schemes/{scheme_id}")
async def update_scheme(
    scheme_id: int, body: SchemePatch, cu: CurrentUser = Depends(require_permission("grading:manage")),
    db: AsyncSession = Depends(get_db),
):
    s = await db.get(GradingScheme, scheme_id)
    if s is None:
        raise NotFound("Grading scheme not found")
    if body.bands is not None:
        in_use = (
            await db.execute(
                select(Exam.id).where(Exam.grading_scheme_id == s.id, Exam.status == "published").limit(1)
            )
        ).first()
        if in_use:
            raise Conflict("This scheme is used by a published exam; create a new scheme instead")
        await _set_bands(db, s.id, body.bands)
    if body.name:
        s.name = body.name
    if body.is_default:
        await _make_default(db, s)
    await db.flush()
    await audit(db, cu.id, "update", "grading_scheme", str(s.id), None, {"name": s.name})
    return await _scheme_out(db, s)


async def _bands(db: AsyncSession, scheme_id: int) -> list[tuple[float, str]]:
    rows = (
        await db.execute(
            select(GradingSchemeBand.min_percent, GradingSchemeBand.grade_code)
            .where(GradingSchemeBand.grading_scheme_id == scheme_id)
            .order_by(GradingSchemeBand.min_percent.desc())
        )
    ).all()
    return [(float(m), g) for m, g in rows]


def grade_for(bands: list[tuple[float, str]], pct: float) -> str | None:
    for lo, code in bands:
        if pct >= lo:
            return code
    return None


# ------------------------------------------------------------------ exams


class ExamIn(BaseModel):
    exam_type_id: int
    grade_id: int
    name: str = Field(min_length=2, max_length=100)
    start_date: date | None = None
    end_date: date | None = None
    grading_scheme_id: int | None = None


class ExamPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    start_date: date | None = None
    end_date: date | None = None
    grading_scheme_id: int | None = None


class ExamSubjectIn(BaseModel):
    subject_id: uuid.UUID
    exam_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    max_marks: float = Field(gt=0, le=1000)
    pass_marks: float | None = Field(default=None, ge=0)


class ExamSubjectsIn(BaseModel):
    items: list[ExamSubjectIn] = Field(min_length=1)


def _exam_out(e: Exam) -> dict:
    return {
        "id": e.id, "academic_year_id": e.academic_year_id, "exam_type_id": e.exam_type_id,
        "grade_id": e.grade_id, "name": e.name, "start_date": e.start_date, "end_date": e.end_date,
        "grading_scheme_id": e.grading_scheme_id, "status": e.status, "published_at": e.published_at,
    }


async def _exam(db: AsyncSession, exam_id: uuid.UUID) -> Exam:
    e = await db.get(Exam, exam_id)
    if e is None:
        raise NotFound("Exam not found")
    return e


def _dates_ok(start: date | None, end: date | None) -> None:
    if start and end and end < start:
        raise ValidationFailed("End date is before start date")


@router.get("/exams")
async def list_exams(
    academic_year_id: uuid.UUID | None = None, grade_id: int | None = None, status: str | None = None,
    page: PageParams = Depends(), cu: CurrentUser = Depends(require_permission("exams:read")),
    db: AsyncSession = Depends(get_db),
):
    q = select(Exam).order_by(Exam.start_date.desc().nullslast(), Exam.created_at.desc())
    if academic_year_id:
        q = q.where(Exam.academic_year_id == academic_year_id)
    if grade_id:
        q = q.where(Exam.grade_id == grade_id)
    if status:
        q = q.where(Exam.status == status)
    if not (cu.has_admin_scope):
        q = q.where(Exam.status != "draft")
    return await paginate(db, q, page, lambda r: _exam_out(r[0]))


@router.get("/exams/{exam_id}")
async def get_exam(
    exam_id: uuid.UUID, cu: CurrentUser = Depends(require_permission("exams:read")),
    db: AsyncSession = Depends(get_db),
):
    return _exam_out(await _exam(db, exam_id))


@router.post("/exams", status_code=201)
async def create_exam(
    body: ExamIn, cu: CurrentUser = Depends(require_permission("exams:create")),
    db: AsyncSession = Depends(get_db),
):
    _dates_ok(body.start_date, body.end_date)
    if await db.get(ExamType, body.exam_type_id) is None or await db.get(Grade, body.grade_id) is None:
        raise ValidationFailed("Unknown exam type or grade")
    scheme_id = body.grading_scheme_id
    if scheme_id is None:
        scheme_id = (
            await db.execute(select(GradingScheme.id).where(GradingScheme.is_default.is_(True)))
        ).scalar_one_or_none()
    if scheme_id is None or await db.get(GradingScheme, scheme_id) is None:
        raise ValidationFailed("No grading scheme available")
    e = Exam(
        academic_year_id=await current_year_id(db), exam_type_id=body.exam_type_id, grade_id=body.grade_id,
        name=body.name, start_date=body.start_date, end_date=body.end_date, grading_scheme_id=scheme_id,
    )
    db.add(e)
    await db.flush()
    await audit(db, cu.id, "create", "exam", str(e.id), None, _exam_out(e))
    return _exam_out(e)


@router.patch("/exams/{exam_id}")
async def update_exam(
    exam_id: uuid.UUID, body: ExamPatch, cu: CurrentUser = Depends(require_permission("exams:update")),
    db: AsyncSession = Depends(get_db),
):
    e = await _exam(db, exam_id)
    if e.status == "published":
        raise Conflict("A published exam cannot be edited; unlock it first")
    data = body.model_dump(exclude_unset=True)
    _dates_ok(data.get("start_date", e.start_date), data.get("end_date", e.end_date))
    before = _exam_out(e)
    for k, v in data.items():
        setattr(e, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "exam", str(e.id), before, _exam_out(e))
    return _exam_out(e)


def _es_out(es: ExamSubject, name: str | None = None) -> dict:
    return {
        "id": es.id, "subject_id": es.subject_id, "subject": name, "exam_date": es.exam_date,
        "start_time": es.start_time, "end_time": es.end_time, "max_marks": es.max_marks,
        "pass_marks": es.pass_marks,
    }


@router.put("/exams/{exam_id}/subjects")
async def set_exam_subjects(
    exam_id: uuid.UUID, body: ExamSubjectsIn, cu: CurrentUser = Depends(require_permission("exams:update")),
    db: AsyncSession = Depends(get_db),
):
    e = await _exam(db, exam_id)
    if e.status == "published":
        raise Conflict("A published exam cannot be edited; unlock it first")
    allowed = set(
        (await db.execute(select(GradeSubject.subject_id).where(GradeSubject.grade_id == e.grade_id))).scalars()
    )
    ids = [i.subject_id for i in body.items]
    if len(set(ids)) != len(ids):
        raise ValidationFailed("A subject appears twice")
    for i in body.items:
        if i.subject_id not in allowed:
            raise ValidationFailed("A subject is not taught in this grade")
        if i.pass_marks is not None and i.pass_marks > i.max_marks:
            raise ValidationFailed("Pass marks cannot exceed max marks")
        if i.start_time and i.end_time and i.end_time <= i.start_time:
            raise ValidationFailed("Exam end time must be after start time")
        if i.exam_date and e.start_date and e.end_date and not (e.start_date <= i.exam_date <= e.end_date):
            raise ValidationFailed("Exam date is outside the exam window")
    existing = {
        s.subject_id: s
        for s in (await db.execute(select(ExamSubject).where(ExamSubject.exam_id == e.id))).scalars()
    }
    for sid, es in existing.items():
        if sid not in ids:
            has = (await db.execute(select(ExamMark.id).where(ExamMark.exam_subject_id == es.id).limit(1))).first()
            if has:
                raise Conflict("Cannot remove a subject that already has marks")
            await db.delete(es)
    for i in body.items:
        es = existing.get(i.subject_id)
        if es is None:
            es = ExamSubject(exam_id=e.id, subject_id=i.subject_id, max_marks=i.max_marks)
            db.add(es)
        es.exam_date, es.start_time, es.end_time = i.exam_date, i.start_time, i.end_time
        es.max_marks, es.pass_marks = i.max_marks, i.pass_marks
    if e.status == "draft":
        e.status = "scheduled"
    await db.flush()
    await audit(db, cu.id, "set_subjects", "exam", str(e.id), None, {"count": len(body.items)})
    return await _schedule(db, e)


async def _schedule(db: AsyncSession, e: Exam) -> dict:
    rows = (
        await db.execute(
            select(ExamSubject, Subject.name).join(Subject, Subject.id == ExamSubject.subject_id)
            .where(ExamSubject.exam_id == e.id).order_by(ExamSubject.exam_date.nullslast(), Subject.name)
        )
    ).all()
    return {**_exam_out(e), "subjects": [_es_out(es, n) for es, n in rows]}


@router.get("/exams/{exam_id}/schedule")
async def exam_schedule(
    exam_id: uuid.UUID, cu: CurrentUser = Depends(require_permission("exams:read")),
    db: AsyncSession = Depends(get_db),
):
    return await _schedule(db, await _exam(db, exam_id))


@router.post("/exams/{exam_id}/open-marks-entry")
async def open_marks_entry(
    exam_id: uuid.UUID, cu: CurrentUser = Depends(require_permission("exams:update")),
    db: AsyncSession = Depends(get_db),
):
    e = await _exam(db, exam_id)
    if e.status not in ("scheduled", "ongoing"):
        raise Conflict(f"Cannot open marks entry from status '{e.status}'")
    if not (await db.execute(select(ExamSubject.id).where(ExamSubject.exam_id == e.id).limit(1))).first():
        raise Conflict("Add subjects to the exam first")
    e.status = "marks_entry"
    await db.flush()
    await audit(db, cu.id, "open_marks_entry", "exam", str(e.id), None, None)
    return _exam_out(e)


# ------------------------------------------------------------------ marks


class MarkItem(BaseModel):
    enrollment_id: uuid.UUID
    marks_obtained: float | None = Field(default=None, ge=0)
    is_absent: bool = False
    remark: str | None = Field(default=None, max_length=500)


class MarksIn(BaseModel):
    items: list[MarkItem] = Field(min_length=1)


async def _exam_subject(db: AsyncSession, exam: Exam, es_id: uuid.UUID) -> ExamSubject:
    es = await db.get(ExamSubject, es_id)
    if es is None or es.exam_id != exam.id:
        raise NotFound("Exam subject not found")
    return es


async def _can_enter(db: AsyncSession, cu: CurrentUser, section_id: uuid.UUID, subject_id: uuid.UUID) -> bool:
    if cu.has_admin_scope:
        return True
    if cu.teacher_id is None:
        return False
    return (
        await db.execute(
            select(TeachingAssignment.id).where(
                TeachingAssignment.teacher_id == cu.teacher_id, TeachingAssignment.section_id == section_id,
                TeachingAssignment.subject_id == subject_id,
            )
        )
    ).first() is not None


@router.get("/exams/{exam_id}/subjects/{exam_subject_id}/marks")
async def marks_sheet(
    exam_id: uuid.UUID, exam_subject_id: uuid.UUID, section_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("marks:read")), db: AsyncSession = Depends(get_db),
):
    e = await _exam(db, exam_id)
    es = await _exam_subject(db, e, exam_subject_id)
    sec = await db.get(Section, section_id)
    if sec is None or sec.grade_id != e.grade_id:
        raise ValidationFailed("Section does not belong to the exam's grade")
    if not await _can_enter(db, cu, section_id, es.subject_id):
        # class coordinators may view (not enter) their section's marks
        if section_id not in cu.coordinator_section_ids:
            raise Forbidden("You do not teach this subject in this section")
    rows = (
        await db.execute(
            select(Enrollment, Student, ExamMark)
            .join(Student, Student.id == Enrollment.student_id)
            .outerjoin(ExamMark, (ExamMark.enrollment_id == Enrollment.id) & (ExamMark.exam_subject_id == es.id))
            .where(Enrollment.section_id == section_id, Enrollment.status == "active")
            .order_by(Enrollment.roll_number)
        )
    ).all()
    return {
        "exam_id": e.id, "exam_status": e.status, "exam_subject_id": es.id, "max_marks": es.max_marks,
        "pass_marks": es.pass_marks, "editable": e.status == "marks_entry",
        "items": [
            {"enrollment_id": en.id, "roll_number": en.roll_number, "name": f"{s.first_name} {s.last_name}",
             "marks_obtained": m.marks_obtained if m else None, "is_absent": m.is_absent if m else False,
             "grade_code": m.grade_code if m else None, "remark": m.remark if m else None}
            for en, s, m in rows
        ],
    }


@router.put("/exams/{exam_id}/subjects/{exam_subject_id}/marks")
async def save_marks(
    exam_id: uuid.UUID, exam_subject_id: uuid.UUID, body: MarksIn,
    cu: CurrentUser = Depends(require_permission("marks:enter")), db: AsyncSession = Depends(get_db),
):
    e = await _exam(db, exam_id)
    es = await _exam_subject(db, e, exam_subject_id)
    if e.status != "marks_entry":
        raise Conflict("Marks entry is not open for this exam" if e.status != "published"
                       else "Results are published and locked")
    ids = [i.enrollment_id for i in body.items]
    if len(set(ids)) != len(ids):
        raise ValidationFailed("A student appears twice")
    enrs = {
        en.id: en
        for en in (
            await db.execute(
                select(Enrollment).where(Enrollment.id.in_(ids), Enrollment.status == "active")
            )
        ).scalars()
    }
    sections = {s.id: s for s in (await db.execute(select(Section).where(Section.id.in_({x.section_id for x in enrs.values()})))).scalars()}
    bands = await _bands(db, e.grading_scheme_id)
    checked: set[uuid.UUID] = set()
    for it in body.items:
        en = enrs.get(it.enrollment_id)
        if en is None or sections[en.section_id].grade_id != e.grade_id:
            raise ValidationFailed("A student is not an active pupil of this exam's grade")
        if en.section_id not in checked:
            if not await _can_enter(db, cu, en.section_id, es.subject_id):
                raise Forbidden("You do not teach this subject in one of these sections")
            checked.add(en.section_id)
        if it.is_absent and it.marks_obtained is not None:
            raise ValidationFailed("An absent student cannot have marks")
        if it.marks_obtained is not None and it.marks_obtained > float(es.max_marks):
            raise ValidationFailed(f"Marks cannot exceed {es.max_marks}")
    existing = {
        m.enrollment_id: m
        for m in (await db.execute(select(ExamMark).where(ExamMark.exam_subject_id == es.id,
                                                          ExamMark.enrollment_id.in_(ids)))).scalars()
    }
    for it in body.items:
        m = existing.get(it.enrollment_id)
        if m is None:
            m = ExamMark(exam_subject_id=es.id, enrollment_id=it.enrollment_id)
            db.add(m)
        m.marks_obtained = None if it.is_absent else it.marks_obtained
        m.is_absent = it.is_absent
        m.remark = it.remark
        m.entered_by = cu.id
        m.grade_code = (
            grade_for(bands, it.marks_obtained * 100 / float(es.max_marks)) if it.marks_obtained is not None else None
        )
    await db.flush()
    await audit(db, cu.id, "save_marks", "exam_subject", str(es.id), None, {"count": len(body.items)})
    return {"saved": len(body.items)}


# ------------------------------------------------------------------ publish / unlock


@router.post("/exams/{exam_id}/publish")
async def publish_exam(
    exam_id: uuid.UUID, allow_incomplete: bool = False,
    cu: CurrentUser = Depends(require_permission("exams:publish")), db: AsyncSession = Depends(get_db),
):
    e = await _exam(db, exam_id)
    if e.status != "marks_entry":
        raise Conflict("Only exams in marks entry can be published")
    subjects = (await db.execute(select(ExamSubject).where(ExamSubject.exam_id == e.id))).scalars().all()
    enr_ids = list(
        (
            await db.execute(
                select(Enrollment.id).join(Section, Section.id == Enrollment.section_id)
                .where(Section.grade_id == e.grade_id, Section.academic_year_id == e.academic_year_id,
                       Enrollment.status == "active")
            )
        ).scalars()
    )
    expected = len(enr_ids) * len(subjects)
    have = (
        await db.execute(
            select(func.count()).select_from(ExamMark)
            .where(ExamMark.exam_subject_id.in_([s.id for s in subjects]), ExamMark.enrollment_id.in_(enr_ids))
        )
    ).scalar_one()
    if have < expected and not allow_incomplete:
        raise Conflict(f"{expected - have} marks are still missing", [{"missing": expected - have}])
    e.status = "published"
    e.published_at = datetime.now(timezone.utc)
    await db.flush()
    rows = (
        await db.execute(
            select(Guardian.user_id, Guardian.email).join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
            .join(Enrollment, Enrollment.student_id == StudentGuardian.student_id)
            .where(Enrollment.id.in_(enr_ids), Guardian.deleted_at.is_(None))
        )
    ).all()
    await notify(
        db, list(dict.fromkeys(u for u, _ in rows if u)), type="result", title=f"{e.name} results published",
        body=f"Results for {e.name} are now available.",
        extra_email_to=sorted({m for u, m in rows if not u and m}), payload={"exam_id": str(e.id)},
    )
    await audit(db, cu.id, "publish", "exam", str(e.id), None, {"incomplete": have < expected})
    return _exam_out(e)


class UnlockIn(BaseModel):
    reason: str = Field(min_length=3, max_length=255)


@router.post("/exams/{exam_id}/unlock")
async def unlock_exam(
    exam_id: uuid.UUID, body: UnlockIn, cu: CurrentUser = Depends(require_permission("exams:unlock")),
    db: AsyncSession = Depends(get_db),
):
    e = await _exam(db, exam_id)
    if e.status != "published":
        raise Conflict("Only published exams can be unlocked")
    e.status = "marks_entry"
    e.published_at = None
    await db.flush()
    await audit(db, cu.id, "unlock", "exam", str(e.id), {"status": "published"}, {"reason": body.reason})
    return _exam_out(e)


# ------------------------------------------------------------------ results


async def compute_results(db: AsyncSession, e: Exam, enrollment_ids: list[uuid.UUID]) -> dict:
    """Per-student totals, percentage, grade and rank (ties share a rank) for given enrollments."""
    subjects = (
        await db.execute(
            select(ExamSubject, Subject.name).join(Subject, Subject.id == ExamSubject.subject_id)
            .where(ExamSubject.exam_id == e.id).order_by(Subject.name)
        )
    ).all()
    bands = await _bands(db, e.grading_scheme_id)
    marks: dict[tuple[uuid.UUID, uuid.UUID], ExamMark] = {
        (m.enrollment_id, m.exam_subject_id): m
        for m in (
            await db.execute(
                select(ExamMark).where(ExamMark.enrollment_id.in_(enrollment_ids),
                                       ExamMark.exam_subject_id.in_([s.id for s, _ in subjects]))
            )
        ).scalars()
    }
    people = {
        en.id: (en, s)
        for en, s in (
            await db.execute(
                select(Enrollment, Student).join(Student, Student.id == Enrollment.student_id)
                .where(Enrollment.id.in_(enrollment_ids))
            )
        ).all()
    }
    max_total = float(sum(s.max_marks for s, _ in subjects))
    rows = []
    for eid, (en, st) in people.items():
        total, failed, per = 0.0, False, []
        for es, name in subjects:
            m = marks.get((eid, es.id))
            got = float(m.marks_obtained) if m and m.marks_obtained is not None else None
            total += got or 0
            if es.pass_marks is not None and (got is None or got < float(es.pass_marks)):
                failed = True
            per.append({"subject_id": es.subject_id, "subject": name, "max_marks": es.max_marks,
                        "marks_obtained": got, "is_absent": bool(m and m.is_absent),
                        "grade_code": m.grade_code if m else None})
        pct = round(total * 100 / max_total, 2) if max_total else 0.0
        rows.append({"enrollment_id": eid, "student_id": st.id, "roll_number": en.roll_number,
                     "name": f"{st.first_name} {st.last_name}", "subjects": per, "total": total,
                     "max_total": max_total, "percentage": pct, "grade": grade_for(bands, pct),
                     "result": "fail" if failed else "pass"})
    rows.sort(key=lambda r: (-r["total"], r["roll_number"] or 0))
    rank, prev = 0, None
    for i, r in enumerate(rows, 1):
        if r["total"] != prev:
            rank, prev = i, r["total"]
        r["rank"] = rank
    return {"exam": _exam_out(e), "items": rows}


@router.get("/exams/{exam_id}/results")
async def exam_results(
    exam_id: uuid.UUID, section_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("results:read")), db: AsyncSession = Depends(get_db),
):
    from app.core.permissions import assert_section_access

    e = await _exam(db, exam_id)
    if cu.guardian_id is not None and not cu.has_admin_scope and cu.teacher_id is None:
        raise Forbidden("Class result sheets are for staff; use your child's results")
    await assert_section_access(db, cu, section_id)
    if e.status != "published" and not cu.has_admin_scope and section_id not in cu.coordinator_section_ids:
        raise Forbidden("Results are not published yet")
    ids = list(
        (await db.execute(select(Enrollment.id).where(Enrollment.section_id == section_id,
                                                      Enrollment.status == "active"))).scalars()
    )
    return await compute_results(db, e, ids)


@router.get("/students/{student_id}/results")
async def student_results(
    student_id: uuid.UUID, academic_year_id: uuid.UUID | None = None,
    cu: CurrentUser = Depends(require_permission("results:read")), db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)
    q = (
        select(Exam, Enrollment.id)
        .join(Section, Section.grade_id == Exam.grade_id)
        .join(Enrollment, (Enrollment.section_id == Section.id) & (Enrollment.student_id == student_id))
        .where(Section.academic_year_id == Exam.academic_year_id, Exam.status == "published")
        .order_by(Exam.published_at.desc())
    )
    if academic_year_id:
        q = q.where(Exam.academic_year_id == academic_year_id)
    out = []
    for e, enr_id in (await db.execute(q)).all():
        section_ids = (
            await db.execute(select(Enrollment.section_id).where(Enrollment.id == enr_id))
        ).scalar_one()
        peers = list(
            (await db.execute(select(Enrollment.id).where(Enrollment.section_id == section_ids,
                                                          Enrollment.status == "active"))).scalars()
        )
        res = await compute_results(db, e, peers or [enr_id])
        mine = next((r for r in res["items"] if r["enrollment_id"] == enr_id), None)
        if mine:
            out.append({"exam": res["exam"], **mine})
    return {"student_id": student_id, "items": out}
