"""Report cards: generate from published exams, coordinator remarks, approval, publish, PDF."""
import io
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, assert_section_access, require_permission, visible_student_ids
from app.modules.academics.exams import _bands, grade_for
from app.modules.academics.models import (
    AttendanceRecord,
    CoScholasticAssessment,
    Exam,
    ExamMark,
    ExamSubject,
    GradingScheme,
    ReportCard,
    ReportCardItem,
)
from app.modules.administration.models import AcademicYear, Grade, SchoolProfile, Section, Subject
from app.modules.communication.notifications import notify
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian

router = APIRouter(tags=["report-cards"])

CO_AREAS = ("art", "music", "physical_education", "discipline", "work_habits", "social_skills")


def _is_parent(cu: CurrentUser) -> bool:
    return cu.guardian_id is not None and not cu.has_admin_scope and cu.teacher_id is None


def _out(rc: ReportCard) -> dict:
    return {
        "id": rc.id, "enrollment_id": rc.enrollment_id, "term_name": rc.term_name,
        "total_marks": rc.total_marks, "marks_obtained": rc.marks_obtained, "percentage": rc.percentage,
        "overall_grade": rc.overall_grade, "rank_in_section": rc.rank_in_section,
        "attendance_days_present": rc.attendance_days_present, "attendance_days_total": rc.attendance_days_total,
        "coordinator_remarks": rc.coordinator_remarks, "principal_remarks": rc.principal_remarks,
        "result": rc.result, "status": rc.status, "published_at": rc.published_at,
    }


async def _load(db: AsyncSession, cu: CurrentUser, rc_id: uuid.UUID) -> tuple[ReportCard, Enrollment, Student]:
    rc = await db.get(ReportCard, rc_id)
    if rc is None:
        raise NotFound("Report card not found")
    enr = await db.get(Enrollment, rc.enrollment_id)
    stu = await db.get(Student, enr.student_id)
    if _is_parent(cu):
        if rc.status != "published" or stu.id not in (await visible_student_ids(db, cu) or []):
            raise NotFound("Report card not found")
    elif not cu.has_admin_scope:
        await assert_section_access(db, cu, enr.section_id)
    return rc, enr, stu


# ------------------------------------------------------------------ generate


class GenerateIn(BaseModel):
    section_id: uuid.UUID
    term_name: str = Field(min_length=2, max_length=50)
    exam_ids: list[uuid.UUID] | None = None


@router.post("/report-cards/generate")
async def generate(
    body: GenerateIn, cu: CurrentUser = Depends(require_permission("report_cards:generate")),
    db: AsyncSession = Depends(get_db),
):
    section = await db.get(Section, body.section_id)
    if section is None:
        raise NotFound("Section not found")
    await assert_section_access(db, cu, body.section_id, coordinator_only=True)
    q = select(Exam).where(Exam.grade_id == section.grade_id, Exam.academic_year_id == section.academic_year_id,
                           Exam.status == "published")
    if body.exam_ids:
        q = q.where(Exam.id.in_(body.exam_ids))
    exams = (await db.execute(q)).scalars().all()
    if not exams or (body.exam_ids and len(exams) != len(set(body.exam_ids))):
        raise ValidationFailed("No published exams found for this term (all selected exams must be published)")
    es_rows = (await db.execute(select(ExamSubject).where(ExamSubject.exam_id.in_([e.id for e in exams])))).scalars().all()
    enrollments = (
        await db.execute(select(Enrollment).where(Enrollment.section_id == section.id, Enrollment.status == "active"))
    ).scalars().all()
    enr_ids = [e.id for e in enrollments]
    existing = {
        rc.enrollment_id: rc
        for rc in (
            await db.execute(select(ReportCard).where(ReportCard.enrollment_id.in_(enr_ids),
                                                      ReportCard.term_name == body.term_name))
        ).scalars()
    }
    if any(rc.status != "draft" for rc in existing.values()):
        raise Conflict("Some report cards for this term are already approved or published")
    marks = {}
    for m in (
        await db.execute(select(ExamMark).where(ExamMark.enrollment_id.in_(enr_ids),
                                                ExamMark.exam_subject_id.in_([s.id for s in es_rows])))
    ).scalars():
        marks[(m.enrollment_id, m.exam_subject_id)] = m
    scheme_id = exams[0].grading_scheme_id
    bands = await _bands(db, scheme_id)
    year = await db.get(AcademicYear, section.academic_year_id)
    today = date.today()
    att = {
        eid: (float(p or 0), int(t or 0))
        for eid, p, t in (
            await db.execute(
                select(
                    AttendanceRecord.enrollment_id,
                    func.sum(case((AttendanceRecord.status.in_(["present", "late"]), 1), else_=0)),
                    func.count(),
                ).where(AttendanceRecord.enrollment_id.in_(enr_ids),
                        AttendanceRecord.attendance_date.between(year.start_date, today))
                .group_by(AttendanceRecord.enrollment_id)
            )
        ).all()
    }
    cards = []
    for enr in enrollments:
        per_subject: dict[uuid.UUID, list[float]] = {}
        for es in es_rows:
            m = marks.get((enr.id, es.id))
            acc = per_subject.setdefault(es.subject_id, [0.0, 0.0])
            acc[1] += float(es.max_marks)
            if m and m.marks_obtained is not None:
                acc[0] += float(m.marks_obtained)
        total = sum(v[1] for v in per_subject.values())
        got = sum(v[0] for v in per_subject.values())
        pct = round(got * 100 / total, 2) if total else 0.0
        rc = existing.get(enr.id)
        if rc is None:
            rc = ReportCard(enrollment_id=enr.id, term_name=body.term_name)
            db.add(rc)
        else:
            await db.execute(delete(ReportCardItem).where(ReportCardItem.report_card_id == rc.id))
        rc.total_marks, rc.marks_obtained, rc.percentage = total, got, pct
        rc.overall_grade = grade_for(bands, pct)
        present, days = att.get(enr.id, (0.0, 0))
        rc.attendance_days_present, rc.attendance_days_total = int(present), days
        await db.flush()
        for sid, (g, mx) in per_subject.items():
            db.add(ReportCardItem(report_card_id=rc.id, subject_id=sid, marks_obtained=g, max_marks=mx,
                                  grade_code=grade_for(bands, g * 100 / mx) if mx else None))
        cards.append((rc, got))
    cards.sort(key=lambda x: -x[1])
    rank, prev = 0, None
    for i, (rc, got) in enumerate(cards, 1):
        if got != prev:
            rank, prev = i, got
        rc.rank_in_section = rank
    await db.flush()
    await audit(db, cu.id, "generate", "report_cards", str(section.id), None,
                {"term": body.term_name, "count": len(cards)})
    return {"generated": len(cards), "term_name": body.term_name, "exams": [e.name for e in exams]}


