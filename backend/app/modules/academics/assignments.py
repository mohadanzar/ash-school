"""Homework/assignments and study materials."""
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import (
    CurrentUser,
    assert_section_access,
    require_permission,
    teacher_section_ids,
    visible_student_ids,
)
from app.core.storage import save_upload
from app.core.year import current_year_id
from app.modules.academics.models import Assignment, AssignmentSubmission, StudyMaterial
from app.modules.administration.models import Section, Subject
from app.modules.communication.notifications import notify
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.teachers.models import TeachingAssignment

router = APIRouter(tags=["assignments"])


# ------------------------------------------------------------------ helpers


async def _child_sections(db: AsyncSession, cu: CurrentUser) -> set[uuid.UUID]:
    ids = await visible_student_ids(db, cu)
    if ids is None:
        return set()
    rows = await db.execute(
        select(Enrollment.section_id).where(Enrollment.student_id.in_(ids), Enrollment.status == "active")
    )
    return set(rows.scalars())


def _is_parent(cu: CurrentUser) -> bool:
    return cu.guardian_id is not None and not cu.has_admin_scope and cu.teacher_id is None


async def _teaches(db: AsyncSession, cu: CurrentUser, section_id: uuid.UUID, subject_id: uuid.UUID) -> bool:
    if cu.teacher_id is None:
        return False
    return (
        await db.execute(
            select(TeachingAssignment.id).where(
                TeachingAssignment.teacher_id == cu.teacher_id,
                TeachingAssignment.section_id == section_id,
                TeachingAssignment.subject_id == subject_id,
            )
        )
    ).first() is not None


def _out(a: Assignment) -> dict:
    return {
        "id": a.id, "section_id": a.section_id, "subject_id": a.subject_id, "teacher_id": a.teacher_id,
        "title": a.title, "description": a.description, "assigned_date": a.assigned_date,
        "due_date": a.due_date, "max_marks": a.max_marks, "attachment_url": a.attachment_url,
        "status": a.status,
    }


async def _load(db: AsyncSession, cu: CurrentUser, assignment_id: uuid.UUID) -> Assignment:
    a = await db.get(Assignment, assignment_id)
    if a is None:
        raise NotFound("Assignment not found")
    if _is_parent(cu):
        if a.status == "draft" or a.section_id not in await _child_sections(db, cu):
            raise NotFound("Assignment not found")
    elif not cu.has_admin_scope:
        await assert_section_access(db, cu, a.section_id)
        if a.status == "draft" and a.teacher_id != cu.teacher_id:
            raise NotFound("Assignment not found")
    return a


async def _assert_owner(db: AsyncSession, cu: CurrentUser, a: Assignment) -> None:
    if not cu.has_admin_scope and a.teacher_id != cu.teacher_id:
        raise Forbidden("Only the teacher who set this assignment can change it")


# ------------------------------------------------------------------ assignments


class AssignmentIn(BaseModel):
    section_id: uuid.UUID
    subject_id: uuid.UUID
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    due_date: date
    max_marks: float | None = Field(default=None, gt=0, le=1000)
    attachment_url: str | None = None
    publish: bool = False


class AssignmentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    due_date: date | None = None
    max_marks: float | None = Field(default=None, gt=0, le=1000)
    attachment_url: str | None = None
    status: str | None = Field(default=None, pattern="^(published|closed)$")


@router.get("/assignments")
async def list_assignments(
    section_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    status: str | None = Query(default=None, pattern="^(draft|published|closed)$"),
    page: PageParams = Depends(),
    cu: CurrentUser = Depends(require_permission("assignments:read")),
    db: AsyncSession = Depends(get_db),
):
    q = select(Assignment).order_by(Assignment.due_date.desc(), Assignment.created_at.desc())
    if _is_parent(cu):
        q = q.where(Assignment.section_id.in_(await _child_sections(db, cu)), Assignment.status != "draft")
    elif not cu.has_admin_scope:
        secs = await teacher_section_ids(db, cu)
        q = q.where(Assignment.section_id.in_(secs))
        q = q.where((Assignment.status != "draft") | (Assignment.teacher_id == cu.teacher_id))
    if section_id:
        q = q.where(Assignment.section_id == section_id)
    if subject_id:
        q = q.where(Assignment.subject_id == subject_id)
    if status:
        q = q.where(Assignment.status == status)
    return await paginate(db, q, page, lambda r: _out(r[0]))


