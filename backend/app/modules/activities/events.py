"""Activity categories, sports catalogue, events (sports day, science day...), registration, results, science projects."""
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import SmallInteger, cast, func, select
from sqlalchemy.dialects.postgresql import ARRAY as PG_ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, get_current_user, require_permission, teacher_section_ids, visible_student_ids
from app.core.year import current_year_id
from app.modules.activities.models import (
    ActivityCategory,
    ActivityEvent,
    EventParticipant,
    EventSportItem,
    ScienceProject,
    ScienceProjectMember,
    Sport,
    StudentAchievement,
)
from app.modules.administration.models import Grade, Section
from app.modules.students.models import Enrollment, Student
from app.modules.teachers.models import Teacher

router = APIRouter(tags=["activities"])

STATUSES = ("planned", "open", "ongoing", "completed", "cancelled")
NEXT = {"planned": {"open", "ongoing", "cancelled"}, "open": {"ongoing", "cancelled", "planned"},
        "ongoing": {"completed", "cancelled"}, "completed": set(), "cancelled": set()}


# ------------------------------------------------------------------ categories & sports


@router.get("/activity-categories")
async def categories(cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ActivityCategory).order_by(ActivityCategory.name))).scalars().all()
    return {"items": [{"id": c.id, "name": c.name, "code": c.code} for c in rows]}


class SportIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    sport_type: str = Field(default="individual", pattern="^(individual|team)$")
    min_grade_id: int | None = None
    max_grade_id: int | None = None


class SportPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    sport_type: str | None = Field(default=None, pattern="^(individual|team)$")
    min_grade_id: int | None = None
    max_grade_id: int | None = None


def _sport(s: Sport) -> dict:
    return {"id": s.id, "name": s.name, "sport_type": s.sport_type, "min_grade_id": s.min_grade_id,
            "max_grade_id": s.max_grade_id}


@router.get("/sports")
async def list_sports(cu: CurrentUser = Depends(require_permission("activities:read")), db: AsyncSession = Depends(get_db)):
    return {"items": [_sport(s) for s in (await db.execute(select(Sport).order_by(Sport.name))).scalars()]}


@router.post("/sports", status_code=201)
async def create_sport(body: SportIn, cu: CurrentUser = Depends(require_permission("activities:manage")),
                       db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(Sport.id).where(func.lower(Sport.name) == body.name.lower()))).first():
        raise Conflict("This sport already exists")
    s = Sport(**body.model_dump())
    db.add(s)
    await db.flush()
    return _sport(s)


