"""Sample data for local use: one academic year, every grade, teachers, students, parents, timetable,
attendance, fees, a published exam, holidays. Safe to run twice (it does nothing if students already exist)."""
import random
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.academics.exams import grade_for
from app.modules.academics.models import (
    AttendanceRecord,
    AttendanceSubmission,
    Exam,
    ExamMark,
    ExamSubject,
    ExamType,
    GradingScheme,
    GradingSchemeBand,
    Period,
    TimetableEntry,
)
from app.modules.administration.accounts import next_code
from app.modules.administration.models import (
    AcademicYear,
    Grade,
    GradeSubject,
    Role,
    Section,
    Staff,
    Subject,
    User,
    UserRole,
)
from app.modules.communication.models import Announcement, Holiday
from app.modules.finance.common import refresh_status
from app.modules.finance.invoices import concession_for, select_items
from app.modules.finance.models import (
    Expense,
    ExpenseCategory,
    FeeCategory,
    FeeInvoice,
    FeeInvoiceItem,
    FeePayment,
    FeeStructure,
    FeeStructureItem,
    Receipt,
    StudentFeeAssignment,
)
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.teachers.models import Teacher, TeacherGradeEligibility, TeachingAssignment

BOYS = ["Aarav", "Vihaan", "Arjun", "Ayaan", "Ishaan", "Kabir", "Rohan", "Zayan", "Imran", "Karthik", "Naveen", "Sanjay"]
GIRLS = ["Aanya", "Diya", "Fatima", "Ira", "Meera", "Priya", "Saanvi", "Zoya", "Ananya", "Kavya", "Lakshmi", "Nisha"]
LAST = ["Khan", "Kumar", "Sharma", "Iyer", "Rao", "Ahmed", "Nair", "Pillai", "Reddy", "Shaikh"]
TEACHERS = ["Asha", "Bala", "Chitra", "Deepa", "Farah", "Gopal", "Hema", "Irfan", "Jaya", "Kiran", "Lata", "Mohan", "Nila"]
PER_SECTION = 8


def _school_days(end: date, n: int) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.isoweekday() != 7:
            out.append(d)
        d -= timedelta(days=1)
    return out


