"""Fee setup: categories, structures, concessions, per-student assignments."""
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, NotFound, ValidationFailed
from app.core.permissions import CurrentUser, require_permission
from app.core.year import current_year_id
from app.modules.administration.models import AcademicYear, Grade, Section
from app.modules.finance.models import (
    FeeCategory,
    FeeConcession,
    FeeInvoice,
    FeeStructure,
    FeeStructureItem,
    StudentFeeAssignment,
)
from app.modules.students.models import Enrollment

router = APIRouter(tags=["fees"])

FREQ = "^(one_time|monthly|quarterly|half_yearly|annual)$"


# ------------------------------------------------------------------ categories


class CategoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    is_recurring: bool = False
    is_refundable: bool = False


class CategoryPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=60)
    is_recurring: bool | None = None
    is_refundable: bool | None = None


def _cat(c: FeeCategory) -> dict:
    return {"id": c.id, "name": c.name, "is_recurring": c.is_recurring, "is_refundable": c.is_refundable}


@router.get("/fees/categories")
async def list_categories(cu: CurrentUser = Depends(require_permission("fees:read")), db: AsyncSession = Depends(get_db)):
    return {"items": [_cat(c) for c in (await db.execute(select(FeeCategory).order_by(FeeCategory.name))).scalars()]}


@router.post("/fees/categories", status_code=201)
async def create_category(body: CategoryIn, cu: CurrentUser = Depends(require_permission("fees:manage")),
                          db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(FeeCategory.id).where(func.lower(FeeCategory.name) == body.name.lower()))).first():
        raise Conflict("A fee category with this name exists")
    c = FeeCategory(**body.model_dump())
    db.add(c)
    await db.flush()
    return _cat(c)


