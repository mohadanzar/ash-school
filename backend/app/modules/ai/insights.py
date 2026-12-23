"""AI insights, attendance risk predictions, performance and finance analysis endpoints."""
import uuid
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Forbidden, NotFound, ValidationFailed
from app.core.permissions import (
    CurrentUser,
    assert_section_access,
    assert_student_visible,
    require_permission,
    teacher_section_ids,
    visible_student_ids,
)
from app.core.year import current_year_id, optional_year_id
from app.modules.ai import analytics as an
from app.modules.ai.models import AiInsight, AttendancePrediction, MlModelRun
from app.modules.academics.models import AttendanceRecord, Exam
from app.modules.administration.models import Grade, Section
from app.modules.students.models import Enrollment, Student

router = APIRouter(tags=["ai"])


def _staff_only(cu: CurrentUser) -> None:
    if cu.is_parent:
        raise Forbidden("This insight is for school staff")


# ------------------------------------------------------------------ prediction run


async def run_predictions(db: AsyncSession, today: date | None = None) -> dict:
    today = today or date.today()
    year = await optional_year_id(db)
    if year is None:
        return {"predicted": 0, "model": None}
    enrs = (await db.execute(select(Enrollment.id).join(Section, Section.id == Enrollment.section_id).where(
        Enrollment.status == "active", Section.academic_year_id == year))).scalars().all()
    history: dict = defaultdict(list)
    for eid, dt, st in (await db.execute(select(AttendanceRecord.enrollment_id, AttendanceRecord.attendance_date,
                                                AttendanceRecord.status).where(AttendanceRecord.enrollment_id.in_(enrs)))).all():
        history[eid].append((dt, st))
    X, y = an.build_training_set(history, today)
    trained = an.train_model(X, y)
    version = "heuristic-v1"
    if trained:
        version = f"logreg-{today:%Y%m%d}"
        db.add(MlModelRun(model_name="attendance_risk", version=version, metrics=trained[2], training_rows=len(X)))
    existing = {p.enrollment_id: p for p in (await db.execute(select(AttendancePrediction).where(
        AttendancePrediction.prediction_date == today))).scalars()}
    levels = {"low": 0, "medium": 0, "high": 0}
    for eid in enrs:
        recs = history.get(eid, [])
        if len(recs) < 5:
            continue  # not enough history to say anything
        f = an.features_at(recs, today + timedelta(days=1))
        score, contrib = an.model_score(trained[0], trained[1], f) if trained else an.heuristic_score(f)
        level = an.risk_level(score)
        levels[level] += 1
        p = existing.get(eid) or AttendancePrediction(enrollment_id=eid, prediction_date=today)
        if p.id is None:
            db.add(p)
        p.horizon_days, p.absence_risk_score, p.risk_level = an.HORIZON, round(score, 3), level
        p.top_factors, p.model_version = {"factors": an.top_factors(f, contrib)}, version
    await db.flush()
    return {"predicted": sum(levels.values()), "levels": levels, "model": version, "trained": bool(trained)}


@router.post("/ai/attendance/predictions/run")
async def run_predictions_endpoint(cu: CurrentUser = Depends(require_permission("ai:manage")), db: AsyncSession = Depends(get_db)):
    res = await run_predictions(db)
    await audit(db, cu.id, "run", "ai_attendance_predictions", None, None, res)
    return res


def _pred_out(p: AttendancePrediction, name: str | None = None, section: str | None = None) -> dict:
    return {"enrollment_id": p.enrollment_id, "student": name, "section": section, "prediction_date": p.prediction_date,
            "horizon_days": p.horizon_days, "risk_score": p.absence_risk_score, "risk_level": p.risk_level,
            "factors": (p.top_factors or {}).get("factors", []), "model_version": p.model_version}


async def _latest_date(db: AsyncSession) -> date | None:
    return (await db.execute(select(AttendancePrediction.prediction_date).order_by(
        AttendancePrediction.prediction_date.desc()).limit(1))).scalar_one_or_none()


