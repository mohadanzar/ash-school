"""School profile, academic years, grades, sections (+ class coordinator), subjects."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.audit import audit, row_to_dict
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, get_current_user, require_permission
from app.modules.administration.models import (
    AcademicYear,
    Grade,
    GradeSubject,
    SchoolProfile,
    Section,
    Staff,
    Subject,
)
from app.modules.students.models import Enrollment, Student
from app.modules.teachers.models import (
    Teacher,
    TeacherGradeEligibility,
    TeachingAssignment,
)

router = APIRouter(tags=["administration"])

DEFAULT_UI_THEMES = {
    "admin": {"sidebar": "#123d33", "primary": "#237a65", "accent": "#e8a33d"},
    "teacher": {"sidebar": "#1e3a5f", "primary": "#2563eb", "accent": "#38bdf8"},
    "parent": {"sidebar": "#4a1942", "primary": "#9333ea", "accent": "#f472b6"},
}


def _dump(obj, **extra) -> dict:
    d = {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
    d.update(extra)
    return d


# ------------------------------------------------------------------ school profile


class RoleThemeIn(BaseModel):
    sidebar: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    primary: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    accent: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")


class UiThemesIn(BaseModel):
    admin: RoleThemeIn
    teacher: RoleThemeIn
    parent: RoleThemeIn


class SchoolIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    code: str | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None
    phone: str | None = None
    email: str | None = None
    website: str | None = None
    logo_url: str | None = None
    affiliation_board: str | None = None
    affiliation_number: str | None = None
    principal_name: str | None = None
    timezone: str | None = None
    currency: str | None = None
    receipt_prefix: str | None = Field(default=None, max_length=10)
    admission_prefix: str | None = Field(default=None, max_length=10)
    ui_themes: UiThemesIn | None = None


def _merged_themes(raw: dict | None) -> dict:
    out = {k: dict(v) for k, v in DEFAULT_UI_THEMES.items()}
    if raw:
        for role, colors in raw.items():
            if role in out and isinstance(colors, dict):
                out[role] = {**out[role], **colors}
    return out


def _normalize_themes(raw: dict) -> dict:
    """Validate and store lowercase hex colors for each portal role."""
    validated = UiThemesIn.model_validate(raw).model_dump()
    return {
        role: {key: val.lower() for key, val in colors.items()}
        for role, colors in validated.items()
    }


async def _school_row(db: AsyncSession) -> SchoolProfile:
    school = await db.get(SchoolProfile, 1)
    if school is None:
        school = SchoolProfile(id=1, name="School")
        db.add(school)
        await db.flush()
    return school


def _set_ui_themes(school: SchoolProfile, raw: dict) -> None:
    school.ui_themes = _normalize_themes(raw)
    flag_modified(school, "ui_themes")


def theme_role_for_user(user_type: str, *, teacher_id, guardian_id, is_super_admin: bool, permissions: set[str]) -> str:
    """Which portal palette this account should use (admin / teacher / parent)."""
    if guardian_id is not None and teacher_id is None and not (
        is_super_admin or "dashboard:admin" in permissions
    ):
        return "parent"
    if teacher_id is not None:
        return "teacher"
    if is_super_admin or "dashboard:admin" in permissions:
        return "admin"
    if user_type == "staff":
        return "teacher"
    return "admin"


def _school_out(school: SchoolProfile | None) -> dict:
    if school is None:
        return {"ui_themes": DEFAULT_UI_THEMES}
    d = _dump(school)
    d["ui_themes"] = _merged_themes(school.ui_themes)
    return d


@router.get("/school/branding")
async def get_school_branding(db: AsyncSession = Depends(get_db)):
    """Public theme colors for login screen (no auth)."""
    school = await db.get(SchoolProfile, 1)
    return {"ui_themes": _merged_themes(school.ui_themes if school else None)}


@router.get("/school/themes")
async def get_school_themes(
    _: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Theme colors for every logged-in user (admin, teacher, parent)."""
    school = await db.get(SchoolProfile, 1)
    return {"ui_themes": _merged_themes(school.ui_themes if school else None)}


