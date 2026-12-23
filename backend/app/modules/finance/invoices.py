"""Invoices, student ledger, pending dues and reminders."""
import uuid
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, assert_student_visible, require_permission, visible_student_ids
from app.modules.administration.accounts import next_code
from app.modules.administration.models import AcademicYear, Grade, Section
from app.modules.communication.notifications import notify
from app.modules.finance.common import balance, d, guardian_contacts, refresh_status
from app.modules.finance.models import (
    FeeCategory,
    FeeConcession,
    FeeInvoice,
    FeeInvoiceItem,
    FeePayment,
    FeeStructureItem,
    Receipt,
    StudentFeeAssignment,
)
from app.modules.students.models import Enrollment, Student

router = APIRouter(tags=["fees"])

QUARTER_MONTHS = {3, 6, 9, 12}
HALF_MONTHS = {6, 12}


def _out(i: FeeInvoice) -> dict:
    return {"id": i.id, "invoice_number": i.invoice_number, "enrollment_id": i.enrollment_id,
            "billing_period": i.billing_period, "issue_date": i.issue_date, "due_date": i.due_date,
            "subtotal": i.subtotal, "concession_total": i.concession_total, "fine_amount": i.fine_amount,
            "total_amount": i.total_amount, "paid_amount": i.paid_amount, "balance": balance(i), "status": i.status}


def select_items(items: list[FeeStructureItem], year_start_month: int, y: int, m: int) -> list[FeeStructureItem]:
    """Which structure items fall into the billing month y-m.

    monthly: every month. quarterly: Mar/Jun/Sep/Dec. half_yearly: Jun/Dec.
    annual and one_time: the first month of the academic year. An item with an explicit due_date is billed
    only in the month of that date, whatever its frequency.
    """
    out = []
    for it in items:
        if it.due_date is not None:
            if (it.due_date.year, it.due_date.month) == (y, m):
                out.append(it)
            continue
        f = it.frequency
        if (f == "monthly" or (f == "quarterly" and m in QUARTER_MONTHS) or (f == "half_yearly" and m in HALF_MONTHS)
                or (f in ("annual", "one_time") and m == year_start_month)):
            out.append(it)
    return out


def concession_for(assign: StudentFeeAssignment, con: FeeConcession | None, lines: list[tuple[int, float]]) -> float:
    """Concession amount for one invoice, from (category_id, amount) lines."""
    subtotal = sum(a for _, a in lines)
    if con is not None:
        eligible = sum(a for c, a in lines if con.applies_to_category_id in (None, c))
        amt = eligible * float(con.value) / 100 if con.concession_type == "percent" else min(float(con.value), eligible)
    elif assign.concession_amount:
        amt = min(float(assign.concession_amount), subtotal)
    else:
        amt = 0.0
    return round(min(amt, subtotal), 2)


class GenerateIn(BaseModel):
    grade_id: int | None = None
    section_id: uuid.UUID | None = None
    billing_period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM")
    due_date: date | None = None
    fee_category_ids: list[int] | None = None


@router.post("/fees/invoices/generate")
async def generate(body: GenerateIn, cu: CurrentUser = Depends(require_permission("fees:invoice")),
                   db: AsyncSession = Depends(get_db)):
    if not body.grade_id and not body.section_id:
        raise ValidationFailed("Provide grade_id or section_id")
    y, m = int(body.billing_period[:4]), int(body.billing_period[5:])
    q = (select(Enrollment, StudentFeeAssignment, Section).join(Section, Section.id == Enrollment.section_id)
         .outerjoin(StudentFeeAssignment, StudentFeeAssignment.enrollment_id == Enrollment.id)
         .where(Enrollment.status == "active").order_by(Enrollment.roll_number))
    q = q.where(Section.id == body.section_id) if body.section_id else q.where(Section.grade_id == body.grade_id)
    rows = (await db.execute(q)).all()
    if not rows:
        raise ValidationFailed("No active students found")
    created = existing = no_assignment = nothing_due = 0
    issue = date.today()
    items_cache: dict = {}
    years: dict = {}
    for enr, assign, sec in rows:
        if assign is None or assign.status != "active":
            no_assignment += 1
            continue
        if (await db.execute(select(FeeInvoice.id).where(FeeInvoice.enrollment_id == enr.id,
                                                         FeeInvoice.billing_period == body.billing_period))).first():
            existing += 1
            continue
        if assign.fee_structure_id not in items_cache:
            items_cache[assign.fee_structure_id] = (await db.execute(select(FeeStructureItem).where(
                FeeStructureItem.fee_structure_id == assign.fee_structure_id))).scalars().all()
        if sec.academic_year_id not in years:
            years[sec.academic_year_id] = (await db.get(AcademicYear, sec.academic_year_id)).start_date.month
        chosen = select_items(items_cache[assign.fee_structure_id], years[sec.academic_year_id], y, m)
        if body.fee_category_ids:
            chosen = [i for i in chosen if i.fee_category_id in body.fee_category_ids]
        if not chosen:
            nothing_due += 1
            continue
        lines = [(i.fee_category_id, d(i.amount)) for i in chosen]
        con = await db.get(FeeConcession, assign.concession_id) if assign.concession_id else None
        discount = concession_for(assign, con, lines)
        subtotal = round(sum(a for _, a in lines), 2)
        due = body.due_date or min(
            [i.due_date for i in chosen if i.due_date] or
            [date(y, m, min(max([i.due_day or 10 for i in chosen]), monthrange(y, m)[1]))])
        number = await next_code(db, f"INV{y}-", FeeInvoice.invoice_number, 5)
        inv = FeeInvoice(invoice_number=number, enrollment_id=enr.id, billing_period=body.billing_period,
                         issue_date=issue, due_date=due, subtotal=subtotal, concession_total=discount,
                         fine_amount=0, total_amount=round(subtotal - discount, 2), paid_amount=0)
        refresh_status(inv)
        db.add(inv)
        await db.flush()
        cats = {c.id: c.name for c in (await db.execute(select(FeeCategory))).scalars()}
        for cid, amt in lines:
            db.add(FeeInvoiceItem(invoice_id=inv.id, fee_category_id=cid, description=cats.get(cid), amount=amt))
        created += 1
    await db.flush()
    await audit(db, cu.id, "generate", "fee_invoices", None, None, {"period": body.billing_period, "created": created})
    return {"created": created, "already_existed": existing, "no_fee_assignment": no_assignment,
            "nothing_due_this_period": nothing_due}


