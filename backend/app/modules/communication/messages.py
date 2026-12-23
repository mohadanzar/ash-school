"""Parent-teacher messaging and meeting requests."""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.permissions import CurrentUser, require_permission, teacher_section_ids, visible_student_ids
from app.modules.administration.models import Staff
from app.modules.communication.models import MeetingRequest, Message, MessageThread
from app.modules.communication.notifications import notify
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.teachers.models import Teacher

router = APIRouter(tags=["messages"])


async def _teacher_user(db: AsyncSession, teacher_id: uuid.UUID) -> uuid.UUID | None:
    return (await db.execute(select(Staff.user_id).join(Teacher, Teacher.staff_id == Staff.id)
                             .where(Teacher.id == teacher_id))).scalar_one_or_none()


async def _guardian_user(db: AsyncSession, guardian_id: uuid.UUID) -> uuid.UUID | None:
    return (await db.execute(select(Guardian.user_id).where(Guardian.id == guardian_id))).scalar_one_or_none()


async def _teacher_reaches_student(db: AsyncSession, teacher_id: uuid.UUID, student_id: uuid.UUID) -> bool:
    """Teacher teaches or coordinates the student's current section."""
    from app.core.permissions import CurrentUser as _CU  # noqa: F401

    sec = (await db.execute(select(Enrollment.section_id).where(Enrollment.student_id == student_id,
                                                                  Enrollment.status == "active"))).scalar_one_or_none()
    if sec is None:
        return False
    from app.modules.administration.models import Section
    from app.modules.teachers.models import TeachingAssignment

    coord = (await db.execute(select(Section.id).where(Section.id == sec, Section.coordinator_teacher_id == teacher_id))).first()
    teach = (await db.execute(select(TeachingAssignment.id).where(TeachingAssignment.section_id == sec,
                                                                   TeachingAssignment.teacher_id == teacher_id))).first()
    return bool(coord or teach)


def _require_party(cu: CurrentUser) -> None:
    if cu.guardian_id is None and cu.teacher_id is None:
        raise Forbidden("Messaging is for parents and teachers")


# ------------------------------------------------------------------ threads


class ThreadIn(BaseModel):
    student_id: uuid.UUID
    teacher_id: uuid.UUID | None = None
    guardian_id: uuid.UUID | None = None
    subject: str | None = Field(default=None, max_length=200)
    body: str = Field(min_length=1, max_length=4000)


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    attachment_url: str | None = None


async def _thread(db: AsyncSession, cu: CurrentUser, tid: uuid.UUID) -> MessageThread:
    t = await db.get(MessageThread, tid)
    if t is None:
        raise NotFound("Thread not found")
    if not ((cu.guardian_id and t.guardian_id == cu.guardian_id) or (cu.teacher_id and t.teacher_id == cu.teacher_id)):
        raise NotFound("Thread not found")
    return t


async def _send(db: AsyncSession, cu: CurrentUser, t: MessageThread, body: str, attach: str | None = None) -> Message:
    if t.status != "open":
        raise Conflict("This conversation is closed")
    m = Message(thread_id=t.id, sender_user_id=cu.id, body=body, attachment_url=attach)
    db.add(m)
    t.updated_at = datetime.now(timezone.utc)
    await db.flush()
    other = await (_guardian_user(db, t.guardian_id) if cu.teacher_id == t.teacher_id and cu.guardian_id != t.guardian_id
                   else _teacher_user(db, t.teacher_id))
    if other:
        await notify(db, [other], type="message", title=t.subject or "New message", body=body[:200],
                     email=False, payload={"thread_id": str(t.id)})
    return m


