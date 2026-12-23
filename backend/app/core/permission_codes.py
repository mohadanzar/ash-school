"""Single source of truth for permission codes and the default role -> permission mapping."""

PERMISSIONS: dict[str, list[str]] = {
    "school": ["school:update"],
    "academic_years": ["academic_years:read", "academic_years:create", "academic_years:update"],
    "sections": ["sections:read", "sections:create", "sections:update", "sections:delete"],
    "subjects": ["subjects:read", "subjects:create", "subjects:update", "subjects:delete"],
    "staff": ["staff:read", "staff:create", "staff:update", "staff:delete"],
    "leaves": ["leaves:create", "leaves:approve"],
    "staff_attendance": ["staff_attendance:mark", "staff_attendance:read"],
    "users": ["users:read", "users:create", "users:update"],
    "roles": ["roles:read", "roles:create", "roles:update", "roles:delete", "roles:assign"],
    "audit": ["audit:read"],
    "admissions": [
        "admissions:create", "admissions:read", "admissions:update",
        "admissions:decide", "admissions:admit",
    ],
    "students": [
        "students:read", "students:create", "students:update", "students:delete",
        "students:import", "students:export",
    ],
    "guardians": ["guardians:read", "guardians:create", "guardians:update"],
    "enrollments": ["enrollments:read", "enrollments:create", "enrollments:update"],
    "promotions": ["promotions:run"],
    "teachers": ["teachers:read", "teachers:create", "teachers:update"],
    "teaching": ["teaching:read", "teaching:assign"],
    "attendance": ["attendance:read", "attendance:mark", "attendance:update", "attendance:report"],
    "timetable": ["timetable:read", "timetable:manage"],
    "exams": [
        "exams:read", "exams:create", "exams:update", "exams:publish",
        "exams:unlock", "exams:manage",
    ],
    "marks": ["marks:read", "marks:enter"],
    "results": ["results:read"],
    "grading": ["grading:manage"],
    "report_cards": [
        "report_cards:read", "report_cards:generate", "report_cards:update",
        "report_cards:approve", "report_cards:publish",
    ],
    "assignments": [
        "assignments:read", "assignments:create", "assignments:update", "assignments:grade",
    ],
    "materials": ["materials:read", "materials:create", "materials:update"],
    "announcements": [
        "announcements:read", "announcements:create", "announcements:update",
        "announcements:publish",
    ],
    "holidays": ["holidays:create", "holidays:update"],
    "calendar": ["calendar:manage"],
    "messages": ["messages:use"],
    "activities": [
        "activities:read", "activities:create", "activities:update",
        "activities:register", "activities:manage",
    ],
    "fees": [
        "fees:read", "fees:manage", "fees:invoice", "fees:collect",
        "fees:reverse", "fees:refund", "fees:remind",
    ],
    "receipts": ["receipts:read", "receipts:void"],
    "expenses": [
        "expenses:read", "expenses:create", "expenses:update",
        "expenses:approve", "expenses:manage",
    ],
    "reports": ["reports:view", "reports:view_financial"],
    "dashboard": ["dashboard:admin"],
    "ai": ["ai:read", "ai:review", "ai:manage", "ai:finance", "ai:chat"],
}

ALL_CODES: list[str] = [c for codes in PERMISSIONS.values() for c in codes]


def _only(*prefixes: str, exclude: tuple[str, ...] = ()) -> list[str]:
    out = []
    for c in ALL_CODES:
        if c in exclude:
            continue
        if any(c == p or c.startswith(p) for p in prefixes):
            out.append(c)
    return out


ROLE_PERMISSIONS: dict[str, list[str]] = {
    # super_admin is handled in code (all permissions); listed here for the seed
    "super_admin": ALL_CODES,
    "principal": [c for c in ALL_CODES if c != "school:update"],
    "admin_staff": _only(
        "admissions:", "students:", "guardians:", "enrollments:", "sections:read",
        "academic_years:read", "subjects:read", "announcements:", "holidays:", "calendar:",
        "teachers:read", "staff:read", "timetable:read", "activities:read",
        "attendance:read", "dashboard:admin", "reports:view",
        exclude=("students:delete",),
    ),
    "accountant": _only(
        "fees:", "receipts:", "expenses:", "reports:view_financial", "students:read",
        "guardians:read", "enrollments:read", "sections:read", "academic_years:read",
        "announcements:read", "ai:finance",
    ),
    # every teacher
    "teacher": [
        "students:read", "enrollments:read", "sections:read", "subjects:read",
        "academic_years:read", "attendance:read", "timetable:read", "marks:read",
        "marks:enter", "results:read", "report_cards:read", "assignments:read",
        "assignments:create", "assignments:update", "assignments:grade", "materials:read",
        "materials:create", "materials:update", "announcements:read", "activities:read",
        "activities:register", "messages:use", "guardians:read", "leaves:create",
        "ai:read", "ai:chat", "teachers:read", "exams:read", "teaching:read",
    ],
    # added automatically to the teacher who coordinates a section
    "class_coordinator": [
        "attendance:mark", "report_cards:update", "report_cards:generate",
        "attendance:report", "guardians:read",
    ],
    "specialist": [
        "students:read", "enrollments:read", "sections:read", "timetable:read",
        "announcements:read", "activities:read", "activities:update", "activities:register",
        "materials:read", "materials:create", "messages:use", "ai:chat",
    ],
    "parent": [
        "students:read", "attendance:read", "results:read", "report_cards:read",
        "assignments:read", "materials:read", "fees:read", "receipts:read",
        "announcements:read", "activities:read", "timetable:read", "messages:use",
        "ai:chat", "ai:read", "guardians:read",  # own family only (scoped in the service)
    ],
}

SYSTEM_ROLE_DESCRIPTIONS = {
    "super_admin": "Full access to everything",
    "principal": "Full access except system settings",
    "admin_staff": "Office staff: admissions, students, communication",
    "accountant": "Finance module",
    "teacher": "Every teacher: own classes, marks, assignments, timetable",
    "class_coordinator": "Added automatically to the coordinator of a section",
    "specialist": "Specialist or visiting consultant",
    "parent": "Parent or guardian: own children only",
}
