"""Student profiles, documents, status changes, history, summary."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit, row_to_dict
from app.core.database import get_db
from app.core.exceptions import NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import (
    CurrentUser,
    assert_student_visible,
    require_permission,
    visible_student_ids,
)
from app.core.security import encrypt_field
from app.core.storage import save_upload
from app.core.year import current_year_id
from app.modules.academics.models import AttendanceRecord, ReportCard
from app.modules.activities.models import StudentAchievement
from app.modules.administration.accounts import next_code
from app.modules.administration.models import AcademicYear, Grade, SchoolProfile, Section
from app.modules.finance.models import FeeInvoice
from app.modules.students.guardians import GuardianNew, guardians_of
from app.modules.students.models import Enrollment, Student, StudentDocument
from app.modules.students.service import (
    create_enrollment,
    current_enrollment,
    dump,
    find_or_create_guardian,
    get_section,
    get_student,
    link_guardian,
    student_dict,
)

router = APIRouter(tags=["students"])

DOC_TYPES = "^(birth_certificate|transfer_certificate|photo|address_proof|medical|other)$"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")


class StudentFields(BaseModel):
    middle_name: str | None = Field(default=None, max_length=80)
    blood_group: str | None = Field(default=None, max_length=5)
    religion: str | None = Field(default=None, max_length=50)
    community: str | None = Field(default=None, max_length=50)
    nationality: str | None = Field(default=None, max_length=50)
    mother_tongue: str | None = Field(default=None, max_length=50)
    aadhaar_number: str | None = Field(default=None, pattern=r"^\d{12}$")
    address_line1: str | None = Field(default=None, max_length=200)
    address_line2: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    medical_conditions: str | None = None
    allergies: str | None = None
    special_needs: str | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=100)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)
    transport_required: bool = False


class StudentIn(StudentFields):
    admission_number: str | None = Field(default=None, max_length=30)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    gender: str = Field(pattern="^(male|female|other)$")
    date_of_birth: date
    admission_date: date | None = None
    section_id: uuid.UUID | None = None
    roll_number: int | None = Field(default=None, ge=1, le=999)
    guardians: list[GuardianNew] = Field(default_factory=list)


class StudentPatch(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    middle_name: str | None = Field(default=None, max_length=80)
    gender: str | None = Field(default=None, pattern="^(male|female|other)$")
    date_of_birth: date | None = None
    blood_group: str | None = Field(default=None, max_length=5)
    religion: str | None = Field(default=None, max_length=50)
    community: str | None = Field(default=None, max_length=50)
    nationality: str | None = Field(default=None, max_length=50)
    mother_tongue: str | None = Field(default=None, max_length=50)
    aadhaar_number: str | None = Field(default=None, pattern=r"^\d{12}$")
    address_line1: str | None = Field(default=None, max_length=200)
    address_line2: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    medical_conditions: str | None = None
    allergies: str | None = None
    special_needs: str | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=100)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)
    transport_required: bool | None = None
    admission_date: date | None = None


class StatusIn(BaseModel):
    status: str = Field(pattern="^(active|transferred|withdrawn|graduated|inactive)$")
    notes: str | None = None


async def generate_admission_number(db: AsyncSession) -> str:
    school = await db.get(SchoolProfile, 1)
    prefix = (school.admission_prefix if school else None) or "ADM"
    return await next_code(db, prefix, Student.admission_number, width=5)


async def register_student(db: AsyncSession, cu: CurrentUser, body: StudentIn) -> tuple[Student, Enrollment | None]:
    number = body.admission_number or await generate_admission_number(db)
    if (await db.execute(select(Student.id).where(Student.admission_number == number))).first():
        raise ValidationFailed("Admission number already exists")
    data = body.model_dump(exclude={"admission_number", "section_id", "roll_number", "guardians", "aadhaar_number", "admission_date"})
    student = Student(
        admission_number=number,
        aadhaar_number=encrypt_field(body.aadhaar_number),
        admission_date=body.admission_date or date.today(),
        status="active",
        **data,
    )
    db.add(student)
    await db.flush()
    for gin in body.guardians:
        gd = gin.model_dump()
        flags = {k: gd.pop(k) for k in ("relationship", "is_primary", "is_emergency_contact", "can_pickup", "has_fee_responsibility")}
        guardian, _ = await find_or_create_guardian(db, **gd)
        await link_guardian(db, student.id, guardian.id, **flags)
    enrollment = None
    if body.section_id is not None:
        section = await get_section(db, body.section_id)
        enrollment = await create_enrollment(
            db, student, section, roll_number=body.roll_number, enrolled_on=student.admission_date
        )
    await audit(db, cu.id, "create", "student", student.id, after=student_dict(student))
    return student, enrollment


def _list_item(s: Student, enr: Enrollment | None, sec: Section | None, grade: Grade | None) -> dict:
    return {
        "id": s.id,
        "admission_number": s.admission_number,
        "first_name": s.first_name,
        "middle_name": s.middle_name,
        "last_name": s.last_name,
        "gender": s.gender,
        "date_of_birth": s.date_of_birth,
        "status": s.status,
        "photo_url": s.photo_url,
        "enrollment_id": enr.id if enr else None,
        "roll_number": enr.roll_number if enr else None,
        "section_id": sec.id if sec else None,
        "section": sec.name if sec else None,
        "grade_id": grade.id if grade else None,
        "grade": grade.name if grade else None,
    }


def student_query(year_id: uuid.UUID, *, section_id=None, grade_id=None, status=None, q=None, visible=None):
    stmt = (
        select(Student, Enrollment, Section, Grade)
        .outerjoin(
            Enrollment,
            (Enrollment.student_id == Student.id) & (Enrollment.academic_year_id == year_id),
        )
        .outerjoin(Section, Section.id == Enrollment.section_id)
        .outerjoin(Grade, Grade.id == Section.grade_id)
        .where(Student.deleted_at.is_(None))
    )
    if visible is not None:
        stmt = stmt.where(Student.id.in_(visible or [uuid.uuid4()]))
    if section_id:
        stmt = stmt.where(Enrollment.section_id == section_id)
    if grade_id:
        stmt = stmt.where(Section.grade_id == grade_id)
    if status:
        stmt = stmt.where(Student.status == status)
    if q:
        like = f"%{q}%"
        full = func.concat_ws(" ", Student.first_name, Student.middle_name, Student.last_name)
        stmt = stmt.where(or_(full.ilike(like), Student.admission_number.ilike(like)))
    return stmt.order_by(Grade.level_order, Section.name, Enrollment.roll_number, Student.first_name)


@router.get("/students")
async def list_students(
    section_id: uuid.UUID | None = None,
    grade_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    academic_year_id: uuid.UUID | None = None,
    params: PageParams = Depends(),
    cu: CurrentUser = Depends(require_permission("students:read")),
    db: AsyncSession = Depends(get_db),
):
    year_id = academic_year_id or await current_year_id(db)
    visible = await visible_student_ids(db, cu)
    stmt = student_query(year_id, section_id=section_id, grade_id=grade_id, status=status, q=q, visible=visible)
    return await paginate(db, stmt, params, lambda r: _list_item(*r))


@router.post("/students", status_code=201)
async def create_student(
    body: StudentIn,
    cu: CurrentUser = Depends(require_permission("students:create")),
    db: AsyncSession = Depends(get_db),
):
    student, enrollment = await register_student(db, cu, body)
    return student_dict(student, enrollment_id=enrollment.id if enrollment else None)


@router.get("/students/{student_id}")
async def get_student_profile(
    student_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("students:read")),
    db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)
    s = await get_student(db, student_id)
    year_id = await current_year_id(db)
    cur = await current_enrollment(db, student_id, year_id)
    current = None
    if cur:
        enr, sec, grade = cur
        current = {
            "enrollment_id": enr.id, "roll_number": enr.roll_number, "status": enr.status,
            "section_id": sec.id, "section": sec.name, "grade_id": grade.id, "grade": grade.name,
        }
    return student_dict(
        s, current_enrollment=current, guardians=await guardians_of(db, cu, student_id)
    )


@router.patch("/students/{student_id}")
async def update_student(
    student_id: uuid.UUID,
    body: StudentPatch,
    cu: CurrentUser = Depends(require_permission("students:update")),
    db: AsyncSession = Depends(get_db),
):
    s = await get_student(db, student_id)
    before = student_dict(s)
    changes = body.model_dump(exclude_unset=True)
    for req in ("first_name", "last_name", "gender", "date_of_birth", "admission_date", "transport_required"):
        if req in changes and changes[req] is None:
            raise ValidationFailed(f"{req} cannot be null")
    if "aadhaar_number" in changes:
        changes["aadhaar_number"] = encrypt_field(changes["aadhaar_number"])
    for k, v in changes.items():
        setattr(s, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "student", s.id, before, student_dict(s))
    return student_dict(s)


@router.delete("/students/{student_id}", status_code=204)
async def delete_student(
    student_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("students:delete")),
    db: AsyncSession = Depends(get_db),
):
    s = await get_student(db, student_id)
    before = student_dict(s)
    s.deleted_at = datetime.now().astimezone()
    # free the seat(s)
    for enr in (
        await db.execute(select(Enrollment).where(Enrollment.student_id == s.id, Enrollment.status == "active"))
    ).scalars():
        enr.status = "withdrawn"
        enr.outcome_notes = "Student record deleted"
    await audit(db, cu.id, "delete", "student", s.id, before)


@router.post("/students/{student_id}/photo")
async def upload_photo(
    student_id: uuid.UUID,
    file: UploadFile = File(...),
    cu: CurrentUser = Depends(require_permission("students:update")),
    db: AsyncSession = Depends(get_db),
):
    s = await get_student(db, student_id)
    if not (file.filename or "").lower().endswith(IMAGE_EXT):
        raise ValidationFailed("Photo must be an image (png, jpg, jpeg, webp, gif)")
    s.photo_url = await save_upload(file, "students/photos")
    await audit(db, cu.id, "update", "student_photo", s.id)
    return {"photo_url": s.photo_url}


@router.get("/students/{student_id}/documents")
async def list_documents(
    student_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("students:read")),
    db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)
    await get_student(db, student_id)
    rows = (
        await db.execute(
            select(StudentDocument).where(StudentDocument.student_id == student_id).order_by(StudentDocument.created_at)
        )
    ).scalars()
    return {"items": [dump(d) for d in rows]}


@router.post("/students/{student_id}/documents", status_code=201)
async def add_document(
    student_id: uuid.UUID,
    doc_type: str = Form(..., pattern=DOC_TYPES),
    file: UploadFile = File(...),
    cu: CurrentUser = Depends(require_permission("students:update")),
    db: AsyncSession = Depends(get_db),
):
    await get_student(db, student_id)
    url = await save_upload(file, f"students/{student_id}/documents")
    doc = StudentDocument(student_id=student_id, doc_type=doc_type, file_url=url, uploaded_by=cu.id)
    db.add(doc)
    await db.flush()
    await audit(db, cu.id, "create", "student_document", doc.id, after={"doc_type": doc_type})
    return dump(doc)


@router.delete("/students/{student_id}/documents/{doc_id}", status_code=204)
async def delete_document(
    student_id: uuid.UUID,
    doc_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("students:update")),
    db: AsyncSession = Depends(get_db),
):
    doc = await db.get(StudentDocument, doc_id)
    if doc is None or doc.student_id != student_id:
        raise NotFound("Document not found")
    await db.delete(doc)
    await audit(db, cu.id, "delete", "student_document", doc_id, before=row_to_dict(doc))


@router.post("/students/{student_id}/status")
async def change_status(
    student_id: uuid.UUID,
    body: StatusIn,
    cu: CurrentUser = Depends(require_permission("students:update")),
    db: AsyncSession = Depends(get_db),
):
    s = await get_student(db, student_id)
    before = s.status
    s.status = body.status
    if body.status in ("transferred", "withdrawn", "graduated"):
        year_id = await current_year_id(db)
        enr = (
            await db.execute(
                select(Enrollment).where(
                    Enrollment.student_id == s.id,
                    Enrollment.academic_year_id == year_id,
                    Enrollment.status == "active",
                )
            )
        ).scalar_one_or_none()
        if enr is not None:
            enr.status = body.status
            enr.outcome_notes = body.notes
    await db.flush()
    await audit(db, cu.id, "update", "student_status", s.id, {"status": before}, {"status": s.status, "notes": body.notes})
    return student_dict(s)


@router.get("/students/{student_id}/history")
async def student_history(
    student_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("students:read")),
    db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)
    await get_student(db, student_id)
    rows = (
        await db.execute(
            select(Enrollment, Section, Grade, AcademicYear)
            .join(Section, Section.id == Enrollment.section_id)
            .join(Grade, Grade.id == Section.grade_id)
            .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
            .where(Enrollment.student_id == student_id)
            .order_by(AcademicYear.start_date)
        )
    ).all()
    enr_ids = [r[0].id for r in rows]
    cards_stmt = select(ReportCard).where(ReportCard.enrollment_id.in_(enr_ids or [uuid.uuid4()]))
    if not (cu.has_admin_scope or cu.is_teacher):  # parents only see published report cards
        cards_stmt = cards_stmt.where(ReportCard.status == "published")
    cards: dict[uuid.UUID, list[dict]] = {}
    for c in (await db.execute(cards_stmt.order_by(ReportCard.term_name))).scalars():
        cards.setdefault(c.enrollment_id, []).append(
            {
                "id": c.id, "term_name": c.term_name, "percentage": c.percentage,
                "overall_grade": c.overall_grade, "rank_in_section": c.rank_in_section,
                "result": c.result, "status": c.status,
            }
        )
    return {
        "student_id": student_id,
        "items": [
            {
                "enrollment_id": e.id,
                "academic_year_id": y.id,
                "academic_year": y.name,
                "grade_id": g.id,
                "grade": g.name,
                "section_id": sec.id,
                "section": sec.name,
                "roll_number": e.roll_number,
                "enrolled_on": e.enrolled_on,
                "outcome": e.status,
                "outcome_notes": e.outcome_notes,
                "promoted_to_enrollment_id": e.promoted_to_enrollment_id,
                "report_cards": cards.get(e.id, []),
            }
            for e, sec, g, y in rows
        ],
    }


@router.get("/students/{student_id}/summary")
async def student_summary(
    student_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("students:read")),
    db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)
    s = await get_student(db, student_id)
    year_id = await current_year_id(db)
    enr_ids = list(
        (await db.execute(select(Enrollment.id).where(Enrollment.student_id == student_id))).scalars()
    )
    cur = await current_enrollment(db, student_id, year_id)

    attendance = {"percentage": None, "days_marked": 0, "present": 0, "absent": 0}
    if cur:
        counts = dict(
            (
                await db.execute(
                    select(AttendanceRecord.status, func.count())
                    .where(AttendanceRecord.enrollment_id == cur[0].id)
                    .group_by(AttendanceRecord.status)
                )
            ).all()
        )
        total = sum(counts.values())
        if total:
            attended = (
                counts.get("present", 0) + counts.get("late", 0) + Decimal("0.5") * counts.get("half_day", 0)
            )
            attendance = {
                "percentage": round(float(attended) * 100 / total, 2),
                "days_marked": total,
                "present": counts.get("present", 0) + counts.get("late", 0),
                "absent": counts.get("absent", 0) + counts.get("excused", 0),
            }

    cards_stmt = select(ReportCard).where(ReportCard.enrollment_id.in_(enr_ids or [uuid.uuid4()]))
    if not (cu.has_admin_scope or cu.is_teacher):
        cards_stmt = cards_stmt.where(ReportCard.status == "published")
    # newest academic year first, then the most recently published/created card within it
    card = (
        await db.execute(
            cards_stmt.join(Enrollment, Enrollment.id == ReportCard.enrollment_id)
            .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
            .order_by(
                AcademicYear.start_date.desc(),
                func.coalesce(ReportCard.published_at, ReportCard.created_at).desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    latest = (
        {
            "id": card.id, "term_name": card.term_name, "percentage": card.percentage,
            "overall_grade": card.overall_grade, "result": card.result, "status": card.status,
        }
        if card
        else None
    )

    fee_dues = None
    if cu.has_admin_scope or cu.can("fees:read"):  # teachers never see money
        fee_dues = (
            await db.execute(
                select(func.coalesce(func.sum(FeeInvoice.balance), 0)).where(
                    FeeInvoice.enrollment_id.in_(enr_ids or [uuid.uuid4()]), FeeInvoice.status != "cancelled"
                )
            )
        ).scalar_one()
    achievements = (
        await db.execute(select(func.count()).select_from(StudentAchievement).where(StudentAchievement.student_id == student_id))
    ).scalar_one()
    return {
        "student_id": s.id,
        "name": f"{s.first_name} {s.last_name}",
        "attendance": attendance,
        "latest_report_card": latest,
        "fee_dues": fee_dues,
        "achievements_count": achievements,
    }