# ------------------------------------------------------------------ list / detail


@router.get("/report-cards")
async def list_cards(
    section_id: uuid.UUID | None = None, term_name: str | None = None, status: str | None = None,
    student_id: uuid.UUID | None = None, page: PageParams = Depends(),
    cu: CurrentUser = Depends(require_permission("report_cards:read")), db: AsyncSession = Depends(get_db),
):
    q = (
        select(ReportCard, Student.first_name, Student.last_name, Enrollment.roll_number, Enrollment.section_id,
               Student.id)
        .join(Enrollment, Enrollment.id == ReportCard.enrollment_id)
        .join(Student, Student.id == Enrollment.student_id)
        .order_by(Enrollment.roll_number)
    )
    if _is_parent(cu):
        q = q.where(ReportCard.status == "published", Student.id.in_(await visible_student_ids(db, cu) or []))
    elif not cu.has_admin_scope:
        from app.core.permissions import teacher_section_ids

        q = q.where(Enrollment.section_id.in_(await teacher_section_ids(db, cu)))
    if section_id:
        q = q.where(Enrollment.section_id == section_id)
    if term_name:
        q = q.where(ReportCard.term_name == term_name)
    if status:
        q = q.where(ReportCard.status == status)
    if student_id:
        q = q.where(Student.id == student_id)
    return await paginate(
        db, q, page,
        lambda r: {**_out(r[0]), "student_id": r[5], "name": f"{r[1]} {r[2]}", "roll_number": r[3],
                   "section_id": r[4]},
    )


async def _detail(db: AsyncSession, rc: ReportCard, enr: Enrollment, stu: Student) -> dict:
    items = (
        await db.execute(
            select(ReportCardItem, Subject.name).join(Subject, Subject.id == ReportCardItem.subject_id)
            .where(ReportCardItem.report_card_id == rc.id).order_by(Subject.name)
        )
    ).all()
    co = (
        await db.execute(select(CoScholasticAssessment).where(
            CoScholasticAssessment.enrollment_id == enr.id, CoScholasticAssessment.term_name == rc.term_name))
    ).scalars().all()
    sec = await db.get(Section, enr.section_id)
    grade = await db.get(Grade, sec.grade_id)
    return {
        **_out(rc), "student": {"id": stu.id, "name": f"{stu.first_name} {stu.last_name}",
                                "admission_number": stu.admission_number, "roll_number": enr.roll_number},
        "grade": grade.name, "section": sec.name,
        "subjects": [{"subject_id": i.subject_id, "subject": n, "marks_obtained": i.marks_obtained,
                      "max_marks": i.max_marks, "grade_code": i.grade_code, "remark": i.remark} for i, n in items],
        "co_scholastic": [{"area": c.area, "grade_code": c.grade_code, "remark": c.remark} for c in co],
    }


