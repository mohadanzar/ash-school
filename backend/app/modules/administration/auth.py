import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import Unauthenticated, ValidationFailed
from app.core.messaging import send_email
from app.core.permissions import CurrentUser, get_current_user
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_opaque_token,
    verify_password,
)
from app.modules.administration.models import (
    AcademicYear,
    Grade,
    PasswordResetToken,
    RefreshToken,
    SchoolProfile,
    Section,
    Subject,
    User,
)
from app.modules.administration.setup import _merged_themes, theme_role_for_user
from app.modules.students.models import Enrollment, Student, StudentGuardian
from app.modules.teachers.models import TeachingAssignment

router = APIRouter(tags=["auth"])


def validate_password_strength(pw: str) -> str:
    if len(pw) < 8 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise ValueError("Password must be at least 8 characters and contain a letter and a digit")
    return pw


class LoginIn(BaseModel):
    identifier: str = Field(description="Email or phone number")
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class ForgotIn(BaseModel):
    identifier: str


class ResetIn(BaseModel):
    token: str
    new_password: str

    _v = field_validator("new_password")(validate_password_strength)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str

    _v = field_validator("new_password")(validate_password_strength)


class ProfilePatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, max_length=20)


async def _issue_tokens(db: AsyncSession, user: User, request: Request) -> dict:
    access, expires_in = create_access_token(str(user.id))
    raw, hashed = new_opaque_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hashed,
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
            user_agent=(request.headers.get("user-agent") or "")[:255],
            ip=request.client.host if request.client else None,
        )
    )
    return {
        "access_token": access,
        "refresh_token": raw,
        "token_type": "bearer",
        "expires_in": expires_in,
    }


