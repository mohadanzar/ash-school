"""Shared helpers to create login accounts (staff and parents)."""
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, ValidationFailed
from app.core.security import generate_temp_password, hash_password
from app.modules.administration.models import Role, User, UserRole


async def create_user_account(
    db: AsyncSession,
    *,
    email: str | None,
    phone: str | None,
    full_name: str,
    user_type: str,
    role_names: list[str],
    password: str | None = None,
) -> tuple[User, str]:
    """Creates a user with a temporary password that must be changed at first login.
    Returns (user, plain_password). The plain password is shown once to the administrator."""
    email = (email or "").strip() or None
    phone = (phone or "").strip() or None
    if not email and not phone:
        raise ValidationFailed("An email or phone number is required to create a login")
    conditions = []
    if email:
        conditions.append(User.email == email)
    if phone:
        conditions.append(User.phone == phone)
    if (await db.execute(select(User.id).where(or_(*conditions)))).first():
        raise Conflict("A user with this email or phone already exists")

    plain = password or generate_temp_password()
    user = User(
        email=email,
        phone=phone,
        password_hash=hash_password(plain),
        full_name=full_name,
        user_type=user_type,
        must_change_password=True,
    )
    db.add(user)
    await db.flush()
    if role_names:
        roles = (await db.execute(select(Role).where(Role.name.in_(role_names)))).scalars().all()
        if len(roles) != len(set(role_names)):
            raise ValidationFailed("Unknown role name")
        for r in roles:
            db.add(UserRole(user_id=user.id, role_id=r.id))
    await db.flush()
    return user, plain


async def next_code(db: AsyncSession, prefix: str, column, width: int = 4) -> str:
    """Next sequential code such as EMP0007, based on the highest existing number."""
    rows = (await db.execute(select(column).where(column.like(f"{prefix}%")))).scalars().all()
    top = 0
    for code in rows:
        tail = code[len(prefix):]
        if tail.isdigit():
            top = max(top, int(tail))
    return f"{prefix}{top + 1:0{width}d}"
