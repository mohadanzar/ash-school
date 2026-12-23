"""Authentication dependency, RBAC permission checks and data-scope helpers."""
import uuid
from dataclasses import dataclass, field

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import Forbidden, Unauthenticated
from app.core.security import decode_access_token
from app.modules.administration.models import (
    AcademicYear,
    Permission,
    Role,
    RolePermission,
    Section,
    Staff,
    User,
    UserRole,
)
from app.modules.students.models import Enrollment, Guardian, StudentGuardian
from app.modules.teachers.models import Teacher, TeachingAssignment

bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    user: User
    roles: list[str]
    permissions: set[str]
    teacher_id: uuid.UUID | None = None
    staff_id: uuid.UUID | None = None
    guardian_id: uuid.UUID | None = None
    coordinator_section_ids: list[uuid.UUID] = field(default_factory=list)

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def is_super_admin(self) -> bool:
        return "super_admin" in self.roles

    @property
    def is_parent(self) -> bool:
        return self.guardian_id is not None and self.teacher_id is None and not self.has_admin_scope

    @property
    def is_teacher(self) -> bool:
        return self.teacher_id is not None

    @property
    def has_admin_scope(self) -> bool:
        """Roles that may see every record (no per-class / per-child restriction)."""
        return bool({"super_admin", "principal", "admin_staff", "accountant"} & set(self.roles))

    def can(self, code: str) -> bool:
        return self.is_super_admin or code in self.permissions


async def load_current_user(db: AsyncSession, user_id: uuid.UUID) -> CurrentUser | None:
    user = (
        await db.execute(select(User).where(User.id == user_id, User.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        return None

    role_rows = (
        await db.execute(
            select(Role.id, Role.name).join(UserRole, UserRole.role_id == Role.id).where(
                UserRole.user_id == user.id
            )
        )
    ).all()
    roles = [r.name for r in role_rows]

    staff = (await db.execute(select(Staff).where(Staff.user_id == user.id))).scalar_one_or_none()
    teacher_id = None
    coordinator_sections: list[uuid.UUID] = []
    if staff is not None:
        teacher_id = (
            await db.execute(select(Teacher.id).where(Teacher.staff_id == staff.id))
        ).scalar_one_or_none()
    if teacher_id is not None:
        current_year = (
            await db.execute(select(AcademicYear.id).where(AcademicYear.is_current.is_(True)))
        ).scalar_one_or_none()
        if current_year is not None:
            coordinator_sections = list(
                (
                    await db.execute(
                        select(Section.id).where(
                            Section.academic_year_id == current_year,
                            Section.coordinator_teacher_id == teacher_id,
                        )
                    )
                ).scalars()
            )
        if "teacher" not in roles:
            roles.append("teacher")
        if coordinator_sections and "class_coordinator" not in roles:
            roles.append("class_coordinator")

    guardian_id = (
        await db.execute(select(Guardian.id).where(Guardian.user_id == user.id))
    ).scalar_one_or_none()

    perm_rows = (
        await db.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .where(Role.name.in_(roles))
        )
    ).scalars()
    return CurrentUser(
        user=user,
        roles=roles,
        permissions=set(perm_rows),
        teacher_id=teacher_id,
        staff_id=staff.id if staff else None,
        guardian_id=guardian_id,
        coordinator_section_ids=coordinator_sections,
    )


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> CurrentUser:
    if creds is None:
        raise Unauthenticated("Missing bearer token")
    sub = decode_access_token(creds.credentials)
    if sub is None:
        raise Unauthenticated("Invalid or expired token")
    cu = await load_current_user(db, uuid.UUID(sub))
    if cu is None:
        raise Unauthenticated("Account not found or inactive")
    return cu


def require_permission(*codes: str):
    """Dependency: user must hold at least one of the given permission codes."""

    async def checker(cu: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if cu.is_super_admin or any(c in cu.permissions for c in codes):
            return cu
        raise Forbidden(f"Missing permission: {' or '.join(codes)}")

    return checker


# ----------------------------------------------------------------- data scoping


async def visible_student_ids(db: AsyncSession, cu: CurrentUser) -> list[uuid.UUID] | None:
    """None means "all students". Otherwise the list of student ids this user may see."""
    if cu.has_admin_scope:
        return None
    ids: set[uuid.UUID] = set()
    if cu.guardian_id is not None:
        ids.update(
            (
                await db.execute(
                    select(StudentGuardian.student_id).where(
                        StudentGuardian.guardian_id == cu.guardian_id
                    )
                )
            ).scalars()
        )
    if cu.teacher_id is not None:
        section_ids = await teacher_section_ids(db, cu)
        if section_ids:
            ids.update(
                (
                    await db.execute(
                        select(Enrollment.student_id).where(
                            Enrollment.section_id.in_(section_ids), Enrollment.status == "active"
                        )
                    )
                ).scalars()
            )
    return list(ids)


async def teacher_section_ids(db: AsyncSession, cu: CurrentUser) -> list[uuid.UUID]:
    """Sections a teacher teaches in or coordinates (current academic year)."""
    if cu.teacher_id is None:
        return []
    current_year = (
        await db.execute(select(AcademicYear.id).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    if current_year is None:
        return []
    ids = set(cu.coordinator_section_ids)
    ids.update(
        (
            await db.execute(
                select(TeachingAssignment.section_id).where(
                    TeachingAssignment.teacher_id == cu.teacher_id,
                    TeachingAssignment.academic_year_id == current_year,
                )
            )
        ).scalars()
    )
    return list(ids)


async def assert_student_visible(db: AsyncSession, cu: CurrentUser, student_id: uuid.UUID) -> None:
    ids = await visible_student_ids(db, cu)
    if ids is not None and student_id not in ids:
        raise Forbidden("You do not have access to this student")


async def assert_section_access(
    db: AsyncSession, cu: CurrentUser, section_id: uuid.UUID, coordinator_only: bool = False
) -> None:
    if cu.has_admin_scope:
        return
    if coordinator_only:
        if section_id not in cu.coordinator_section_ids:
            raise Forbidden("Only the class coordinator of this section can do this")
        return
    if section_id not in await teacher_section_ids(db, cu):
        raise Forbidden("You do not teach or coordinate this section")
