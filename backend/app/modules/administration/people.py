"""Staff, leaves, staff attendance, users, roles and permissions, audit log."""
import uuid
from datetime import date, datetime, time

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.core.types import Email
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit, row_to_dict
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, get_current_user, require_permission
from app.core.security import generate_temp_password, hash_password
from app.modules.administration.accounts import create_user_account, next_code
from app.modules.administration.models import (
    AuditLog,
    Department,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    Staff,
    StaffAttendance,
    StaffLeave,
    User,
    UserRole,
)
from app.modules.teachers.models import Teacher, TeacherGradeEligibility

router = APIRouter(tags=["administration"])


def _dump(obj, **extra) -> dict:
    d = {c.name: getattr(obj, c.name) for c in obj.__table__.columns}
    d.update(extra)
    return d


# ------------------------------------------------------------------ staff


class TeacherProfileIn(BaseModel):
    teacher_category: str = Field(default="subject_teacher", pattern="^(subject_teacher|specialist|consultant)$")
    highest_qualification: str | None = None
    experience_years: float | None = Field(default=None, ge=0, le=60)
    bio: str | None = None
    max_periods_per_week: int | None = Field(default=None, ge=1, le=60)
    grade_ids: list[int] = Field(default_factory=list)


class StaffIn(BaseModel):
    employee_code: str | None = Field(default=None, max_length=30)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    gender: str | None = None
    date_of_birth: date | None = None
    phone: str = Field(min_length=5, max_length=20)
    email: Email | None = None
    address: str | None = None
    staff_type: str = Field(pattern="^(teaching|non_teaching|admin|support)$")
    designation: str | None = None
    department_id: uuid.UUID | None = None
    employment_type: str = Field(
        default="full_time", pattern="^(full_time|part_time|visiting_consultant|contract)$"
    )
    joining_date: date
    salary: float | None = Field(default=None, ge=0)
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    create_login: bool = False
    role_names: list[str] = Field(default_factory=list)
    teacher: TeacherProfileIn | None = None  # used when staff_type == teaching


