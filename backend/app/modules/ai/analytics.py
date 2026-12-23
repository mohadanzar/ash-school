"""Deterministic analytics behind the AI features: performance, attendance risk, class analysis, finance.

Everything here works offline. The assistant (assistant.py) can layer an LLM on top, but the numbers
always come from these functions.
"""
import math
import statistics
import uuid
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academics.models import AttendanceRecord, Exam, ExamMark, ExamSubject
from app.modules.administration.models import Grade, Section, Subject
from app.modules.finance.common import balance, d
from app.modules.finance.models import Expense, ExpenseCategory, FeeInvoice, FeePayment
from app.modules.students.models import Enrollment, Student

ATTENDED = {"present": 1.0, "late": 1.0, "half_day": 0.5, "absent": 0.0, "excused": 0.0}
HORIZON = 14


def pct(n: float, total: float) -> float | None:
    return round(n * 100 / total, 1) if total else None


# ------------------------------------------------------------------ student performance


async def student_performance(db: AsyncSession, student_id: uuid.UUID) -> dict:
    stu = await db.get(Student, student_id)
    rows = (await db.execute(
        select(Exam.id, Exam.name, Exam.published_at, ExamSubject.id, Subject.name, ExamSubject.max_marks,
               ExamMark.marks_obtained, ExamMark.is_absent, Enrollment.id, Enrollment.section_id, Exam.grade_id)
        .join(ExamSubject, ExamSubject.exam_id == Exam.id).join(Subject, Subject.id == ExamSubject.subject_id)
        .join(ExamMark, ExamMark.exam_subject_id == ExamSubject.id)
        .join(Enrollment, Enrollment.id == ExamMark.enrollment_id)
        .where(Enrollment.student_id == student_id, Exam.status == "published")
        .order_by(Exam.published_at))).all()
    exams: dict = {}
    subj: dict = defaultdict(list)
    for eid, ename, pub, esid, sname, mx, got, absent, enr, sec, gid in rows:
        e = exams.setdefault(eid, {"exam_id": eid, "exam": ename, "published_at": pub, "got": 0.0, "max": 0.0})
        if not absent and got is not None:
            e["got"] += float(got)
            e["max"] += float(mx)
            subj[sname].append((eid, esid, float(got) * 100 / float(mx), sec))
    trend = [{"exam": e["exam"], "percentage": pct(e["got"], e["max"])} for e in exams.values() if e["max"]]
    # class average per subject over the same exam subjects, for comparison
    class_avg: dict[str, float] = {}
    if subj:
        sec_id = next(iter(subj.values()))[0][3]
        for sname, items in subj.items():
            esids = [i[1] for i in items]
            avg = (await db.execute(
                select(func.avg(ExamMark.marks_obtained * 100.0 / ExamSubject.max_marks)).select_from(ExamMark)
                .join(ExamSubject, ExamSubject.id == ExamMark.exam_subject_id)
                .join(Enrollment, Enrollment.id == ExamMark.enrollment_id)
                .where(ExamMark.exam_subject_id.in_(esids), Enrollment.section_id == sec_id,
                       ExamMark.marks_obtained.is_not(None)))).scalar_one()
            class_avg[sname] = round(float(avg), 1) if avg is not None else None
    subjects = []
    for sname, items in subj.items():
        mine = round(statistics.mean(i[2] for i in items), 1)
        subjects.append({"subject": sname, "average": mine, "class_average": class_avg.get(sname),
                         "vs_class": round(mine - class_avg[sname], 1) if class_avg.get(sname) is not None else None})
    subjects.sort(key=lambda s: -s["average"])
    overall = round(statistics.mean(t["percentage"] for t in trend), 1) if trend else None
    strengths = [s["subject"] for s in subjects if s["average"] >= 80][:3]
    weak = [s["subject"] for s in subjects if s["average"] < 50 or (overall is not None and s["average"] < overall - 12)][:3]
    direction = None
    if len(trend) >= 2:
        delta = trend[-1]["percentage"] - trend[-2]["percentage"]
        direction = "improving" if delta >= 5 else "declining" if delta <= -5 else "steady"
    att = await attendance_rate(db, student_id)
    name = stu.first_name
    if not trend:
        narrative = f"No published exam results are available for {name} yet."
    else:
        parts = [f"{name}'s overall average is {overall}%"]
        if direction:
            parts.append(f"and results are {direction} ({trend[-2]['percentage']}% to {trend[-1]['percentage']}%)")
        text = " ".join(parts) + "."
        if strengths:
            text += f" Strongest in {', '.join(strengths)}."
        if weak:
            text += f" Needs support in {', '.join(weak)}."
        if att is not None and att < 85:
            text += f" Attendance is {att}%, which may be affecting progress."
        narrative = text
    return {"student_id": student_id, "student": f"{stu.first_name} {stu.last_name}", "overall_average": overall,
            "trend": trend, "direction": direction, "subjects": subjects, "strengths": strengths,
            "weak_subjects": weak, "attendance_percentage": att, "narrative": narrative}


