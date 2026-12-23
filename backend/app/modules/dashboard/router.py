"""Dashboards (admin, teacher, parent), general reports and file upload."""
import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import Forbidden, NotFound
from app.core.permissions import (
    CurrentUser,
    get_current_user,
    require_permission,
    teacher_section_ids,
    visible_student_ids,
)
from app.core.storage import save_upload
from app.core.year import current_year_id, optional_year_id
from app.modules.academics.models import (
    AttendanceRecord,
    AttendanceSubmission,
    Exam,
    ExamMark,
    ExamSubject,
    Period,
    ReportCard,
    TimetableEntry,
    TimetableSubstitution,
)
from app.modules.ai import analytics as an
from app.modules.ai.models import AiInsight
from app.modules.administration.models import Grade, Section, Subject
from app.modules.communication.models import CalendarEvent, Holiday, MeetingRequest, Message, MessageThread, Notification
from app.modules.finance.common import balance, d
from app.modules.finance.models import Expense, FeeInvoice, FeePayment
from app.modules.students.models import Enrollment, Student
from app.modules.teachers.models import TeachingAssignment

router = APIRouter(tags=["dashboard"])


async def _upcoming(db: AsyncSession, days: int = 14) -> list[dict]:
    today, end = date.today(), date.today() + timedelta(days=days)
    items = [{"type": "holiday", "title": h.name, "date": h.start_date}
             for h in (await db.execute(select(Holiday).where(Holiday.end_date >= today, Holiday.start_date <= end).order_by(Holiday.start_date))).scalars()]
    now = datetime.now(timezone.utc)
    items += [{"type": "event", "title": e.title, "date": e.start_at.date()}
              for e in (await db.execute(select(CalendarEvent).where(CalendarEvent.start_at >= now, CalendarEvent.start_at <= now + timedelta(days=days))
                                         .order_by(CalendarEvent.start_at))).scalars()]
    items.sort(key=lambda i: i["date"])
    return items[:10]


# ------------------------------------------------------------------ admin


@router.get("/dashboard/admin")
async def admin_dashboard(cu: CurrentUser = Depends(require_permission("dashboard:admin")), db: AsyncSession = Depends(get_db)):
    today = date.today()
    year = await optional_year_id(db)
    strength = []
    if year:
        strength = [{"grade": g, "students": n} for g, n in (await db.execute(
            select(Grade.name, func.count(Enrollment.id)).join(Section, Section.grade_id == Grade.id)
            .outerjoin(Enrollment, (Enrollment.section_id == Section.id) & (Enrollment.status == "active"))
            .where(Section.academic_year_id == year).group_by(Grade.name, Grade.id).order_by(Grade.id))).all()]
    sections_total = (await db.execute(select(func.count()).select_from(Section).where(Section.academic_year_id == year))).scalar_one() if year else 0
    submitted = (await db.execute(select(func.count()).select_from(AttendanceSubmission).where(AttendanceSubmission.attendance_date == today))).scalar_one()
    att = dict((await db.execute(select(AttendanceRecord.status, func.count()).where(AttendanceRecord.attendance_date == today).group_by(AttendanceRecord.status))).all())
    marked = sum(att.values())
    month_start = today.replace(day=1)
    collected_today = (await db.execute(select(func.coalesce(func.sum(FeePayment.amount), 0)).where(
        FeePayment.payment_date == today, FeePayment.status.in_(["received", "cleared"])))).scalar_one()
    collected_month = (await db.execute(select(func.coalesce(func.sum(FeePayment.amount), 0)).where(
        FeePayment.payment_date >= month_start, FeePayment.status.in_(["received", "cleared"])))).scalar_one()
    overdue = [i for i in (await db.execute(select(FeeInvoice).where(FeeInvoice.status.in_(["pending", "partial", "overdue"]), FeeInvoice.due_date < today))).scalars() if balance(i) > 0]
    pending_exp = (await db.execute(select(func.count()).select_from(Expense).where(Expense.status == "pending_approval"))).scalar_one()
    to_approve = (await db.execute(select(func.count()).select_from(ReportCard).where(ReportCard.status == "draft", ReportCard.coordinator_remarks.is_not(None)))).scalar_one()
    insights = (await db.execute(select(func.count()).select_from(AiInsight).where(AiInsight.status == "new", AiInsight.severity == "alert"))).scalar_one()
    return {
        "date": today, "strength": {"total": sum(s["students"] for s in strength), "by_grade": strength},
        "attendance_today": {"sections_total": sections_total, "sections_submitted": submitted, "marked": marked,
                             "present": att.get("present", 0) + att.get("late", 0), "absent": att.get("absent", 0),
                             "percentage": an.pct(sum(an.ATTENDED.get(s, 0) * n for s, n in att.items()), marked)},
        "fees": {"collected_today": d(collected_today), "collected_this_month": d(collected_month),
                 "overdue_total": round(sum(balance(i) for i in overdue), 2), "overdue_invoices": len(overdue)},
        "pending_actions": {"expenses_to_approve": pending_exp, "report_cards_awaiting_approval": to_approve, "ai_alerts": insights},
        "upcoming": await _upcoming(db),
    }


