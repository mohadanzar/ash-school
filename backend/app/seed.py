"""Idempotent seed data: permissions, roles, grades, subjects, grading scheme, categories."""
from datetime import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.permission_codes import (
    PERMISSIONS,
    ROLE_PERMISSIONS,
    SYSTEM_ROLE_DESCRIPTIONS,
)
from app.core.security import hash_password
from app.modules.academics.models import ExamType, GradingScheme, GradingSchemeBand, Period
from app.modules.activities.models import ActivityCategory, Sport
from app.modules.administration.models import (
    Grade,
    GradeSubject,
    Permission,
    Role,
    RolePermission,
    SchoolProfile,
    Subject,
    User,
    UserRole,
)
from app.modules.finance.models import ExpenseCategory, FeeCategory

GRADES = [
    ("LKG", 1, 3.0),
    ("UKG", 2, 4.0),
    ("Grade 1", 3, 5.0),
    ("Grade 2", 4, 6.0),
    ("Grade 3", 5, 7.0),
    ("Grade 4", 6, 8.0),
    ("Grade 5", 7, 9.0),
]

# code, name, type, periods per week
SUBJECTS = [
    ("URD", "Urdu", "language", 5),
    ("TAM", "Tamil", "language", 5),
    ("ENG", "English", "language", 6),
    ("MAT", "Maths", "core", 6),
    ("EVS", "EVS", "core", 4),
    ("SCI", "Science", "core", 4),
    ("MOR", "Moral Instruction / Humanity", "core", 2),
]
NO_SCIENCE = {"LKG", "UKG"}

BANDS = [
    ("A1", 91, 100, 10, "Outstanding"),
    ("A2", 81, 90.99, 9, "Excellent"),
    ("B1", 71, 80.99, 8, "Very good"),
    ("B2", 61, 70.99, 7, "Good"),
    ("C1", 51, 60.99, 6, "Above average"),
    ("C2", 41, 50.99, 5, "Average"),
    ("D", 33, 40.99, 4, "Needs improvement"),
    ("E", 0, 32.99, 0, "Needs much improvement"),
]

PERIODS = [
    ("Period 1", time(9, 0), time(9, 40), "class"),
    ("Period 2", time(9, 40), time(10, 20), "class"),
    ("Break", time(10, 20), time(10, 35), "break"),
    ("Period 3", time(10, 35), time(11, 15), "class"),
    ("Period 4", time(11, 15), time(11, 55), "class"),
    ("Lunch", time(11, 55), time(12, 35), "lunch"),
    ("Period 5", time(12, 35), time(13, 15), "class"),
    ("Period 6", time(13, 15), time(13, 55), "class"),
]


async def seed_reference_data(db: AsyncSession) -> None:
    # permissions
    existing = {c for (c,) in (await db.execute(select(Permission.code))).all()}
    for module, codes in PERMISSIONS.items():
        for code in codes:
            if code not in existing:
                db.add(Permission(code=code, module=module))
    await db.flush()
    perm_ids = {p.code: p.id for p in (await db.execute(select(Permission))).scalars()}

    # roles + default role permissions (only filled for new roles, so admin edits survive reseeding)
    roles = {r.name: r for r in (await db.execute(select(Role))).scalars()}
    for name, codes in ROLE_PERMISSIONS.items():
        if name in roles:
            continue
        role = Role(name=name, description=SYSTEM_ROLE_DESCRIPTIONS.get(name), is_system=True)
        db.add(role)
        await db.flush()
        roles[name] = role
        for code in dict.fromkeys(codes):
            db.add(RolePermission(role_id=role.id, permission_id=perm_ids[code]))

    # grades
    if not (await db.execute(select(Grade.id).limit(1))).first():
        for name, order, age in GRADES:
            db.add(Grade(name=name, level_order=order, min_age_years=age))
        await db.flush()

    # subjects + grade mapping
    if not (await db.execute(select(Subject.id).limit(1))).first():
        for code, name, stype, _ in SUBJECTS:
            db.add(Subject(code=code, name=name, subject_type=stype))
        await db.flush()
        subj = {s.code: s for s in (await db.execute(select(Subject))).scalars()}
        grades = (await db.execute(select(Grade))).scalars().all()
        for g in grades:
            for code, _, _, ppw in SUBJECTS:
                if code == "SCI" and g.name in NO_SCIENCE:
                    continue
                db.add(
                    GradeSubject(
                        grade_id=g.id, subject_id=subj[code].id, periods_per_week=ppw, max_marks=100
                    )
                )

    # grading scheme
    if not (await db.execute(select(GradingScheme.id).limit(1))).first():
        scheme = GradingScheme(name="Standard (A1 to E)", is_default=True)
        db.add(scheme)
        await db.flush()
        for code, lo, hi, gp, desc in BANDS:
            db.add(
                GradingSchemeBand(
                    grading_scheme_id=scheme.id,
                    grade_code=code,
                    min_percent=lo,
                    max_percent=hi,
                    grade_point=gp,
                    description=desc,
                )
            )

    if not (await db.execute(select(ExamType.id).limit(1))).first():
        for i, name in enumerate(["Unit Test 1", "Term 1", "Unit Test 2", "Term 2", "Annual"], 1):
            db.add(ExamType(name=name, sort_order=i))

    if not (await db.execute(select(Period.id).limit(1))).first():
        for i, (name, start, end, ptype) in enumerate(PERIODS, 1):
            db.add(Period(name=name, start_time=start, end_time=end, period_type=ptype, sort_order=i))

    if not (await db.execute(select(FeeCategory.id).limit(1))).first():
        for name, recurring in [
            ("Tuition", True), ("Admission", False), ("Annual", False),
            ("Books", False), ("Uniform", False), ("Activity", False), ("Exam", False),
        ]:
            db.add(FeeCategory(name=name, is_recurring=recurring))

    if not (await db.execute(select(ExpenseCategory.id).limit(1))).first():
        for name in [
            "Salaries", "Utilities", "Maintenance", "Stationery", "Events",
            "Sports Equipment", "Lab Supplies", "Transport",
        ]:
            db.add(ExpenseCategory(name=name))

    if not (await db.execute(select(ActivityCategory.id).limit(1))).first():
        for code, name in [
            ("SPORTS", "Sports"), ("SCIENCE", "Science"), ("ARTS", "Arts"),
            ("CULTURAL", "Cultural"), ("COMPETITION", "Academic Competition"),
        ]:
            db.add(ActivityCategory(code=code, name=name))

    if not (await db.execute(select(Sport.id).limit(1))).first():
        for name, stype in [
            ("Running", "individual"), ("Relay", "team"), ("Long Jump", "individual"),
            ("Kho-Kho", "team"), ("Football", "team"), ("Throwball", "team"),
        ]:
            db.add(Sport(name=name, sport_type=stype))

    if not await db.get(SchoolProfile, 1):
        db.add(SchoolProfile(id=1, name="My Primary School", code="SCHOOL001", city="Chennai",
                             state="Tamil Nadu", country="India"))
    await db.flush()


async def seed_super_admin(db: AsyncSession) -> User:
    user = (
        await db.execute(select(User).where(User.email == settings.admin_email))
    ).scalar_one_or_none()
    if user:
        return user
    user = User(
        email=settings.admin_email,
        password_hash=hash_password(settings.admin_password),
        full_name="System Administrator",
        user_type="staff",
    )
    db.add(user)
    await db.flush()
    role = (await db.execute(select(Role).where(Role.name == "super_admin"))).scalar_one()
    db.add(UserRole(user_id=user.id, role_id=role.id))
    await db.flush()
    return user