class StaffPatch(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    gender: str | None = None
    date_of_birth: date | None = None
    phone: str | None = None
    email: Email | None = None
    address: str | None = None
    designation: str | None = None
    department_id: uuid.UUID | None = None
    employment_type: str | None = None
    leaving_date: date | None = None
    salary: float | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    status: str | None = Field(default=None, pattern="^(active|on_leave|resigned)$")
    photo_url: str | None = None


async def create_staff_member(
    db: AsyncSession, cu: CurrentUser, body: StaffIn
) -> tuple[Staff, Teacher | None, dict | None]:
    code = body.employee_code or await next_code(db, "EMP", Staff.employee_code)
    if (await db.execute(select(Staff.id).where(Staff.employee_code == code))).first():
        raise Conflict("Employee code already exists")
    login = None
    user_id = None
    if body.create_login:
        user, plain = await create_user_account(
            db,
            email=body.email,
            phone=body.phone if not body.email else None,
            full_name=f"{body.first_name} {body.last_name}",
            user_type="staff",
            role_names=body.role_names,
        )
        user_id = user.id
        login = {"identifier": user.email or user.phone, "temporary_password": plain}
    data = body.model_dump(exclude={"create_login", "role_names", "teacher", "employee_code"})
    staff = Staff(employee_code=code, user_id=user_id, **data)
    db.add(staff)
    await db.flush()

    teacher = None
    if body.staff_type == "teaching":
        tp = body.teacher or TeacherProfileIn()
        teacher = Teacher(
            staff_id=staff.id,
            **tp.model_dump(exclude={"grade_ids"}),
        )
        db.add(teacher)
        await db.flush()
        for gid in dict.fromkeys(tp.grade_ids):
            db.add(TeacherGradeEligibility(teacher_id=teacher.id, grade_id=gid))
        await db.flush()
    await audit(db, cu.id, "create", "staff", staff.id, after=row_to_dict(staff))
    return staff, teacher, login


@router.get("/staff")
async def list_staff(
    staff_type: str | None = None,
    status: str | None = None,
    q: str | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Staff).where(Staff.deleted_at.is_(None))
    if staff_type:
        stmt = stmt.where(Staff.staff_type == staff_type)
    if status:
        stmt = stmt.where(Staff.status == status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(Staff.first_name.ilike(like), Staff.last_name.ilike(like),
                Staff.employee_code.ilike(like), Staff.phone.ilike(like))
        )
    stmt = stmt.order_by(Staff.first_name, Staff.last_name)
    return await paginate(db, stmt, params, lambda r: _dump(r[0]))


@router.post("/staff", status_code=201)
async def create_staff(
    body: StaffIn,
    cu: CurrentUser = Depends(require_permission("staff:create")),
    db: AsyncSession = Depends(get_db),
):
    staff, teacher, login = await create_staff_member(db, cu, body)
    return {
        "staff": _dump(staff),
        "teacher_id": teacher.id if teacher else None,
        "login": login,
    }


async def _get_staff(db: AsyncSession, staff_id: uuid.UUID) -> Staff:
    s = await db.get(Staff, staff_id)
    if s is None or s.deleted_at is not None:
        raise NotFound("Staff member not found")
    return s


@router.get("/staff/{staff_id}")
async def get_staff(
    staff_id: uuid.UUID,
    _: CurrentUser = Depends(require_permission("staff:read")),
    db: AsyncSession = Depends(get_db),
):
    s = await _get_staff(db, staff_id)
    teacher_id = (await db.execute(select(Teacher.id).where(Teacher.staff_id == s.id))).scalar_one_or_none()
    return _dump(s, teacher_id=teacher_id, has_login=s.user_id is not None)


@router.patch("/staff/{staff_id}")
async def update_staff(
    staff_id: uuid.UUID,
    body: StaffPatch,
    cu: CurrentUser = Depends(require_permission("staff:update")),
    db: AsyncSession = Depends(get_db),
):
    s = await _get_staff(db, staff_id)
    before = row_to_dict(s)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(s, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "staff", s.id, before, row_to_dict(s))
    return _dump(s)


@router.delete("/staff/{staff_id}", status_code=204)
async def delete_staff(
    staff_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("staff:delete")),
    db: AsyncSession = Depends(get_db),
):
    s = await _get_staff(db, staff_id)
    s.deleted_at = datetime.now().astimezone()
    s.status = "resigned"
    if s.user_id:
        u = await db.get(User, s.user_id)
        u.is_active = False
    await audit(db, cu.id, "delete", "staff", s.id, before=row_to_dict(s))


class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    head_staff_id: uuid.UUID | None = None


@router.get("/departments")
async def list_departments(
    _: CurrentUser = Depends(require_permission("staff:read")), db: AsyncSession = Depends(get_db)
):
    rows = (await db.execute(select(Department).order_by(Department.name))).scalars()
    return {"items": [_dump(d) for d in rows]}


@router.post("/departments", status_code=201)
async def create_department(
    body: DepartmentIn,
    _: CurrentUser = Depends(require_permission("staff:create")),
    db: AsyncSession = Depends(get_db),
):
    d = Department(**body.model_dump())
    db.add(d)
    await db.flush()
    return _dump(d)


@router.patch("/departments/{dept_id}")
async def update_department(
    dept_id: uuid.UUID,
    body: DepartmentIn,
    _: CurrentUser = Depends(require_permission("staff:update")),
    db: AsyncSession = Depends(get_db),
):
    d = await db.get(Department, dept_id)
    if d is None:
        raise NotFound("Department not found")
    for k, v in body.model_dump().items():
        setattr(d, k, v)
    await db.flush()
    return _dump(d)


# ------------------------------------------------------------------ leaves & staff attendance


class LeaveIn(BaseModel):
    leave_type: str = Field(min_length=1, max_length=30)
    from_date: date
    to_date: date
    reason: str | None = None


class LeaveDecision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")