@router.post("/messages/threads", status_code=201)
async def start_thread(
    body: ThreadIn, cu: CurrentUser = Depends(require_permission("messages:use")), db: AsyncSession = Depends(get_db),
):
    _require_party(cu)
    if cu.guardian_id is not None and cu.teacher_id is None:
        if body.student_id not in (await visible_student_ids(db, cu) or []):
            raise Forbidden("You do not have access to this student")
        if body.teacher_id is None:
            raise ValidationFailed("teacher_id is required")
        teacher_id, guardian_id = body.teacher_id, cu.guardian_id
    else:
        teacher_id = cu.teacher_id
        guardian_id = body.guardian_id or (await db.execute(
            select(StudentGuardian.guardian_id).where(StudentGuardian.student_id == body.student_id)
            .order_by(StudentGuardian.is_primary.desc()).limit(1))).scalar_one_or_none()
        if guardian_id is None:
            raise ValidationFailed("This student has no guardian on record")
        link = (await db.execute(select(StudentGuardian.guardian_id).where(StudentGuardian.student_id == body.student_id,
                                                                    StudentGuardian.guardian_id == guardian_id))).first()
        if not link:
            raise ValidationFailed("That guardian is not linked to the student")
        if not await _guardian_user(db, guardian_id):
            raise ValidationFailed("This guardian has no login, so cannot receive messages")
    if not await _teacher_reaches_student(db, teacher_id, body.student_id):
        raise ValidationFailed("That teacher does not teach or coordinate this student's class")
    t = (await db.execute(select(MessageThread).where(
        MessageThread.student_id == body.student_id, MessageThread.guardian_id == guardian_id,
        MessageThread.teacher_id == teacher_id))).scalar_one_or_none()
    if t is None:
        t = MessageThread(student_id=body.student_id, guardian_id=guardian_id, teacher_id=teacher_id,
                          subject=body.subject)
        db.add(t)
        await db.flush()
    await _send(db, cu, t, body.body)
    return {"id": t.id, "student_id": t.student_id, "teacher_id": t.teacher_id, "guardian_id": t.guardian_id,
            "subject": t.subject}


@router.get("/messages/threads")
async def my_threads(cu: CurrentUser = Depends(require_permission("messages:use")), db: AsyncSession = Depends(get_db)):
    _require_party(cu)
    cond = MessageThread.guardian_id == cu.guardian_id if cu.guardian_id and not cu.teacher_id else MessageThread.teacher_id == cu.teacher_id
    threads = (await db.execute(select(MessageThread, Student.first_name, Student.last_name)
                                .join(Student, Student.id == MessageThread.student_id).where(cond)
                                .order_by(MessageThread.updated_at.desc()))).all()
    out = []
    for t, fn, ln in threads:
        last = (await db.execute(select(Message).where(Message.thread_id == t.id).order_by(Message.sent_at.desc()).limit(1))).scalar_one_or_none()
        unread = (await db.execute(select(func.count()).select_from(Message).where(
            Message.thread_id == t.id, Message.sender_user_id != cu.id, Message.read_at.is_(None)))).scalar_one()
        out.append({"id": t.id, "student_id": t.student_id, "student": f"{fn} {ln}", "subject": t.subject,
                    "status": t.status, "last_message": last.body[:120] if last else None,
                    "last_at": last.sent_at if last else None, "unread": unread})
    return {"items": out}


@router.get("/messages/threads/{tid}")
async def get_thread(tid: uuid.UUID, cu: CurrentUser = Depends(require_permission("messages:use")),
                     db: AsyncSession = Depends(get_db)):
    t = await _thread(db, cu, tid)
    msgs = (await db.execute(select(Message).where(Message.thread_id == t.id).order_by(Message.sent_at))).scalars().all()
    return {"id": t.id, "subject": t.subject, "status": t.status, "student_id": t.student_id,
            "messages": [{"id": m.id, "sender_user_id": m.sender_user_id, "mine": m.sender_user_id == cu.id,
                          "body": m.body, "attachment_url": m.attachment_url, "sent_at": m.sent_at,
                          "read_at": m.read_at} for m in msgs]}


@router.post("/messages/threads/{tid}/messages", status_code=201)
async def send_message(tid: uuid.UUID, body: MessageIn, cu: CurrentUser = Depends(require_permission("messages:use")),
                       db: AsyncSession = Depends(get_db)):
    t = await _thread(db, cu, tid)
    m = await _send(db, cu, t, body.body, body.attachment_url)
    return {"id": m.id, "sent_at": m.sent_at}


@router.post("/messages/threads/{tid}/read", status_code=204)
async def read_thread(tid: uuid.UUID, cu: CurrentUser = Depends(require_permission("messages:use")),
                      db: AsyncSession = Depends(get_db)):
    t = await _thread(db, cu, tid)
    for m in (await db.execute(select(Message).where(Message.thread_id == t.id, Message.sender_user_id != cu.id,
                                                      Message.read_at.is_(None)))).scalars():
        m.read_at = datetime.now(timezone.utc)


# ------------------------------------------------------------------ meetings