async def _students_map(db: AsyncSession, enr_ids: list[uuid.UUID]) -> dict:
    if not enr_ids:
        return {}
    rows = (await db.execute(select(Enrollment.id, Student.id, Student.first_name, Student.last_name,
                                    Student.admission_number, Section.name, Grade.name, Section.id)
                             .join(Student, Student.id == Enrollment.student_id)
                             .join(Section, Section.id == Enrollment.section_id)
                             .join(Grade, Grade.id == Section.grade_id).where(Enrollment.id.in_(enr_ids)))).all()
    return {e: {"student_id": s, "name": f"{f} {l}", "admission_number": a, "section": sec, "grade": g,
                "section_id": secid} for e, s, f, l, a, sec, g, secid in rows}


async def _scope(db: AsyncSession, cu: CurrentUser, q):
    if cu.has_admin_scope:
        return q
    ids = await visible_student_ids(db, cu) or []
    return q.where(FeeInvoice.enrollment_id.in_(select(Enrollment.id).where(Enrollment.student_id.in_(ids))))


@router.get("/fees/invoices")
async def list_invoices(status: str | None = None, section_id: uuid.UUID | None = None, student_id: uuid.UUID | None = None,
                        billing_period: str | None = None, page: PageParams = Depends(),
                        cu: CurrentUser = Depends(require_permission("fees:read")), db: AsyncSession = Depends(get_db)):
    q = await _scope(db, cu, select(FeeInvoice).order_by(FeeInvoice.issue_date.desc(), FeeInvoice.invoice_number.desc()))
    if status:
        q = q.where(FeeInvoice.status == status)
    if billing_period:
        q = q.where(FeeInvoice.billing_period == billing_period)
    if section_id:
        q = q.where(FeeInvoice.enrollment_id.in_(select(Enrollment.id).where(Enrollment.section_id == section_id)))
    if student_id:
        q = q.where(FeeInvoice.enrollment_id.in_(select(Enrollment.id).where(Enrollment.student_id == student_id)))
    res = await paginate(db, q, page, lambda r: _out(r[0]))
    people = await _students_map(db, [i["enrollment_id"] for i in res["items"]])
    for i in res["items"]:
        i["student"] = people.get(i["enrollment_id"])
    return res


async def _load(db: AsyncSession, cu: CurrentUser, iid: uuid.UUID, lock: bool = False) -> FeeInvoice:
    q = select(FeeInvoice).where(FeeInvoice.id == iid)
    if lock:
        q = q.with_for_update()
    inv = (await db.execute(q)).scalar_one_or_none()
    if inv is None:
        raise NotFound("Invoice not found")
    if not cu.has_admin_scope:
        enr = await db.get(Enrollment, inv.enrollment_id)
        if enr.student_id not in (await visible_student_ids(db, cu) or []):
            raise NotFound("Invoice not found")
    return inv