@router.get("/ai/attendance/predictions")
async def predictions(section_id: uuid.UUID | None = None, risk_level: str | None = Query(default=None, pattern="^(low|medium|high)$"),
                      cu: CurrentUser = Depends(require_permission("ai:read")), db: AsyncSession = Depends(get_db)):
    _staff_only(cu)
    day = await _latest_date(db)
    if day is None:
        return {"prediction_date": None, "items": []}
    q = (select(AttendancePrediction, Student.first_name, Student.last_name, Section.name, Enrollment.section_id)
         .join(Enrollment, Enrollment.id == AttendancePrediction.enrollment_id)
         .join(Student, Student.id == Enrollment.student_id).join(Section, Section.id == Enrollment.section_id)
         .where(AttendancePrediction.prediction_date == day).order_by(AttendancePrediction.absence_risk_score.desc()))
    if section_id:
        await assert_section_access(db, cu, section_id)
        q = q.where(Enrollment.section_id == section_id)
    elif not cu.has_admin_scope:
        q = q.where(Enrollment.section_id.in_(await teacher_section_ids(db, cu)))
    if risk_level:
        q = q.where(AttendancePrediction.risk_level == risk_level)
    return {"prediction_date": day, "items": [_pred_out(p, f"{f} {l}", s) for p, f, l, s, _ in (await db.execute(q)).all()]}


@router.get("/ai/students/{sid}/attendance-prediction")
async def student_prediction(sid: uuid.UUID, cu: CurrentUser = Depends(require_permission("ai:read")), db: AsyncSession = Depends(get_db)):
    _staff_only(cu)
    if await db.get(Student, sid) is None:
        raise NotFound("Student not found")
    await assert_student_visible(db, cu, sid)
    p = (await db.execute(select(AttendancePrediction).join(Enrollment, Enrollment.id == AttendancePrediction.enrollment_id)
                          .where(Enrollment.student_id == sid).order_by(AttendancePrediction.prediction_date.desc()).limit(1))).scalar_one_or_none()
    if p is None:
        raise NotFound("No prediction yet for this student (needs a few weeks of attendance)")
    return _pred_out(p)


# ------------------------------------------------------------------ performance / analysis / finance


@router.get("/ai/students/{sid}/performance")
async def performance(sid: uuid.UUID, cu: CurrentUser = Depends(require_permission("ai:read")), db: AsyncSession = Depends(get_db)):
    if await db.get(Student, sid) is None:
        raise NotFound("Student not found")
    await assert_student_visible(db, cu, sid)
    return await an.student_performance(db, sid)


@router.get("/ai/academics/analysis")
async def analysis(exam_id: uuid.UUID, section_id: uuid.UUID | None = None, cu: CurrentUser = Depends(require_permission("ai:read")),
                   db: AsyncSession = Depends(get_db)):
    _staff_only(cu)
    exam = await db.get(Exam, exam_id)
    if exam is None:
        raise NotFound("Exam not found")
    if section_id:
        await assert_section_access(db, cu, section_id)
        scope = [section_id]
    else:
        scope = None if cu.has_admin_scope else await teacher_section_ids(db, cu)
    return await an.academic_analysis(db, exam_id, scope)


@router.get("/ai/finance/insights")
async def finance(cu: CurrentUser = Depends(require_permission("ai:finance")), db: AsyncSession = Depends(get_db)):
    return await an.finance_insights(db)


# ------------------------------------------------------------------ stored insights


