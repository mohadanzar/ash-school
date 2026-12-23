import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: str) -> tuple[str, int]:
    expires = timedelta(minutes=settings.access_token_minutes)
    payload = {
        "sub": user_id,
        "type": "access",
        "exp": datetime.now(UTC) + expires,
        "iat": datetime.now(UTC),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256"), int(expires.total_seconds())


def decode_access_token(token: str) -> str | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    return payload.get("sub")


def new_opaque_token() -> tuple[str, str]:
    """Returns (raw_token, sha256_hash). Only the hash is stored."""
    raw = secrets.token_urlsafe(48)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_temp_password() -> str:
    return secrets.token_urlsafe(9) + "A1"


# ---- Field-level encryption for sensitive student data (e.g. national ID) ----
def _fernet() -> Fernet | None:
    if not settings.field_encryption_key:
        return None
    return Fernet(settings.field_encryption_key.encode())


def encrypt_field(value: str | None) -> str | None:
    if not value:
        return value
    f = _fernet()
    if f is None:
        return value  # local dev without a key: stored as-is
    return "enc:" + f.encrypt(value.encode()).decode()


def decrypt_field(value: str | None) -> str | None:
    if not value or not value.startswith("enc:"):
        return value
    f = _fernet()
    if f is None:
        return None
    try:
        return f.decrypt(value[4:].encode()).decode()
    except InvalidToken:
        return None