@router.get("/fees/invoices/{iid}")
async def get_invoice(iid: uuid.UUID, cu: CurrentUser = Depends(require_permission("fees:read")),
                      db: AsyncSession = Depends(get_db)):
    inv = await _load(db, cu, iid)
    items = (await db.execute(select(FeeInvoiceItem).where(FeeInvoiceItem.invoice_id == inv.id))).scalars().all()
    pays = (await db.execute(select(FeePayment, Receipt.receipt_number, Receipt.id).outerjoin(
        Receipt, Receipt.payment_id == FeePayment.id).where(FeePayment.invoice_id == inv.id)
        .order_by(FeePayment.payment_date, FeePayment.created_at))).all()
    return {**_out(inv), "student": (await _students_map(db, [inv.enrollment_id])).get(inv.enrollment_id),
            "items": [{"fee_category_id": i.fee_category_id, "description": i.description, "amount": i.amount} for i in items],
            "payments": [{"id": p.id, "amount": p.amount, "payment_date": p.payment_date, "payment_mode": p.payment_mode,
                          "status": p.status, "receipt_number": rn, "receipt_id": rid} for p, rn, rid in pays]}


@router.post("/fees/invoices/{iid}/cancel")
async def cancel(iid: uuid.UUID, reason: str = Query(min_length=3, max_length=255),
                 cu: CurrentUser = Depends(require_permission("fees:invoice")), db: AsyncSession = Depends(get_db)):
    inv = await _load(db, cu, iid, lock=True)
    if inv.status == "cancelled":
        raise Conflict("Already cancelled")
    inv.status = "cancelled"
    await db.flush()
    await audit(db, cu.id, "cancel", "fee_invoice", str(inv.id), None, {"reason": reason, "paid": d(inv.paid_amount)})
    return _out(inv)


class FineIn(BaseModel):
    amount: float = Field(gt=0, le=1_000_000)
    reason: str = Field(min_length=3, max_length=255)


@router.post("/fees/invoices/{iid}/fine")
async def add_fine(iid: uuid.UUID, body: FineIn, cu: CurrentUser = Depends(require_permission("fees:invoice")),
                   db: AsyncSession = Depends(get_db)):
    inv = await _load(db, cu, iid, lock=True)
    if inv.status in ("cancelled", "paid"):
        raise Conflict(f"A fine cannot be added to a {inv.status} invoice")
    inv.fine_amount = round(d(inv.fine_amount) + body.amount, 2)
    inv.total_amount = round(d(inv.total_amount) + body.amount, 2)
    refresh_status(inv)
    await db.flush()
    await audit(db, cu.id, "fine", "fee_invoice", str(inv.id), None, {"amount": body.amount, "reason": body.reason})
    return _out(inv)


# ------------------------------------------------------------------ ledger


@router.get("/students/{sid}/fees")
async def ledger(sid: uuid.UUID, cu: CurrentUser = Depends(require_permission("fees:read")),
                 db: AsyncSession = Depends(get_db)):
    if await db.get(Student, sid) is None:
        raise NotFound("Student not found")
    await assert_student_visible(db, cu, sid)
    ids = select(Enrollment.id).where(Enrollment.student_id == sid)
    invs = (await db.execute(select(FeeInvoice).where(FeeInvoice.enrollment_id.in_(ids)).order_by(FeeInvoice.issue_date))).scalars().all()
    pays = (await db.execute(select(FeePayment, FeeInvoice.invoice_number, Receipt.receipt_number)
                             .join(FeeInvoice, FeeInvoice.id == FeePayment.invoice_id)
                             .outerjoin(Receipt, Receipt.payment_id == FeePayment.id)
                             .where(FeeInvoice.enrollment_id.in_(ids)).order_by(FeePayment.payment_date))).all()
    live = [i for i in invs if i.status != "cancelled"]
    return {"student_id": sid, "total_billed": round(sum(d(i.total_amount) for i in live), 2),
            "total_paid": round(sum(d(i.paid_amount) for i in live), 2),
            "balance": round(sum(balance(i) for i in live), 2),
            "invoices": [_out(i) for i in invs],
            "payments": [{"id": p.id, "invoice_number": n, "receipt_number": r, "amount": p.amount,
                          "payment_date": p.payment_date, "payment_mode": p.payment_mode, "status": p.status}
                         for p, n, r in pays]}


# ------------------------------------------------------------------ pending & reminders


def _staff_only(cu: CurrentUser) -> None:
    if not cu.has_admin_scope:
        raise Forbidden("This list is for the accounts office")