@router.get("/assignments/{assignment_id}")
async def get_assignment(
    assignment_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("assignments:read")),
    db: AsyncSession = Depends(get_db),
):
    return _out(await _load(db, cu, assignment_id))


async def _notify_publish(db: AsyncSession, a: Assignment) -> None:
    rows = (
        await db.execute(
            select(Guardian.user_id, Guardian.email)
            .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
            .join(Enrollment, Enrollment.student_id == StudentGuardian.student_id)
            .where(Enrollment.section_id == a.section_id, Enrollment.status == "active",
                   Guardian.deleted_at.is_(None))
        )
    ).all()
    users = [u for u, _ in rows if u]
    emails = sorted({e for u, e in rows if not u and e})
    subj = await db.get(Subject, a.subject_id)
    await notify(
        db, users, type="assignment", title=f"New {subj.name if subj else ''} homework: {a.title}",
        body=f"{a.title} is due on {a.due_date:%A, %d %B %Y}.", extra_email_to=emails,
        payload={"assignment_id": str(a.id)},
    )


@router.post("/assignments", status_code=201)
async def create_assignment(
    body: AssignmentIn,
    cu: CurrentUser = Depends(require_permission("assignments:create")),
    db: AsyncSession = Depends(get_db),
):
    section = await db.get(Section, body.section_id)
    if section is None:
        raise NotFound("Section not found")
    if cu.teacher_id is None:
        raise Forbidden("Only teachers can set assignments")
    if not await _teaches(db, cu, body.section_id, body.subject_id):
        raise Forbidden("You do not teach this subject in this section")
    if body.due_date < date.today():
        raise ValidationFailed("Due date cannot be in the past")
    a = Assignment(
        academic_year_id=section.academic_year_id, section_id=body.section_id, subject_id=body.subject_id,
        teacher_id=cu.teacher_id, title=body.title, description=body.description,
        assigned_date=date.today(), due_date=body.due_date, max_marks=body.max_marks,
        attachment_url=body.attachment_url, status="published" if body.publish else "draft",
    )
    db.add(a)
    await db.flush()
    if body.publish:
        await _notify_publish(db, a)
    await audit(db, cu.id, "create", "assignment", str(a.id), None, _out(a))
    return _out(a)


@router.post("/assignments/upload")
async def upload_attachment(
    file: UploadFile = File(...),
    cu: CurrentUser = Depends(require_permission("assignments:create")),
):
    return {"url": await save_upload(file, "assignments")}


@router.patch("/assignments/{assignment_id}")
async def update_assignment(
    assignment_id: uuid.UUID,
    body: AssignmentPatch,
    cu: CurrentUser = Depends(require_permission("assignments:update")),
    db: AsyncSession = Depends(get_db),
):
    a = await _load(db, cu, assignment_id)
    await _assert_owner(db, cu, a)
    before = _out(a)
    data = body.model_dump(exclude_unset=True)
    if data.get("status") == "published" and a.status == "draft":
        await db.flush()
    for k, v in data.items():
        setattr(a, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "assignment", str(a.id), before, _out(a))
    return _out(a)


@router.post("/assignments/{assignment_id}/publish")
async def publish_assignment(
    assignment_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("assignments:update")),
    db: AsyncSession = Depends(get_db),
):
    a = await _load(db, cu, assignment_id)
    await _assert_owner(db, cu, a)
    if a.status != "draft":
        raise Conflict("Only drafts can be published")
    a.status = "published"
    await db.flush()
    await _notify_publish(db, a)
    await audit(db, cu.id, "publish", "assignment", str(a.id), None, None)
    return _out(a)


@router.delete("/assignments/{assignment_id}", status_code=204)
async def delete_assignment(
    assignment_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("assignments:update")),
    db: AsyncSession = Depends(get_db),
):
    a = await _load(db, cu, assignment_id)
    await _assert_owner(db, cu, a)
    await audit(db, cu.id, "delete", "assignment", str(a.id), _out(a), None)
    await db.delete(a)


# ------------------------------------------------------------------ submissions


class SubItem(BaseModel):
    enrollment_id: uuid.UUID
    status: str = Field(pattern="^(pending|submitted|late|checked)$")
    marks_obtained: float | None = Field(default=None, ge=0)
    teacher_feedback: str | None = None


class SubsIn(BaseModel):
    items: list[SubItem] = Field(min_length=1)