async def build_me(db: AsyncSession, cu: CurrentUser) -> dict:
    out: dict = {
        "id": str(cu.user.id),
        "full_name": cu.user.full_name,
        "email": cu.user.email,
        "phone": cu.user.phone,
        "user_type": cu.user.user_type,
        "roles": cu.roles,
        "permissions": sorted(cu.permissions),
        "must_change_password": cu.user.must_change_password,
        "is_super_admin": cu.is_super_admin,
    }
    current_year = (
        await db.execute(select(AcademicYear).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    out["current_academic_year"] = (
        {"id": str(current_year.id), "name": current_year.name} if current_year else None
    )
    if cu.teacher_id is not None:
        out["teacher_id"] = str(cu.teacher_id)

    if cu.teacher_id is not None and current_year is not None:
        rows = (
            await db.execute(
                select(Section.id, Section.name, Grade.name.label("grade"), Subject.name.label("subject"))
                .join(TeachingAssignment, TeachingAssignment.section_id == Section.id)
                .join(Grade, Grade.id == Section.grade_id)
                .join(Subject, Subject.id == TeachingAssignment.subject_id)
                .where(
                    TeachingAssignment.teacher_id == cu.teacher_id,
                    TeachingAssignment.academic_year_id == current_year.id,
                )
            )
        ).all()
        out["teaching_summary"] = [
            {
                "section_id": str(r.id),
                "section": f"{r.grade} {r.name}",
                "subject": r.subject,
                "is_coordinator": r.id in cu.coordinator_section_ids,
            }
            for r in rows
        ]
        coord = None
        if cu.coordinator_section_ids:
            sec = (
                await db.execute(
                    select(Section.id, Section.name, Grade.name.label("grade"))
                    .join(Grade, Grade.id == Section.grade_id)
                    .where(Section.id == cu.coordinator_section_ids[0])
                )
            ).first()
            if sec:
                coord = {"section_id": str(sec.id), "section": f"{sec.grade} {sec.name}"}
        out["coordinator_section"] = coord

    if cu.guardian_id is not None and current_year is not None:
        kids = (
            await db.execute(
                select(
                    Student.id, Student.first_name, Student.last_name, Student.admission_number,
                    Enrollment.id.label("enrollment_id"), Enrollment.section_id.label("section_id"), Section.name.label("section"),
                    Grade.name.label("grade"),
                )
                .join(StudentGuardian, StudentGuardian.student_id == Student.id)
                .outerjoin(
                    Enrollment,
                    (Enrollment.student_id == Student.id)
                    & (Enrollment.academic_year_id == current_year.id),
                )
                .outerjoin(Section, Section.id == Enrollment.section_id)
                .outerjoin(Grade, Grade.id == Section.grade_id)
                .where(StudentGuardian.guardian_id == cu.guardian_id, Student.deleted_at.is_(None))
            )
        ).all()
        out["guardian_id"] = str(cu.guardian_id)
        out["children"] = [
            {
                "student_id": str(k.id),
                "name": f"{k.first_name} {k.last_name}",
                "admission_number": k.admission_number,
                "enrollment_id": str(k.enrollment_id) if k.enrollment_id else None,
                "section_id": str(k.section_id) if k.section_id else None,
                "class": f"{k.grade} {k.section}" if k.grade else None,
            }
            for k in kids
        ]
    return out


@router.post("/auth/login")
async def login(body: LoginIn, request: Request, db: AsyncSession = Depends(get_db)):
    ident = body.identifier.strip()
    user = (
        await db.execute(
            select(User).where(
                or_(User.email == ident, User.phone == ident), User.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    now = datetime.now(UTC)
    if user is None:
        # same message and similar work as a real failure, to avoid revealing which accounts exist
        verify_password(body.password, hash_password("dummy-password-1"))
        raise Unauthenticated("Invalid credentials")
    if user.locked_until and user.locked_until > now:
        raise Unauthenticated("Account temporarily locked. Try again later.")
    if not user.is_active:
        raise Unauthenticated("Account is disabled")
    if not verify_password(body.password, user.password_hash):
        user.failed_login_count = (user.failed_login_count or 0) + 1
        if user.failed_login_count >= settings.max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            user.failed_login_count = 0
        await db.commit()  # persist the counter even though we are about to raise
        raise Unauthenticated("Invalid credentials")

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    tokens = await _issue_tokens(db, user, request)
    await audit(db, user.id, "login", "user", user.id, ip=request.client.host if request.client else None)
    from app.core.permissions import load_current_user

    cu = await load_current_user(db, user.id)
    school = await db.get(SchoolProfile, 1)
    ui_themes = _merged_themes(school.ui_themes if school else None)
    role_key = theme_role_for_user(
        cu.user.user_type,
        teacher_id=cu.teacher_id,
        guardian_id=cu.guardian_id,
        is_super_admin=cu.is_super_admin,
        permissions=cu.permissions,
    )
    me_body = await build_me(db, cu)
    return {
        **tokens,
        "user": {**me_body, "ui_themes": ui_themes, "theme_role": role_key},
        "ui_themes": ui_themes,
        "theme_role": role_key,
    }


@router.post("/auth/refresh")
async def refresh(body: RefreshIn, request: Request, db: AsyncSession = Depends(get_db)):
    now = datetime.now(UTC)
    tok = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(body.refresh_token))
        )
    ).scalar_one_or_none()
    if tok is None or tok.revoked_at is not None or tok.expires_at < now:
        if tok is not None and tok.revoked_at is not None:
            # a rotated token was presented again: treat as theft, revoke the whole family
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == tok.user_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
            await db.commit()
        raise Unauthenticated("Invalid refresh token")
    user = await db.get(User, tok.user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise Unauthenticated("Account not found or inactive")
    tok.revoked_at = now
    return await _issue_tokens(db, user, request)


@router.post("/auth/logout", status_code=204)
async def logout(body: RefreshIn, db: AsyncSession = Depends(get_db)):
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == hash_token(body.refresh_token))
        .values(revoked_at=datetime.now(UTC))
    )


@router.post("/auth/forgot-password")
async def forgot_password(body: ForgotIn, db: AsyncSession = Depends(get_db)):
    ident = body.identifier.strip()
    user = (
        await db.execute(
            select(User).where(
                or_(User.email == ident, User.phone == ident), User.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if user is not None and user.email:
        raw, hashed = new_opaque_token()
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hashed,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        link = f"{settings.frontend_url}/reset-password?token={raw}"
        await send_email(
            user.email,
            "Reset your school portal password",
            f"Hello {user.full_name},\n\nUse this link within 1 hour to set a new password:\n{link}\n\n"
            "If you did not ask for this, you can ignore this email.",
        )
    # always the same answer so the endpoint cannot be used to discover accounts
    return {"message": "If the account exists and has an email, a reset link has been sent."}


@router.post("/auth/reset-password")
async def reset_password(body: ResetIn, db: AsyncSession = Depends(get_db)):
    now = datetime.now(UTC)
    tok = (
        await db.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(body.token))
        )
    ).scalar_one_or_none()
    if tok is None or tok.used_at is not None or tok.expires_at < now:
        raise ValidationFailed("Reset link is invalid or has expired")
    user = await db.get(User, tok.user_id)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.failed_login_count = 0
    user.locked_until = None
    tok.used_at = now
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await audit(db, user.id, "update", "user_password", user.id)
    return {"message": "Password updated"}


@router.post("/auth/change-password")
async def change_password(
    body: ChangePasswordIn,
    cu: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(body.current_password, cu.user.password_hash):
        raise ValidationFailed("Current password is incorrect")
    if body.current_password == body.new_password:
        raise ValidationFailed("New password must be different")
    cu.user.password_hash = hash_password(body.new_password)
    cu.user.must_change_password = False
    await audit(db, cu.id, "update", "user_password", cu.id)
    return {"message": "Password changed"}


async def _session_branding(db: AsyncSession, cu: CurrentUser) -> dict:
    school = await db.get(SchoolProfile, 1)
    ui_themes = _merged_themes(school.ui_themes if school else None)
    role_key = theme_role_for_user(
        cu.user.user_type,
        teacher_id=cu.teacher_id,
        guardian_id=cu.guardian_id,
        is_super_admin=cu.is_super_admin,
        permissions=cu.permissions,
    )
    return {"ui_themes": ui_themes, "theme_role": role_key}


@router.get("/me")
async def me(cu: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {**(await build_me(db, cu)), **(await _session_branding(db, cu))}


@router.patch("/me")
async def update_me(
    body: ProfilePatch,
    cu: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.full_name is not None:
        cu.user.full_name = body.full_name
    if body.phone is not None:
        cu.user.phone = body.phone or None
    await db.flush()
    return await build_me(db, cu)