async def _pending_rows(db: AsyncSession, grade_id, section_id, min_days: int):
    cutoff = date.today() - timedelta(days=max(min_days, 0))
    q = (select(FeeInvoice).where(FeeInvoice.status.in_(["pending", "partial", "overdue"]),
                                  FeeInvoice.due_date <= cutoff)
         .order_by(FeeInvoice.due_date))
    if section_id:
        q = q.where(FeeInvoice.enrollment_id.in_(select(Enrollment.id).where(Enrollment.section_id == section_id)))
    if grade_id:
        q = q.where(FeeInvoice.enrollment_id.in_(select(Enrollment.id).join(Section, Section.id == Enrollment.section_id)
                                                 .where(Section.grade_id == grade_id)))
    invs = [i for i in (await db.execute(q)).scalars() if balance(i) > 0]
    people = await _students_map(db, list({i.enrollment_id for i in invs}))
    by_student: dict = {}
    for i in invs:
        p = people[i.enrollment_id]
        g = by_student.setdefault(p["student_id"], {**p, "total_due": 0.0, "oldest_due_date": i.due_date,
                                                    "max_days_overdue": 0, "invoices": []})
        g["total_due"] = round(g["total_due"] + balance(i), 2)
        g["max_days_overdue"] = max(g["max_days_overdue"], (date.today() - i.due_date).days)
        g["invoices"].append({"id": i.id, "invoice_number": i.invoice_number, "balance": balance(i),
                              "due_date": i.due_date, "last_reminder_at": i.last_reminder_at})
    return invs, by_student


@router.get("/fees/pending")
async def pending(grade_id: int | None = None, section_id: uuid.UUID | None = None, min_days_overdue: int = 0,
                  cu: CurrentUser = Depends(require_permission("fees:read")), db: AsyncSession = Depends(get_db)):
    _staff_only(cu)
    _, by_student = await _pending_rows(db, grade_id, section_id, min_days_overdue)
    items = sorted(by_student.values(), key=lambda r: -r["total_due"])
    contacts = await guardian_contacts(db, [r["student_id"] for r in items])
    for r in items:
        r["guardians"] = [{"name": g["name"], "phone": g["phone"], "email": g["email"], "is_primary": g["is_primary"]}
                          for g in contacts.get(r["student_id"], [])]
    return {"total_students": len(items), "total_due": round(sum(r["total_due"] for r in items), 2), "items": items}


class RemindIn(BaseModel):
    student_ids: list[uuid.UUID] | None = None
    grade_id: int | None = None
    section_id: uuid.UUID | None = None
    min_days_overdue: int = 1
    force: bool = False


async def send_reminders(db: AsyncSession, student_ids: list[uuid.UUID] | None, grade_id, section_id, min_days: int,
                         force: bool = False) -> dict:
    """SMS + in-app + email to guardians of students with dues. This is the only place SMS is sent."""
    invs, by_student = await _pending_rows(db, grade_id, section_id, min_days)
    cooldown = datetime.now(timezone.utc) - timedelta(days=settings.fee_reminder_interval_days)
    by_inv: dict = {}
    for i in invs:
        by_inv.setdefault(i.enrollment_id, []).append(i)
    contacts = await guardian_contacts(db, list(by_student))
    sent = skipped_recent = no_contact = 0
    enr_student = {i["id"]: sid for sid, r in by_student.items() for i in r["invoices"]}
    for sid, row in by_student.items():
        if student_ids is not None and sid not in student_ids:
            continue
        group = [i for lst in by_inv.values() for i in lst if enr_student.get(i.id) == sid]
        if not force and all(i.last_reminder_at and i.last_reminder_at > cooldown for i in group):
            skipped_recent += 1
            continue
        gs = contacts.get(sid, [])
        phones = [g["phone"] for g in gs if g["is_primary"] and g["phone"]] or [g["phone"] for g in gs[:1] if g["phone"]]
        users = [g["user_id"] for g in gs if g["user_id"]]
        emails = [g["email"] for g in gs if not g["user_id"] and g["email"]]
        if not (phones or users or emails):
            no_contact += 1
            continue
        due = f"{row['total_due']:.2f}"
        await notify(
            db, users, type="fee_due", title=f"Fee reminder for {row['name']}",
            body=f"Dear parent, fees of Rs {due} for {row['name']} ({row['grade']} {row['section']}) are pending. "
                 "Please pay at the school office.",
            sms_to=phones, extra_email_to=emails, payload={"student_id": str(sid), "amount": due},
        )
        now = datetime.now(timezone.utc)
        for i in group:
            i.last_reminder_at = now
        sent += 1
    await db.flush()
    return {"reminders_sent": sent, "skipped_recently_reminded": skipped_recent, "no_contact_details": no_contact}


@router.post("/fees/pending/remind")
async def remind(body: RemindIn, cu: CurrentUser = Depends(require_permission("fees:remind")),
                 db: AsyncSession = Depends(get_db)):
    if not (body.student_ids or body.grade_id or body.section_id):
        raise ValidationFailed("Select students, a section or a grade")
    res = await send_reminders(db, body.student_ids, body.grade_id, body.section_id, body.min_days_overdue, body.force)
    await audit(db, cu.id, "remind", "fee_invoices", None, None, res)
    return res