@router.patch("/fees/categories/{cid}")
async def update_category(cid: int, body: CategoryPatch, cu: CurrentUser = Depends(require_permission("fees:manage")),
                          db: AsyncSession = Depends(get_db)):
    c = await db.get(FeeCategory, cid)
    if c is None:
        raise NotFound("Fee category not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    await db.flush()
    return _cat(c)


# ------------------------------------------------------------------ structures


class ItemIn(BaseModel):
    fee_category_id: int
    amount: float = Field(gt=0, le=10_000_000)
    frequency: str = Field(default="one_time", pattern=FREQ)
    due_day: int | None = Field(default=None, ge=1, le=28)
    due_date: str | None = None  # ISO date


class StructureIn(BaseModel):
    grade_id: int
    name: str | None = Field(default=None, max_length=100)
    academic_year_id: uuid.UUID | None = None
    items: list[ItemIn] = Field(min_length=1)


class ItemsIn(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    items: list[ItemIn] = Field(min_length=1)


async def _check_items(db: AsyncSession, items: list[ItemIn]) -> None:
    ids = {i.fee_category_id for i in items}
    if len(ids) != len(items):
        raise ValidationFailed("A fee category appears twice in the structure")
    found = set((await db.execute(select(FeeCategory.id).where(FeeCategory.id.in_(ids)))).scalars())
    if found != ids:
        raise ValidationFailed("Unknown fee category")


def _parse_date(v: str | None):
    from datetime import date

    try:
        return date.fromisoformat(v) if v else None
    except ValueError as exc:
        raise ValidationFailed("due_date must be YYYY-MM-DD") from exc


async def _structure_out(db: AsyncSession, s: FeeStructure) -> dict:
    items = (await db.execute(select(FeeStructureItem, FeeCategory.name).join(
        FeeCategory, FeeCategory.id == FeeStructureItem.fee_category_id).where(
        FeeStructureItem.fee_structure_id == s.id).order_by(FeeCategory.name))).all()
    return {"id": s.id, "academic_year_id": s.academic_year_id, "grade_id": s.grade_id, "name": s.name,
            "items": [{"id": i.id, "fee_category_id": i.fee_category_id, "category": n, "amount": i.amount,
                       "frequency": i.frequency, "due_day": i.due_day, "due_date": i.due_date} for i, n in items]}


async def _write_items(db: AsyncSession, s: FeeStructure, items: list[ItemIn]) -> None:
    await db.execute(delete(FeeStructureItem).where(FeeStructureItem.fee_structure_id == s.id))
    for i in items:
        db.add(FeeStructureItem(fee_structure_id=s.id, fee_category_id=i.fee_category_id, amount=i.amount,
                                frequency=i.frequency, due_day=i.due_day, due_date=_parse_date(i.due_date)))
    await db.flush()


@router.get("/fees/structures")
async def list_structures(academic_year_id: uuid.UUID | None = None, grade_id: int | None = None,
                          cu: CurrentUser = Depends(require_permission("fees:read")), db: AsyncSession = Depends(get_db)):
    q = select(FeeStructure).where(FeeStructure.academic_year_id == (academic_year_id or await current_year_id(db)))
    if grade_id:
        q = q.where(FeeStructure.grade_id == grade_id)
    rows = (await db.execute(q.order_by(FeeStructure.grade_id))).scalars().all()
    return {"items": [await _structure_out(db, s) for s in rows]}


@router.post("/fees/structures", status_code=201)
async def create_structure(body: StructureIn, cu: CurrentUser = Depends(require_permission("fees:manage")),
                           db: AsyncSession = Depends(get_db)):
    year = body.academic_year_id or await current_year_id(db)
    if await db.get(Grade, body.grade_id) is None:
        raise ValidationFailed("Unknown grade")
    if (await db.execute(select(FeeStructure.id).where(FeeStructure.academic_year_id == year,
                                                       FeeStructure.grade_id == body.grade_id))).first():
        raise Conflict("This grade already has a fee structure for the year")
    await _check_items(db, body.items)
    s = FeeStructure(academic_year_id=year, grade_id=body.grade_id, name=body.name)
    db.add(s)
    await db.flush()
    await _write_items(db, s, body.items)
    await audit(db, cu.id, "create", "fee_structure", str(s.id), None, {"grade_id": s.grade_id})
    return await _structure_out(db, s)


@router.put("/fees/structures/{sid}")
async def update_structure(sid: uuid.UUID, body: ItemsIn, cu: CurrentUser = Depends(require_permission("fees:manage")),
                           db: AsyncSession = Depends(get_db)):
    s = await db.get(FeeStructure, sid)
    if s is None:
        raise NotFound("Fee structure not found")
    await _check_items(db, body.items)
    before = await _structure_out(db, s)
    if body.name is not None:
        s.name = body.name
    await _write_items(db, s, body.items)
    await audit(db, cu.id, "update", "fee_structure", str(s.id), {"items": len(before["items"])}, {"items": len(body.items)})
    return await _structure_out(db, s)


class CloneIn(BaseModel):
    target_academic_year_id: uuid.UUID
    percent_increase: float = Field(default=0, ge=0, le=100)


@router.post("/fees/structures/{sid}/clone", status_code=201)
async def clone_structure(sid: uuid.UUID, body: CloneIn, cu: CurrentUser = Depends(require_permission("fees:manage")),
                          db: AsyncSession = Depends(get_db)):
    s = await db.get(FeeStructure, sid)
    if s is None:
        raise NotFound("Fee structure not found")
    if await db.get(AcademicYear, body.target_academic_year_id) is None:
        raise ValidationFailed("Unknown target academic year")
    if body.target_academic_year_id == s.academic_year_id:
        raise ValidationFailed("Choose a different academic year")
    if (await db.execute(select(FeeStructure.id).where(FeeStructure.academic_year_id == body.target_academic_year_id,
                                                       FeeStructure.grade_id == s.grade_id))).first():
        raise Conflict("The target year already has a structure for this grade")
    new = FeeStructure(academic_year_id=body.target_academic_year_id, grade_id=s.grade_id, name=s.name)
    db.add(new)
    await db.flush()
    for i in (await db.execute(select(FeeStructureItem).where(FeeStructureItem.fee_structure_id == s.id))).scalars():
        db.add(FeeStructureItem(fee_structure_id=new.id, fee_category_id=i.fee_category_id,
                                amount=round(float(i.amount) * (1 + body.percent_increase / 100), 2),
                                frequency=i.frequency, due_day=i.due_day, due_date=None))
    await db.flush()
    return await _structure_out(db, new)


# ------------------------------------------------------------------ concessions


class ConcessionIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    concession_type: str = Field(default="percent", pattern="^(percent|fixed)$")
    value: float = Field(gt=0)
    applies_to_category_id: int | None = None


def _con(c: FeeConcession) -> dict:
    return {"id": c.id, "name": c.name, "concession_type": c.concession_type, "value": c.value,
            "applies_to_category_id": c.applies_to_category_id}


@router.get("/fees/concessions")
async def list_concessions(cu: CurrentUser = Depends(require_permission("fees:read")), db: AsyncSession = Depends(get_db)):
    return {"items": [_con(c) for c in (await db.execute(select(FeeConcession).order_by(FeeConcession.name))).scalars()]}


@router.post("/fees/concessions", status_code=201)
async def create_concession(body: ConcessionIn, cu: CurrentUser = Depends(require_permission("fees:manage")),
                            db: AsyncSession = Depends(get_db)):
    if body.concession_type == "percent" and body.value > 100:
        raise ValidationFailed("A percentage cannot exceed 100")
    if (await db.execute(select(FeeConcession.id).where(func.lower(FeeConcession.name) == body.name.lower()))).first():
        raise Conflict("A concession with this name exists")
    c = FeeConcession(**body.model_dump())
    db.add(c)
    await db.flush()
    return _con(c)


# ------------------------------------------------------------------ assignments


class AssignIn(BaseModel):
    enrollment_id: uuid.UUID
    fee_structure_id: uuid.UUID | None = None
    concession_id: int | None = None
    concession_amount: float | None = Field(default=None, ge=0)
    concession_reason: str | None = Field(default=None, max_length=255)


class BulkAssignIn(BaseModel):
    grade_id: int | None = None
    section_id: uuid.UUID | None = None


def _a_out(a: StudentFeeAssignment) -> dict:
    return {"id": a.id, "enrollment_id": a.enrollment_id, "fee_structure_id": a.fee_structure_id,
            "concession_id": a.concession_id, "concession_amount": a.concession_amount,
            "concession_reason": a.concession_reason, "status": a.status}


async def _structure_for(db: AsyncSession, enr: Enrollment) -> FeeStructure:
    sec = await db.get(Section, enr.section_id)
    s = (await db.execute(select(FeeStructure).where(FeeStructure.academic_year_id == sec.academic_year_id,
                                                     FeeStructure.grade_id == sec.grade_id))).scalar_one_or_none()
    if s is None:
        raise ValidationFailed("No fee structure exists for this grade and year")
    return s


@router.post("/fees/assignments", status_code=201)
async def assign(body: AssignIn, cu: CurrentUser = Depends(require_permission("fees:manage")),
                 db: AsyncSession = Depends(get_db)):
    enr = await db.get(Enrollment, body.enrollment_id)
    if enr is None:
        raise NotFound("Enrollment not found")
    structure = await db.get(FeeStructure, body.fee_structure_id) if body.fee_structure_id else await _structure_for(db, enr)
    if structure is None:
        raise ValidationFailed("Unknown fee structure")
    has_con = body.concession_id is not None or bool(body.concession_amount)
    if has_con and not body.concession_reason:
        raise ValidationFailed("A reason is required for a concession")
    if body.concession_id is not None and await db.get(FeeConcession, body.concession_id) is None:
        raise ValidationFailed("Unknown concession")
    if body.concession_id is not None and body.concession_amount:
        raise ValidationFailed("Choose either a concession scheme or a manual amount")
    a = (await db.execute(select(StudentFeeAssignment).where(
        StudentFeeAssignment.enrollment_id == enr.id))).scalar_one_or_none()
    if a is None:
        a = StudentFeeAssignment(enrollment_id=enr.id, fee_structure_id=structure.id)
        db.add(a)
    a.fee_structure_id = structure.id
    a.concession_id = body.concession_id
    a.concession_amount = body.concession_amount or None
    a.concession_reason = body.concession_reason
    a.approved_by = cu.id if has_con else None
    a.status = "active"
    await db.flush()
    await audit(db, cu.id, "assign", "fee_assignment", str(a.id), None, _a_out(a) | {"enrollment_id": str(enr.id)})
    return _a_out(a)


@router.post("/fees/assignments/bulk")
async def assign_bulk(body: BulkAssignIn, cu: CurrentUser = Depends(require_permission("fees:manage")),
                      db: AsyncSession = Depends(get_db)):
    if not body.grade_id and not body.section_id:
        raise ValidationFailed("Provide grade_id or section_id")
    q = select(Enrollment).join(Section, Section.id == Enrollment.section_id).where(Enrollment.status == "active")
    q = q.where(Section.id == body.section_id) if body.section_id else q.where(
        Section.grade_id == body.grade_id, Section.academic_year_id == await current_year_id(db))
    created = skipped = 0
    for enr in (await db.execute(q)).scalars().all():
        if (await db.execute(select(StudentFeeAssignment.id).where(StudentFeeAssignment.enrollment_id == enr.id))).first():
            skipped += 1
            continue
        s = await _structure_for(db, enr)
        db.add(StudentFeeAssignment(enrollment_id=enr.id, fee_structure_id=s.id))
        created += 1
    await db.flush()
    await audit(db, cu.id, "assign_bulk", "fee_assignment", None, None, {"created": created})
    return {"assigned": created, "already_assigned": skipped}