@router.get("/report-cards/{rc_id}")
async def get_card(
    rc_id: uuid.UUID, cu: CurrentUser = Depends(require_permission("report_cards:read")),
    db: AsyncSession = Depends(get_db),
):
    rc, enr, stu = await _load(db, cu, rc_id)
    return await _detail(db, rc, enr, stu)


# ------------------------------------------------------------------ remarks, co-scholastic


class RemarksIn(BaseModel):
    coordinator_remarks: str | None = Field(default=None, max_length=1000)
    principal_remarks: str | None = Field(default=None, max_length=1000)
    result: str | None = Field(default=None, pattern="^(promoted|retained|pending)$")


@router.patch("/report-cards/{rc_id}")
async def update_card(
    rc_id: uuid.UUID, body: RemarksIn, cu: CurrentUser = Depends(require_permission("report_cards:update")),
    db: AsyncSession = Depends(get_db),
):
    rc, enr, _ = await _load(db, cu, rc_id)
    await assert_section_access(db, cu, enr.section_id, coordinator_only=True)
    if rc.status == "published":
        raise Conflict("Published report cards cannot be edited")
    data = body.model_dump(exclude_unset=True)
    if ("principal_remarks" in data or "result" in data) and not cu.can("report_cards:approve"):
        raise Forbidden("Only the principal can set principal remarks and the result")
    if rc.status == "approved":
        rc.status = "draft"  # editing an approved card sends it back for approval
    for k, v in data.items():
        setattr(rc, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "report_card", str(rc.id), None, data)
    return _out(rc)


class CoItem(BaseModel):
    area: str
    grade_code: str | None = Field(default=None, max_length=10)
    remark: str | None = None


class CoIn(BaseModel):
    items: list[CoItem] = Field(min_length=1)


@router.put("/report-cards/{rc_id}/co-scholastic")
async def set_co_scholastic(
    rc_id: uuid.UUID, body: CoIn, cu: CurrentUser = Depends(require_permission("report_cards:update")),
    db: AsyncSession = Depends(get_db),
):
    rc, enr, _ = await _load(db, cu, rc_id)
    await assert_section_access(db, cu, enr.section_id, coordinator_only=True)
    if rc.status == "published":
        raise Conflict("Published report cards cannot be edited")
    for it in body.items:
        if it.area not in CO_AREAS:
            raise ValidationFailed(f"Unknown area '{it.area}'. Allowed: {', '.join(CO_AREAS)}")
    existing = {
        c.area: c
        for c in (await db.execute(select(CoScholasticAssessment).where(
            CoScholasticAssessment.enrollment_id == enr.id,
            CoScholasticAssessment.term_name == rc.term_name))).scalars()
    }
    for it in body.items:
        c = existing.get(it.area)
        if c is None:
            c = CoScholasticAssessment(enrollment_id=enr.id, term_name=rc.term_name, area=it.area)
            db.add(c)
        c.grade_code, c.remark, c.assessed_by = it.grade_code, it.remark, cu.id
    await db.flush()
    return {"updated": len(body.items)}


# ------------------------------------------------------------------ approve / publish


@router.post("/report-cards/{rc_id}/approve")
async def approve(
    rc_id: uuid.UUID, cu: CurrentUser = Depends(require_permission("report_cards:approve")),
    db: AsyncSession = Depends(get_db),
):
    rc, _, _ = await _load(db, cu, rc_id)
    if rc.status != "draft":
        raise Conflict("Only draft report cards can be approved")
    if not rc.coordinator_remarks:
        raise ValidationFailed("The class coordinator must add remarks before approval")
    rc.status = "approved"
    await db.flush()
    await audit(db, cu.id, "approve", "report_card", str(rc.id), None, None)
    return _out(rc)


class PublishIn(BaseModel):
    section_id: uuid.UUID
    term_name: str