async def generate_insights(db: AsyncSession, today: date | None = None) -> dict:
    """Create AiInsight rows from the analytics. Safe to run repeatedly: identical open insights are not duplicated."""
    today = today or date.today()
    year = await optional_year_id(db)
    created = 0

    async def add(kind, stype, sid, severity, summary, data):
        nonlocal created
        dup = (await db.execute(select(AiInsight.id).where(AiInsight.insight_type == kind, AiInsight.subject_id == sid,
                                                            AiInsight.summary == summary, AiInsight.status == "new"))).first()
        if dup:
            return
        db.add(AiInsight(insight_type=kind, subject_type=stype, subject_id=sid, academic_year_id=year, severity=severity,
                         summary=summary, data=data, model_version="rules-v1"))
        created += 1

    day = await _latest_date(db)
    if day:
        rows = (await db.execute(select(AttendancePrediction, Student.id, Student.first_name, Student.last_name)
                                 .join(Enrollment, Enrollment.id == AttendancePrediction.enrollment_id)
                                 .join(Student, Student.id == Enrollment.student_id)
                                 .where(AttendancePrediction.prediction_date == day, AttendancePrediction.risk_level == "high"))).all()
        for p, sid, fn, ln in rows:
            factors = ", ".join(f["label"].lower() for f in (p.top_factors or {}).get("factors", [])[:2])
            await add("attendance_risk", "student", sid, "alert",
                      f"{fn} {ln} is at high risk of being absent in the next {p.horizon_days} days ({factors}).",
                      {"score": float(p.absence_risk_score)})
    # students whose latest exam result fell by 15+ points
    for sid, fn, ln in (await db.execute(select(Student.id, Student.first_name, Student.last_name).join(
            Enrollment, Enrollment.student_id == Student.id).where(Enrollment.status == "active"))).all():
        perf = await an.student_performance(db, sid)
        t = perf["trend"]
        if len(t) >= 2 and t[-1]["percentage"] - t[-2]["percentage"] <= -15:
            await add("student_performance", "student", sid, "watch", perf["narrative"], {"trend": t})
    # weak subjects per section on the latest published exam
    exam = (await db.execute(select(Exam).where(Exam.status == "published").order_by(Exam.published_at.desc()).limit(1))).scalar_one_or_none()
    if exam:
        for sec in (await db.execute(select(Section).where(Section.grade_id == exam.grade_id, Section.academic_year_id == exam.academic_year_id))).scalars():
            a = await an.academic_analysis(db, exam.id, [sec.id])
            if a["subjects"] and a["subjects"][0]["average"] < 50:
                w = a["subjects"][0]
                await add("class_analysis", "section", sec.id, "watch",
                          f"Section {sec.name}: {w['subject']} average is only {w['average']}% in {exam.name}.", {"analysis": a["subjects"][:3]})
    fin = await an.finance_insights(db, today)
    if fin["ageing"]["60+"] > 0:
        await add("financial", "school", None, "alert", f"Rs {fin['ageing']['60+']:,.0f} of fees are more than 60 days overdue.", {"ageing": fin["ageing"]})
    for a in fin["expense_anomalies"][:3]:
        await add("financial", "school", None, "watch", f"Unusual spending in {a['category']}.", a)
    await db.flush()
    return {"created": created}


@router.post("/ai/insights/generate")
async def generate_endpoint(cu: CurrentUser = Depends(require_permission("ai:manage")), db: AsyncSession = Depends(get_db)):
    res = await generate_insights(db)
    await audit(db, cu.id, "generate", "ai_insights", None, None, res)
    return res


def _ins(i: AiInsight) -> dict:
    return {"id": i.id, "type": i.insight_type, "subject_type": i.subject_type, "subject_id": i.subject_id,
            "severity": i.severity, "summary": i.summary, "status": i.status, "generated_at": i.generated_at,
            "model_version": i.model_version, "reviewed_by": i.reviewed_by}


async def _visible(db: AsyncSession, cu: CurrentUser, rows: list[AiInsight]) -> list[AiInsight]:
    if cu.has_admin_scope:
        return rows
    kids = set(await visible_student_ids(db, cu) or [])
    secs = set(await teacher_section_ids(db, cu))
    return [r for r in rows if (r.subject_type == "student" and r.subject_id in kids)
            or (r.subject_type == "section" and r.subject_id in secs)]


@router.get("/ai/insights")
async def list_insights(type: str | None = None, subject_type: str | None = None, severity: str | None = None,
                        status: str | None = None, cu: CurrentUser = Depends(require_permission("ai:read")),
                        db: AsyncSession = Depends(get_db)):
    _staff_only(cu)
    q = select(AiInsight).order_by(AiInsight.generated_at.desc()).limit(500)
    for col, v in ((AiInsight.insight_type, type), (AiInsight.subject_type, subject_type), (AiInsight.severity, severity), (AiInsight.status, status)):
        if v:
            q = q.where(col == v)
    rows = await _visible(db, cu, list((await db.execute(q)).scalars()))
    return {"items": [_ins(r) for r in rows]}


@router.get("/ai/insights/{iid}")
async def get_insight(iid: uuid.UUID, cu: CurrentUser = Depends(require_permission("ai:read")), db: AsyncSession = Depends(get_db)):
    _staff_only(cu)
    i = await db.get(AiInsight, iid)
    if i is None or not await _visible(db, cu, [i]):
        raise NotFound("Insight not found")
    return {**_ins(i), "data": i.data}


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(reviewed|dismissed)$")


@router.patch("/ai/insights/{iid}")
async def review(iid: uuid.UUID, body: ReviewIn, cu: CurrentUser = Depends(require_permission("ai:review")), db: AsyncSession = Depends(get_db)):
    i = await db.get(AiInsight, iid)
    if i is None or not await _visible(db, cu, [i]):
        raise NotFound("Insight not found")
    i.status, i.reviewed_by = body.status, cu.id
    await db.flush()
    return _ins(i)