@router.put("/school/themes")
async def update_school_themes(
    body: UiThemesIn,
    cu: CurrentUser = Depends(require_permission("school:update")),
    db: AsyncSession = Depends(get_db),
):
    school = await _school_row(db)
    before = row_to_dict(school)
    _set_ui_themes(school, body.model_dump())
    await db.flush()
    await audit(db, cu.id, "update", "school_ui_themes", 1, before, row_to_dict(school))
    return {"ui_themes": _merged_themes(school.ui_themes)}


@router.get("/school")
async def get_school(_: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    school = await db.get(SchoolProfile, 1)
    return _school_out(school)


@router.put("/school")
async def update_school(
    body: SchoolIn,
    cu: CurrentUser = Depends(require_permission("school:update")),
    db: AsyncSession = Depends(get_db),
):
    school = await _school_row(db)
    before = row_to_dict(school)
    data = body.model_dump(exclude_unset=True)
    if "ui_themes" in data and data["ui_themes"] is not None:
        _set_ui_themes(school, data.pop("ui_themes"))
    for k, v in data.items():
        if v is not None:
            setattr(school, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "school_profile", 1, before, row_to_dict(school))
    return _school_out(school)


# ------------------------------------------------------------------ academic years


class YearIn(BaseModel):
    name: str = Field(max_length=20, examples=["2026-27"])
    start_date: date
    end_date: date


class YearPatch(BaseModel):
    name: str | None = Field(default=None, max_length=20)
    start_date: date | None = None
    end_date: date | None = None


@router.get("/academic-years")
async def list_years(
    _: CurrentUser = Depends(require_permission("academic_years:read")),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(select(AcademicYear).order_by(AcademicYear.start_date.desc()))).scalars()
    return {"items": [_dump(y) for y in rows]}


@router.post("/academic-years", status_code=201)
async def create_year(
    body: YearIn,
    cu: CurrentUser = Depends(require_permission("academic_years:create")),
    db: AsyncSession = Depends(get_db),
):
    if body.end_date <= body.start_date:
        raise ValidationFailed("end_date must be after start_date")
    year = AcademicYear(**body.model_dump(), status="upcoming")
    db.add(year)
    await db.flush()
    await audit(db, cu.id, "create", "academic_year", year.id, after=row_to_dict(year))
    return _dump(year)


async def _get_year(db: AsyncSession, year_id: uuid.UUID) -> AcademicYear:
    year = await db.get(AcademicYear, year_id)
    if year is None:
        raise NotFound("Academic year not found")
    return year


@router.patch("/academic-years/{year_id}")
async def update_year(
    year_id: uuid.UUID,
    body: YearPatch,
    cu: CurrentUser = Depends(require_permission("academic_years:update")),
    db: AsyncSession = Depends(get_db),
):
    year = await _get_year(db, year_id)
    before = row_to_dict(year)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(year, k, v)
    if year.end_date <= year.start_date:
        raise ValidationFailed("end_date must be after start_date")
    await db.flush()
    await audit(db, cu.id, "update", "academic_year", year.id, before, row_to_dict(year))
    return _dump(year)


@router.post("/academic-years/{year_id}/activate")
async def activate_year(
    year_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("academic_years:update")),
    db: AsyncSession = Depends(get_db),
):
    year = await _get_year(db, year_id)
    if year.status == "closed":
        raise Conflict("A closed academic year cannot be re-activated")
    current = (
        await db.execute(select(AcademicYear).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    if current is not None and current.id != year.id:
        current.is_current = False
        current.status = "closed"
        await db.flush()  # clear the old flag first: only one row may be current
    year.is_current = True
    year.status = "active"
    await db.flush()
    await audit(db, cu.id, "update", "academic_year_activate", year.id)
    return _dump(year)


@router.post("/academic-years/{year_id}/close")
async def close_year(
    year_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("academic_years:update")),
    db: AsyncSession = Depends(get_db),
):
    year = await _get_year(db, year_id)
    year.is_current = False
    year.status = "closed"
    await db.flush()
    await audit(db, cu.id, "update", "academic_year_close", year.id)
    return _dump(year)


# ------------------------------------------------------------------ grades


@router.get("/grades")
async def list_grades(_: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Grade).order_by(Grade.level_order))).scalars()
    return {"items": [_dump(g) for g in rows]}


