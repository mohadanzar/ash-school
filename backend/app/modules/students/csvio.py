"""Bulk CSV import (validation report, dry run, all-or-nothing) and CSV export of students."""
import csv
import io
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import AppError, ValidationFailed
from app.core.permissions import CurrentUser, require_permission, visible_student_ids
from app.core.year import current_year_id
from app.modules.administration.models import AcademicYear, Grade, Section
from app.modules.students.models import Guardian, StudentGuardian
from app.modules.students.service import mask_aadhaar
from app.modules.students.students import StudentIn, register_student, student_query

router = APIRouter(tags=["students"])

MAX_ROWS = 2000
MAX_BYTES = 2 * 1024 * 1024
REQUIRED = ["first_name", "last_name", "gender", "date_of_birth"]
STUDENT_COLUMNS = [
    "admission_number", "first_name", "middle_name", "last_name", "gender", "date_of_birth",
    "blood_group", "religion", "community", "nationality", "mother_tongue", "aadhaar_number",
    "address_line1", "address_line2", "city", "state", "postal_code", "medical_conditions",
    "allergies", "special_needs", "emergency_contact_name", "emergency_contact_phone",
    "transport_required", "admission_date",
]
EXTRA_COLUMNS = [
    "grade", "section", "roll_number", "guardian_first_name", "guardian_last_name",
    "guardian_phone", "guardian_email", "guardian_relationship",
]
TRUE = {"1", "true", "yes", "y"}


def _safe_cell(v) -> str:
    """Neutralise spreadsheet formula injection in exported text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _row_to_payload(raw: dict, sections: dict) -> dict:
    row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
    payload: dict = {k: row[k] for k in STUDENT_COLUMNS if row.get(k)}
    if "transport_required" in payload:
        payload["transport_required"] = payload["transport_required"].lower() in TRUE
    if row.get("roll_number"):
        payload["roll_number"] = row["roll_number"]
    grade, section = row.get("grade"), row.get("section")
    if bool(grade) != bool(section):
        raise ValueError("grade and section must be given together")
    if grade:
        sec = sections.get((grade.lower(), section.lower()))
        if sec is None:
            raise ValueError(f"Section '{grade} {section}' not found in the current academic year")
        payload["section_id"] = sec
    gfields = [row.get(k) for k in ("guardian_first_name", "guardian_last_name", "guardian_phone")]
    if any(gfields) or row.get("guardian_email"):
        if not all(gfields):
            raise ValueError("guardian_first_name, guardian_last_name and guardian_phone are all required")
        payload["guardians"] = [
            {
                "first_name": gfields[0], "last_name": gfields[1], "phone": gfields[2],
                "email": row.get("guardian_email") or None,
                "relationship": (row.get("guardian_relationship") or "guardian").lower(),
                "is_primary": True, "is_emergency_contact": True, "has_fee_responsibility": True,
            }
        ]
    return payload


@router.post("/students/import")
async def import_students(
    file: UploadFile = File(...),
    dry_run: bool = Form(default=False),
    dry_run_q: bool | None = Query(default=None, alias="dry_run"),
    cu: CurrentUser = Depends(require_permission("students:import")),
    db: AsyncSession = Depends(get_db),
):
    """All-or-nothing: if any row is invalid nothing is imported. With dry_run=true (form field or
    query parameter) rows are validated against the database but nothing is saved."""
    dry = dry_run or bool(dry_run_q)
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise ValidationFailed("CSV is larger than 2 MB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValidationFailed("CSV must be UTF-8 encoded") from None
    reader = csv.DictReader(io.StringIO(text))
    headers = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        raise ValidationFailed(f"Missing required column(s): {', '.join(missing)}")
    rows = list(reader)
    if not rows:
        raise ValidationFailed("CSV has no data rows")
    if len(rows) > MAX_ROWS:
        raise ValidationFailed(f"CSV has more than {MAX_ROWS} rows")

    year_id = await current_year_id(db)
    sections = {
        (g.name.lower(), s.name.lower()): s.id
        for s, g in (
            await db.execute(
                select(Section, Grade).join(Grade, Grade.id == Section.grade_id).where(Section.academic_year_id == year_id)
            )
        ).all()
    }
    errors: list[dict] = []
    ok = 0
    outer = await db.begin_nested()
    for i, raw in enumerate(rows, start=2):  # row 1 is the header
        try:
            payload = _row_to_payload(raw, sections)
            body = StudentIn.model_validate(payload)
            async with db.begin_nested():
                await register_student(db, cu, body)
            ok += 1
        except ValidationError as exc:
            for e in exc.errors():
                errors.append({"row": i, "field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]})
        except ValueError as exc:
            errors.append({"row": i, "field": None, "message": str(exc)})
        except AppError as exc:
            errors.append({"row": i, "field": None, "message": exc.message})
        except IntegrityError:
            errors.append({"row": i, "field": None, "message": "Duplicate or conflicting data"})
    if errors or dry:
        await outer.rollback()
    else:
        await outer.commit()
        await audit(db, cu.id, "create", "student_import", None, after={"imported": ok})
    return {
        "dry_run": dry,
        "total_rows": len(rows),
        "valid_rows": ok,
        "imported": ok if not (errors or dry) else 0,
        "error_count": len(errors),
        "errors": errors,
        "unknown_columns": [h for h in headers if h not in STUDENT_COLUMNS + EXTRA_COLUMNS],
    }


@router.get("/students/export")
async def export_students(
    section_id: uuid.UUID | None = None,
    grade_id: int | None = None,
    status: str | None = None,
    q: str | None = None,
    cu: CurrentUser = Depends(require_permission("students:export")),
    db: AsyncSession = Depends(get_db),
):
    # export works even before a year is activated (class columns are then blank)
    year_id = (
        await db.execute(select(AcademicYear.id).where(AcademicYear.is_current.is_(True)))
    ).scalar_one_or_none()
    visible = await visible_student_ids(db, cu)
    rows = (
        await db.execute(student_query(year_id, section_id=section_id, grade_id=grade_id, status=status, q=q, visible=visible))
    ).all()
    ids = [r[0].id for r in rows]
    primary: dict[uuid.UUID, Guardian] = {}
    if ids:
        for sid, g in (
            await db.execute(
                select(StudentGuardian.student_id, Guardian)
                .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
                .where(StudentGuardian.student_id.in_(ids), StudentGuardian.is_primary.is_(True))
            )
        ).all():
            primary[sid] = g
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(
        [
            "admission_number", "first_name", "middle_name", "last_name", "gender", "date_of_birth",
            "grade", "section", "roll_number", "status", "blood_group", "aadhaar_masked",
            "address_line1", "city", "guardian_name", "guardian_phone",
        ]
    )
    for s, enr, sec, grade in rows:
        g = primary.get(s.id)
        w.writerow(
            [
                _safe_cell(v)
                for v in (
                    s.admission_number, s.first_name, s.middle_name, s.last_name, s.gender,
                    s.date_of_birth, grade.name if grade else "", sec.name if sec else "",
                    enr.roll_number if enr else "", s.status, s.blood_group, mask_aadhaar(s.aadhaar_number),
                    s.address_line1, s.city, f"{g.first_name} {g.last_name}" if g else "", g.phone if g else "",
                )
            ]
        )
    return Response(
        content=out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="students-{date.today().isoformat()}.csv"'},
    )