def _sub_out(e: Enrollment, s: Student, sub: AssignmentSubmission | None) -> dict:
    return {
        "enrollment_id": e.id, "student_id": s.id, "roll_number": e.roll_number,
        "name": f"{s.first_name} {s.last_name}", "status": sub.status if sub else "pending",
        "submitted_at": sub.submitted_at if sub else None, "file_url": sub.file_url if sub else None,
        "marks_obtained": sub.marks_obtained if sub else None,
        "teacher_feedback": sub.teacher_feedback if sub else None,
    }


@router.get("/assignments/{assignment_id}/submissions")
async def list_submissions(
    assignment_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("assignments:read")),
    db: AsyncSession = Depends(get_db),
):
    a = await _load(db, cu, assignment_id)
    rows = (
        await db.execute(
            select(Enrollment, Student)
            .join(Student, Student.id == Enrollment.student_id)
            .where(Enrollment.section_id == a.section_id, Enrollment.status == "active")
            .order_by(Enrollment.roll_number)
        )
    ).all()
    if _is_parent(cu):
        mine = set(await visible_student_ids(db, cu) or [])
        rows = [(e, s) for e, s in rows if s.id in mine]
    subs = {
        s.enrollment_id: s
        for s in (
            await db.execute(select(AssignmentSubmission).where(AssignmentSubmission.assignment_id == a.id))
        ).scalars()
    }
    items = [_sub_out(e, s, subs.get(e.id)) for e, s in rows]
    done = sum(1 for i in items if i["status"] != "pending")
    return {"assignment_id": a.id, "total": len(items), "completed": done, "items": items}


@router.put("/assignments/{assignment_id}/submissions")
async def grade_submissions(
    assignment_id: uuid.UUID,
    body: SubsIn,
    cu: CurrentUser = Depends(require_permission("assignments:grade")),
    db: AsyncSession = Depends(get_db),
):
    a = await _load(db, cu, assignment_id)
    await _assert_owner(db, cu, a)
    if a.status == "draft":
        raise Conflict("Publish the assignment before recording submissions")
    valid = set(
        (await db.execute(select(Enrollment.id).where(Enrollment.section_id == a.section_id,
                                                       Enrollment.status == "active"))).scalars()
    )
    existing = {
        s.enrollment_id: s
        for s in (
            await db.execute(select(AssignmentSubmission).where(AssignmentSubmission.assignment_id == a.id))
        ).scalars()
    }
    for it in body.items:
        if it.enrollment_id not in valid:
            raise ValidationFailed("A student in the list is not in this section")
        if it.marks_obtained is not None:
            if a.max_marks is None:
                raise ValidationFailed("This assignment has no marks")
            if it.marks_obtained > float(a.max_marks):
                raise ValidationFailed(f"Marks cannot exceed {a.max_marks}")
    now = datetime.now(timezone.utc)
    for it in body.items:
        sub = existing.get(it.enrollment_id)
        if sub is None:
            sub = AssignmentSubmission(assignment_id=a.id, enrollment_id=it.enrollment_id)
            db.add(sub)
        sub.status = it.status
        sub.marks_obtained = it.marks_obtained
        sub.teacher_feedback = it.teacher_feedback
        if it.status != "pending" and sub.submitted_at is None:
            sub.submitted_at = now
    await db.flush()
    await audit(db, cu.id, "grade", "assignment", str(a.id), None, {"count": len(body.items)})
    return {"updated": len(body.items)}


@router.post("/assignments/{assignment_id}/submit")
async def parent_submit(
    assignment_id: uuid.UUID,
    student_id: uuid.UUID = Form(),
    file: UploadFile = File(...),
    cu: CurrentUser = Depends(require_permission("assignments:read")),
    db: AsyncSession = Depends(get_db),
):
    if not _is_parent(cu):
        raise Forbidden("Only parents can submit work for their child")
    a = await _load(db, cu, assignment_id)
    if a.status != "published":
        raise Conflict("This assignment is closed")
    if student_id not in (await visible_student_ids(db, cu) or []):
        raise Forbidden("You do not have access to this student")
    enr = (
        await db.execute(
            select(Enrollment).where(Enrollment.student_id == student_id, Enrollment.section_id == a.section_id,
                                     Enrollment.status == "active")
        )
    ).scalar_one_or_none()
    if enr is None:
        raise ValidationFailed("This student is not in the assignment's section")
    url = await save_upload(file, "submissions")
    sub = (
        await db.execute(
            select(AssignmentSubmission).where(AssignmentSubmission.assignment_id == a.id,
                                               AssignmentSubmission.enrollment_id == enr.id)
        )
    ).scalar_one_or_none()
    if sub is None:
        sub = AssignmentSubmission(assignment_id=a.id, enrollment_id=enr.id)
        db.add(sub)
    elif sub.status == "checked":
        raise Conflict("This work has already been checked")
    sub.file_url = url
    sub.submitted_at = datetime.now(timezone.utc)
    sub.status = "late" if date.today() > a.due_date else "submitted"
    await db.flush()
    return {"status": sub.status, "file_url": url}