class GradeSubjectItem(BaseModel):
    subject_id: uuid.UUID
    periods_per_week: int | None = Field(default=None, ge=0, le=40)
    max_marks: int | None = Field(default=None, ge=1, le=1000)


@router.get("/grades/{grade_id}/subjects")
async def grade_subjects(
    grade_id: int,
    _: CurrentUser = Depends(require_permission("subjects:read")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(GradeSubject, Subject)
            .join(Subject, Subject.id == GradeSubject.subject_id)
            .where(GradeSubject.grade_id == grade_id)
            .order_by(Subject.name)
        )
    ).all()
    return {
        "items": [
            {
                "subject_id": s.id,
                "code": s.code,
                "name": s.name,
                "periods_per_week": gs.periods_per_week,
                "max_marks": gs.max_marks,
            }
            for gs, s in rows
        ]
    }


@router.put("/grades/{grade_id}/subjects")
async def set_grade_subjects(
    grade_id: int,
    items: list[GradeSubjectItem],
    cu: CurrentUser = Depends(require_permission("subjects:update")),
    db: AsyncSession = Depends(get_db),
):
    if await db.get(Grade, grade_id) is None:
        raise NotFound("Grade not found")
    ids = [i.subject_id for i in items]
    if len(set(ids)) != len(ids):
        raise ValidationFailed("Duplicate subject in list")
    known = set((await db.execute(select(Subject.id).where(Subject.id.in_(ids)))).scalars())
    if known != set(ids):
        raise ValidationFailed("Unknown subject in list")
    await db.execute(delete(GradeSubject).where(GradeSubject.grade_id == grade_id))
    for i in items:
        db.add(GradeSubject(grade_id=grade_id, **i.model_dump()))
    await db.flush()
    await audit(db, cu.id, "update", "grade_subjects", grade_id, after={"subjects": ids})
    return await grade_subjects(grade_id, cu, db)


# ------------------------------------------------------------------ sections


class SectionIn(BaseModel):
    academic_year_id: uuid.UUID | None = None  # defaults to the current year
    grade_id: int
    name: str = Field(min_length=1, max_length=10)
    capacity: int = Field(default=30, ge=1, le=100)
    room: str | None = Field(default=None, max_length=30)


class SectionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=10)
    capacity: int | None = Field(default=None, ge=1, le=100)
    room: str | None = Field(default=None, max_length=30)


class CoordinatorIn(BaseModel):
    teacher_id: uuid.UUID | None = None  # null removes the coordinator


