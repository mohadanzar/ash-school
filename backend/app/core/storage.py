"""File storage. Local folder for now (served at /files); the same interface can be backed by S3 later."""
import re
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.core.exceptions import ValidationFailed

ALLOWED_EXTENSIONS = {
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".doc", ".docx", ".xls", ".xlsx",
    ".ppt", ".pptx", ".txt", ".csv", ".mp4", ".mp3",
}
MAX_BYTES = 15 * 1024 * 1024


def storage_root() -> Path:
    root = Path(settings.storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_name(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)[-80:] or "file"
    return name


def _folder(folder: str) -> str:
    return re.sub(r"[^A-Za-z0-9_/-]", "_", folder).strip("/") or "misc"


def save_bytes(data: bytes, folder: str, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationFailed(f"File type '{ext}' is not allowed")
    if len(data) > MAX_BYTES:
        raise ValidationFailed("File is larger than 15 MB")
    rel = Path(_folder(folder)) / f"{uuid.uuid4().hex[:12]}_{_safe_name(filename)}"
    dest = storage_root() / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return f"/files/{rel.as_posix()}"


async def save_upload(file: UploadFile, folder: str) -> str:
    data = await file.read()
    return save_bytes(data, folder, file.filename or "upload")