async def seed_demo_data(db: AsyncSession) -> list[str]:
    if (await db.execute(select(Student.id).limit(1))).first():
        return ["Demo data skipped: students already exist."]
    rng = random.Random(42)
    today = date.today()
    start_year = today.year if today.month >= 6 else today.year - 1
    year = AcademicYear(name=f"{start_year}-{str(start_year + 1)[2:]}", start_date=date(start_year, 6, 1),
                        end_date=date(start_year + 1, 4, 30), is_current=True, status="active")
    db.add(year)
    await db.flush()
    grades = (await db.execute(select(Grade).order_by(Grade.level_order))).scalars().all()
    subjects = {s.code: s for s in (await db.execute(select(Subject))).scalars()}
    gs = {}
    for g in grades:
        gs[g.id] = (await db.execute(select(GradeSubject, Subject.code).join(Subject, Subject.id == GradeSubject.subject_id).where(GradeSubject.grade_id == g.id))).all()

    # teachers: one coordinator per section + language teachers
    role_pw = hash_password("Teach@1234")
    sections: list[Section] = []
    for g in grades:
        for name in (["A", "B"] if g.level_order <= 3 else ["A"]):
            s = Section(academic_year_id=year.id, grade_id=g.id, name=name, capacity=30)
            db.add(s)
            sections.append(s)
    await db.flush()
    teachers: list[tuple[Teacher, User]] = []
    for i, first in enumerate(TEACHERS[: len(sections) + 3]):
        u = User(email=f"{first.lower()}@demo.school.local", password_hash=role_pw, full_name=f"{first} Teacher", user_type="staff")
        db.add(u)
        await db.flush()
        st = Staff(user_id=u.id, employee_code=f"EMP{i + 1:04d}", first_name=first, last_name="Teacher", phone=f"90000{i + 1:05d}",
                   staff_type="teaching", joining_date=date(2023, 6, 1))
        db.add(st)
        await db.flush()
        t = Teacher(staff_id=st.id, teacher_category="subject_teacher", highest_qualification="B.Ed", experience_years=3 + i)
        db.add(t)
        await db.flush()
        for g in grades:
            db.add(TeacherGradeEligibility(teacher_id=t.id, grade_id=g.id, is_primary=False))
        teachers.append((t, u))
    await db.flush()
    coordinators = teachers[: len(sections)]
    lang_urdu, lang_tamil = teachers[len(sections)][0], teachers[len(sections) + 1][0]
    for sec, (t, _) in zip(sections, coordinators):
        sec.coordinator_teacher_id = t.id
    await db.flush()
    for sec, (t, _) in zip(sections, coordinators):
        for gsub, code in gs[sec.grade_id]:
            owner = lang_urdu if code == "URD" else lang_tamil if code == "TAM" else t
            db.add(TeachingAssignment(academic_year_id=year.id, section_id=sec.id, subject_id=gsub.subject_id, teacher_id=owner.id))
    await db.flush()

    # timetable (greedy, no teacher clashes)
    periods = (await db.execute(select(Period).where(Period.period_type == "class").order_by(Period.sort_order))).scalars().all()
    busy: set = set()
    owners = {(a.section_id, a.subject_id): a.teacher_id for a in (await db.execute(select(TeachingAssignment))).scalars()}
    for sec in sections:
        quota = {gsub.subject_id: (gsub.periods_per_week or 4) for gsub, _ in gs[sec.grade_id]}
        for day in range(1, 7):
            for p in periods:
                for sid in sorted(quota, key=lambda k: -quota[k]):
                    t = owners[(sec.id, sid)]
                    if quota[sid] > 0 and (t, day, p.id) not in busy:
                        busy.add((t, day, p.id))
                        quota[sid] -= 1
                        db.add(TimetableEntry(academic_year_id=year.id, section_id=sec.id, day_of_week=day, period_id=p.id, subject_id=sid, teacher_id=t))
                        break
    await db.flush()

    # students and parents
    parent_role = (await db.execute(select(Role).where(Role.name == "parent"))).scalar_one()
    parent_pw = hash_password("Parent@123")
    n_students = 0
    enrollments: dict = {}
    for sec in sections:
        grade = next(g for g in grades if g.id == sec.grade_id)
        for roll in range(1, PER_SECTION + 1):
            male = rng.random() < 0.5
            first = rng.choice(BOYS if male else GIRLS)
            last = rng.choice(LAST)
            n_students += 1
            age_years = 3 + grade.level_order - 1 + 0.5
            dob = date(start_year - int(age_years), rng.randint(1, 12), rng.randint(1, 28))
            stu = Student(admission_number=f"ADM{start_year}-{n_students:04d}", first_name=first, last_name=last, gender="male" if male else "female",
                          date_of_birth=dob, admission_date=date(start_year, 6, 1))
            db.add(stu)
            await db.flush()
            enr = Enrollment(student_id=stu.id, academic_year_id=year.id, section_id=sec.id, roll_number=roll, enrolled_on=date(start_year, 6, 1))
            db.add(enr)
            pu = User(email=f"parent{n_students}@demo.school.local", password_hash=parent_pw, full_name=f"Mr. {last}", user_type="guardian")
            db.add(pu)
            await db.flush()
            db.add(UserRole(user_id=pu.id, role_id=parent_role.id))
            g = Guardian(user_id=pu.id, first_name="Mr.", last_name=last, phone=f"98{n_students:08d}", email=pu.email)
            db.add(g)
            await db.flush()
            db.add(StudentGuardian(student_id=stu.id, guardian_id=g.id, relationship="father", is_primary=True, has_fee_responsibility=True))
            await db.flush()
            enrollments[enr.id] = (enr, sec, stu, pu)

    # attendance for the last 25 school days
    coord_user = {sec.id: u for sec, (_, u) in zip(sections, coordinators)}
    days = _school_days(today - timedelta(days=1), 25)
    flaky = set(rng.sample(list(enrollments), 5))
    for sec in sections:
        for d in days:
            db.add(AttendanceSubmission(section_id=sec.id, attendance_date=d, submitted_by=coord_user[sec.id].id))
    for eid, (enr, sec, stu, _) in enrollments.items():
        for d in days:
            p_abs = 0.35 if eid in flaky else 0.05
            r = rng.random()
            status = "absent" if r < p_abs else "late" if r < p_abs + 0.03 else "present"
            db.add(AttendanceRecord(enrollment_id=eid, attendance_date=d, status=status, marked_by=coord_user[sec.id].id))
    await db.flush()

    # exam with marks
    et = (await db.execute(select(ExamType).order_by(ExamType.sort_order).limit(1))).scalar_one()
    scheme = (await db.execute(select(GradingScheme).where(GradingScheme.is_default.is_(True)))).scalar_one()
    bands = [(float(b.min_percent), b.grade_code) for b in (await db.execute(
        select(GradingSchemeBand).where(GradingSchemeBand.grading_scheme_id == scheme.id).order_by(GradingSchemeBand.min_percent.desc()))).scalars()]
    for g in grades:
        ex = Exam(academic_year_id=year.id, exam_type_id=et.id, grade_id=g.id, name="Term 1", start_date=date(start_year, 9, 15), end_date=date(start_year, 9, 25),
                  grading_scheme_id=scheme.id, status="published", published_at=datetime(start_year, 10, 5, tzinfo=timezone.utc))
        db.add(ex)
        await db.flush()
        ess = []
        for gsub, code in gs[g.id]:
            es = ExamSubject(exam_id=ex.id, subject_id=gsub.subject_id, max_marks=100, pass_marks=35)
            db.add(es)
            ess.append(es)
        await db.flush()
        for eid, (enr, sec, stu, _) in enrollments.items():
            if sec.grade_id != g.id:
                continue
            ability = rng.gauss(72, 14)
            for es in ess:
                m = max(5, min(100, round(rng.gauss(ability, 9))))
                db.add(ExamMark(exam_subject_id=es.id, enrollment_id=eid, marks_obtained=m, grade_code=grade_for(bands, m), entered_by=coord_user[sec.id].id))
    await db.flush()

    # fees: structure per grade, assignment, invoices Jun..Dec, payments
    cat = {c.name: c for c in (await db.execute(select(FeeCategory))).scalars()}
    tuition = cat.get("Tuition Fee") or next(iter(cat.values()))
    other = [c for n, c in cat.items() if c.id != tuition.id][:2]
    structs = {}
    for g in grades:
        s = FeeStructure(academic_year_id=year.id, grade_id=g.id, name=f"{g.name} fees")
        db.add(s)
        await db.flush()
        db.add(FeeStructureItem(fee_structure_id=s.id, fee_category_id=tuition.id, amount=1500 + 100 * g.level_order, frequency="monthly", due_day=10))
        if other:
            db.add(FeeStructureItem(fee_structure_id=s.id, fee_category_id=other[0].id, amount=2000, frequency="annual"))
        structs[g.id] = s
    await db.flush()
    items = {sid: (await db.execute(select(FeeStructureItem).where(FeeStructureItem.fee_structure_id == s.id))).scalars().all() for sid, s in structs.items()}
    names = {c.id: c.name for c in cat.values()}
    admin_user = (await db.execute(select(User).where(User.email == "admin@school.local"))).scalar_one_or_none() or coordinators[0][1]
    months = [(start_year, m) for m in range(6, 13) if date(start_year, m, 1) <= today]
    n_inv = n_pay = 0
    for eid, (enr, sec, stu, _) in enrollments.items():
        con = StudentFeeAssignment(enrollment_id=eid, fee_structure_id=structs[sec.grade_id].id)
        if rng.random() < 0.1:
            con.concession_amount, con.concession_reason, con.approved_by = 200, "Staff ward", admin_user.id
        db.add(con)
        defaulter = rng.random() < 0.25
        for y, m in months:
            chosen = select_items(items[sec.grade_id], year.start_date.month, y, m)
            if not chosen:
                continue
            lines = [(i.fee_category_id, float(i.amount)) for i in chosen]
            discount = concession_for(con, None, lines)
            sub = sum(a for _, a in lines)
            due = date(y, m, 10)
            inv = FeeInvoice(invoice_number=await next_code(db, f"INV{y}-", FeeInvoice.invoice_number, 5), enrollment_id=eid,
                             billing_period=f"{y}-{m:02d}", issue_date=date(y, m, 1), due_date=due, subtotal=sub, concession_total=discount,
                             fine_amount=0, total_amount=sub - discount, paid_amount=0)
            db.add(inv)
            await db.flush()
            for cid, amt in lines:
                db.add(FeeInvoiceItem(invoice_id=inv.id, fee_category_id=cid, description=names[cid], amount=amt))
            n_inv += 1
            late_months = (today.year, today.month) >= (y, m + 1 if m < 12 else 13) if False else (y * 12 + m) >= (today.year * 12 + today.month - 2)
            if defaulter and late_months:
                refresh_status(inv)
                continue
            paid = float(inv.total_amount) if rng.random() < 0.85 or not late_months else float(inv.total_amount) / 2
            pay_day = min(due + timedelta(days=rng.randint(-3, 6)), today)
            mode = rng.choice(["cash", "upi", "cash"])
            p = FeePayment(invoice_id=inv.id, amount=paid, payment_date=pay_day, payment_mode=mode,
                           reference_number=None if mode == "cash" else f"UTR{rng.randint(10**9, 10**10 - 1)}",
                           collected_by=admin_user.id, status="received")
            db.add(p)
            inv.paid_amount = paid
            refresh_status(inv)
            await db.flush()
            db.add(Receipt(receipt_number=await next_code(db, f"RCP{pay_day.year}-", Receipt.receipt_number, 5), payment_id=p.id))
            n_pay += 1
        await db.flush()

    # expenses, holidays, announcements
    exp_cats = (await db.execute(select(ExpenseCategory).limit(3))).scalars().all()
    for i, c in enumerate(exp_cats):
        db.add(Expense(academic_year_id=year.id, category_id=c.id, expense_date=today - timedelta(days=5 + i * 9), amount=1500 + 700 * i,
                       description=f"{c.name} purchase", payment_mode="cash", status="approved", submitted_by=admin_user.id, approved_by=admin_user.id))
    for name, d0 in (("Christmas", date(start_year, 12, 25)), ("Republic Day", date(start_year + 1, 1, 26)), ("Pongal", date(start_year + 1, 1, 14))):
        db.add(Holiday(academic_year_id=year.id, name=name, start_date=d0, end_date=d0, holiday_type="public"))
    ann = Announcement(title="Welcome to the new term", body="We wish all students a joyful term. Please check the app for timetables and updates.",
                       category="general", audience_type="all", status="draft", created_by=admin_user.id)
    db.add(ann)
    await db.flush()
    from app.modules.communication.announcements import deliver
    await deliver(db, ann)
    await db.flush()
    lines = [
        f"Demo data created for {year.name}: {len(sections)} sections, {len(teachers)} teachers, {n_students} students, {n_inv} invoices, {n_pay} payments.",
        "Logins (passwords: teachers Teach@1234, parents Parent@123, admin from .env):",
        f"  teacher (coordinator of {sections[0].name} / {grades[0].name}): {coordinators[0][1].email}",
        "  parent: parent1@demo.school.local",
        f"  admin: {admin_user.email}",
    ]
    return lines