async def _current_year_id(db: AsyncSession) -> uuid.UUID:
    yid = (
        await db.execute(select(AcademicYear.id).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    if yid is None:
        raise ValidationFailed("No current academic year is set. Create and activate one first.")
    return yid


def _section_row(r) -> dict:
    s = r.Section
    return {
        **_dump(s),
        "grade": r.grade,
        "coordinator_name": r.coordinator_name,
        "strength": r.strength or 0,
    }


def _section_query():
    coord_name = (Staff.first_name + " " + Staff.last_name).label("coordinator_name")
    strength = (
        select(func.count(Enrollment.id))
        .where(Enrollment.section_id == Section.id, Enrollment.status == "active")
        .correlate(Section)
        .scalar_subquery()
    )
    return (
        select(Section, Grade.name.label("grade"), coord_name, strength.label("strength"))
        .join(Grade, Grade.id == Section.grade_id)
        .outerjoin(Teacher, Teacher.id == Section.coordinator_teacher_id)
        .outerjoin(Staff, Staff.id == Teacher.staff_id)
    )


@router.get("/sections")
async def list_sections(
    academic_year_id: uuid.UUID | None = None,
    grade_id: int | None = None,
    _: CurrentUser = Depends(require_permission("sections:read")),
    db: AsyncSession = Depends(get_db),
):
    year_id = academic_year_id or await _current_year_id(db)
    stmt = _section_query().where(Section.academic_year_id == year_id)
    if grade_id:
        stmt = stmt.where(Section.grade_id == grade_id)
    rows = (await db.execute(stmt.order_by(Grade.level_order, Section.name))).all()
    return {"items": [_section_row(r) for r in rows]}


@router.post("/sections", status_code=201)
async def create_section(
    body: SectionIn,
    cu: CurrentUser = Depends(require_permission("sections:create")),
    db: AsyncSession = Depends(get_db),
):
    year_id = body.academic_year_id or await _current_year_id(db)
    if await db.get(Grade, body.grade_id) is None:
        raise ValidationFailed("Unknown grade")
    if await db.get(AcademicYear, year_id) is None:
        raise ValidationFailed("Unknown academic year")
    dup = (
        await db.execute(
            select(Section.id).where(
                Section.academic_year_id == year_id,
                Section.grade_id == body.grade_id,
                Section.name == body.name,
            )
        )
    ).first()
    if dup:
        raise Conflict("This section already exists for the grade and year")
    section = Section(
        academic_year_id=year_id,
        grade_id=body.grade_id,
        name=body.name,
        capacity=body.capacity,
        room=body.room,
    )
    db.add(section)
    await db.flush()
    await audit(db, cu.id, "create", "section", section.id, after=row_to_dict(section))
    return await get_section(section.id, cu, db)


@router.get("/sections/{section_id}")
async def get_section(
    section_id: uuid.UUID,
    _: CurrentUser = Depends(require_permission("sections:read")),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(_section_query().where(Section.id == section_id))).first()
    if row is None:
        raise NotFound("Section not found")
    return _section_row(row)


@router.patch("/sections/{section_id}")
async def update_section(
    section_id: uuid.UUID,
    body: SectionPatch,
    cu: CurrentUser = Depends(require_permission("sections:update")),
    db: AsyncSession = Depends(get_db),
):
    section = await db.get(Section, section_id)
    if section is None:
        raise NotFound("Section not found")
    before = row_to_dict(section)
    data = body.model_dump(exclude_unset=True)
    if "capacity" in data and data["capacity"] is not None:
        strength = (
            await db.execute(
                select(func.count(Enrollment.id)).where(
                    Enrollment.section_id == section_id, Enrollment.status == "active"
                )
            )
        ).scalar_one()
        if data["capacity"] < strength:
            raise ValidationFailed(f"Capacity cannot be below the current strength ({strength})")
    for k, v in data.items():
        if v is not None:
            setattr(section, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "section", section.id, before, row_to_dict(section))
    return await get_section(section_id, cu, db)


@router.put("/sections/{section_id}/coordinator")
async def set_coordinator(
    section_id: uuid.UUID,
    body: CoordinatorIn,
    cu: CurrentUser = Depends(require_permission("sections:update")),
    db: AsyncSession = Depends(get_db),
):
    section = await db.get(Section, section_id)
    if section is None:
        raise NotFound("Section not found")
    before = section.coordinator_teacher_id
    if body.teacher_id is not None:
        teacher = await db.get(Teacher, body.teacher_id)
        if teacher is None:
            raise ValidationFailed("Teacher not found")
        eligible = (
            await db.execute(
                select(TeacherGradeEligibility.grade_id).where(
                    TeacherGradeEligibility.teacher_id == teacher.id,
                    TeacherGradeEligibility.grade_id == section.grade_id,
                )
            )
        ).first()
        if not eligible:
            raise ValidationFailed("This teacher is not eligible to teach this grade")
        other = (
            await db.execute(
                select(Section.id).where(
                    Section.academic_year_id == section.academic_year_id,
                    Section.coordinator_teacher_id == teacher.id,
                    Section.id != section.id,
                )
            )
        ).first()
        if other:
            raise Conflict("This teacher already coordinates another section this year")
    section.coordinator_teacher_id = body.teacher_id
    await db.flush()
    await audit(
        db, cu.id, "update", "section_coordinator", section.id,
        {"coordinator_teacher_id": before}, {"coordinator_teacher_id": body.teacher_id},
    )
    return await get_section(section_id, cu, db)


@router.delete("/sections/{section_id}", status_code=204)
async def delete_section(
    section_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("sections:delete")),
    db: AsyncSession = Depends(get_db),
):
    section = await db.get(Section, section_id)
    if section is None:
        raise NotFound("Section not found")
    used = (await db.execute(select(Enrollment.id).where(Enrollment.section_id == section_id).limit(1))).first()
    if used:
        raise Conflict("Section has students enrolled and cannot be deleted")
    await db.execute(delete(TeachingAssignment).where(TeachingAssignment.section_id == section_id))
    await audit(db, cu.id, "delete", "section", section.id, before=row_to_dict(section))
    await db.delete(section)


@router.get("/sections/{section_id}/students")
async def section_students(
    section_id: uuid.UUID,
    _: CurrentUser = Depends(require_permission("sections:read")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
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
    return {
        "items": [
            {
                "enrollment_id": e.id,
                "student_id": s.id,
                "roll_number": e.roll_number,
                "admission_number": s.admission_number,
                "name": f"{s.first_name} {s.last_name}",
                "gender": s.gender,
                "photo_url": s.photo_url,
            }
            for e, s in rows
        ]
    }


# ------------------------------------------------------------------ subjects


class SubjectIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    subject_type: str = Field(default="core", pattern="^(core|language|activity|co_scholastic)$")
    is_graded: bool = True


class SubjectPatch(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    subject_type: str | None = Field(default=None, pattern="^(core|language|activity|co_scholastic)$")
    is_graded: bool | None = None


@router.get("/subjects")
async def list_subjects(
    _: CurrentUser = Depends(require_permission("subjects:read")),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(select(Subject).order_by(Subject.name))).scalars()
    return {"items": [_dump(s) for s in rows]}


@router.post("/subjects", status_code=201)
async def create_subject(
    body: SubjectIn,
    cu: CurrentUser = Depends(require_permission("subjects:create")),
    db: AsyncSession = Depends(get_db),
):
    code = body.code.upper()
    if (await db.execute(select(Subject.id).where(Subject.code == code))).first():
        raise Conflict("A subject with this code already exists")
    s = Subject(**{**body.model_dump(), "code": code})
    db.add(s)
    await db.flush()
    await audit(db, cu.id, "create", "subject", s.id, after=row_to_dict(s))
    return _dump(s)


@router.patch("/subjects/{subject_id}")
async def update_subject(
    subject_id: uuid.UUID,
    body: SubjectPatch,
    cu: CurrentUser = Depends(require_permission("subjects:update")),
    db: AsyncSession = Depends(get_db),
):
    s = await db.get(Subject, subject_id)
    if s is None:
        raise NotFound("Subject not found")
    before = row_to_dict(s)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(s, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "subject", s.id, before, row_to_dict(s))
    return _dump(s)


@router.delete("/subjects/{subject_id}", status_code=204)
async def delete_subject(
    subject_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("subjects:delete")),
    db: AsyncSession = Depends(get_db),
):
    s = await db.get(Subject, subject_id)
    if s is None:
        raise NotFound("Subject not found")
    in_use = (
        await db.execute(select(TeachingAssignment.id).where(TeachingAssignment.subject_id == subject_id).limit(1))
    ).first()
    if in_use:
        raise Conflict("Subject is assigned to teachers and cannot be deleted")
    await db.execute(delete(GradeSubject).where(GradeSubject.subject_id == subject_id))
    await audit(db, cu.id, "delete", "subject", s.id, before=row_to_dict(s))
    await db.delete(s)