async def attendance_rate(db: AsyncSession, student_id: uuid.UUID, since: date | None = None) -> float | None:
    q = (select(AttendanceRecord.status, func.count()).join(Enrollment, Enrollment.id == AttendanceRecord.enrollment_id)
         .where(Enrollment.student_id == student_id).group_by(AttendanceRecord.status))
    if since:
        q = q.where(AttendanceRecord.attendance_date >= since)
    counts = dict((await db.execute(q)).all())
    total = sum(counts.values())
    return pct(sum(ATTENDED.get(s, 0) * n for s, n in counts.items()), total)


# ------------------------------------------------------------------ attendance risk


FEATURES = ["rate_30", "rate_14", "trend", "streak", "absences_30", "late_30"]
FEATURE_LABELS = {
    "rate_30": "Attendance over the last 30 days", "rate_14": "Attendance over the last 14 days",
    "trend": "Recent change in attendance", "streak": "Consecutive recent absences",
    "absences_30": "Absences in the last 30 days", "late_30": "Late arrivals in the last 30 days",
}


def _rate(records: list[tuple[date, str]], start: date, end: date) -> float | None:
    sel = [ATTENDED.get(s, 0.0) for dt, s in records if start <= dt < end]
    return sum(sel) / len(sel) if sel else None


def features_at(records: list[tuple[date, str]], as_of: date) -> dict:
    """Features using only records strictly before `as_of`."""
    r30 = _rate(records, as_of - timedelta(days=30), as_of)
    r14 = _rate(records, as_of - timedelta(days=14), as_of)
    prev = _rate(records, as_of - timedelta(days=28), as_of - timedelta(days=14))
    past = sorted((x for x in records if x[0] < as_of), reverse=True)
    streak = 0
    for _, s in past:
        if s in ("absent",):
            streak += 1
        else:
            break
    last30 = [s for dt, s in past if dt >= as_of - timedelta(days=30)]
    return {"rate_30": 1.0 if r30 is None else r30, "rate_14": 1.0 if r14 is None else r14,
            "trend": 0.0 if (r14 is None or prev is None) else r14 - prev, "streak": float(streak),
            "absences_30": float(sum(1 for s in last30 if s == "absent")),
            "late_30": float(sum(1 for s in last30 if s == "late"))}


def heuristic_score(f: dict) -> tuple[float, dict]:
    contrib = {
        "rate_30": 1.2 * (1 - f["rate_30"]), "rate_14": 0.0, "trend": 0.5 * max(0.0, -f["trend"]),
        "streak": 0.1 * min(f["streak"], 3), "absences_30": 0.0, "late_30": 0.02 * min(f["late_30"], 10),
    }
    return min(1.0, sum(contrib.values())), contrib


def risk_level(score: float) -> str:
    return "high" if score >= 0.6 else "medium" if score >= 0.3 else "low"


def build_training_set(history: dict[uuid.UUID, list[tuple[date, str]]], today: date):
    X, y = [], []
    for recs in history.values():
        if len(recs) < 20:
            continue
        first = min(r[0] for r in recs)
        t = first + timedelta(days=30)
        while t + timedelta(days=HORIZON) <= today:
            future_abs = sum(1 for dt, s in recs if t <= dt < t + timedelta(days=HORIZON) and s == "absent")
            X.append([features_at(recs, t)[k] for k in FEATURES])
            y.append(1 if future_abs >= 2 else 0)
            t += timedelta(days=7)
    return X, y


def train_model(X, y):
    """Logistic regression if there is enough varied data; returns (model, scaler_stats, metrics) or None."""
    if len(X) < 200 or len(set(y)) < 2 or min(sum(y), len(y) - sum(y)) < 20:
        return None
    try:
        import numpy as np
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import roc_auc_score
        from sklearn.model_selection import train_test_split
    except ImportError:  # pragma: no cover
        return None
    A = np.array(X)
    mean, std = A.mean(axis=0), A.std(axis=0)
    std[std == 0] = 1.0
    Z = (A - mean) / std
    Ztr, Zte, ytr, yte = train_test_split(Z, np.array(y), test_size=0.25, random_state=7, stratify=y)
    m = LogisticRegression(max_iter=500, class_weight="balanced").fit(Ztr, ytr)
    auc = float(roc_auc_score(yte, m.predict_proba(Zte)[:, 1]))
    m = LogisticRegression(max_iter=500, class_weight="balanced").fit(Z, y)
    return m, (mean, std), {"auc_holdout": round(auc, 3), "rows": len(X), "positive_rate": round(sum(y) / len(y), 3)}