@router.get("/staff/{staff_id}/leaves")
async def list_leaves(
    staff_id: uuid.UUID,
    cu: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if cu.staff_id != staff_id and not cu.can("staff:read"):
        raise Forbidden("You can only view your own leave requests")
    rows = (
        await db.execute(
            select(StaffLeave).where(StaffLeave.staff_id == staff_id).order_by(StaffLeave.from_date.desc())
        )
    ).scalars()
    return {"items": [_dump(r) for r in rows]}


@router.post("/staff/{staff_id}/leaves", status_code=201)
async def create_leave(
    staff_id: uuid.UUID,
    body: LeaveIn,
    cu: CurrentUser = Depends(require_permission("leaves:create")),
    db: AsyncSession = Depends(get_db),
):
    if cu.staff_id != staff_id and not cu.can("staff:update"):
        raise Forbidden("You can only request leave for yourself")
    if body.to_date < body.from_date:
        raise ValidationFailed("to_date must not be before from_date")
    await _get_staff(db, staff_id)
    leave = StaffLeave(staff_id=staff_id, **body.model_dump())
    db.add(leave)
    await db.flush()
    return _dump(leave)


@router.patch("/leaves/{leave_id}/decision")
async def decide_leave(
    leave_id: uuid.UUID,
    body: LeaveDecision,
    cu: CurrentUser = Depends(require_permission("leaves:approve")),
    db: AsyncSession = Depends(get_db),
):
    leave = await db.get(StaffLeave, leave_id)
    if leave is None:
        raise NotFound("Leave request not found")
    if leave.status != "pending":
        raise Conflict("This request has already been decided")
    leave.status = body.decision
    leave.approved_by = cu.id
    await audit(db, cu.id, "update", "staff_leave", leave.id, after={"status": body.decision})
    return _dump(leave)


class StaffAttendanceItem(BaseModel):
    staff_id: uuid.UUID
    status: str = Field(pattern="^(present|absent|half_day|leave)$")
    check_in: time | None = None
    check_out: time | None = None


class StaffAttendanceBulk(BaseModel):
    date: date
    records: list[StaffAttendanceItem]


@router.post("/staff-attendance/bulk")
async def mark_staff_attendance(
    body: StaffAttendanceBulk,
    _: CurrentUser = Depends(require_permission("staff_attendance:mark")),
    db: AsyncSession = Depends(get_db),
):
    existing = {
        r.staff_id: r
        for r in (
            await db.execute(select(StaffAttendance).where(StaffAttendance.attendance_date == body.date))
        ).scalars()
    }
    for item in body.records:
        row = existing.get(item.staff_id)
        if row:
            row.status, row.check_in, row.check_out = item.status, item.check_in, item.check_out
        else:
            db.add(StaffAttendance(attendance_date=body.date, **item.model_dump()))
    await db.flush()
    return {"saved": len(body.records)}


@router.get("/staff-attendance")
async def list_staff_attendance(
    date: date = Query(...),
    _: CurrentUser = Depends(require_permission("staff_attendance:read")),
    db: AsyncSession = Depends(get_db),
):
    staff_rows = (
        await db.execute(
            select(Staff).where(Staff.deleted_at.is_(None), Staff.status != "resigned").order_by(Staff.first_name)
        )
    ).scalars().all()
    marked = {
        r.staff_id: r
        for r in (
            await db.execute(select(StaffAttendance).where(StaffAttendance.attendance_date == date))
        ).scalars()
    }
    return {
        "date": date,
        "items": [
            {
                "staff_id": s.id,
                "name": f"{s.first_name} {s.last_name}",
                "employee_code": s.employee_code,
                "status": marked[s.id].status if s.id in marked else None,
                "check_in": marked[s.id].check_in if s.id in marked else None,
                "check_out": marked[s.id].check_out if s.id in marked else None,
            }
            for s in staff_rows
        ],
    }


# ------------------------------------------------------------------ users


class UserIn(BaseModel):
    email: Email | None = None
    phone: str | None = Field(default=None, max_length=20)
    full_name: str = Field(min_length=1, max_length=150)
    user_type: str = Field(default="staff", pattern="^(staff|guardian)$")
    role_names: list[str] = Field(default_factory=list)


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=150)
    email: Email | None = None
    phone: str | None = Field(default=None, max_length=20)
    is_active: bool | None = None


class RolesIn(BaseModel):
    role_names: list[str]


def _user_dict(u: User, roles: list[str]) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "phone": u.phone,
        "full_name": u.full_name,
        "user_type": u.user_type,
        "is_active": u.is_active,
        "must_change_password": u.must_change_password,
        "last_login_at": u.last_login_at,
        "roles": roles,
    }


async def _user_roles(db: AsyncSession, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    if not user_ids:
        return {}
    rows = (
        await db.execute(
            select(UserRole.user_id, Role.name)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id.in_(user_ids))
        )
    ).all()
    out: dict[uuid.UUID, list[str]] = {}
    for uid, name in rows:
        out.setdefault(uid, []).append(name)
    return out


