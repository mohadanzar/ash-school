"""Direct-to-database test data helpers, so a module's tests do not depend on other modules' routers.

Usage inside a test:

    async with SessionLocal() as db:
        year = await make_year(db)
        section = await make_section(db, year, "Grade 1", "A")
        teacher, tuser = await make_teacher(db, "Asha", grades=["Grade 1"], coordinator_of=section)
        student, enr = await make_student(db, year, section, "Ravi")
        guardian, guser = await make_guardian(db, student, "parent1@school.local")
        await db.commit()
    headers = await login_headers(client, "asha@school.local", "Teach@1234")
"""
import itertools
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.administration.models import (
    AcademicYear,
    Grade,
    Role,
    Section,
    Staff,
    Subject,
    User,
    UserRole,
)
from app.modules.students.models import Enrollment, Guardian, Student, StudentGuardian
from app.modules.teachers.models import (
    Teacher,
    TeacherGradeEligibility,
    TeachingAssignment,
)

_counter = itertools.count(1)


async def login_headers(client, identifier: str, password: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _role(db: AsyncSession, name: str) -> Role:
    return (await db.execute(select(Role).where(Role.name == name))).scalar_one()


async def make_year(db: AsyncSession, name: str = "2026-27", current: bool = True) -> AcademicYear:
    start = int(name[:4])
    year = AcademicYear(
        name=name, start_date=date(start, 6, 1), end_date=date(start + 1, 4, 30),
        is_current=current, status="active" if current else "upcoming",
    )
    db.add(year)
    await db.flush()
    return year


async def grade(db: AsyncSession, name: str) -> Grade:
    return (await db.execute(select(Grade).where(Grade.name == name))).scalar_one()


async def subject(db: AsyncSession, code: str) -> Subject:
    return (await db.execute(select(Subject).where(Subject.code == code))).scalar_one()


async def make_section(
    db: AsyncSession, year: AcademicYear, grade_name: str = "Grade 1", name: str = "A", capacity: int = 30
) -> Section:
    g = await grade(db, grade_name)
    section = Section(academic_year_id=year.id, grade_id=g.id, name=name, capacity=capacity)
    db.add(section)
    await db.flush()
    return section


async def make_teacher(
    db: AsyncSession,
    first: str = "Asha",
    grades: list[str] | None = None,
    coordinator_of: Section | None = None,
    password: str = "Teach@1234",
    category: str = "subject_teacher",
) -> tuple[Teacher, User]:
    """Creates user (email <first>@school.local, lower case) + staff + teacher. Role 'teacher' is implicit."""
    n = next(_counter)
    user = User(
        email=f"{first.lower()}{n}@school.local" if n > 1 else f"{first.lower()}@school.local",
        password_hash=hash_password(password),
        full_name=f"{first} Teacher",
        user_type="staff",
    )
    db.add(user)
    await db.flush()
    staff = Staff(
        user_id=user.id, employee_code=f"EMP{n:04d}", first_name=first, last_name="Teacher",
        phone=f"90000{n:05d}", staff_type="teaching", joining_date=date(2024, 6, 1),
    )
    db.add(staff)
    await db.flush()
    teacher = Teacher(staff_id=staff.id, teacher_category=category)
    db.add(teacher)
    await db.flush()
    for gname in grades or []:
        db.add(TeacherGradeEligibility(teacher_id=teacher.id, grade_id=(await grade(db, gname)).id))
    if coordinator_of is not None:
        coordinator_of.coordinator_teacher_id = teacher.id
    await db.flush()
    return teacher, user


async def assign_teacher(
    db: AsyncSession, year: AcademicYear, section: Section, subject_code: str, teacher: Teacher
) -> TeachingAssignment:
    ta = TeachingAssignment(
        academic_year_id=year.id, section_id=section.id,
        subject_id=(await subject(db, subject_code)).id, teacher_id=teacher.id,
    )
    db.add(ta)
    await db.flush()
    return ta


async def make_staff_user(
    db: AsyncSession, role_name: str, email: str, password: str = "Staff@1234"
) -> User:
    """A non-teaching staff login with one role (admin_staff, accountant, principal...)."""
    n = next(_counter)
    user = User(email=email, password_hash=hash_password(password), full_name=email.split("@")[0],
                user_type="staff")
    db.add(user)
    await db.flush()
    db.add(UserRole(user_id=user.id, role_id=(await _role(db, role_name)).id))
    db.add(Staff(user_id=user.id, employee_code=f"EMP{n:04d}", first_name=email.split("@")[0],
                 last_name="Staff", phone=f"91000{n:05d}", staff_type="admin",
                 joining_date=date(2024, 6, 1)))
    await db.flush()
    return user


async def make_student(
    db: AsyncSession, year: AcademicYear, section: Section, first: str = "Ravi", roll: int | None = None
) -> tuple[Student, Enrollment]:
    n = next(_counter)
    student = Student(
        admission_number=f"ADM{n:05d}", first_name=first, last_name="Kumar", gender="male",
        date_of_birth=date(2020, 1, 1), admission_date=date(2026, 6, 1),
    )
    db.add(student)
    await db.flush()
    enr = Enrollment(
        student_id=student.id, academic_year_id=year.id, section_id=section.id,
        roll_number=roll or n, enrolled_on=date(2026, 6, 1),
    )
    db.add(enr)
    await db.flush()
    return student, enr


async def make_guardian(
    db: AsyncSession, student: Student, email: str, password: str = "Parent@123",
    primary: bool = True, phone: str | None = None,
) -> tuple[Guardian, User]:
    """Guardian with a parent login, linked to the student."""
    n = next(_counter)
    user = User(email=email, password_hash=hash_password(password), full_name=f"Parent {n}",
                user_type="guardian")
    db.add(user)
    await db.flush()
    db.add(UserRole(user_id=user.id, role_id=(await _role(db, "parent")).id))
    g = Guardian(user_id=user.id, first_name="Parent", last_name=str(n), phone=phone or f"98000{n:05d}",
                 email=email)
    db.add(g)
    await db.flush()
    db.add(StudentGuardian(student_id=student.id, guardian_id=g.id, relationship="father",
                           is_primary=primary, has_fee_responsibility=primary))
    await db.flush()
    return g, user
