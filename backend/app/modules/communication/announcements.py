"""Announcements: audience targeting, publish/schedule, read tracking."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.permissions import CurrentUser, get_current_user, require_permission, teacher_section_ids, visible_student_ids
from app.modules.administration.models import Section, Staff, User
from app.modules.communication.models import Announcement, AnnouncementRead, AnnouncementTarget
from app.modules.communication.notifications import notify
from app.modules.students.models import Enrollment, Guardian, StudentGuardian
from app.modules.teachers.models import Teacher, TeachingAssignment

router = APIRouter(tags=["announcements"])

AUDIENCES = "^(all|staff|parents|grade|section)$"
CATEGORIES = "^(general|academic|event|holiday|fee|emergency|sports|exam)$"


class AnnouncementIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=1)
    category: str = Field(default="general", pattern=CATEGORIES)
    priority: str = Field(default="normal", pattern="^(low|normal|high|urgent)$")
    audience_type: str = Field(default="all", pattern=AUDIENCES)
    grade_ids: list[int] = []
    section_ids: list[uuid.UUID] = []
    attachment_url: str | None = None
    publish_at: datetime | None = None
    expires_at: datetime | None = None


class AnnouncementPatch(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    body: str | None = Field(default=None, min_length=1)
    category: str | None = Field(default=None, pattern=CATEGORIES)
    priority: str | None = Field(default=None, pattern="^(low|normal|high|urgent)$")
    attachment_url: str | None = None
    publish_at: datetime | None = None
    expires_at: datetime | None = None


class PublishIn(BaseModel):
    publish_at: datetime | None = None


async def _targets(db: AsyncSession, a: Announcement) -> dict:
    rows = (await db.execute(select(AnnouncementTarget).where(AnnouncementTarget.announcement_id == a.id))).scalars().all()
    return {"grade_ids": [r.grade_id for r in rows if r.grade_id], "section_ids": [r.section_id for r in rows if r.section_id]}


async def _out(db: AsyncSession, a: Announcement, read: bool | None = None) -> dict:
    d = {
        "id": a.id, "title": a.title, "body": a.body, "category": a.category, "priority": a.priority,
        "audience_type": a.audience_type, "attachment_url": a.attachment_url, "publish_at": a.publish_at,
        "expires_at": a.expires_at, "status": a.status, "published_at": a.published_at,
        "created_by": a.created_by, **await _targets(db, a),
    }
    if read is not None:
        d["is_read"] = read
    return d


async def _get(db: AsyncSession, aid: uuid.UUID) -> Announcement:
    a = await db.get(Announcement, aid)
    if a is None:
        raise NotFound("Announcement not found")
    return a


# ------------------------------------------------------------------ audience


async def _section_ids_for(db: AsyncSession, a: Announcement) -> set[uuid.UUID]:
    t = await _targets(db, a)
    secs = set(t["section_ids"])
    if t["grade_ids"]:
        secs.update(
            (await db.execute(select(Section.id).where(Section.grade_id.in_(t["grade_ids"]),
                                                        Section.academic_year_id.in_(_current_year_ids())))).scalars()
        )
    return secs


def _current_year_ids():
    from app.modules.administration.models import AcademicYear

    return select(AcademicYear.id).where(AcademicYear.is_current.is_(True))


async def resolve_audience(db: AsyncSession, a: Announcement) -> tuple[list[uuid.UUID], list[str]]:
    """(user ids with a login, emails of guardians without a login)."""
    users: set[uuid.UUID] = set()
    emails: set[str] = set()

    async def guardians(section_ids: set[uuid.UUID] | None) -> None:
        q = (
            select(Guardian.user_id, Guardian.email)
            .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
            .join(Enrollment, Enrollment.student_id == StudentGuardian.student_id)
            .where(Enrollment.status == "active", Guardian.deleted_at.is_(None))
        )
        if section_ids is not None:
            q = q.where(Enrollment.section_id.in_(section_ids))
        for uid, em in (await db.execute(q)).all():
            if uid:
                users.add(uid)
            elif em:
                emails.add(em)

    async def staff(teacher_sections: set[uuid.UUID] | None) -> None:
        q = select(User.id).where(User.user_type == "staff", User.is_active.is_(True), User.deleted_at.is_(None))
        if teacher_sections is not None:
            q = (
                select(Staff.user_id).join(Teacher, Teacher.staff_id == Staff.id)
                .join(TeachingAssignment, TeachingAssignment.teacher_id == Teacher.id)
                .where(TeachingAssignment.section_id.in_(teacher_sections))
            )
            users.update(u for u in (await db.execute(q)).scalars() if u)
            coord = select(Staff.user_id).join(Teacher, Teacher.staff_id == Staff.id).join(
                Section, Section.coordinator_teacher_id == Teacher.id).where(Section.id.in_(teacher_sections))
            users.update(u for u in (await db.execute(coord)).scalars() if u)
        else:
            users.update((await db.execute(q)).scalars())

    t = a.audience_type
    secs = await _section_ids_for(db, a) if t in ("grade", "section") else None
    if t in ("all", "staff"):
        await staff(None)
    if t in ("all", "parents"):
        await guardians(None)
    if t in ("grade", "section"):
        await guardians(secs)
        await staff(secs)
    return list(users), sorted(emails)


async def _visible_to(db: AsyncSession, cu: CurrentUser, a: Announcement, cache: dict) -> bool:
    t = a.audience_type
    if t == "all":
        return True
    is_staff = cu.user.user_type == "staff"
    if t == "staff":
        return is_staff
    if t == "parents":
        return cu.guardian_id is not None
    if "mine" not in cache:
        mine: set[uuid.UUID] = set()
        if cu.guardian_id is not None:
            kids = await visible_student_ids(db, cu) or []
            mine.update((await db.execute(select(Enrollment.section_id).where(
                Enrollment.student_id.in_(kids), Enrollment.status == "active"))).scalars())
        if cu.teacher_id is not None:
            mine.update(await teacher_section_ids(db, cu))
        cache["mine"] = mine
    return bool(cache["mine"] & await _section_ids_for(db, a))


# ------------------------------------------------------------------ endpoints


@router.get("/announcements")
async def list_announcements(
    category: str | None = None, status: str | None = None, page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100), cu: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admin = cu.can("announcements:create") or cu.has_admin_scope
    q = select(Announcement).order_by(func.coalesce(Announcement.published_at, Announcement.created_at).desc())
    if category:
        q = q.where(Announcement.category == category)
    if admin:
        if status:
            q = q.where(Announcement.status == status)
    else:
        now = datetime.now(timezone.utc)
        q = q.where(Announcement.status == "published", (Announcement.expires_at.is_(None)) | (Announcement.expires_at > now))
    rows = (await db.execute(q)).scalars().all()
    cache: dict = {}
    if not admin:
        rows = [a for a in rows if await _visible_to(db, cu, a, cache)]
    total = len(rows)
    rows = rows[(page - 1) * page_size: page * page_size]
    reads = set(
        (await db.execute(select(AnnouncementRead.announcement_id).where(
            AnnouncementRead.user_id == cu.id, AnnouncementRead.announcement_id.in_([a.id for a in rows])))).scalars()
    ) if rows else set()
    return {"items": [await _out(db, a, a.id in reads) for a in rows], "total": total, "page": page, "page_size": page_size}


async def _save_targets(db: AsyncSession, a: Announcement, grade_ids: list[int], section_ids: list[uuid.UUID]) -> None:
    await db.execute(delete(AnnouncementTarget).where(AnnouncementTarget.announcement_id == a.id))
    if a.audience_type == "grade":
        for g in set(grade_ids):
            db.add(AnnouncementTarget(announcement_id=a.id, grade_id=g))
    if a.audience_type == "section":
        for s in set(section_ids):
            db.add(AnnouncementTarget(announcement_id=a.id, section_id=s))
    await db.flush()


@router.post("/announcements", status_code=201)
async def create_announcement(
    body: AnnouncementIn, cu: CurrentUser = Depends(require_permission("announcements:create")),
    db: AsyncSession = Depends(get_db),
):
    if body.audience_type == "grade" and not body.grade_ids:
        raise ValidationFailed("Choose at least one grade")
    if body.audience_type == "section" and not body.section_ids:
        raise ValidationFailed("Choose at least one section")
    if body.expires_at and body.publish_at and body.expires_at <= body.publish_at:
        raise ValidationFailed("Expiry must be after the publish time")
    a = Announcement(created_by=cu.id, **body.model_dump(exclude={"grade_ids", "section_ids"}))
    db.add(a)
    await db.flush()
    await _save_targets(db, a, body.grade_ids, body.section_ids)
    await audit(db, cu.id, "create", "announcement", str(a.id), None, {"title": a.title})
    return await _out(db, a)


@router.patch("/announcements/{aid}")
async def update_announcement(
    aid: uuid.UUID, body: AnnouncementPatch, cu: CurrentUser = Depends(require_permission("announcements:update")),
    db: AsyncSession = Depends(get_db),
):
    a = await _get(db, aid)
    if a.status in ("published", "archived"):
        raise Conflict("Published announcements cannot be edited; archive and create a new one")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(a, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "announcement", str(a.id), None, body.model_dump(exclude_unset=True, mode="json"))
    return await _out(db, a)


@router.delete("/announcements/{aid}", status_code=204)
async def archive_announcement(
    aid: uuid.UUID, cu: CurrentUser = Depends(require_permission("announcements:update")),
    db: AsyncSession = Depends(get_db),
):
    a = await _get(db, aid)
    a.status = "archived"
    await db.flush()
    await audit(db, cu.id, "archive", "announcement", str(a.id), None, None)


async def deliver(db: AsyncSession, a: Announcement) -> int:
    users, emails = await resolve_audience(db, a)
    a.status, a.published_at = "published", datetime.now(timezone.utc)
    await db.flush()
    return await notify(
        db, users, type="announcement", title=a.title, body=a.body, extra_email_to=emails,
        payload={"announcement_id": str(a.id), "category": a.category, "priority": a.priority},
    )


@router.post("/announcements/{aid}/publish")
async def publish_announcement(
    aid: uuid.UUID, body: PublishIn | None = None,
    cu: CurrentUser = Depends(require_permission("announcements:publish")), db: AsyncSession = Depends(get_db),
):
    a = await _get(db, aid)
    if a.status not in ("draft", "scheduled"):
        raise Conflict(f"Cannot publish an announcement that is {a.status}")
    when = (body.publish_at if body else None) or a.publish_at
    if when and when > datetime.now(timezone.utc):
        a.publish_at, a.status = when, "scheduled"
        await db.flush()
        await audit(db, cu.id, "schedule", "announcement", str(a.id), None, {"publish_at": when.isoformat()})
        return {**await _out(db, a), "notifications_created": 0}
    n = await deliver(db, a)
    await audit(db, cu.id, "publish", "announcement", str(a.id), None, {"notifications": n})
    return {**await _out(db, a), "notifications_created": n}


async def publish_due(db: AsyncSession) -> int:
    """Publish scheduled announcements whose time has come (called by the background worker)."""
    due = (
        await db.execute(select(Announcement).where(Announcement.status == "scheduled",
                                                    Announcement.publish_at <= datetime.now(timezone.utc))
                         .with_for_update(skip_locked=True))
    ).scalars().all()
    for a in due:
        await deliver(db, a)
    return len(due)


@router.post("/announcements/{aid}/read", status_code=204)
async def mark_read(aid: uuid.UUID, cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    a = await _get(db, aid)
    if a.status != "published" or not (cu.can("announcements:create") or await _visible_to(db, cu, a, {})):
        raise NotFound("Announcement not found")
    if await db.get(AnnouncementRead, (aid, cu.id)) is None:
        db.add(AnnouncementRead(announcement_id=aid, user_id=cu.id))


@router.get("/announcements/{aid}/stats")
async def stats(
    aid: uuid.UUID, cu: CurrentUser = Depends(require_permission("announcements:read")),
    db: AsyncSession = Depends(get_db),
):
    if not (cu.has_admin_scope or cu.can("announcements:create")):
        raise NotFound("Announcement not found")
    a = await _get(db, aid)
    users, emails = await resolve_audience(db, a)
    read = (await db.execute(select(func.count()).select_from(AnnouncementRead).where(
        AnnouncementRead.announcement_id == aid))).scalar_one()
    return {"audience_users": len(users), "email_only_recipients": len(emails), "read": read,
            "unread": max(len(users) - read, 0)}
