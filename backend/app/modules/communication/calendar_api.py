"""Holidays, school calendar events and the merged calendar."""
import uuid
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import NotFound, ValidationFailed
from app.core.permissions import CurrentUser, get_current_user, require_permission, teacher_section_ids, visible_student_ids
from app.core.year import current_year_id
from app.modules.academics.models import Exam
from app.modules.administration.models import AcademicYear, Section
from app.modules.communication.announcements import deliver
from app.modules.communication.models import Announcement, CalendarEvent, Holiday, MeetingRequest
from app.modules.students.models import Enrollment

router = APIRouter(tags=["calendar"])


# ------------------------------------------------------------------ holidays


class HolidayIn(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    start_date: date
    end_date: date
    holiday_type: str = Field(default="school", pattern="^(school|public|weather|other)$")
    description: str | None = None
    announce: bool = True


class HolidayPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    start_date: date | None = None
    end_date: date | None = None
    holiday_type: str | None = Field(default=None, pattern="^(school|public|weather|other)$")
    description: str | None = None


def _h(h: Holiday) -> dict:
    return {"id": h.id, "academic_year_id": h.academic_year_id, "name": h.name, "start_date": h.start_date,
            "end_date": h.end_date, "holiday_type": h.holiday_type, "description": h.description,
            "announcement_id": h.announcement_id}


async def _year_for(db: AsyncSession, day: date) -> uuid.UUID:
    y = (await db.execute(select(AcademicYear.id).where(AcademicYear.start_date <= day,
                                                         AcademicYear.end_date >= day))).scalars().first()
    return y or await current_year_id(db)


@router.get("/holidays")
async def list_holidays(academic_year_id: uuid.UUID | None = None, cu: CurrentUser = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    q = select(Holiday).order_by(Holiday.start_date)
    q = q.where(Holiday.academic_year_id == (academic_year_id or await current_year_id(db)))
    return {"items": [_h(h) for h in (await db.execute(q)).scalars()]}


@router.post("/holidays", status_code=201)
async def create_holiday(body: HolidayIn, cu: CurrentUser = Depends(require_permission("holidays:create")),
                         db: AsyncSession = Depends(get_db)):
    if body.end_date < body.start_date:
        raise ValidationFailed("End date is before start date")
    h = Holiday(academic_year_id=await _year_for(db, body.start_date),
                **body.model_dump(exclude={"announce"}))
    db.add(h)
    await db.flush()
    if body.announce:
        span = f"{body.start_date:%d %b %Y}" + (f" to {body.end_date:%d %b %Y}" if body.end_date != body.start_date else "")
        a = Announcement(title=f"Holiday: {body.name}", body=f"The school will be closed on {span}. {body.description or ''}".strip(),
                         category="holiday", audience_type="all", created_by=cu.id)
        db.add(a)
        await db.flush()
        await deliver(db, a)
        h.announcement_id = a.id
    await audit(db, cu.id, "create", "holiday", str(h.id), None, {"name": h.name})
    return _h(h)


@router.patch("/holidays/{hid}")
async def update_holiday(hid: uuid.UUID, body: HolidayPatch, cu: CurrentUser = Depends(require_permission("holidays:update")),
                         db: AsyncSession = Depends(get_db)):
    h = await db.get(Holiday, hid)
    if h is None:
        raise NotFound("Holiday not found")
    data = body.model_dump(exclude_unset=True)
    if data.get("end_date", h.end_date) < data.get("start_date", h.start_date):
        raise ValidationFailed("End date is before start date")
    for k, v in data.items():
        setattr(h, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "holiday", str(h.id), None, body.model_dump(exclude_unset=True, mode="json"))
    return _h(h)


@router.delete("/holidays/{hid}", status_code=204)
async def delete_holiday(hid: uuid.UUID, cu: CurrentUser = Depends(require_permission("holidays:update")),
                         db: AsyncSession = Depends(get_db)):
    h = await db.get(Holiday, hid)
    if h is None:
        raise NotFound("Holiday not found")
    await audit(db, cu.id, "delete", "holiday", str(h.id), _h(h), None)
    await db.delete(h)


# ------------------------------------------------------------------ calendar events


class EventIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str | None = None
    event_type: str = Field(default="general", max_length=30)
    start_at: datetime
    end_at: datetime | None = None
    location: str | None = Field(default=None, max_length=150)
    audience_type: str = Field(default="all", pattern="^(all|staff|parents|grade|section)$")
    grade_id: int | None = None
    section_id: uuid.UUID | None = None


class EventPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    event_type: str | None = Field(default=None, max_length=30)
    start_at: datetime | None = None
    end_at: datetime | None = None
    location: str | None = Field(default=None, max_length=150)


def _e(e: CalendarEvent) -> dict:
    return {"id": e.id, "title": e.title, "description": e.description, "event_type": e.event_type,
            "start_at": e.start_at, "end_at": e.end_at, "location": e.location, "audience_type": e.audience_type,
            "grade_id": e.grade_id, "section_id": e.section_id}


@router.post("/calendar/events", status_code=201)
async def create_event(body: EventIn, cu: CurrentUser = Depends(require_permission("calendar:manage")),
                       db: AsyncSession = Depends(get_db)):
    if body.end_at and body.end_at < body.start_at:
        raise ValidationFailed("End is before start")
    if body.audience_type == "grade" and not body.grade_id:
        raise ValidationFailed("grade_id is required for a grade audience")
    if body.audience_type == "section" and not body.section_id:
        raise ValidationFailed("section_id is required for a section audience")
    e = CalendarEvent(academic_year_id=await _year_for(db, body.start_at.date()), created_by=cu.id, **body.model_dump())
    db.add(e)
    await db.flush()
    await audit(db, cu.id, "create", "calendar_event", str(e.id), None, {"title": e.title})
    return _e(e)


@router.patch("/calendar/events/{eid}")
async def update_event(eid: uuid.UUID, body: EventPatch, cu: CurrentUser = Depends(require_permission("calendar:manage")),
                       db: AsyncSession = Depends(get_db)):
    e = await db.get(CalendarEvent, eid)
    if e is None:
        raise NotFound("Event not found")
    data = body.model_dump(exclude_unset=True)
    if (data.get("end_at") or e.end_at) and (data.get("end_at") or e.end_at) < (data.get("start_at") or e.start_at):
        raise ValidationFailed("End is before start")
    for k, v in data.items():
        setattr(e, k, v)
    await db.flush()
    return _e(e)


@router.delete("/calendar/events/{eid}", status_code=204)
async def delete_event(eid: uuid.UUID, cu: CurrentUser = Depends(require_permission("calendar:manage")),
                       db: AsyncSession = Depends(get_db)):
    e = await db.get(CalendarEvent, eid)
    if e is None:
        raise NotFound("Event not found")
    await db.delete(e)


# ------------------------------------------------------------------ merged calendar


@router.get("/calendar")
async def calendar(from_: date = Query(alias="from"), to: date = Query(), cu: CurrentUser = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db)):
    if to < from_:
        raise ValidationFailed("'to' is before 'from'")
    if (to - from_).days > 366:
        raise ValidationFailed("Range is too long (max one year)")
    start = datetime.combine(from_, time.min, tzinfo=timezone.utc)
    end = datetime.combine(to, time.max, tzinfo=timezone.utc)
    admin = cu.has_admin_scope
    my_sections: set[uuid.UUID] = set()
    my_grades: set[int] = set()
    if not admin:
        if cu.guardian_id is not None:
            kids = await visible_student_ids(db, cu) or []
            my_sections.update((await db.execute(select(Enrollment.section_id).where(
                Enrollment.student_id.in_(kids), Enrollment.status == "active"))).scalars())
        if cu.teacher_id is not None:
            my_sections.update(await teacher_section_ids(db, cu))
        if my_sections:
            my_grades = set((await db.execute(select(Section.grade_id).where(Section.id.in_(my_sections)))).scalars())
    items: list[dict] = []

    for h in (await db.execute(select(Holiday).where(Holiday.start_date <= to, Holiday.end_date >= from_))).scalars():
        items.append({"type": "holiday", "id": h.id, "title": h.name, "start": h.start_date, "end": h.end_date,
                      "all_day": True})

    for e in (await db.execute(select(CalendarEvent).where(CalendarEvent.start_at <= end,
                                                            or_(CalendarEvent.end_at >= start,
                                                                (CalendarEvent.end_at.is_(None)) & (CalendarEvent.start_at >= start))))).scalars():
        t = e.audience_type
        if not admin:
            if t == "staff" and cu.user.user_type != "staff":
                continue
            if t == "parents" and cu.guardian_id is None:
                continue
            if t == "grade" and e.grade_id not in my_grades:
                continue
            if t == "section" and e.section_id not in my_sections:
                continue
        items.append({"type": "event", "id": e.id, "title": e.title, "start": e.start_at, "end": e.end_at,
                      "event_type": e.event_type, "location": e.location, "all_day": False})

    q = select(Exam).where(Exam.status != "draft", Exam.start_date <= to, Exam.end_date >= from_)
    for x in (await db.execute(q)).scalars():
        if not admin and x.grade_id not in my_grades:
            continue
        items.append({"type": "exam", "id": x.id, "title": x.name, "start": x.start_date, "end": x.end_date, "all_day": True})

    try:
        from app.modules.activities.models import ActivityEvent

        for a in (await db.execute(select(ActivityEvent).where(ActivityEvent.start_at <= end, ActivityEvent.start_at >= start,
                                                                ActivityEvent.status != "cancelled"))).scalars():
            if not admin and a.eligible_grade_ids and not (set(a.eligible_grade_ids) & my_grades):
                continue
            items.append({"type": "activity", "id": a.id, "title": a.title, "start": a.start_at, "end": a.end_at,
                          "event_type": a.event_type, "location": a.venue, "all_day": False})
    except ImportError:  # pragma: no cover
        pass

    mq = select(MeetingRequest).where(MeetingRequest.status == "confirmed", MeetingRequest.confirmed_slot.between(start, end))
    if cu.teacher_id is not None:
        mq = mq.where(MeetingRequest.teacher_id == cu.teacher_id)
    elif cu.guardian_id is not None:
        mq = mq.where(MeetingRequest.guardian_id == cu.guardian_id)
    else:
        mq = mq.where(False)
    for m in (await db.execute(mq)).scalars():
        items.append({"type": "meeting", "id": m.id, "title": "Parent-teacher meeting", "start": m.confirmed_slot,
                      "end": None, "all_day": False})

    def key(i: dict):
        s = i["start"]
        return s if isinstance(s, datetime) else datetime.combine(s, time.min, tzinfo=timezone.utc)

    items.sort(key=key)
    return {"from": from_, "to": to, "items": items}