@router.patch("/sports/{sid}")
async def update_sport(sid: int, body: SportPatch, cu: CurrentUser = Depends(require_permission("activities:manage")),
                       db: AsyncSession = Depends(get_db)):
    s = await db.get(Sport, sid)
    if s is None:
        raise NotFound("Sport not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    await db.flush()
    return _sport(s)


# ------------------------------------------------------------------ events


class EventIn(BaseModel):
    category_id: int
    event_type: str = Field(min_length=2, max_length=30)
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    venue: str | None = Field(default=None, max_length=150)
    eligible_grade_ids: list[int] | None = None
    coordinator_id: uuid.UUID | None = None
    registration_deadline: date | None = None


class EventPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    venue: str | None = Field(default=None, max_length=150)
    eligible_grade_ids: list[int] | None = None
    coordinator_id: uuid.UUID | None = None
    registration_deadline: date | None = None
    status: str | None = Field(default=None, pattern="^(planned|open|ongoing|completed|cancelled)$")


def _ev(e: ActivityEvent) -> dict:
    return {"id": e.id, "category_id": e.category_id, "event_type": e.event_type, "title": e.title,
            "description": e.description, "start_at": e.start_at, "end_at": e.end_at, "venue": e.venue,
            "eligible_grade_ids": e.eligible_grade_ids, "coordinator_id": e.coordinator_id,
            "registration_deadline": e.registration_deadline, "status": e.status}


async def _event(db: AsyncSession, eid: uuid.UUID) -> ActivityEvent:
    e = await db.get(ActivityEvent, eid)
    if e is None:
        raise NotFound("Event not found")
    return e


async def _child_grades(db: AsyncSession, cu: CurrentUser) -> set[int]:
    kids = await visible_student_ids(db, cu) or []
    return set((await db.execute(select(Section.grade_id).join(Enrollment, Enrollment.section_id == Section.id)
                                 .where(Enrollment.student_id.in_(kids), Enrollment.status == "active"))).scalars())


@router.get("/events")
async def list_events(type: str | None = None, category_id: int | None = None, status: str | None = None,
                      page: PageParams = Depends(), cu: CurrentUser = Depends(require_permission("activities:read")),
                      db: AsyncSession = Depends(get_db)):
    q = select(ActivityEvent).order_by(ActivityEvent.start_at.desc().nullslast())
    if type:
        q = q.where(ActivityEvent.event_type == type)
    if category_id:
        q = q.where(ActivityEvent.category_id == category_id)
    if status:
        q = q.where(ActivityEvent.status == status)
    if cu.is_parent:
        grades = await _child_grades(db, cu)
        q = q.where((ActivityEvent.eligible_grade_ids.is_(None)) | (ActivityEvent.eligible_grade_ids.op("&&")(cast(list(grades), PG_ARRAY(SmallInteger)))))
        q = q.where(ActivityEvent.status != "planned")
    return await paginate(db, q, page, lambda r: _ev(r[0]))


@router.post("/events", status_code=201)
async def create_event(body: EventIn, cu: CurrentUser = Depends(require_permission("activities:create")),
                       db: AsyncSession = Depends(get_db)):
    if await db.get(ActivityCategory, body.category_id) is None:
        raise ValidationFailed("Unknown category")
    if body.start_at and body.end_at and body.end_at < body.start_at:
        raise ValidationFailed("End is before start")
    if body.coordinator_id and await db.get(Teacher, body.coordinator_id) is None:
        raise ValidationFailed("Unknown coordinator")
    e = ActivityEvent(academic_year_id=await current_year_id(db), **body.model_dump())
    db.add(e)
    await db.flush()
    await audit(db, cu.id, "create", "activity_event", str(e.id), None, {"title": e.title})
    return _ev(e)


@router.get("/events/{eid}")
async def get_event(eid: uuid.UUID, cu: CurrentUser = Depends(require_permission("activities:read")),
                    db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    items = (await db.execute(select(EventSportItem, Sport.name).join(Sport, Sport.id == EventSportItem.sport_id)
                              .where(EventSportItem.event_id == e.id))).all()
    n = (await db.execute(select(func.count()).select_from(EventParticipant).where(EventParticipant.event_id == e.id))).scalar_one()
    return {**_ev(e), "participant_count": n,
            "sport_items": [{"id": i.id, "sport_id": i.sport_id, "sport": nm, "grade_id": i.grade_id,
                             "gender_category": i.gender_category, "max_participants": i.max_participants}
                            for i, nm in items]}


@router.patch("/events/{eid}")
async def update_event(eid: uuid.UUID, body: EventPatch, cu: CurrentUser = Depends(require_permission("activities:update")),
                       db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    data = body.model_dump(exclude_unset=True)
    st = data.pop("status", None)
    if st and st != e.status:
        if st not in NEXT[e.status]:
            raise Conflict(f"Cannot move an event from {e.status} to {st}")
    if e.status in ("completed", "cancelled") and data:
        raise Conflict(f"A {e.status} event cannot be edited")
    s, en = data.get("start_at", e.start_at), data.get("end_at", e.end_at)
    if s and en and en < s:
        raise ValidationFailed("End is before start")
    before = _ev(e)
    for k, v in data.items():
        setattr(e, k, v)
    if st:
        e.status = st
    await db.flush()
    await audit(db, cu.id, "update", "activity_event", str(e.id), before, _ev(e))
    return _ev(e)


class ItemIn(BaseModel):
    sport_id: int
    grade_id: int
    gender_category: str = Field(default="mixed", pattern="^(boys|girls|mixed)$")
    max_participants: int | None = Field(default=None, ge=1)


@router.post("/events/{eid}/sport-items", status_code=201)
async def add_item(eid: uuid.UUID, body: ItemIn, cu: CurrentUser = Depends(require_permission("activities:update")),
                   db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    if e.status in ("completed", "cancelled"):
        raise Conflict(f"A {e.status} event cannot be changed")
    sport, grade = await db.get(Sport, body.sport_id), await db.get(Grade, body.grade_id)
    if sport is None or grade is None:
        raise ValidationFailed("Unknown sport or grade")
    if e.eligible_grade_ids and body.grade_id not in e.eligible_grade_ids:
        raise ValidationFailed("This grade is not eligible for the event")
    for bound, ok in ((sport.min_grade_id, lambda b: body.grade_id >= b), (sport.max_grade_id, lambda b: body.grade_id <= b)):
        if bound is not None and not ok(bound):
            raise ValidationFailed(f"{sport.name} is not offered for this grade")
    dup = (await db.execute(select(EventSportItem.id).where(
        EventSportItem.event_id == e.id, EventSportItem.sport_id == body.sport_id,
        EventSportItem.grade_id == body.grade_id, EventSportItem.gender_category == body.gender_category))).first()
    if dup:
        raise Conflict("This race/game category already exists in the event")
    i = EventSportItem(event_id=e.id, **body.model_dump())
    db.add(i)
    await db.flush()
    return {"id": i.id, **body.model_dump()}


# ------------------------------------------------------------------ registration


class RegisterIn(BaseModel):
    enrollment_ids: list[uuid.UUID] = Field(min_length=1)
    sport_item_id: uuid.UUID | None = None
    team_name: str | None = Field(default=None, max_length=100)
    parental_consent: bool = False


async def _can_register(db: AsyncSession, cu: CurrentUser, e: ActivityEvent, section_id: uuid.UUID,
                        cache: dict) -> bool:
    if cu.has_admin_scope or (cu.teacher_id and e.coordinator_id == cu.teacher_id):
        return True
    if cu.teacher_id is None:
        return False
    if "cat" not in cache:
        cache["cat"] = (await db.execute(select(Teacher.teacher_category).where(Teacher.id == cu.teacher_id))).scalar_one_or_none()
        cache["secs"] = set(await teacher_section_ids(db, cu))
    return cache["cat"] == "specialist" or section_id in cache["secs"]


@router.post("/events/{eid}/register")
async def register(eid: uuid.UUID, body: RegisterIn, cu: CurrentUser = Depends(require_permission("activities:register")),
                   db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    if e.status not in ("planned", "open"):
        raise Conflict("Registration is closed for this event")
    if e.registration_deadline and date.today() > e.registration_deadline:
        raise Conflict("The registration deadline has passed")
    item = None
    if body.sport_item_id:
        item = await db.get(EventSportItem, body.sport_item_id)
        if item is None or item.event_id != e.id:
            raise ValidationFailed("Unknown race/game category for this event")
    rows = (await db.execute(select(Enrollment, Student, Section).join(Student, Student.id == Enrollment.student_id)
                             .join(Section, Section.id == Enrollment.section_id)
                             .where(Enrollment.id.in_(body.enrollment_ids), Enrollment.status == "active"))).all()
    found = {en.id: (en, st, sec) for en, st, sec in rows}
    if len(found) != len(set(body.enrollment_ids)):
        raise ValidationFailed("Some students were not found or are not active")
    cache: dict = {}
    registered, skipped = [], []
    count = 0
    if item and item.max_participants:
        count = (await db.execute(select(func.count()).select_from(EventParticipant).where(
            EventParticipant.sport_item_id == item.id))).scalar_one()
    for eid_ in dict.fromkeys(body.enrollment_ids):
        en, st, sec = found[eid_]
        if not await _can_register(db, cu, e, sec.id, cache):
            raise Forbidden("You can only register students from classes you teach")
        if e.eligible_grade_ids and sec.grade_id not in e.eligible_grade_ids:
            raise ValidationFailed(f"{st.first_name} is not in an eligible grade")
        if item:
            if sec.grade_id != item.grade_id:
                raise ValidationFailed(f"{st.first_name} is not in the grade for this category")
            if item.gender_category != "mixed" and (st.gender or "")[:1].lower() != ("m" if item.gender_category == "boys" else "f"):
                raise ValidationFailed(f"{st.first_name} does not fit the {item.gender_category} category")
        exists = (await db.execute(select(EventParticipant.id).where(
            EventParticipant.event_id == e.id, EventParticipant.enrollment_id == eid_,
            EventParticipant.sport_item_id == (item.id if item else None)))).first()
        if exists:
            skipped.append(eid_)
            continue
        if item and item.max_participants and count >= item.max_participants:
            raise Conflict("This category is full")
        db.add(EventParticipant(event_id=e.id, sport_item_id=item.id if item else None, enrollment_id=eid_,
                                team_name=body.team_name, parental_consent=body.parental_consent))
        count += 1
        registered.append(eid_)
    await db.flush()
    return {"registered": len(registered), "already_registered": len(skipped)}


async def _participant_rows(db: AsyncSession, e: ActivityEvent):
    return (await db.execute(
        select(EventParticipant, Student, Enrollment, Section, EventSportItem, Sport.name)
        .join(Enrollment, Enrollment.id == EventParticipant.enrollment_id)
        .join(Student, Student.id == Enrollment.student_id).join(Section, Section.id == Enrollment.section_id)
        .outerjoin(EventSportItem, EventSportItem.id == EventParticipant.sport_item_id)
        .outerjoin(Sport, Sport.id == EventSportItem.sport_id)
        .where(EventParticipant.event_id == e.id).order_by(Student.first_name))).all()


def _p(p, st, en, sec, item, sport) -> dict:
    return {"id": p.id, "enrollment_id": en.id, "student_id": st.id, "name": f"{st.first_name} {st.last_name}",
            "section": sec.name, "grade_id": sec.grade_id, "sport_item_id": p.sport_item_id, "sport": sport,
            "gender_category": item.gender_category if item else None, "team_name": p.team_name,
            "result_position": p.result_position, "score": p.score, "parental_consent": p.parental_consent}


@router.get("/events/{eid}/participants")
async def participants(eid: uuid.UUID, cu: CurrentUser = Depends(require_permission("activities:read")),
                       db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    rows = await _participant_rows(db, e)
    if cu.is_parent:
        mine = set(await visible_student_ids(db, cu) or [])
        rows = [r for r in rows if r[1].id in mine]
    return {"items": [_p(*r[:2], r[2], r[3], r[4], r[5]) for r in rows]}


class ResultItem(BaseModel):
    participant_id: uuid.UUID
    result_position: int | None = Field(default=None, ge=1, le=500)
    score: float | None = None


class ResultsIn(BaseModel):
    items: list[ResultItem] = Field(min_length=1)


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


@router.put("/events/{eid}/results")
async def record_results(eid: uuid.UUID, body: ResultsIn, cu: CurrentUser = Depends(require_permission("activities:update")),
                         db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    if e.status not in ("ongoing", "completed"):
        raise Conflict("Results can be recorded once the event has started")
    ids = [i.participant_id for i in body.items]
    parts = {p.id: p for p in (await db.execute(select(EventParticipant).where(
        EventParticipant.id.in_(ids), EventParticipant.event_id == e.id))).scalars()}
    if len(parts) != len(set(ids)):
        raise ValidationFailed("Some participants are not part of this event")
    # two people may not share a position within one race/game category
    taken: dict[tuple, uuid.UUID] = {}
    for it in body.items:
        if it.result_position is None:
            continue
        key = (parts[it.participant_id].sport_item_id, it.result_position)
        if key in taken and taken[key] != it.participant_id:
            raise ValidationFailed(f"Position {it.result_position} is given to two participants in one category")
        taken[key] = it.participant_id
    year_id = e.academic_year_id
    made = 0
    for it in body.items:
        p = parts[it.participant_id]
        p.result_position, p.score = it.result_position, it.score
        if it.result_position and it.result_position <= 3:
            en = await db.get(Enrollment, p.enrollment_id)
            item = await db.get(EventSportItem, p.sport_item_id) if p.sport_item_id else None
            sport = await db.get(Sport, item.sport_id) if item else None
            title = f"{e.title}" + (f" - {sport.name}" if sport else "")
            pos = _ordinal(it.result_position)
            ach = (await db.execute(select(StudentAchievement).where(
                StudentAchievement.student_id == en.student_id, StudentAchievement.event_id == e.id,
                StudentAchievement.title == title))).scalar_one_or_none()
            if ach is None:
                db.add(StudentAchievement(student_id=en.student_id, academic_year_id=year_id, event_id=e.id,
                                          category_id=e.category_id, title=title, level="school", position=pos,
                                          achieved_on=(e.start_at.date() if e.start_at else date.today())))
                made += 1
            else:
                ach.position = pos
    await db.flush()
    await audit(db, cu.id, "results", "activity_event", str(e.id), None, {"count": len(body.items)})
    return {"updated": len(body.items), "achievements_created": made}


@router.get("/events/{eid}/leaderboard")
async def leaderboard(eid: uuid.UUID, cu: CurrentUser = Depends(require_permission("activities:read")),
                      db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    groups: dict = {}
    for p, st, en, sec, item, sport in await _participant_rows(db, e):
        if p.result_position is None:
            continue
        key = str(p.sport_item_id)
        g = groups.setdefault(key, {"sport_item_id": p.sport_item_id, "sport": sport,
                                    "gender_category": item.gender_category if item else None,
                                    "grade_id": item.grade_id if item else None, "winners": []})
        g["winners"].append({"position": p.result_position, "name": f"{st.first_name} {st.last_name}",
                             "section": sec.name, "score": p.score, "team_name": p.team_name})
    for g in groups.values():
        g["winners"].sort(key=lambda w: w["position"])
    return {"event_id": e.id, "title": e.title, "categories": list(groups.values())}


# ------------------------------------------------------------------ science projects


class ProjectIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    category: str = Field(default="working_model", pattern="^(working_model|still_model|experiment|chart|other)$")
    guide_teacher_id: uuid.UUID | None = None
    enrollment_ids: list[uuid.UUID] = Field(min_length=1, max_length=6)
    media_url: str | None = None


class ProjectPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    score: float | None = Field(default=None, ge=0, le=1000)
    award: str | None = Field(default=None, max_length=100)
    media_url: str | None = None


async def _project_out(db: AsyncSession, p: ScienceProject) -> dict:
    members = (await db.execute(select(Student.first_name, Student.last_name, Enrollment.id)
                                .join(Enrollment, Enrollment.student_id == Student.id)
                                .join(ScienceProjectMember, ScienceProjectMember.enrollment_id == Enrollment.id)
                                .where(ScienceProjectMember.project_id == p.id))).all()
    return {"id": p.id, "event_id": p.event_id, "title": p.title, "description": p.description,
            "category": p.category, "guide_teacher_id": p.guide_teacher_id, "score": p.score, "award": p.award,
            "media_url": p.media_url,
            "members": [{"enrollment_id": i, "name": f"{f} {l}"} for f, l, i in members]}


@router.get("/events/{eid}/science-projects")
async def list_projects(eid: uuid.UUID, cu: CurrentUser = Depends(require_permission("activities:read")),
                        db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    rows = (await db.execute(select(ScienceProject).where(ScienceProject.event_id == e.id)
                             .order_by(ScienceProject.score.desc().nullslast(), ScienceProject.title))).scalars().all()
    return {"items": [await _project_out(db, p) for p in rows]}


@router.post("/events/{eid}/science-projects", status_code=201)
async def create_project(eid: uuid.UUID, body: ProjectIn, cu: CurrentUser = Depends(require_permission("activities:register")),
                         db: AsyncSession = Depends(get_db)):
    e = await _event(db, eid)
    if e.status not in ("planned", "open"):
        raise Conflict("Registration is closed for this event")
    rows = (await db.execute(select(Enrollment, Section).join(Section, Section.id == Enrollment.section_id)
                             .where(Enrollment.id.in_(body.enrollment_ids), Enrollment.status == "active"))).all()
    if len(rows) != len(set(body.enrollment_ids)):
        raise ValidationFailed("Some students were not found or are not active")
    cache: dict = {}
    for en, sec in rows:
        if not await _can_register(db, cu, e, sec.id, cache):
            raise Forbidden("You can only register students from classes you teach")
        if e.eligible_grade_ids and sec.grade_id not in e.eligible_grade_ids:
            raise ValidationFailed("A student is not in an eligible grade")
    guide = body.guide_teacher_id or cu.teacher_id
    p = ScienceProject(event_id=e.id, title=body.title, description=body.description, category=body.category,
                       guide_teacher_id=guide, media_url=body.media_url)
    db.add(p)
    await db.flush()
    for en_id in set(body.enrollment_ids):
        db.add(ScienceProjectMember(project_id=p.id, enrollment_id=en_id))
    await db.flush()
    return await _project_out(db, p)


@router.patch("/science-projects/{pid}")
async def update_project(pid: uuid.UUID, body: ProjectPatch, cu: CurrentUser = Depends(require_permission("activities:update")),
                         db: AsyncSession = Depends(get_db)):
    p = await db.get(ScienceProject, pid)
    if p is None:
        raise NotFound("Project not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    await db.flush()
    return await _project_out(db, p)