def model_score(model, stats, f: dict) -> tuple[float, dict]:
    import numpy as np

    mean, std = stats
    z = (np.array([f[k] for k in FEATURES]) - mean) / std
    p = float(model.predict_proba(z.reshape(1, -1))[0, 1])
    contrib = {k: float(c * zi) for k, c, zi in zip(FEATURES, model.coef_[0], z)}
    return p, contrib


def top_factors(f: dict, contrib: dict, n: int = 3) -> list[dict]:
    ranked = sorted(contrib.items(), key=lambda kv: -kv[1])
    out = []
    for k, c in ranked:
        if c <= 0 or len(out) >= n:
            continue
        v = f[k]
        shown = f"{v * 100:.0f}%" if k.startswith("rate") else f"{v * 100:+.0f} points" if k == "trend" else f"{v:.0f}"
        out.append({"factor": k, "label": FEATURE_LABELS[k], "value": shown, "weight": round(c, 3)})
    return out


# ------------------------------------------------------------------ class / academic analysis


async def academic_analysis(db: AsyncSession, exam_id: uuid.UUID, section_ids: list[uuid.UUID] | None) -> dict:
    exam = await db.get(Exam, exam_id)
    q = (select(Subject.name, ExamSubject.pass_marks, ExamSubject.max_marks, ExamMark.marks_obtained, ExamMark.is_absent,
                Enrollment.section_id, Section.name, Enrollment.id)
         .join(ExamSubject, ExamSubject.id == ExamMark.exam_subject_id).join(Subject, Subject.id == ExamSubject.subject_id)
         .join(Enrollment, Enrollment.id == ExamMark.enrollment_id).join(Section, Section.id == Enrollment.section_id)
         .where(ExamSubject.exam_id == exam_id))
    if section_ids is not None:
        q = q.where(Enrollment.section_id.in_(section_ids))
    rows = (await db.execute(q)).all()
    by_subject: dict = defaultdict(list)
    by_section: dict = defaultdict(list)
    student_tot: dict = defaultdict(lambda: [0.0, 0.0])
    for sname, passm, mx, got, absent, secid, secname, enr in rows:
        if absent or got is None:
            continue
        p = float(got) * 100 / float(mx)
        by_subject[sname].append((p, got, passm))
        by_section[secname].append(p)
        student_tot[enr][0] += float(got)
        student_tot[enr][1] += float(mx)
    subjects = []
    for sname, items in by_subject.items():
        ps = [i[0] for i in items]
        passed = [1 for _, got, pm in items if pm is None or float(got) >= float(pm)]
        subjects.append({"subject": sname, "students": len(items), "average": round(statistics.mean(ps), 1),
                         "highest": round(max(ps), 1), "lowest": round(min(ps), 1), "pass_percentage": pct(len(passed), len(items))})
    subjects.sort(key=lambda s: s["average"])
    sections = sorted(({"section": n, "average": round(statistics.mean(v), 1), "students": len(v)} for n, v in by_section.items()),
                      key=lambda s: -s["average"])
    low = sum(1 for g, m in student_tot.values() if m and g * 100 / m < 40)
    notes = []
    if subjects:
        w, b = subjects[0], subjects[-1]
        notes.append(f"{w['subject']} is the weakest subject (average {w['average']}%) and {b['subject']} the strongest ({b['average']}%).")
    if len(sections) >= 2:
        notes.append(f"Section {sections[0]['section']} leads with {sections[0]['average']}% while "
                     f"{sections[-1]['section']} is at {sections[-1]['average']}%.")
    if low:
        notes.append(f"{low} student(s) scored below 40% overall and may need extra support.")
    if not rows:
        notes.append("No marks have been entered for this exam yet.")
    return {"exam_id": exam_id, "exam": exam.name if exam else None, "subjects": subjects, "sections": sections,
            "students_below_40_percent": low, "narrative": " ".join(notes)}


# ------------------------------------------------------------------ finance