@router.get("/users")
async def list_users(
    q: str | None = None,
    user_type: str | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("users:read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).where(User.deleted_at.is_(None))
    if user_type:
        stmt = stmt.where(User.user_type == user_type)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(User.full_name.ilike(like), User.email.ilike(like), User.phone.ilike(like)))
    stmt = stmt.order_by(User.full_name)
    page = await paginate(db, stmt, params, lambda r: r[0])
    roles = await _user_roles(db, [u.id for u in page["items"]])
    page["items"] = [_user_dict(u, roles.get(u.id, [])) for u in page["items"]]
    return page


@router.post("/users", status_code=201)
async def create_user(
    body: UserIn,
    cu: CurrentUser = Depends(require_permission("users:create")),
    db: AsyncSession = Depends(get_db),
):
    user, plain = await create_user_account(
        db,
        email=body.email,
        phone=body.phone,
        full_name=body.full_name,
        user_type=body.user_type,
        role_names=body.role_names,
    )
    await audit(db, cu.id, "create", "user", user.id, after=row_to_dict(user))
    return {"user": _user_dict(user, body.role_names), "temporary_password": plain}


@router.patch("/users/{user_id}")
async def update_user(
    user_id: uuid.UUID,
    body: UserPatch,
    cu: CurrentUser = Depends(require_permission("users:update")),
    db: AsyncSession = Depends(get_db),
):
    u = await db.get(User, user_id)
    if u is None or u.deleted_at is not None:
        raise NotFound("User not found")
    if body.is_active is False and u.id == cu.id:
        raise ValidationFailed("You cannot deactivate your own account")
    before = row_to_dict(u)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(u, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "user", u.id, before, row_to_dict(u))
    return _user_dict(u, (await _user_roles(db, [u.id])).get(u.id, []))


@router.post("/users/{user_id}/reset-password")
async def admin_reset_password(
    user_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("users:update")),
    db: AsyncSession = Depends(get_db),
):
    u = await db.get(User, user_id)
    if u is None or u.deleted_at is not None:
        raise NotFound("User not found")
    plain = generate_temp_password()
    u.password_hash = hash_password(plain)
    u.must_change_password = True
    u.failed_login_count = 0
    u.locked_until = None
    await db.execute(
        RefreshToken.__table__.update()
        .where(RefreshToken.user_id == u.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
    await audit(db, cu.id, "update", "user_password_reset", u.id)
    return {"temporary_password": plain}


@router.put("/users/{user_id}/roles")
async def set_user_roles(
    user_id: uuid.UUID,
    body: RolesIn,
    cu: CurrentUser = Depends(require_permission("roles:assign")),
    db: AsyncSession = Depends(get_db),
):
    u = await db.get(User, user_id)
    if u is None:
        raise NotFound("User not found")
    roles = (await db.execute(select(Role).where(Role.name.in_(body.role_names)))).scalars().all()
    if len(roles) != len(set(body.role_names)):
        raise ValidationFailed("Unknown role name")
    if "super_admin" in body.role_names and not cu.is_super_admin:
        raise Forbidden("Only a super admin can grant the super_admin role")
    before = (await _user_roles(db, [u.id])).get(u.id, [])
    await db.execute(delete(UserRole).where(UserRole.user_id == user_id))
    for r in roles:
        db.add(UserRole(user_id=user_id, role_id=r.id))
    await db.flush()
    await audit(db, cu.id, "update", "user_roles", user_id, {"roles": before}, {"roles": body.role_names})
    return {"user_id": user_id, "roles": body.role_names}


# ------------------------------------------------------------------ roles & permissions


class RoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=50, pattern="^[a-z][a-z0-9_]*$")
    description: str | None = None
    permissions: list[str] = Field(default_factory=list)


class RolePermsIn(BaseModel):
    permissions: list[str]


async def _role_perms(db: AsyncSession, role_ids: list[int]) -> dict[int, list[str]]:
    rows = (
        await db.execute(
            select(RolePermission.role_id, Permission.code)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(RolePermission.role_id.in_(role_ids))
        )
    ).all()
    out: dict[int, list[str]] = {}
    for rid, code in rows:
        out.setdefault(rid, []).append(code)
    return out


@router.get("/roles")
async def list_roles(
    _: CurrentUser = Depends(require_permission("roles:read")), db: AsyncSession = Depends(get_db)
):
    roles = (await db.execute(select(Role).order_by(Role.id))).scalars().all()
    perms = await _role_perms(db, [r.id for r in roles])
    return {
        "items": [
            {
                "id": r.id, "name": r.name, "description": r.description, "is_system": r.is_system,
                "permissions": sorted(perms.get(r.id, [])),
            }
            for r in roles
        ]
    }


async def _set_perms(db: AsyncSession, role_id: int, codes: list[str]) -> None:
    perms = (await db.execute(select(Permission).where(Permission.code.in_(codes)))).scalars().all()
    if len(perms) != len(set(codes)):
        raise ValidationFailed("Unknown permission code in list")
    await db.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
    for p in perms:
        db.add(RolePermission(role_id=role_id, permission_id=p.id))
    await db.flush()


@router.post("/roles", status_code=201)
async def create_role(
    body: RoleIn,
    cu: CurrentUser = Depends(require_permission("roles:create")),
    db: AsyncSession = Depends(get_db),
):
    if (await db.execute(select(Role.id).where(Role.name == body.name))).first():
        raise Conflict("A role with this name already exists")
    role = Role(name=body.name, description=body.description, is_system=False)
    db.add(role)
    await db.flush()
    await _set_perms(db, role.id, body.permissions)
    await audit(db, cu.id, "create", "role", role.id, after={"name": body.name, "permissions": body.permissions})
    return {"id": role.id, "name": role.name, "permissions": body.permissions}


@router.put("/roles/{role_id}/permissions")
async def set_role_permissions(
    role_id: int,
    body: RolePermsIn,
    cu: CurrentUser = Depends(require_permission("roles:update")),
    db: AsyncSession = Depends(get_db),
):
    role = await db.get(Role, role_id)
    if role is None:
        raise NotFound("Role not found")
    if role.name == "super_admin":
        raise Forbidden("The super_admin role always has every permission")
    before = (await _role_perms(db, [role_id])).get(role_id, [])
    await _set_perms(db, role_id, body.permissions)
    await audit(db, cu.id, "update", "role_permissions", role_id, {"permissions": before}, {"permissions": body.permissions})
    return {"id": role.id, "name": role.name, "permissions": sorted(body.permissions)}


@router.delete("/roles/{role_id}", status_code=204)
async def delete_role(
    role_id: int,
    cu: CurrentUser = Depends(require_permission("roles:delete")),
    db: AsyncSession = Depends(get_db),
):
    role = await db.get(Role, role_id)
    if role is None:
        raise NotFound("Role not found")
    if role.is_system:
        raise Forbidden("System roles cannot be deleted")
    in_use = (await db.execute(select(UserRole.user_id).where(UserRole.role_id == role_id).limit(1))).first()
    if in_use:
        raise Conflict("Role is assigned to users. Remove it from them first.")
    await db.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
    await db.delete(role)
    await audit(db, cu.id, "delete", "role", role_id)


@router.get("/permissions")
async def list_permissions(
    _: CurrentUser = Depends(require_permission("roles:read")), db: AsyncSession = Depends(get_db)
):
    rows = (await db.execute(select(Permission).order_by(Permission.module, Permission.code))).scalars()
    return {"items": [{"id": p.id, "code": p.code, "module": p.module} for p in rows]}


# ------------------------------------------------------------------ audit log


@router.get("/audit-logs")
async def list_audit_logs(
    entity_type: str | None = None,
    user_id: uuid.UUID | None = None,
    from_: date | None = Query(default=None, alias="from"),
    to: date | None = None,
    params: PageParams = Depends(),
    _: CurrentUser = Depends(require_permission("audit:read")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if from_:
        stmt = stmt.where(AuditLog.created_at >= datetime.combine(from_, time.min).astimezone())
    if to:
        stmt = stmt.where(AuditLog.created_at <= datetime.combine(to, time.max).astimezone())
    stmt = stmt.order_by(AuditLog.id.desc())
    return await paginate(
        db, stmt, params,
        lambda r: {**_dump(r[0], ip_address=str(r[0].ip_address) if r[0].ip_address else None), "user_name": r[1]},
    )