# ------------------------------------------------------------------ study materials


class MaterialIn(BaseModel):
    grade_id: int
    section_id: uuid.UUID | None = None
    subject_id: uuid.UUID
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    material_type: str = Field(default="pdf", pattern="^(pdf|image|video|link|document|audio)$")
    file_url: str | None = None
    external_url: str | None = None
    is_published: bool = True


class MaterialPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    file_url: str | None = None
    external_url: str | None = None
    is_published: bool | None = None


def _mat_out(m: StudyMaterial) -> dict:
    return {
        "id": m.id, "grade_id": m.grade_id, "section_id": m.section_id, "subject_id": m.subject_id,
        "title": m.title, "description": m.description, "material_type": m.material_type,
        "file_url": m.file_url, "external_url": m.external_url, "is_published": m.is_published,
        "uploaded_by": m.uploaded_by,
    }


@router.get("/study-materials")
async def list_materials(
    grade_id: int | None = None,
    subject_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    page: PageParams = Depends(),
    cu: CurrentUser = Depends(require_permission("materials:read")),
    db: AsyncSession = Depends(get_db),
):
    q = select(StudyMaterial).order_by(StudyMaterial.created_at.desc())
    if _is_parent(cu):
        secs = await _child_sections(db, cu)
        rows = (await db.execute(select(Section.grade_id).where(Section.id.in_(secs)))).scalars().all()
        q = q.where(StudyMaterial.is_published.is_(True), StudyMaterial.grade_id.in_(set(rows)))
        q = q.where(StudyMaterial.section_id.is_(None) | StudyMaterial.section_id.in_(secs))
    elif not cu.has_admin_scope:
        q = q.where((StudyMaterial.is_published.is_(True)) | (StudyMaterial.uploaded_by == cu.id))
    if grade_id:
        q = q.where(StudyMaterial.grade_id == grade_id)
    if subject_id:
        q = q.where(StudyMaterial.subject_id == subject_id)
    if section_id:
        q = q.where(StudyMaterial.section_id == section_id)
    return await paginate(db, q, page, lambda r: _mat_out(r[0]))


@router.post("/study-materials/upload")
async def upload_material(
    file: UploadFile = File(...), cu: CurrentUser = Depends(require_permission("materials:create"))
):
    return {"url": await save_upload(file, "materials")}


@router.post("/study-materials", status_code=201)
async def create_material(
    body: MaterialIn,
    cu: CurrentUser = Depends(require_permission("materials:create")),
    db: AsyncSession = Depends(get_db),
):
    if not body.file_url and not body.external_url:
        raise ValidationFailed("Provide a file or a link")
    if body.section_id:
        sec = await db.get(Section, body.section_id)
        if sec is None or sec.grade_id != body.grade_id:
            raise ValidationFailed("Section does not belong to that grade")
    m = StudyMaterial(
        academic_year_id=await current_year_id(db), uploaded_by=cu.id, **body.model_dump()
    )
    db.add(m)
    await db.flush()
    return _mat_out(m)


async def _own_material(db: AsyncSession, cu: CurrentUser, mid: uuid.UUID) -> StudyMaterial:
    m = await db.get(StudyMaterial, mid)
    if m is None:
        raise NotFound("Material not found")
    if not cu.has_admin_scope and m.uploaded_by != cu.id:
        raise Forbidden("You can only change materials you uploaded")
    return m


@router.patch("/study-materials/{material_id}")
async def update_material(
    material_id: uuid.UUID,
    body: MaterialPatch,
    cu: CurrentUser = Depends(require_permission("materials:update")),
    db: AsyncSession = Depends(get_db),
):
    m = await _own_material(db, cu, material_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(m, k, v)
    await db.flush()
    return _mat_out(m)


@router.delete("/study-materials/{material_id}", status_code=204)
async def delete_material(
    material_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("materials:update")),
    db: AsyncSession = Depends(get_db),
):
    await db.delete(await _own_material(db, cu, material_id))
