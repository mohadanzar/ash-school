"""Guardians of students: link existing or create new, update links, parent login."""
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit, row_to_dict
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.permissions import (
    CurrentUser,
    assert_student_visible,
    require_permission,
    visible_student_ids,
)
from app.core.types import Email
from app.modules.administration.accounts import create_user_account
from app.modules.students.models import Guardian, Student, StudentGuardian
from app.modules.students.service import (
    RELATIONSHIPS,
    clear_primary,
    dump,
    find_or_create_guardian,
    get_student,
    link_guardian,
)

router = APIRouter(tags=["students"])


class GuardianFields(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    phone: str = Field(min_length=5, max_length=20)
    alternate_phone: str | None = Field(default=None, max_length=20)
    email: Email | None = None
    occupation: str | None = Field(default=None, max_length=100)
    annual_income: float | None = Field(default=None, ge=0)
    address: str | None = None


class LinkFlags(BaseModel):
    relationship: str = Field(default="guardian", pattern=RELATIONSHIPS)
    is_primary: bool = False
    is_emergency_contact: bool = False
    can_pickup: bool = True
    has_fee_responsibility: bool = False


class GuardianNew(GuardianFields, LinkFlags):
    """Used inline when registering a student."""


class GuardianLinkIn(LinkFlags):
    guardian_id: uuid.UUID | None = None
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    phone: str | None = Field(default=None, min_length=5, max_length=20)
    alternate_phone: str | None = Field(default=None, max_length=20)
    email: Email | None = None
    occupation: str | None = Field(default=None, max_length=100)
    annual_income: float | None = Field(default=None, ge=0)
    address: str | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.guardian_id is None and not (self.first_name and self.last_name and self.phone):
            raise ValueError("Provide guardian_id, or first_name, last_name and phone for a new guardian")
        return self


class LinkPatch(BaseModel):
    relationship: str | None = Field(default=None, pattern=RELATIONSHIPS)
    is_primary: bool | None = None
    is_emergency_contact: bool | None = None
    can_pickup: bool | None = None
    has_fee_responsibility: bool | None = None


class GuardianPatch(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=80)
    last_name: str | None = Field(default=None, min_length=1, max_length=80)
    phone: str | None = Field(default=None, min_length=5, max_length=20)
    alternate_phone: str | None = Field(default=None, max_length=20)
    email: Email | None = None
    occupation: str | None = Field(default=None, max_length=100)
    annual_income: float | None = Field(default=None, ge=0)
    address: str | None = None


def guardian_dict(g: Guardian, cu: CurrentUser) -> dict:
    d = dump(g)
    d.pop("deleted_at", None)
    d["has_login"] = g.user_id is not None
    if not cu.can("guardians:update"):  # financial/personal detail only for office staff
        d.pop("annual_income", None)
        d.pop("occupation", None)
        d.pop("address", None)
    return d


def _link_dict(link: StudentGuardian) -> dict:
    return {
        "relationship": link.relationship,
        "is_primary": link.is_primary,
        "is_emergency_contact": link.is_emergency_contact,
        "can_pickup": link.can_pickup,
        "has_fee_responsibility": link.has_fee_responsibility,
    }


async def guardians_of(db: AsyncSession, cu: CurrentUser, student_id: uuid.UUID) -> list[dict]:
    rows = (
        await db.execute(
            select(Guardian, StudentGuardian)
            .join(StudentGuardian, StudentGuardian.guardian_id == Guardian.id)
            .where(StudentGuardian.student_id == student_id, Guardian.deleted_at.is_(None))
            .order_by(StudentGuardian.is_primary.desc(), Guardian.first_name)
        )
    ).all()
    return [{**guardian_dict(g, cu), **_link_dict(link)} for g, link in rows]


async def _get_link(db: AsyncSession, student_id: uuid.UUID, guardian_id: uuid.UUID) -> StudentGuardian:
    link = await db.get(StudentGuardian, (student_id, guardian_id))
    if link is None:
        raise NotFound("Guardian is not linked to this student")
    return link


@router.get("/students/{student_id}/guardians")
async def list_student_guardians(
    student_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("students:read")),
    db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)
    await get_student(db, student_id)
    return {"items": await guardians_of(db, cu, student_id)}


@router.post("/students/{student_id}/guardians", status_code=201)
async def add_student_guardian(
    student_id: uuid.UUID,
    body: GuardianLinkIn,
    cu: CurrentUser = Depends(require_permission("guardians:create")),
    db: AsyncSession = Depends(get_db),
):
    await assert_student_visible(db, cu, student_id)  # a teacher cannot edit other classes' families
    if not cu.has_admin_scope:
        raise Forbidden("Only office staff can add guardians")
    await get_student(db, student_id)
    if body.guardian_id is not None:
        guardian = await db.get(Guardian, body.guardian_id)
        if guardian is None or guardian.deleted_at is not None:
            raise NotFound("Guardian not found")
    else:
        guardian, _ = await find_or_create_guardian(
            db,
            first_name=body.first_name,
            last_name=body.last_name,
            phone=body.phone,
            email=body.email,
            alternate_phone=body.alternate_phone,
            occupation=body.occupation,
            annual_income=body.annual_income,
            address=body.address,
        )
    link = await link_guardian(db, student_id, guardian.id, **body.model_dump(include=set(LinkFlags.model_fields)))
    await audit(db, cu.id, "create", "student_guardian", f"{student_id}:{guardian.id}", after=_link_dict(link))
    return {**guardian_dict(guardian, cu), **_link_dict(link)}


