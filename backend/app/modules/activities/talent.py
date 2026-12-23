"""Student achievements, sports talent profiles and fitness records."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import Forbidden, NotFound, ValidationFailed
from app.core.permissions import CurrentUser, assert_student_visible, require_permission
from app.core.year import current_year_id
from app.modules.activities.models import (
    ActivityCategory,
    FitnessRecord,
    Sport,
    StudentAchievement,
    StudentTalentProfile,
)
from app.modules.administration.models import Grade, Section
from app.modules.students.models import Enrollment, Student

router = APIRouter(tags=["activities"])

LEVELS = ["beginner", "intermediate", "advanced", "elite"]


async def _student(db: AsyncSession, sid: uuid.UUID) -> Student:
    s = await db.get(Student, sid)
    if s is None:
        raise NotFound("Student not found")
    return s


# ------------------------------------------------------------------ achievements


class AchievementIn(BaseModel):
    category_id: int
    title: str = Field(min_length=2, max_length=200)
    level: str = Field(default="school", pattern="^(class|school|inter_school|district|state|national)$")
    position: str | None = Field(default=None, max_length=30)
    certificate_url: str | None = None
    achieved_on: date | None = None
    event_id: uuid.UUID | None = None


def _a(a: StudentAchievement) -> dict:
    return {"id": a.id, "student_id": a.student_id, "event_id": a.event_id, "category_id": a.category_id,
            "title": a.title, "level": a.level, "position": a.position, "certificate_url": a.certificate_url,
            "achieved_on": a.achieved_on}


@router.get("/students/{sid}/achievements")
async def achievements(sid: uuid.UUID, cu: CurrentUser = Depends(require_permission("activities:read")),
                       db: AsyncSession = Depends(get_db)):
    await _student(db, sid)
    await assert_student_visible(db, cu, sid)
    rows = (await db.execute(select(StudentAchievement).where(StudentAchievement.student_id == sid)
                             .order_by(StudentAchievement.achieved_on.desc().nullslast()))).scalars()
    return {"items": [_a(a) for a in rows]}


@router.post("/students/{sid}/achievements", status_code=201)
async def add_achievement(sid: uuid.UUID, body: AchievementIn, cu: CurrentUser = Depends(require_permission("activities:update")),
                          db: AsyncSession = Depends(get_db)):
    await _student(db, sid)
    if await db.get(ActivityCategory, body.category_id) is None:
        raise ValidationFailed("Unknown category")
    a = StudentAchievement(student_id=sid, academic_year_id=await current_year_id(db), **body.model_dump())
    db.add(a)
    await db.flush()
    return _a(a)


# ------------------------------------------------------------------ talent


class TalentIn(BaseModel):
    skill_level: str = Field(pattern="^(beginner|intermediate|advanced|elite)$")
    rating: int | None = Field(default=None, ge=1, le=10)
    strengths: str | None = None
    recommended_for_training: bool = False
    coach_notes: str | None = None


def _t(t: StudentTalentProfile, sport: str | None = None) -> dict:
    return {"id": t.id, "student_id": t.student_id, "sport_id": t.sport_id, "sport": sport,
            "skill_level": t.skill_level, "rating": t.rating, "strengths": t.strengths,
            "recommended_for_training": t.recommended_for_training, "coach_notes": t.coach_notes}


@router.put("/students/{sid}/talent-profiles/{sport_id}")
async def put_talent(sid: uuid.UUID, sport_id: int, body: TalentIn,
                     cu: CurrentUser = Depends(require_permission("activities:update")), db: AsyncSession = Depends(get_db)):
    await _student(db, sid)
    if await db.get(Sport, sport_id) is None:
        raise NotFound("Sport not found")
    year = await current_year_id(db)
    t = (await db.execute(select(StudentTalentProfile).where(
        StudentTalentProfile.student_id == sid, StudentTalentProfile.academic_year_id == year,
        StudentTalentProfile.sport_id == sport_id))).scalar_one_or_none()
    if t is None:
        t = StudentTalentProfile(student_id=sid, academic_year_id=year, sport_id=sport_id)
        db.add(t)
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    t.assessed_by = cu.teacher_id
    await db.flush()
    return _t(t)


@router.get("/students/{sid}/talent-profiles")
async def student_talent(sid: uuid.UUID, cu: CurrentUser = Depends(require_permission("activities:read")),
                         db: AsyncSession = Depends(get_db)):
    await _student(db, sid)
    await assert_student_visible(db, cu, sid)
    rows = (await db.execute(select(StudentTalentProfile, Sport.name).join(Sport, Sport.id == StudentTalentProfile.sport_id)
                             .where(StudentTalentProfile.student_id == sid))).all()
    return {"items": [_t(t, n) for t, n in rows]}


@router.get("/talent/sports")
async def talent_search(sport_id: int | None = None, grade_id: int | None = None, min_level: str = "advanced",
                        cu: CurrentUser = Depends(require_permission("activities:read")), db: AsyncSession = Depends(get_db)):
    if cu.is_parent:
        raise Forbidden("Talent lists are for staff")
    if min_level not in LEVELS:
        raise ValidationFailed(f"min_level must be one of {', '.join(LEVELS)}")
    allowed = LEVELS[LEVELS.index(min_level):]
    q = (select(StudentTalentProfile, Student, Sport.name, Section.name, Grade.name)
         .join(Student, Student.id == StudentTalentProfile.student_id).join(Sport, Sport.id == StudentTalentProfile.sport_id)
         .join(Enrollment, (Enrollment.student_id == Student.id) & (Enrollment.status == "active"))
         .join(Section, Section.id == Enrollment.section_id).join(Grade, Grade.id == Section.grade_id)
         .where(StudentTalentProfile.skill_level.in_(allowed))
         .order_by(StudentTalentProfile.rating.desc().nullslast(), Student.first_name))
    if sport_id:
        q = q.where(StudentTalentProfile.sport_id == sport_id)
    if grade_id:
        q = q.where(Section.grade_id == grade_id)
    return {"items": [{**_t(t, sp), "name": f"{st.first_name} {st.last_name}", "grade": g, "section": sec}
                      for t, st, sp, sec, g in (await db.execute(q)).all()]}


# ------------------------------------------------------------------ fitness


class FitnessIn(BaseModel):
    recorded_on: date | None = None
    height_cm: float | None = Field(default=None, gt=30, lt=220)
    weight_kg: float | None = Field(default=None, gt=5, lt=150)
    endurance_score: int | None = Field(default=None, ge=1, le=10)
    flexibility_score: int | None = Field(default=None, ge=1, le=10)
    notes: str | None = None


async def _active_enrollment(db: AsyncSession, sid: uuid.UUID) -> Enrollment:
    e = (await db.execute(select(Enrollment).where(Enrollment.student_id == sid, Enrollment.status == "active"))).scalars().first()
    if e is None:
        raise ValidationFailed("The student has no active enrollment")
    return e


def _f(f: FitnessRecord) -> dict:
    return {"id": f.id, "recorded_on": f.recorded_on, "height_cm": f.height_cm, "weight_kg": f.weight_kg,
            "endurance_score": f.endurance_score, "flexibility_score": f.flexibility_score, "notes": f.notes}


@router.get("/students/{sid}/fitness")
async def fitness(sid: uuid.UUID, cu: CurrentUser = Depends(require_permission("activities:read")),
                  db: AsyncSession = Depends(get_db)):
    await _student(db, sid)
    await assert_student_visible(db, cu, sid)
    ids = select(Enrollment.id).where(Enrollment.student_id == sid)
    rows = (await db.execute(select(FitnessRecord).where(FitnessRecord.enrollment_id.in_(ids))
                             .order_by(FitnessRecord.recorded_on.desc()))).scalars()
    return {"items": [_f(f) for f in rows]}


@router.post("/students/{sid}/fitness", status_code=201)
async def add_fitness(sid: uuid.UUID, body: FitnessIn, cu: CurrentUser = Depends(require_permission("activities:update")),
                      db: AsyncSession = Depends(get_db)):
    await _student(db, sid)
    if all(v is None for v in (body.height_cm, body.weight_kg, body.endurance_score, body.flexibility_score)):
        raise ValidationFailed("Enter at least one measurement")
    en = await _active_enrollment(db, sid)
    data = body.model_dump()
    data["recorded_on"] = data["recorded_on"] or date.today()
    if data["recorded_on"] > date.today():
        raise ValidationFailed("Date cannot be in the future")
    f = FitnessRecord(enrollment_id=en.id, **data)
    db.add(f)
    await db.flush()
    return _f(f)