class MeetingIn(BaseModel):
    student_id: uuid.UUID
    teacher_id: uuid.UUID
    requested_slot: datetime
    mode: str = Field(default="in_person", pattern="^(in_person|phone|video)$")
    purpose: str | None = Field(default=None, max_length=1000)


class MeetingPatch(BaseModel):
    status: str = Field(pattern="^(confirmed|declined|completed|cancelled)$")
    confirmed_slot: datetime | None = None
    notes: str | None = Field(default=None, max_length=1000)


def _m_out(m: MeetingRequest) -> dict:
    return {"id": m.id, "student_id": m.student_id, "teacher_id": m.teacher_id, "guardian_id": m.guardian_id,
            "requested_slot": m.requested_slot, "confirmed_slot": m.confirmed_slot, "mode": m.mode,
            "purpose": m.purpose, "status": m.status, "notes": m.notes}


@router.post("/meetings", status_code=201)
async def request_meeting(body: MeetingIn, cu: CurrentUser = Depends(require_permission("messages:use")),
                          db: AsyncSession = Depends(get_db)):
    if cu.guardian_id is None or cu.teacher_id is not None:
        raise Forbidden("Only parents can request a meeting")
    if body.student_id not in (await visible_student_ids(db, cu) or []):
        raise Forbidden("You do not have access to this student")
    if body.requested_slot <= datetime.now(timezone.utc):
        raise ValidationFailed("Choose a future time")
    if not await _teacher_reaches_student(db, body.teacher_id, body.student_id):
        raise ValidationFailed("That teacher does not teach or coordinate this student's class")
    m = MeetingRequest(guardian_id=cu.guardian_id, **body.model_dump())
    db.add(m)
    await db.flush()
    tu = await _teacher_user(db, body.teacher_id)
    if tu:
        await notify(db, [tu], type="meeting", title="Meeting requested", email=False,
                     body=f"A parent asked to meet on {body.requested_slot:%d %b %Y %H:%M}.",
                     payload={"meeting_id": str(m.id)})
    return _m_out(m)


@router.get("/meetings")
async def list_meetings(status: str | None = None, cu: CurrentUser = Depends(require_permission("messages:use")),
                        db: AsyncSession = Depends(get_db)):
    _require_party(cu)
    q = select(MeetingRequest).order_by(MeetingRequest.requested_slot.desc())
    q = q.where(MeetingRequest.teacher_id == cu.teacher_id) if cu.teacher_id else q.where(MeetingRequest.guardian_id == cu.guardian_id)
    if status:
        q = q.where(MeetingRequest.status == status)
    return {"items": [_m_out(m) for m in (await db.execute(q)).scalars()]}


@router.patch("/meetings/{mid}")
async def update_meeting(mid: uuid.UUID, body: MeetingPatch, cu: CurrentUser = Depends(require_permission("messages:use")),
                         db: AsyncSession = Depends(get_db)):
    _require_party(cu)
    m = await db.get(MeetingRequest, mid)
    if m is None or not ((cu.teacher_id and m.teacher_id == cu.teacher_id) or (cu.guardian_id and m.guardian_id == cu.guardian_id)):
        raise NotFound("Meeting not found")
    is_teacher = cu.teacher_id == m.teacher_id
    if not is_teacher and body.status != "cancelled":
        raise Forbidden("Parents can only cancel a request")
    if m.status in ("declined", "completed", "cancelled"):
        raise Conflict(f"This meeting is already {m.status}")
    if body.status == "confirmed":
        m.confirmed_slot = body.confirmed_slot or m.requested_slot
        if m.confirmed_slot <= datetime.now(timezone.utc):
            raise ValidationFailed("Choose a future time")
    if body.status == "completed" and m.status != "confirmed":
        raise Conflict("Only confirmed meetings can be completed")
    m.status = body.status
    if body.notes is not None:
        m.notes = body.notes
    await db.flush()
    target = await (_guardian_user(db, m.guardian_id) if is_teacher else _teacher_user(db, m.teacher_id))
    if target and body.status != "completed":
        await notify(db, [target], type="meeting", title=f"Meeting {body.status}", email=False,
                     body=f"Meeting on {(m.confirmed_slot or m.requested_slot):%d %b %Y %H:%M} is {body.status}.",
                     payload={"meeting_id": str(m.id)})
    return _m_out(m)