# ------------------------------------------------------------------ teacher


@router.get("/dashboard/teacher")
async def teacher_dashboard(cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if cu.teacher_id is None:
        raise Forbidden("This dashboard is for teachers")
    today = date.today()
    dow = today.isoweekday()
    classes = []
    if dow <= 6:
        year = await current_year_id(db)
        rows = (await db.execute(select(TimetableEntry, Period, Subject.name, Section.name, Grade.name)
                                 .join(Period, Period.id == TimetableEntry.period_id).join(Subject, Subject.id == TimetableEntry.subject_id)
                                 .join(Section, Section.id == TimetableEntry.section_id).join(Grade, Grade.id == Section.grade_id)
                                 .where(TimetableEntry.academic_year_id == year, TimetableEntry.day_of_week == dow).order_by(Period.sort_order))).all()
        subs = {s.timetable_entry_id: s for s in (await db.execute(select(TimetableSubstitution).where(TimetableSubstitution.substitution_date == today))).scalars()}
        for e, p, sub, sec, gr in rows:
            s = subs.get(e.id)
            teacher = s.substitute_teacher_id if s else e.teacher_id
            if teacher != cu.teacher_id:
                continue
            classes.append({"period": p.name, "start_time": p.start_time, "end_time": p.end_time, "subject": sub, "class": f"{gr} {sec}",
                            "section_id": e.section_id, "is_substitution": s is not None})
    unmarked = []
    for sid in cu.coordinator_section_ids:
        if not (await db.execute(select(AttendanceSubmission.id).where(AttendanceSubmission.section_id == sid, AttendanceSubmission.attendance_date == today))).first() and dow != 7:
            sec = await db.get(Section, sid)
            unmarked.append({"section_id": sid, "section": sec.name})
    # marks still to enter: exams in marks_entry for subjects/sections this teacher teaches
    pending_marks = []
    for ta in (await db.execute(select(TeachingAssignment).where(TeachingAssignment.teacher_id == cu.teacher_id))).scalars():
        sec = await db.get(Section, ta.section_id)
        for ex in (await db.execute(select(Exam).where(Exam.status == "marks_entry", Exam.grade_id == sec.grade_id, Exam.academic_year_id == ta.academic_year_id))).scalars():
            es = (await db.execute(select(ExamSubject).where(ExamSubject.exam_id == ex.id, ExamSubject.subject_id == ta.subject_id))).scalar_one_or_none()
            if es is None:
                continue
            total = (await db.execute(select(func.count()).select_from(Enrollment).where(Enrollment.section_id == sec.id, Enrollment.status == "active"))).scalar_one()
            done = (await db.execute(select(func.count()).select_from(ExamMark).join(Enrollment, Enrollment.id == ExamMark.enrollment_id)
                                     .where(ExamMark.exam_subject_id == es.id, Enrollment.section_id == sec.id))).scalar_one()
            if done < total:
                pending_marks.append({"exam": ex.name, "exam_id": ex.id, "exam_subject_id": es.id, "section_id": sec.id, "section": sec.name, "remaining": total - done})
    unread_msgs = (await db.execute(select(func.count()).select_from(Message).join(MessageThread, MessageThread.id == Message.thread_id)
                                    .where(MessageThread.teacher_id == cu.teacher_id, Message.sender_user_id != cu.id, Message.read_at.is_(None)))).scalar_one()
    meetings = (await db.execute(select(func.count()).select_from(MeetingRequest).where(MeetingRequest.teacher_id == cu.teacher_id, MeetingRequest.status == "requested"))).scalar_one()
    unread_n = (await db.execute(select(func.count()).select_from(Notification).where(Notification.user_id == cu.id, Notification.channel == "in_app", Notification.read_at.is_(None)))).scalar_one()
    return {"date": today, "todays_classes": classes, "unmarked_attendance": unmarked, "pending_marks_entry": pending_marks,
            "unread_messages": unread_msgs, "meeting_requests_waiting": meetings, "unread_notifications": unread_n,
            "upcoming": await _upcoming(db, 7)}


# ------------------------------------------------------------------ parent


@router.get("/dashboard/parent")
async def parent_dashboard(cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not cu.is_parent:
        raise Forbidden("This dashboard is for parents")
    kids = await visible_student_ids(db, cu) or []
    children = []
    for sid in kids:
        stu = await db.get(Student, sid)
        enr = (await db.execute(select(Enrollment, Section.name, Grade.name).join(Section, Section.id == Enrollment.section_id).join(Grade, Grade.id == Section.grade_id)
                                .where(Enrollment.student_id == sid, Enrollment.status == "active"))).first()
        if enr is None:
            continue
        perf = await an.student_performance(db, sid)
        invs = (await db.execute(select(FeeInvoice).where(FeeInvoice.enrollment_id == enr[0].id, FeeInvoice.status != "cancelled"))).scalars().all()
        today_att = (await db.execute(select(AttendanceRecord.status).where(AttendanceRecord.enrollment_id == enr[0].id, AttendanceRecord.attendance_date == date.today()))).scalar_one_or_none()
        children.append({
            "student_id": sid, "name": f"{stu.first_name} {stu.last_name}", "class": f"{enr[2]} {enr[1]}", "section_id": enr[0].section_id,
            "attendance_percentage": await an.attendance_rate(db, sid), "attendance_today": today_att,
            "latest_result": ({"exam": perf["trend"][-1]["exam"], "percentage": perf["trend"][-1]["percentage"]} if perf["trend"] else None),
            "performance_note": perf["narrative"] if perf["trend"] else None,
            "fees_outstanding": round(sum(balance(i) for i in invs), 2),
            "fees_overdue": round(sum(balance(i) for i in invs if i.status == "overdue"), 2),
        })
    recent = (await db.execute(select(Notification).where(Notification.user_id == cu.id, Notification.channel == "in_app", Notification.type == "announcement")
                               .order_by(Notification.created_at.desc()).limit(5))).scalars().all()
    unread = (await db.execute(select(func.count()).select_from(Notification).where(Notification.user_id == cu.id, Notification.channel == "in_app", Notification.read_at.is_(None)))).scalar_one()
    return {"children": children, "recent_announcements": [{"title": n.title, "body": n.body, "created_at": n.created_at, "payload": n.payload} for n in recent],
            "unread_notifications": unread, "upcoming": await _upcoming(db, 14)}


# ------------------------------------------------------------------ general reports


@router.get("/reports/students/strength")
async def strength(cu: CurrentUser = Depends(require_permission("reports:view")), db: AsyncSession = Depends(get_db)):
    year = await current_year_id(db)
    rows = (await db.execute(select(Grade.name, Section.id, Section.name, Section.capacity, Student.gender, func.count(Enrollment.id))
                             .select_from(Section).join(Grade, Grade.id == Section.grade_id)
                             .outerjoin(Enrollment, (Enrollment.section_id == Section.id) & (Enrollment.status == "active"))
                             .outerjoin(Student, Student.id == Enrollment.student_id)
                             .where(Section.academic_year_id == year).group_by(Grade.name, Grade.id, Section.id, Section.name, Section.capacity, Student.gender)
                             .order_by(Grade.id, Section.name))).all()
    secs: dict = {}
    for g, sid, sname, cap, gender, n in rows:
        s = secs.setdefault(sid, {"grade": g, "section": sname, "capacity": cap, "students": 0, "boys": 0, "girls": 0, "other": 0})
        s["students"] += n
        key = "boys" if (gender or "").lower().startswith("m") else "girls" if (gender or "").lower().startswith("f") else "other"
        s[key] += n
    items = list(secs.values())
    return {"total": sum(s["students"] for s in items), "sections": items}


@router.get("/reports/academics/class-performance")
async def class_performance(exam_id: uuid.UUID, cu: CurrentUser = Depends(require_permission("reports:view")), db: AsyncSession = Depends(get_db)):
    if await db.get(Exam, exam_id) is None:
        raise NotFound("Exam not found")
    base = await an.academic_analysis(db, exam_id, None)
    rows = (await db.execute(select(Enrollment.id, func.sum(ExamMark.marks_obtained), func.sum(ExamSubject.max_marks))
                             .join(ExamMark, ExamMark.enrollment_id == Enrollment.id).join(ExamSubject, ExamSubject.id == ExamMark.exam_subject_id)
                             .where(ExamSubject.exam_id == exam_id, ExamMark.marks_obtained.is_not(None)).group_by(Enrollment.id))).all()
    buckets = {"90-100": 0, "75-89": 0, "60-74": 0, "40-59": 0, "below 40": 0}
    for _, got, mx in rows:
        p = float(got) * 100 / float(mx)
        buckets["90-100" if p >= 90 else "75-89" if p >= 75 else "60-74" if p >= 60 else "40-59" if p >= 40 else "below 40"] += 1
    return {**base, "students": len(rows), "distribution": buckets,
            "pass_percentage": an.pct(sum(1 for _, g, m in rows if float(g) * 100 / float(m) >= 40), len(rows))}


# ------------------------------------------------------------------ files

files_router = APIRouter(tags=["files"])


@files_router.get("/files/{rel_path:path}")
async def get_file(rel_path: str, cu: CurrentUser = Depends(get_current_user)):
    """Serve an uploaded file to signed-in users only (path traversal blocked)."""
    from fastapi.responses import FileResponse

    from app.core.storage import storage_root

    root = storage_root()
    target = (root / rel_path).resolve()
    if root not in target.parents or not target.is_file():
        raise NotFound("File not found")
    return FileResponse(target, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"})


@router.post("/files/upload", status_code=201)
async def upload(file: UploadFile = File(...), cu: CurrentUser = Depends(get_current_user)):
    """Generic upload (type and size checked). Files are served from /files/..."""
    return {"url": await save_upload(file, f"uploads/{cu.id.hex[:8]}")}
