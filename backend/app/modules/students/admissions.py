"""Admission applications: submitted -> under_review -> interview_scheduled -> approved/rejected/
waitlisted -> admitted."""
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit, row_to_dict
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, require_permission
from app.core.types import Email
from app.core.year import current_year_id
from app.modules.administration.accounts import next_code
from app.modules.administration.models import AcademicYear, Grade, SchoolProfile
from app.modules.finance.models import FeeConcession, FeeStructure, StudentFeeAssignment
from app.modules.students.models import (
    AdmissionApplication,
    PreviousSchool,
    Student,
)
from app.modules.students.service import (
    create_enrollment,
    dump,
    find_or_create_guardian,
    get_section,
    link_guardian,
)

router = APIRouter(tags=["students"])

DECIDABLE = {"submitted", "under_review", "interview_scheduled", "waitlisted"}
RELATIONS = {"mother", "father", "guardian", "grandparent", "other"}


class ApplicationIn(BaseModel):
    academic_year_id: uuid.UUID | None = None
    applying_grade_id: int
    child_first_name: str = Field(min_length=1, max_length=80)
    child_last_name: str = Field(min_length=1, max_length=80)
    child_gender: str | None = Field(default=None, pattern="^(male|female|other)$")
    child_dob: date | None = None
    guardian_name: str = Field(min_length=1, max_length=150)
    guardian_phone: str = Field(min_length=5, max_length=20)
    guardian_email: Email | None = None
    guardian_relation: str | None = Field(default=None, pattern="^(mother|father|guardian|grandparent|other)$")
    address: str | None = None
    previous_school: str | None = Field(default=None, max_length=200)
    application_fee_paid: bool = False


class ApplicationPatch(BaseModel):
    applying_grade_id: int | None = None
    child_first_name: str | None = Field(default=None, min_length=1, max_length=80)
    child_last_name: str | None = Field(default=None, min_length=1, max_length=80)
    child_gender: str | None = Field(default=None, pattern="^(male|female|other)$")
    child_dob: date | None = None
    guardian_name: str | None = Field(default=None, min_length=1, max_length=150)
    guardian_phone: str | None = Field(default=None, min_length=5, max_length=20)
    guardian_email: Email | None = None
    guardian_relation: str | None = Field(default=None, pattern="^(mother|father|guardian|grandparent|other)$")
    address: str | None = None
    previous_school: str | None = Field(default=None, max_length=200)
    application_fee_paid: bool | None = None
    status: str | None = Field(default=None, pattern="^under_review$")


class InterviewIn(BaseModel):
    interview_date: datetime
    notes: str | None = None


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject|waitlist)$")
    notes: str | None = None


class AdmitIn(BaseModel):
    section_id: uuid.UUID
    admission_date: date
    roll_number: int | None = Field(default=None, ge=1, le=999)
    fee_concession_id: int | None = None


async def _get_app(db: AsyncSession, app_id: uuid.UUID) -> AdmissionApplication:
    a = await db.get(AdmissionApplication, app_id)
    if a is None:
        raise NotFound("Application not found")
    return a


@router.post("/admissions/applications", status_code=201)
async def submit_application(
    body: ApplicationIn,
    cu: CurrentUser = Depends(require_permission("admissions:create")),
    db: AsyncSession = Depends(get_db),
):
    year_id = body.academic_year_id or await current_year_id(db)
    if await db.get(AcademicYear, year_id) is None:
        raise ValidationFailed("Academic year not found")
    if await db.get(Grade, body.applying_grade_id) is None:
        raise ValidationFailed("Grade not found")
    data = body.model_dump(exclude={"academic_year_id"})
    number = await next_code(db, "APP", AdmissionApplication.application_number, width=5)
    app = AdmissionApplication(application_number=number, academic_year_id=year_id, status="submitted", **data)
    db.add(app)
    await db.flush()
    await audit(db, cu.id, "create", "admission_application", app.id, after=row_to_dict(app))
    return dump(app)