@router.patch("/students/{student_id}/guardians/{guardian_id}")
async def update_student_guardian(
    student_id: uuid.UUID,
    guardian_id: uuid.UUID,
    body: LinkPatch,
    cu: CurrentUser = Depends(require_permission("guardians:update")),
    db: AsyncSession = Depends(get_db),
):
    link = await _get_link(db, student_id, guardian_id)
    changes = body.model_dump(exclude_unset=True)
    for k in ("relationship", "is_primary", "is_emergency_contact", "can_pickup", "has_fee_responsibility"):
        if k in changes and changes[k] is None:
            raise ValidationFailed(f"{k} cannot be null")
    before = _link_dict(link)
    if changes.get("is_primary"):
        await clear_primary(db, student_id)
    for k, v in changes.items():
        setattr(link, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "student_guardian", f"{student_id}:{guardian_id}", before, _link_dict(link))
    return _link_dict(link)


@router.delete("/students/{student_id}/guardians/{guardian_id}", status_code=204)
async def unlink_student_guardian(
    student_id: uuid.UUID,
    guardian_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("guardians:update")),
    db: AsyncSession = Depends(get_db),
):
    link = await _get_link(db, student_id, guardian_id)
    before = _link_dict(link)
    await db.delete(link)
    await audit(db, cu.id, "delete", "student_guardian", f"{student_id}:{guardian_id}", before)


async def _get_guardian(db: AsyncSession, guardian_id: uuid.UUID) -> Guardian:
    g = await db.get(Guardian, guardian_id)
    if g is None or g.deleted_at is not None:
        raise NotFound("Guardian not found")
    return g


@router.get("/guardians/{guardian_id}")
async def get_guardian(
    guardian_id: uuid.UUID,
    cu: CurrentUser = Depends(require_permission("guardians:read")),
    db: AsyncSession = Depends(get_db),
):
    visible = await visible_student_ids(db, cu)
    child_ids = list(
        (
            await db.execute(select(StudentGuardian.student_id).where(StudentGuardian.guardian_id == guardian_id))
        ).scalars()
    )
    if visible is not None:
        if cu.guardian_id != guardian_id and not (set(child_ids) & set(visible)):
            raise Forbidden("You do not have access to this guardian")
        child_ids = [c for c in child_ids if c in set(visible)]
    g = await _get_guardian(db, guardian_id)
    children = (
        await db.execute(
            select(Student, StudentGuardian)
            .join(StudentGuardian, StudentGuardian.student_id == Student.id)
            .where(
                StudentGuardian.guardian_id == guardian_id,
                Student.id.in_(child_ids or [uuid.uuid4()]),
                Student.deleted_at.is_(None),
            )
        )
    ).all()
    return {
        **guardian_dict(g, cu),
        "children": [
            {
                "student_id": s.id,
                "admission_number": s.admission_number,
                "name": f"{s.first_name} {s.last_name}",
                "status": s.status,
                **_link_dict(link),
            }
            for s, link in children
        ],
    }


@router.patch("/guardians/{guardian_id}")
async def update_guardian(
    guardian_id: uuid.UUID,
    body: GuardianPatch,
    cu: CurrentUser = Depends(require_permission("guardians:update")),
    db: AsyncSession = Depends(get_db),
):
    g = await _get_guardian(db, guardian_id)
    before = row_to_dict(g)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is None and k in ("first_name", "last_name", "phone"):
            raise ValidationFailed(f"{k} cannot be null")
        setattr(g, k, v)
    await db.flush()
    await audit(db, cu.id, "update", "guardian", g.id, before, row_to_dict(g))
    return guardian_dict(g, cu)


class CreateLoginIn(BaseModel):
    email: Email | None = None
    phone: str | None = Field(default=None, max_length=20)


@router.post("/guardians/{guardian_id}/create-login", status_code=201)
async def create_guardian_login(
    guardian_id: uuid.UUID,
    body: CreateLoginIn | None = None,
    cu: CurrentUser = Depends(require_permission("users:create")),
    db: AsyncSession = Depends(get_db),
):
    g = await _get_guardian(db, guardian_id)
    if g.user_id is not None:
        raise Conflict("This guardian already has a login")
    email = (body.email if body else None) or g.email
    phone = (body.phone if body else None) or (g.phone if not email else None)
    user, plain = await create_user_account(
        db,
        email=email,
        phone=phone,
        full_name=f"{g.first_name} {g.last_name}",
        user_type="guardian",
        role_names=["parent"],
    )
    g.user_id = user.id
    await db.flush()
    await audit(db, cu.id, "create", "guardian_login", g.id, after={"user_id": user.id})
    return {
        "guardian_id": g.id,
        "user_id": user.id,
        "login": {"identifier": user.email or user.phone, "temporary_password": plain},
    }