@router.post("/report-cards/publish")
async def publish(
    body: PublishIn, cu: CurrentUser = Depends(require_permission("report_cards:publish")),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(ReportCard, Student.id).join(Enrollment, Enrollment.id == ReportCard.enrollment_id)
            .join(Student, Student.id == Enrollment.student_id)
            .where(Enrollment.section_id == body.section_id, ReportCard.term_name == body.term_name,
                   ReportCard.status == "approved")
        )
    ).all()
    if not rows:
        raise Conflict("No approved report cards to publish")
    pending = (
        await db.execute(
            select(func.count()).select_from(ReportCard).join(Enrollment, Enrollment.id == ReportCard.enrollment_id)
            .where(Enrollment.section_id == body.section_id, ReportCard.term_name == body.term_name,
                   ReportCard.status == "draft")
        )
    ).scalar_one()
    now = datetime.now(timezone.utc)
    for rc, _ in rows:
        rc.status, rc.published_at = "published", now
    await db.flush()
    links = (
        await db.execute(
            select(Guardian.user_id, Guardian.email).join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
            .where(StudentGuardian.student_id.in_([s for _, s in rows]), Guardian.deleted_at.is_(None))
        )
    ).all()
    await notify(
        db, list(dict.fromkeys(u for u, _ in links if u)), type="report_card",
        title=f"{body.term_name} report card published", body="Your child's report card is now available.",
        extra_email_to=sorted({e for u, e in links if not u and e}),
    )
    await audit(db, cu.id, "publish", "report_cards", str(body.section_id), None,
                {"term": body.term_name, "count": len(rows)})
    return {"published": len(rows), "still_draft": pending}


# ------------------------------------------------------------------ PDF


def build_pdf(school: SchoolProfile | None, d: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=f"Report card - {d['student']['name']}")
    st = getSampleStyleSheet()
    story = [Paragraph(school.name if school else "School", st["Title"]),
             Paragraph(f"Progress report - {d['term_name']}", st["Heading3"]), Spacer(1, 4 * mm)]
    s = d["student"]
    info = Table([
        ["Name", s["name"], "Class", f"{d['grade']} {d['section']}"],
        ["Admission no.", s["admission_number"], "Roll no.", str(s["roll_number"] or "")],
        ["Attendance", f"{d['attendance_days_present']} / {d['attendance_days_total']} days", "Rank",
         str(d["rank_in_section"] or "")],
    ], colWidths=[28 * mm, 55 * mm, 25 * mm, 55 * mm])
    info.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                              ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                              ("BACKGROUND", (2, 0), (2, -1), colors.whitesmoke)]))
    story += [info, Spacer(1, 5 * mm)]
    rows = [["Subject", "Marks", "Out of", "Grade"]]
    for i in d["subjects"]:
        rows.append([i["subject"], f"{float(i['marks_obtained'] or 0):g}", f"{float(i['max_marks'] or 0):g}",
                     i["grade_code"] or "-"])
    rows.append(["Total", f"{float(d['marks_obtained'] or 0):g}", f"{float(d['total_marks'] or 0):g}",
                 d["overall_grade"] or "-"])
    t = Table(rows, colWidths=[70 * mm, 30 * mm, 30 * mm, 30 * mm])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 10), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                           ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("ALIGN", (1, 0), (-1, -1), "CENTER")]))
    story += [t, Spacer(1, 3 * mm), Paragraph(f"Percentage: {float(d['percentage'] or 0):.2f}%", st["Normal"])]
    if d["co_scholastic"]:
        story += [Spacer(1, 4 * mm), Paragraph("Co-scholastic areas", st["Heading4"])]
        co = Table([["Area", "Grade", "Remark"]] + [
            [c["area"].replace("_", " ").title(), c["grade_code"] or "-", c["remark"] or ""] for c in d["co_scholastic"]
        ], colWidths=[50 * mm, 25 * mm, 85 * mm])
        co.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey)]))
        story.append(co)
    if d["coordinator_remarks"]:
        story += [Spacer(1, 4 * mm), Paragraph(f"<b>Class teacher's remarks:</b> {d['coordinator_remarks']}", st["Normal"])]
    if d["principal_remarks"]:
        story += [Spacer(1, 2 * mm), Paragraph(f"<b>Principal's remarks:</b> {d['principal_remarks']}", st["Normal"])]
    story += [Spacer(1, 3 * mm), Paragraph(f"<b>Result:</b> {d['result'].title()}", st["Normal"]),
              Spacer(1, 18 * mm), Table([["Class Teacher", "Principal", "Parent"]], colWidths=[57 * mm] * 3)]
    doc.build(story)
    return buf.getvalue()


@router.get("/report-cards/{rc_id}/pdf")
async def pdf(
    rc_id: uuid.UUID, cu: CurrentUser = Depends(require_permission("report_cards:read")),
    db: AsyncSession = Depends(get_db),
):
    rc, enr, stu = await _load(db, cu, rc_id)
    d = await _detail(db, rc, enr, stu)
    school = (await db.execute(select(SchoolProfile))).scalar_one_or_none()
    data = build_pdf(school, d)
    name = f"report-card-{stu.admission_number}-{rc.term_name}.pdf".replace(" ", "_")
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
