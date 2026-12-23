"""Expense categories, vendors, expenses with approval, and budgets."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, require_permission
from app.core.year import current_year_id
from app.modules.finance.models import Budget, Expense, ExpenseCategory, Vendor

router = APIRouter(tags=["expenses"])

MODES = "^(cash|cheque|upi|bank_transfer|card_pos|dd)$"


# ------------------------------------------------------------------ categories & vendors


class CatIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    parent_id: int | None = None


class CatPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    parent_id: int | None = None


def _c(c: ExpenseCategory) -> dict:
    return {"id": c.id, "name": c.name, "parent_id": c.parent_id}


@router.get("/expenses/categories")
async def categories(cu: CurrentUser = Depends(require_permission("expenses:read")), db: AsyncSession = Depends(get_db)):
    return {"items": [_c(c) for c in (await db.execute(select(ExpenseCategory).order_by(ExpenseCategory.name))).scalars()]}


@router.post("/expenses/categories", status_code=201)
async def create_category(body: CatIn, cu: CurrentUser = Depends(require_permission("expenses:manage")),
                          db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(ExpenseCategory.id).where(func.lower(ExpenseCategory.name) == body.name.lower()))).first():
        raise Conflict("A category with this name exists")
    if body.parent_id and await db.get(ExpenseCategory, body.parent_id) is None:
        raise ValidationFailed("Unknown parent category")
    c = ExpenseCategory(**body.model_dump())
    db.add(c)
    await db.flush()
    return _c(c)


@router.patch("/expenses/categories/{cid}")
async def update_category(cid: int, body: CatPatch, cu: CurrentUser = Depends(require_permission("expenses:manage")),
                          db: AsyncSession = Depends(get_db)):
    c = await db.get(ExpenseCategory, cid)
    if c is None:
        raise NotFound("Category not found")
    data = body.model_dump(exclude_unset=True)
    if data.get("parent_id") == cid:
        raise ValidationFailed("A category cannot be its own parent")
    for k, v in data.items():
        setattr(c, k, v)
    await db.flush()
    return _c(c)


class VendorIn(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    contact_person: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=150)
    address: str | None = None
    gstin: str | None = Field(default=None, max_length=20)


class VendorPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    contact_person: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    gstin: str | None = None


def _v(v: Vendor) -> dict:
    return {"id": v.id, "name": v.name, "contact_person": v.contact_person, "phone": v.phone, "email": v.email,
            "address": v.address, "gstin": v.gstin}


@router.get("/vendors")
async def vendors(cu: CurrentUser = Depends(require_permission("expenses:read")), db: AsyncSession = Depends(get_db)):
    return {"items": [_v(v) for v in (await db.execute(select(Vendor).order_by(Vendor.name))).scalars()]}


@router.post("/vendors", status_code=201)
async def create_vendor(body: VendorIn, cu: CurrentUser = Depends(require_permission("expenses:manage")),
                        db: AsyncSession = Depends(get_db)):
    v = Vendor(**body.model_dump())
    db.add(v)
    await db.flush()
    return _v(v)


@router.patch("/vendors/{vid}")
async def update_vendor(vid: uuid.UUID, body: VendorPatch, cu: CurrentUser = Depends(require_permission("expenses:manage")),
                        db: AsyncSession = Depends(get_db)):
    v = await db.get(Vendor, vid)
    if v is None:
        raise NotFound("Vendor not found")
    for k, val in body.model_dump(exclude_unset=True).items():
        setattr(v, k, val)
    await db.flush()
    return _v(v)


# ------------------------------------------------------------------ expenses


class ExpenseIn(BaseModel):
    category_id: int
    vendor_id: uuid.UUID | None = None
    expense_date: date
    amount: float = Field(gt=0, le=100_000_000)
    description: str | None = None
    payment_mode: str | None = Field(default=None, pattern=MODES)
    reference_number: str | None = Field(default=None, max_length=60)
    bill_url: str | None = None
    event_id: uuid.UUID | None = None


class ExpensePatch(BaseModel):
    category_id: int | None = None
    vendor_id: uuid.UUID | None = None
    expense_date: date | None = None
    amount: float | None = Field(default=None, gt=0, le=100_000_000)
    description: str | None = None
    payment_mode: str | None = Field(default=None, pattern=MODES)
    reference_number: str | None = Field(default=None, max_length=60)
    bill_url: str | None = None


def _e(e: Expense) -> dict:
    return {"id": e.id, "category_id": e.category_id, "vendor_id": e.vendor_id, "expense_date": e.expense_date,
            "amount": e.amount, "description": e.description, "payment_mode": e.payment_mode,
            "reference_number": e.reference_number, "bill_url": e.bill_url, "event_id": e.event_id, "status": e.status,
            "submitted_by": e.submitted_by, "approved_by": e.approved_by}


@router.get("/expenses")
async def list_expenses(category_id: int | None = None, from_: date | None = None, to: date | None = None,
                        status: str | None = None, page: PageParams = Depends(),
                        cu: CurrentUser = Depends(require_permission("expenses:read")), db: AsyncSession = Depends(get_db)):
    q = select(Expense).order_by(Expense.expense_date.desc(), Expense.created_at.desc())
    if category_id:
        q = q.where(Expense.category_id == category_id)
    if from_:
        q = q.where(Expense.expense_date >= from_)
    if to:
        q = q.where(Expense.expense_date <= to)
    if status:
        q = q.where(Expense.status == status)
    return await paginate(db, q, page, lambda r: _e(r[0]))


@router.post("/expenses", status_code=201)
async def create_expense(body: ExpenseIn, cu: CurrentUser = Depends(require_permission("expenses:create")),
                         db: AsyncSession = Depends(get_db)):
    if await db.get(ExpenseCategory, body.category_id) is None:
        raise ValidationFailed("Unknown category")
    if body.vendor_id and await db.get(Vendor, body.vendor_id) is None:
        raise ValidationFailed("Unknown vendor")
    if body.expense_date > date.today():
        raise ValidationFailed("Expense date cannot be in the future")
    e = Expense(academic_year_id=await current_year_id(db), submitted_by=cu.id, status="pending_approval",
                **body.model_dump())
    db.add(e)
    await db.flush()
    await audit(db, cu.id, "create", "expense", str(e.id), None, {"amount": body.amount})
    return _e(e)


async def _get(db: AsyncSession, eid: uuid.UUID) -> Expense:
    e = await db.get(Expense, eid)
    if e is None:
        raise NotFound("Expense not found")
    return e


@router.patch("/expenses/{eid}")
async def update_expense(eid: uuid.UUID, body: ExpensePatch, cu: CurrentUser = Depends(require_permission("expenses:update")),
                         db: AsyncSession = Depends(get_db)):
    e = await _get(db, eid)
    if e.status not in ("pending_approval", "rejected"):
        raise Conflict("An approved expense cannot be edited")
    data = body.model_dump(exclude_unset=True)
    if data.get("expense_date") and data["expense_date"] > date.today():
        raise ValidationFailed("Expense date cannot be in the future")
    before = _e(e)
    for k, v in data.items():
        setattr(e, k, v)
    if e.status == "rejected":
        e.status = "pending_approval"
    await db.flush()
    await audit(db, cu.id, "update", "expense", str(e.id), before, _e(e))
    return _e(e)


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/expenses/{eid}/approve")
async def approve(eid: uuid.UUID, cu: CurrentUser = Depends(require_permission("expenses:approve")),
                  db: AsyncSession = Depends(get_db)):
    e = await _get(db, eid)
    if e.status != "pending_approval":
        raise Conflict(f"Only pending expenses can be approved (this one is {e.status})")
    if e.submitted_by == cu.id and not cu.is_super_admin:
        raise Forbidden("You cannot approve an expense you submitted")
    e.status, e.approved_by = "approved", cu.id
    await db.flush()
    await audit(db, cu.id, "approve", "expense", str(e.id), None, None)
    return _e(e)


@router.post("/expenses/{eid}/reject")
async def reject(eid: uuid.UUID, body: RejectIn, cu: CurrentUser = Depends(require_permission("expenses:approve")),
                 db: AsyncSession = Depends(get_db)):
    e = await _get(db, eid)
    if e.status != "pending_approval":
        raise Conflict(f"Only pending expenses can be rejected (this one is {e.status})")
    e.status, e.approved_by = "rejected", cu.id
    await db.flush()
    await audit(db, cu.id, "reject", "expense", str(e.id), None, {"reason": body.reason})
    return _e(e)


# ------------------------------------------------------------------ budgets


class BudgetItem(BaseModel):
    category_id: int
    planned_amount: float = Field(ge=0, le=1_000_000_000)


class BudgetsIn(BaseModel):
    academic_year_id: uuid.UUID | None = None
    items: list[BudgetItem] = Field(min_length=1)


@router.get("/budgets")
async def get_budgets(academic_year_id: uuid.UUID | None = None, cu: CurrentUser = Depends(require_permission("expenses:manage")),
                      db: AsyncSession = Depends(get_db)):
    year = academic_year_id or await current_year_id(db)
    rows = (await db.execute(select(Budget).where(Budget.academic_year_id == year))).scalars().all()
    return {"academic_year_id": year, "items": [{"category_id": b.category_id, "planned_amount": b.planned_amount} for b in rows]}


@router.put("/budgets")
async def put_budgets(body: BudgetsIn, cu: CurrentUser = Depends(require_permission("expenses:manage")),
                      db: AsyncSession = Depends(get_db)):
    year = body.academic_year_id or await current_year_id(db)
    ids = [i.category_id for i in body.items]
    if len(set(ids)) != len(ids):
        raise ValidationFailed("A category appears twice")
    known = set((await db.execute(select(ExpenseCategory.id).where(ExpenseCategory.id.in_(ids)))).scalars())
    if known != set(ids):
        raise ValidationFailed("Unknown category")
    existing = {b.category_id: b for b in (await db.execute(select(Budget).where(Budget.academic_year_id == year))).scalars()}
    for i in body.items:
        b = existing.get(i.category_id)
        if b is None:
            db.add(Budget(academic_year_id=year, category_id=i.category_id, planned_amount=i.planned_amount))
        else:
            b.planned_amount = i.planned_amount
    await db.flush()
    await audit(db, cu.id, "update", "budget", str(year), None, {"items": len(body.items)})
    return await get_budgets(year, cu, db)