async def finance_insights(db: AsyncSession, today: date | None = None) -> dict:
    today = today or date.today()
    start = (today.replace(day=1) - timedelta(days=150)).replace(day=1)
    pay = defaultdict(float)
    for dt, amt in (await db.execute(select(FeePayment.payment_date, FeePayment.amount).where(
            FeePayment.payment_date >= start, FeePayment.status.in_(["received", "cleared"])))).all():
        pay[dt.strftime("%Y-%m")] += d(amt)
    months = sorted(pay)
    collection_trend = [{"month": m, "collected": round(pay[m], 2)} for m in months]
    invs = (await db.execute(select(FeeInvoice).where(FeeInvoice.status != "cancelled"))).scalars().all()
    due_so_far = [i for i in invs if i.due_date <= today]
    billed = sum(d(i.total_amount) for i in due_so_far)
    collected = sum(d(i.paid_amount) for i in due_so_far)
    overdue = [i for i in invs if i.status in ("overdue", "partial", "pending") and i.due_date < today and balance(i) > 0]
    ageing = {"0-30": 0.0, "31-60": 0.0, "60+": 0.0}
    for i in overdue:
        age = (today - i.due_date).days
        ageing["0-30" if age <= 30 else "31-60" if age <= 60 else "60+"] += balance(i)
    # students at risk: oldest overdue > 30 days
    at_risk = defaultdict(float)
    for i in overdue:
        if (today - i.due_date).days > 30:
            at_risk[i.enrollment_id] += balance(i)
    names = {}
    if at_risk:
        for eid, fn, ln in (await db.execute(select(Enrollment.id, Student.first_name, Student.last_name).join(
                Student, Student.id == Enrollment.student_id).where(Enrollment.id.in_(list(at_risk))))).all():
            names[eid] = f"{fn} {ln}"
    risks = sorted(({"student": names.get(e), "overdue_amount": round(a, 2)} for e, a in at_risk.items()),
                   key=lambda r: -r["overdue_amount"])[:10]
    # expense anomalies
    exp_rows = (await db.execute(select(Expense.category_id, Expense.expense_date, Expense.amount, Expense.description).where(
        Expense.status == "approved", Expense.expense_date >= start))).all()
    cat_names = {i: n for i, n in (await db.execute(select(ExpenseCategory.id, ExpenseCategory.name))).all()}
    monthly: dict = defaultdict(lambda: defaultdict(float))
    single: dict = defaultdict(list)
    for cat, dt, amt, desc in exp_rows:
        monthly[cat][dt.strftime("%Y-%m")] += d(amt)
        single[cat].append((d(amt), dt, desc))
    anomalies = []
    cur = today.strftime("%Y-%m")
    for cat, mm in monthly.items():
        prior = [v for m, v in mm.items() if m != cur]
        if len(prior) >= 3 and cur in mm:
            mean, sd = statistics.mean(prior), statistics.pstdev(prior)
            if mm[cur] > mean + 2 * max(sd, mean * 0.1):
                anomalies.append({"type": "monthly_spike", "category": cat_names.get(cat), "this_month": round(mm[cur], 2),
                                  "usual": round(mean, 2)})
        amts = [a for a, _, _ in single[cat]]
        if len(amts) >= 5:
            med = statistics.median(amts)
            for a, dt, desc in single[cat]:
                if med > 0 and a > 3 * med and a == max(amts):
                    anomalies.append({"type": "large_expense", "category": cat_names.get(cat), "amount": a,
                                      "date": dt, "description": desc, "usual_median": round(med, 2)})
    recent = [pay[m] for m in months if m != cur][-3:]
    next_due = sum(balance(i) for i in invs if today <= i.due_date <= today + timedelta(days=30) and i.status != "paid")
    rate = (collected / billed) if billed else 0.0
    forecast = {"based_on_last_months": round(statistics.mean(recent), 2) if recent else None,
                "expected_from_invoices_due_next_30_days": round(next_due * rate, 2), "collection_rate_used": round(rate, 3)}
    notes = []
    if billed:
        notes.append(f"{rate * 100:.0f}% of fees due so far have been collected (Rs {collected:,.0f} of Rs {billed:,.0f}).")
    if ageing["60+"] > 0:
        notes.append(f"Rs {ageing['60+']:,.0f} is more than 60 days overdue.")
    if len(recent) >= 2 and recent[-1] < recent[-2] * 0.8:
        notes.append("Last month's collections fell by more than 20% compared with the month before.")
    for a in anomalies[:2]:
        notes.append(f"Unusual spending in {a['category']}.")
    return {"collection_trend": collection_trend, "collection_rate": round(rate, 3), "ageing": {k: round(v, 2) for k, v in ageing.items()},
            "students_at_overdue_risk": risks, "expense_anomalies": anomalies, "forecast": forecast, "narrative": " ".join(notes)}
