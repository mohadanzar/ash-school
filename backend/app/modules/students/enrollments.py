"""Class allocation (enrollments) and year-end promotions."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit, row_to_dict
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, require_permission, visible_student_ids
from app.core.year import current_year_id
from app.modules.academics.models import ReportCard
from app.modules.administration.models import AcademicYear, Grade, Section
from app.modules.students.models import Enrollment, Student
from app.modules.students.service import (
    active_count,
    create_enrollment,
    dump,
    get_section,
    get_student,
    next_roll,
)

router = APIRouter(tags=["students"])


class EnrollmentIn(BaseModel):
    student_id: uuid.UUID
    section_id: uuid.UUID
    roll_number: int | None = Field(default=None, ge=1, le=999)
    enrolled_on: date | None = None


class EnrollmentPatch(BaseModel):
    section_id: uuid.UUID | None = None
    roll_number: int | None = Field(default=None, ge=1, le=999)


class BulkAllocateIn(BaseModel):
    section_ids: list[uuid.UUID] = Field(min_length=1)
    student_ids: list[uuid.UUID] | None = None  # default: active students with no enrollment at all


def _enr_item(e: Enrollment, s: Student, sec: Section, g: Grade) -> dict:
    return {
        **dump(e),
        "student_name": f"{s.first_name} {s.last_name}",
        "admission_number": s.admission_number,
        "section": sec.name,
        "grade_id": g.id,
        "grade": g.name,
    }


@router.get("/enrollments")
async def list_enrollments(
    academic_year_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    student_id: uuid.UUID | None = None,
    status: str | None = None,
    params: PageParams = Depends(),
    cu: CurrentUser = Depends(require_permission("enrollments:read")),
    db: AsyncSession = Depends(get_db),
):
    year_id = academic_year_id or await current_year_id(db)
    stmt = (
        select(Enrollment, Student, Section, Grade)
        .join(Student, Student.id == Enrollment.student_id)
        .join(Section, Section.id == Enrollment.section_id)
        .join(Grade, Grade.id == Section.grade_id)
        .where(Enrollment.academic_year_id == year_id, Student.deleted_at.is_(None))
    )
    visible = await visible_student_ids(db, cu)
    if visible is not None:
        stmt = stmt.where(Enrollment.student_id.in_(visible or [uuid.uuid4()]))
    if section_id:
        stmt = stmt.where(Enrollment.section_id == section_id)
    if student_id:
        stmt = stmt.where(Enrollment.student_id == student_id)
    if status:
        stmt = stmt.where(Enrollment.status == status)
    stmt = stmt.order_by(Grade.level_order, Section.name, Enrollment.roll_number)
    return await paginate(db, stmt, params, lambda r: _enr_item(*r))


@router.post("/enrollments", status_code=201)
async def allocate_student(
    body: EnrollmentIn,
    cu: CurrentUser = Depends(require_permission("enrollments:create")),
    db: AsyncSession = Depends(get_db),
):
    student = await get_student(db, body.student_id)
    if student.status != "active":
        raise ValidationFailed(f"Cannot enrol a {student.status} student")
    section = await get_section(db, body.section_id)
    enr = await create_enrollment(
        db, student, section, roll_number=body.roll_number, enrolled_on=body.enrolled_on
    )
    await audit(db, cu.id, "create", "enrollment", enr.id, after=row_to_dict(enr))
    return dump(enr)


@router.patch("/enrollments/{enrollment_id}")
async def update_enrollment(
    enrollment_id: uuid.UUID,
    body: EnrollmentPatch,
    cu: CurrentUser = Depends(require_permission("enrollments:update")),
    db: AsyncSession = Depends(get_db),
):
    enr = await db.get(Enrollment, enrollment_id)
    if enr is None:
        raise NotFound("Enrollment not found")
    if enr.status != "active":
        raise Conflict(f"A {enr.status} enrollment cannot be changed")
    before = row_to_dict(enr)
    target_id = body.section_id or enr.section_id
    changing_section = target_id != enr.section_id
    if changing_section:
        section = await get_section(db, target_id, lock=True)
        if section.academic_year_id != enr.academic_year_id:
            raise ValidationFailed("Section belongs to a different academic year")
        if await active_count(db, section.id) >= section.capacity:
            raise Conflict(f"Section is full (capacity {section.capacity})")
    roll = body.roll_number
    if roll is None and changing_section:
        roll = await next_roll(db, target_id)
    if roll is not None and (changing_section or roll != enr.roll_number):
        clash = (
            await db.execute(
                select(Enrollment.id).where(
                    Enrollment.section_id == target_id, Enrollment.roll_number == roll, Enrollment.id != enr.id
                )
            )
        ).first()
        if clash:
            raise Conflict(f"Roll number {roll} is already used in this section")
    enr.section_id = target_id
    if roll is not None:
        enr.roll_number = roll
    await db.flush()
    await audit(db, cu.id, "update", "enrollment", enr.id, before, row_to_dict(enr))
    return dump(enr)


@router.post("/enrollments/bulk-allocate")
async def bulk_allocate(
    body: BulkAllocateIn,
    cu: CurrentUser = Depends(require_permission("enrollments:create")),
    db: AsyncSession = Depends(get_db),
):
    """Spread unallocated students over the given sections, always filling the emptiest section
    that still has room. Students that do not fit are returned in `unallocated`."""
    sections = [await get_section(db, sid, lock=True) for sid in dict.fromkeys(body.section_ids)]
    if len({s.academic_year_id for s in sections}) != 1:
        raise ValidationFailed("All sections must belong to the same academic year")
    year_id = sections[0].academic_year_id
    if body.student_ids is None:
        ever = select(Enrollment.student_id)
        stmt = select(Student).where(
            Student.status == "active", Student.deleted_at.is_(None), Student.id.not_in(ever)
        )
    else:
        stmt = select(Student).where(Student.id.in_(body.student_ids), Student.deleted_at.is_(None))
    students = (await db.execute(stmt.order_by(Student.first_name, Student.last_name))).scalars().all()
    if body.student_ids is not None and len(students) != len(set(body.student_ids)):
        raise NotFound("One or more students were not found")
    already = set(
        (await db.execute(select(Enrollment.student_id).where(Enrollment.academic_year_id == year_id))).scalars()
    )
    load = {s.id: await active_count(db, s.id) for s in sections}
    allocated: list[dict] = []
    unallocated: list[uuid.UUID] = []
    for st in students:
        if st.id in already:
            raise Conflict(f"{st.admission_number} is already enrolled for this academic year")
        open_secs = [s for s in sections if load[s.id] < s.capacity]
        if not open_secs:
            unallocated.append(st.id)
            continue
        sec = min(open_secs, key=lambda s: load[s.id])
        enr = await create_enrollment(db, st, sec)
        load[sec.id] += 1
        allocated.append({"student_id": st.id, "section_id": sec.id, "roll_number": enr.roll_number})
    await audit(db, cu.id, "create", "enrollment_bulk", None, after={"allocated": len(allocated)})
    return {
        "allocated": len(allocated),
        "items": allocated,
        "unallocated": unallocated,
        "sections": [{"section_id": s.id, "strength": load[s.id], "capacity": s.capacity} for s in sections],
    }


@router.post("/enrollments/roll-numbers/generate")
async def generate_roll_numbers(
    section_id: uuid.UUID = Query(...),
    cu: CurrentUser = Depends(require_permission("enrollments:update")),
    db: AsyncSession = Depends(get_db),
):
    """Alphabetical roll numbers 1..n for the active students of a section (numbers still held by
    transferred/withdrawn students are skipped so history stays unique)."""
    await get_section(db, section_id)
    rows = (
        await db.execute(
            select(Enrollment, Student)
            .join(Student, Student.id == Enrollment.student_id)
            .where(Enrollment.section_id == section_id)
        )
    ).all()
    active = sorted(
        [(e, s) for e, s in rows if e.status == "active"],
        key=lambda r: (r[1].first_name.lower(), r[1].last_name.lower(), r[1].admission_number),
    )
    held = {e.roll_number for e, _ in rows if e.status != "active" and e.roll_number is not None}
    for e, _ in active:  # clear first so renumbering cannot trip the unique constraint
        e.roll_number = None
    await db.flush()
    n = 0
    result = []
    for e, s in active:
        n += 1
        while n in held:
            n += 1
        e.roll_number = n
        result.append({"enrollment_id": e.id, "student_id": s.id, "roll_number": n})
    await db.flush()
    await audit(db, cu.id, "update", "enrollment_roll_numbers", section_id, after={"count": len(result)})
    return {"section_id": section_id, "items": result}


# ------------------------------------------------------------------ promotions


class PromotionPreviewIn(BaseModel):
    from_year_id: uuid.UUID
    to_year_id: uuid.UUID
    section_id: uuid.UUID | None = None  # limit to one section of the old year


class PromotionItem(BaseModel):
    enrollment_id: uuid.UUID
    action: str = Field(pattern="^(promote|repeat|graduate)$")
    section_id: uuid.UUID | None = None  # target section in the new year; auto-picked when omitted


class PromotionExecuteIn(BaseModel):
    from_year_id: uuid.UUID
    to_year_id: uuid.UUID
    items: list[PromotionItem] = Field(min_length=1)


async def _check_years(db: AsyncSession, from_id: uuid.UUID, to_id: uuid.UUID) -> None:
    if from_id == to_id:
        raise ValidationFailed("from_year_id and to_year_id must be different")
    fy, ty = await db.get(AcademicYear, from_id), await db.get(AcademicYear, to_id)
    if fy is None or ty is None:
        raise NotFound("Both academic years must exist")
    if ty.start_date <= fy.start_date:
        raise ValidationFailed("The target year must come after the source year")


async def _grades(db: AsyncSession) -> list[Grade]:
    return list((await db.execute(select(Grade).order_by(Grade.level_order))).scalars())


def _next_grade(grades: list[Grade], current: Grade) -> Grade | None:
    """The following grade by level_order, or None after the last grade (Grade 5)."""
    later = [g for g in grades if g.level_order > current.level_order]
    return later[0] if later else None


@router.post("/promotions/preview")
async def preview_promotion(
    body: PromotionPreviewIn,
    _: CurrentUser = Depends(require_permission("promotions:run")),
    db: AsyncSession = Depends(get_db),
):
    await _check_years(db, body.from_year_id, body.to_year_id)
    grades = await _grades(db)
    by_id = {g.id: g for g in grades}
    stmt = (
        select(Enrollment, Student, Section, Grade)
        .join(Student, Student.id == Enrollment.student_id)
        .join(Section, Section.id == Enrollment.section_id)
        .join(Grade, Grade.id == Section.grade_id)
        .where(
            Enrollment.academic_year_id == body.from_year_id,
            Enrollment.status == "active",
            Student.deleted_at.is_(None),
            Student.status == "active",
        )
        .order_by(Grade.level_order, Section.name, Enrollment.roll_number)
    )
    if body.section_id:
        stmt = stmt.where(Enrollment.section_id == body.section_id)
    rows = (await db.execute(stmt)).all()
    retained = set(
        (
            await db.execute(
                select(ReportCard.enrollment_id).where(
                    ReportCard.enrollment_id.in_([r[0].id for r in rows] or [uuid.uuid4()]),
                    ReportCard.result == "retained",
                )
            )
        ).scalars()
    )
    already = set(
        (await db.execute(select(Enrollment.student_id).where(Enrollment.academic_year_id == body.to_year_id))).scalars()
    )
    target_sections = (
        await db.execute(
            select(Section, Grade).join(Grade, Grade.id == Section.grade_id).where(Section.academic_year_id == body.to_year_id).order_by(Grade.level_order, Section.name)
        )
    ).all()
    strengths = {s.id: await active_count(db, s.id) for s, _ in target_sections}
    items = []
    for enr, st, sec, grade in rows:
        nxt = _next_grade(grades, grade)
        if enr.id in retained:
            action, target_grade = "repeat", grade
        elif nxt is None:
            action, target_grade = "graduate", None
        else:
            action, target_grade = "promote", nxt
        items.append(
            {
                "enrollment_id": enr.id,
                "student_id": st.id,
                "student_name": f"{st.first_name} {st.last_name}",
                "admission_number": st.admission_number,
                "from_grade": grade.name,
                "from_section": sec.name,
                "roll_number": enr.roll_number,
                "suggested_action": action,
                "target_grade_id": target_grade.id if target_grade else None,
                "target_grade": target_grade.name if target_grade else None,
                "already_enrolled_in_target_year": st.id in already,
            }
        )
    summary: dict[str, int] = {"promote": 0, "repeat": 0, "graduate": 0}
    for i in items:
        summary[i["suggested_action"]] += 1
    return {
        "from_year_id": body.from_year_id,
        "to_year_id": body.to_year_id,
        "summary": summary,
        "items": items,
        "target_sections": [
            {
                "section_id": s.id, "grade_id": g.id, "grade": g.name, "name": s.name,
                "capacity": s.capacity, "strength": strengths[s.id],
            }
            for s, g in target_sections
        ],
        "grade_order": [g.name for g in by_id.values()],
    }


@router.post("/promotions/execute")
async def execute_promotion(
    body: PromotionExecuteIn,
    cu: CurrentUser = Depends(require_permission("promotions:run")),
    db: AsyncSession = Depends(get_db),
):
    """All-or-nothing batch. Old enrollments become promoted/repeated/graduated and point at the
    new enrollment; graduates get student.status = graduated."""
    await _check_years(db, body.from_year_id, body.to_year_id)
    grades = await _grades(db)
    target_sections = {
        s.id: s
        for s in (
            await db.execute(select(Section).where(Section.academic_year_id == body.to_year_id))
        ).scalars()
    }
    if len({i.enrollment_id for i in body.items}) != len(body.items):
        raise ValidationFailed("An enrollment appears more than once in the batch")
    counts = {"promote": 0, "repeat": 0, "graduate": 0}
    results = []
    for item in body.items:
        enr = await db.get(Enrollment, item.enrollment_id)
        if enr is None:
            raise NotFound(f"Enrollment {item.enrollment_id} not found")
        if enr.academic_year_id != body.from_year_id:
            raise ValidationFailed(f"Enrollment {item.enrollment_id} is not in the source year")
        if enr.status != "active":
            raise Conflict(f"Enrollment {item.enrollment_id} is already {enr.status}")
        old_section = await get_section(db, enr.section_id)
        grade = next(g for g in grades if g.id == old_section.grade_id)
        student = await db.get(Student, enr.student_id)
        if item.action == "graduate":
            if _next_grade(grades, grade) is not None:
                raise ValidationFailed(f"Only the final grade can graduate ({grade.name} has a next grade)")
            enr.status = "graduated"
            student.status = "graduated"
            counts["graduate"] += 1
            results.append({"enrollment_id": enr.id, "action": "graduate", "new_enrollment_id": None})
            continue
        wanted = grade if item.action == "repeat" else _next_grade(grades, grade)
        if wanted is None:
            raise ValidationFailed(f"{grade.name} is the final grade: graduate the student instead")
        section = None
        if item.section_id is not None:
            section = target_sections.get(item.section_id)
            if section is None:
                raise ValidationFailed("Target section does not belong to the target academic year")
            if section.grade_id != wanted.id:
                raise ValidationFailed(f"Target section must be in {wanted.name} for action '{item.action}'")
        else:
            candidates = [s for s in target_sections.values() if s.grade_id == wanted.id]
            loads = {s.id: await active_count(db, s.id) for s in candidates}
            open_secs = [s for s in candidates if loads[s.id] < s.capacity]
            if not candidates:
                raise ValidationFailed(f"No {wanted.name} section exists in the target year")
            if not open_secs:
                raise Conflict(f"All {wanted.name} sections in the target year are full")
            section = min(open_secs, key=lambda s: (loads[s.id], s.name))
        new = await create_enrollment(db, student, section, enrolled_on=date.today())
        enr.status = "promoted" if item.action == "promote" else "repeated"
        enr.promoted_to_enrollment_id = new.id
        counts[item.action] += 1
        results.append({"enrollment_id": enr.id, "action": item.action, "new_enrollment_id": new.id,
                        "section_id": section.id, "roll_number": new.roll_number})
    await audit(db, cu.id, "create", "promotion_batch", None, after={
        "from_year_id": body.from_year_id, "to_year_id": body.to_year_id, **counts})
    return {"summary": counts, "items": results}