@router.get("/admissions/applications")
async def list_applications(
    status: str | None = None,
    grade_id: int | None = None,
    academic_year_id: uuid.UUID | None = None,
    q: str | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("admissions:read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AdmissionApplication)
    if status:
        stmt = stmt.where(AdmissionApplication.status == status)
    if grade_id:
        stmt = stmt.where(AdmissionApplication.applying_grade_id == grade_id)
    if academic_year_id:
        stmt = stmt.where(AdmissionApplication.academic_year_id == academic_year_id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                AdmissionApplication.child_first_name.ilike(like),
                AdmissionApplication.child_last_name.ilike(like),
                AdmissionApplication.guardian_name.ilike(like),
                AdmissionApplication.application_number.ilike(like),
            )
        )
    stmt = stmt.order_by(AdmissionApplication.created_at.desc())
    return await paginate(db, stmt, params, lambda r: dump(r[0]))


@router.get("/admissions/applications/{app_id}")
async def get_application(
    app_id: uuid.UUID,
    _: CurrentUser = Depends(require_permission("admissions:read")),
    db: AsyncSession = Depends(get_db),
):
    return dump(await _get_app(db, app_id))


@router.patch("/admissions/applications/{app_id}")
async def update_application(
    app_id: uuid.UUID,
    body: ApplicationPatch,
    cu: CurrentUser = Depends(require_permission("admissions:update")),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_app(db, app_id)
    if app.status in ("admitted", "rejected"):
        raise Conflict(f"A {app.status} application can no longer be edited")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status") == "under_review" and app.status != "submitted":
        raise Conflict("Only a submitted application can be moved to under_review")
    if "applying_grade_id" in changes and await db.get(Grade, changes["applying_grade_id"]) is None:
        raise ValidationFailed("Grade not found")
    before = row_to_dict(app)
    for k, v in changes.items():
        setattr(app, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "admission_application", app.id, before, row_to_dict(app))
    return dump(app)


@router.post("/admissions/applications/{app_id}/schedule-interview")
async def schedule_interview(
    app_id: uuid.UUID,
    body: InterviewIn,
    cu: CurrentUser = Depends(require_permission("admissions:update")),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_app(db, app_id)
    if app.status not in ("submitted", "under_review", "interview_scheduled"):
        raise Conflict(f"Cannot schedule an interview for a {app.status} application")
    before = row_to_dict(app)
    app.interview_date = body.interview_date
    app.status = "interview_scheduled"
    if body.notes:
        app.decision_notes = body.notes
    await db.flush()
    await audit(db, cu.id, "update", "admission_application", app.id, before, row_to_dict(app))
    return dump(app)


@router.post("/admissions/applications/{app_id}/decision")
async def decide_application(
    app_id: uuid.UUID,
    body: DecisionIn,
    cu: CurrentUser = Depends(require_permission("admissions:decide")),
    db: AsyncSession = Depends(get_db),
):
    app = await _get_app(db, app_id)
    if app.status not in DECIDABLE:
        raise Conflict(f"Cannot decide on a {app.status} application")
    before = row_to_dict(app)
    app.status = {"approve": "approved", "reject": "rejected", "waitlist": "waitlisted"}[body.decision]
    app.decided_by = cu.id
    if body.notes:
        app.decision_notes = body.notes
    await db.flush()
    await audit(db, cu.id, "update", "admission_application", app.id, before, row_to_dict(app))
    return dump(app)


def _split_name(full: str, fallback_last: str) -> tuple[str, str]:
    parts = full.split()
    if len(parts) == 1:
        return parts[0], fallback_last
    return parts[0], " ".join(parts[1:])


@router.post("/admissions/applications/{app_id}/admit")
async def admit_application(
    app_id: uuid.UUID,
    body: AdmitIn,
    cu: CurrentUser = Depends(require_permission("admissions:admit")),
    db: AsyncSession = Depends(get_db),
):
    """One transaction: student + guardian + enrollment (capacity checked) + fee assignment."""
    app = await _get_app(db, app_id)
    if app.status != "approved":
        raise Conflict("Only an approved application can be admitted")
    if app.child_gender is None or app.child_dob is None:
        raise ValidationFailed("Application needs the child's gender and date of birth before admission")
    section = await get_section(db, body.section_id)
    if section.academic_year_id != app.academic_year_id:
        raise ValidationFailed("Section belongs to a different academic year than the application")
    if section.grade_id != app.applying_grade_id:
        raise ValidationFailed("Section is not in the grade the child applied for")
    concession = None
    if body.fee_concession_id is not None:
        concession = await db.get(FeeConcession, body.fee_concession_id)
        if concession is None:
            raise ValidationFailed("Fee concession not found")

    school = await db.get(SchoolProfile, 1)
    prefix = (school.admission_prefix if school else None) or "ADM"
    number = await next_code(db, prefix, Student.admission_number, width=5)
    student = Student(
        admission_number=number,
        first_name=app.child_first_name,
        last_name=app.child_last_name,
        gender=app.child_gender,
        date_of_birth=app.child_dob,
        address_line1=(app.address or None) and app.address[:200],
        admission_date=body.admission_date,
        status="active",
    )
    db.add(student)
    await db.flush()

    first, last = _split_name(app.guardian_name, app.child_last_name)
    guardian, _ = await find_or_create_guardian(
        db, first_name=first, last_name=last, phone=app.guardian_phone, email=app.guardian_email,
        address=app.address,
    )
    relation = app.guardian_relation if app.guardian_relation in RELATIONS else "guardian"
    await link_guardian(
        db, student.id, guardian.id, relationship=relation, is_primary=True,
        is_emergency_contact=True, has_fee_responsibility=True,
    )
    if app.previous_school:
        db.add(PreviousSchool(student_id=student.id, school_name=app.previous_school))

    enrollment = await create_enrollment(
        db, student, section, roll_number=body.roll_number, enrolled_on=body.admission_date
    )

    fee_assignment_id = None
    structure = (
        await db.execute(
            select(FeeStructure).where(
                FeeStructure.academic_year_id == section.academic_year_id,
                FeeStructure.grade_id == section.grade_id,
            )
        )
    ).scalar_one_or_none()
    if structure is not None:  # no structure yet: skipped silently, fees can be assigned later
        fa = StudentFeeAssignment(
            enrollment_id=enrollment.id,
            fee_structure_id=structure.id,
            concession_id=concession.id if concession else None,
            approved_by=cu.id if concession else None,
        )
        db.add(fa)
        await db.flush()
        fee_assignment_id = fa.id

    before = row_to_dict(app)
    app.status = "admitted"
    app.student_id = student.id
    await db.flush()
    await audit(db, cu.id, "update", "admission_application", app.id, before, row_to_dict(app))
    await audit(db, cu.id, "create", "student", student.id, after={"admission_number": number})
    return {
        "application_id": app.id,
        "student_id": student.id,
        "admission_number": number,
        "guardian_id": guardian.id,
        "enrollment_id": enrollment.id,
        "roll_number": enrollment.roll_number,
        "fee_assignment_id": fee_assignment_id,
    }
