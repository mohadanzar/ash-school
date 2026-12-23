"""Offline fee collection, receipts, reversals and refunds."""
import io
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import PageParams, paginate
from app.core.permissions import CurrentUser, require_permission, visible_student_ids
from app.modules.administration.accounts import next_code
from app.modules.administration.models import SchoolProfile
from app.modules.communication.notifications import notify
from app.modules.finance.common import balance, d, guardian_contacts, refresh_status
from app.modules.finance.models import FeeCategory, FeeInvoice, FeeInvoiceItem, FeePayment, FeeRefund, Receipt
from app.modules.students.models import Enrollment, Student

router = APIRouter(tags=["fees"])

MODES = "^(cash|cheque|upi|bank_transfer|card_pos|dd)$"
COUNTED = ("received", "cleared")


class PaymentIn(BaseModel):
    invoice_id: uuid.UUID
    amount: float = Field(gt=0, le=10_000_000)
    payment_date: date | None = None
    payment_mode: str = Field(pattern=MODES)
    reference_number: str | None = Field(default=None, max_length=60)
    bank_name: str | None = Field(default=None, max_length=100)
    paid_by_guardian_id: uuid.UUID | None = None
    remarks: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=64)


def _pay(p: FeePayment, receipt: Receipt | None = None) -> dict:
    out = {"id": p.id, "invoice_id": p.invoice_id, "amount": p.amount, "payment_date": p.payment_date,
           "payment_mode": p.payment_mode, "reference_number": p.reference_number, "bank_name": p.bank_name,
           "status": p.status, "remarks": p.remarks, "collected_by": p.collected_by}
    if receipt:
        out["receipt"] = {"id": receipt.id, "receipt_number": receipt.receipt_number, "is_void": receipt.is_void}
    return out


@router.post("/fees/payments", status_code=201)
async def record_payment(body: PaymentIn, cu: CurrentUser = Depends(require_permission("fees:collect")),
                         db: AsyncSession = Depends(get_db)):
    if body.idempotency_key:
        prev = (await db.execute(select(FeePayment).where(FeePayment.idempotency_key == body.idempotency_key))).scalar_one_or_none()
        if prev is not None:
            r = (await db.execute(select(Receipt).where(Receipt.payment_id == prev.id))).scalar_one_or_none()
            return _pay(prev, r)
    day = body.payment_date or date.today()
    if day > date.today():
        raise ValidationFailed("Payment date cannot be in the future")
    if body.payment_mode != "cash" and not body.reference_number:
        raise ValidationFailed("A reference number (cheque, UTR, transaction id) is required for non-cash payments")
    inv = (await db.execute(select(FeeInvoice).where(FeeInvoice.id == body.invoice_id).with_for_update())).scalar_one_or_none()
    if inv is None:
        raise NotFound("Invoice not found")
    if inv.status == "cancelled":
        raise Conflict("This invoice is cancelled")
    due = balance(inv)
    if due <= 0:
        raise Conflict("This invoice is already fully paid")
    if round(body.amount, 2) > due:
        raise ValidationFailed(f"Amount exceeds the balance of {due:.2f}")
    p = FeePayment(invoice_id=inv.id, amount=round(body.amount, 2), payment_date=day, payment_mode=body.payment_mode,
                   reference_number=body.reference_number, bank_name=body.bank_name,
                   paid_by_guardian_id=body.paid_by_guardian_id, collected_by=cu.id, remarks=body.remarks,
                   idempotency_key=body.idempotency_key, status="received")
    db.add(p)
    inv.paid_amount = round(d(inv.paid_amount) + p.amount, 2)
    refresh_status(inv)
    await db.flush()
    number = await next_code(db, f"RCP{day.year}-", Receipt.receipt_number, 5)
    r = Receipt(receipt_number=number, payment_id=p.id)
    db.add(r)
    await db.flush()
    await audit(db, cu.id, "collect", "fee_payment", str(p.id), None, {"amount": p.amount, "invoice": inv.invoice_number})
    await _notify_guardians(db, inv, p, r)
    return _pay(p, r)


async def _notify_guardians(db: AsyncSession, inv: FeeInvoice, p: FeePayment, r: Receipt) -> None:
    enr = await db.get(Enrollment, inv.enrollment_id)
    stu = await db.get(Student, enr.student_id)
    gs = (await guardian_contacts(db, [stu.id])).get(stu.id, [])
    await notify(db, [g["user_id"] for g in gs if g["user_id"]], type="payment_received",
                 title=f"Payment received for {stu.first_name}",
                 body=f"Rs {d(p.amount):.2f} received on {p.payment_date:%d %b %Y}. Receipt {r.receipt_number}. "
                      f"Balance on {inv.invoice_number}: Rs {balance(inv):.2f}.",
                 extra_email_to=[g["email"] for g in gs if not g["user_id"] and g["email"]],
                 payload={"receipt_id": str(r.id)})


@router.get("/fees/payments")
async def payments(from_: date | None = Query(default=None, alias="from"), to: date | None = None, mode: str | None = None,
                   collected_by: uuid.UUID | None = None, status: str | None = None, page: PageParams = Depends(),
                   cu: CurrentUser = Depends(require_permission("fees:read")), db: AsyncSession = Depends(get_db)):
    if not cu.has_admin_scope:
        raise Forbidden("The collection register is for the accounts office")
    q = select(FeePayment, Receipt.receipt_number, FeeInvoice.invoice_number).join(
        FeeInvoice, FeeInvoice.id == FeePayment.invoice_id).outerjoin(Receipt, Receipt.payment_id == FeePayment.id).order_by(
        FeePayment.payment_date.desc(), FeePayment.created_at.desc())
    if from_:
        q = q.where(FeePayment.payment_date >= from_)
    if to:
        q = q.where(FeePayment.payment_date <= to)
    if mode:
        q = q.where(FeePayment.payment_mode == mode)
    if collected_by:
        q = q.where(FeePayment.collected_by == collected_by)
    if status:
        q = q.where(FeePayment.status == status)
    return await paginate(db, q, page, lambda r: {**_pay(r[0]), "receipt_number": r[1], "invoice_number": r[2]})


async def _payment_for_update(db: AsyncSession, pid: uuid.UUID) -> tuple[FeePayment, FeeInvoice]:
    p = (await db.execute(select(FeePayment).where(FeePayment.id == pid).with_for_update())).scalar_one_or_none()
    if p is None:
        raise NotFound("Payment not found")
    inv = (await db.execute(select(FeeInvoice).where(FeeInvoice.id == p.invoice_id).with_for_update())).scalar_one()
    return p, inv


async def reverse_payment(db: AsyncSession, cu: CurrentUser, pid: uuid.UUID, reason: str) -> FeePayment:
    p, inv = await _payment_for_update(db, pid)
    if p.status not in COUNTED:
        raise Conflict(f"This payment is already {p.status}")
    refunded = (await db.execute(select(func.coalesce(func.sum(FeeRefund.amount), 0)).where(FeeRefund.payment_id == p.id))).scalar_one()
    if d(refunded) > 0:
        raise Conflict("This payment has refunds and cannot be reversed")
    p.status = "reversed"
    inv.paid_amount = round(d(inv.paid_amount) - d(p.amount), 2)
    if inv.status != "cancelled":
        inv.status = "pending"
        refresh_status(inv)
    r = (await db.execute(select(Receipt).where(Receipt.payment_id == p.id))).scalar_one_or_none()
    if r:
        r.is_void, r.void_reason = True, reason
    await db.flush()
    await audit(db, cu.id, "reverse", "fee_payment", str(p.id), {"status": "received"}, {"reason": reason})
    return p


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/fees/payments/{pid}/reverse")
async def reverse(pid: uuid.UUID, body: ReasonIn, cu: CurrentUser = Depends(require_permission("fees:reverse")),
                  db: AsyncSession = Depends(get_db)):
    return _pay(await reverse_payment(db, cu, pid, body.reason))


class RefundIn(BaseModel):
    amount: float = Field(gt=0)
    reason: str = Field(min_length=3, max_length=500)
    mode: str | None = Field(default=None, pattern=MODES)


@router.post("/fees/payments/{pid}/refund", status_code=201)
async def refund(pid: uuid.UUID, body: RefundIn, cu: CurrentUser = Depends(require_permission("fees:refund")),
                 db: AsyncSession = Depends(get_db)):
    p, inv = await _payment_for_update(db, pid)
    if p.status not in COUNTED:
        raise Conflict(f"A {p.status} payment cannot be refunded")
    refundable_cat = (await db.execute(select(FeeCategory.id).join(FeeInvoiceItem, FeeInvoiceItem.fee_category_id == FeeCategory.id)
                                       .where(FeeInvoiceItem.invoice_id == inv.id, FeeCategory.is_refundable.is_(True)).limit(1))).first()
    if inv.status != "cancelled" and not refundable_cat:
        raise Conflict("Only payments on cancelled invoices or refundable fees (such as deposits) can be refunded")
    done = d((await db.execute(select(func.coalesce(func.sum(FeeRefund.amount), 0)).where(FeeRefund.payment_id == p.id))).scalar_one())
    if round(body.amount, 2) > round(d(p.amount) - done, 2):
        raise ValidationFailed(f"Only {d(p.amount) - done:.2f} can still be refunded")
    r = FeeRefund(payment_id=p.id, amount=round(body.amount, 2), reason=body.reason, refunded_on=date.today(),
                  mode=body.mode, approved_by=cu.id)
    db.add(r)
    await db.flush()
    await audit(db, cu.id, "refund", "fee_payment", str(p.id), None, {"amount": r.amount, "reason": body.reason})
    return {"id": r.id, "payment_id": p.id, "amount": r.amount, "refunded_on": r.refunded_on, "status": r.status}


# ------------------------------------------------------------------ receipts


async def _receipt_row(db: AsyncSession, cu: CurrentUser, rid: uuid.UUID):
    row = (await db.execute(select(Receipt, FeePayment, FeeInvoice, Student).join(FeePayment, FeePayment.id == Receipt.payment_id)
                            .join(FeeInvoice, FeeInvoice.id == FeePayment.invoice_id)
                            .join(Enrollment, Enrollment.id == FeeInvoice.enrollment_id)
                            .join(Student, Student.id == Enrollment.student_id).where(Receipt.id == rid))).first()
    if row is None or (not cu.has_admin_scope and row[3].id not in (await visible_student_ids(db, cu) or [])):
        raise NotFound("Receipt not found")
    return row


def _r_out(r: Receipt, p: FeePayment, inv: FeeInvoice, s: Student) -> dict:
    return {"id": r.id, "receipt_number": r.receipt_number, "issued_on": r.issued_on, "is_void": r.is_void,
            "void_reason": r.void_reason, "amount": p.amount, "payment_date": p.payment_date,
            "payment_mode": p.payment_mode, "reference_number": p.reference_number, "invoice_number": inv.invoice_number,
            "invoice_balance": balance(inv), "student_id": s.id, "student": f"{s.first_name} {s.last_name}",
            "admission_number": s.admission_number}


@router.get("/receipts")
async def list_receipts(from_: date | None = Query(default=None, alias="from"), to: date | None = None,
                        student_id: uuid.UUID | None = None, page: PageParams = Depends(),
                        cu: CurrentUser = Depends(require_permission("receipts:read")), db: AsyncSession = Depends(get_db)):
    q = (select(Receipt, FeePayment, FeeInvoice, Student).join(FeePayment, FeePayment.id == Receipt.payment_id)
         .join(FeeInvoice, FeeInvoice.id == FeePayment.invoice_id).join(Enrollment, Enrollment.id == FeeInvoice.enrollment_id)
         .join(Student, Student.id == Enrollment.student_id).order_by(Receipt.issued_on.desc()))
    if not cu.has_admin_scope:
        q = q.where(Student.id.in_(await visible_student_ids(db, cu) or []))
    if from_:
        q = q.where(FeePayment.payment_date >= from_)
    if to:
        q = q.where(FeePayment.payment_date <= to)
    if student_id:
        q = q.where(Student.id == student_id)
    return await paginate(db, q, page, lambda r: _r_out(*r))


@router.get("/receipts/{rid}")
async def get_receipt(rid: uuid.UUID, cu: CurrentUser = Depends(require_permission("receipts:read")), db: AsyncSession = Depends(get_db)):
    return _r_out(*await _receipt_row(db, cu, rid))


def build_receipt_pdf(school: SchoolProfile | None, r: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A5
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A5, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Receipt {r['receipt_number']}")
    st = getSampleStyleSheet()
    story = [Paragraph(school.name if school else "School", st["Title"]), Paragraph("Fee receipt", st["Heading3"])]
    if r["is_void"]:
        story.append(Paragraph(f"<b>VOID</b> - {r['void_reason'] or ''}", st["Normal"]))
    rows = [["Receipt no.", r["receipt_number"]], ["Date", f"{r['payment_date']:%d %b %Y}"],
            ["Student", f"{r['student']} ({r['admission_number']})"], ["Invoice", r["invoice_number"]],
            ["Mode", r["payment_mode"].replace("_", " ").title() + (f" - {r['reference_number']}" if r["reference_number"] else "")],
            ["Amount paid", f"Rs {d(r['amount']):.2f}"], ["Balance on invoice", f"Rs {d(r['invoice_balance']):.2f}"]]
    t = Table(rows, colWidths=[40 * mm, 75 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                           ("FONTSIZE", (0, 0), (-1, -1), 9)]))
    story += [Spacer(1, 4 * mm), t, Spacer(1, 14 * mm), Paragraph("Authorised signatory", st["Normal"])]
    doc.build(story)
    return buf.getvalue()


@router.get("/receipts/{rid}/pdf")
async def receipt_pdf(rid: uuid.UUID, cu: CurrentUser = Depends(require_permission("receipts:read")), db: AsyncSession = Depends(get_db)):
    out = _r_out(*await _receipt_row(db, cu, rid))
    school = (await db.execute(select(SchoolProfile))).scalar_one_or_none()
    return Response(build_receipt_pdf(school, out), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{out["receipt_number"]}.pdf"'})


@router.post("/receipts/{rid}/void")
async def void_receipt(rid: uuid.UUID, body: ReasonIn, cu: CurrentUser = Depends(require_permission("receipts:void")),
                       db: AsyncSession = Depends(get_db)):
    r, p, _, _ = await _receipt_row(db, cu, rid)
    if r.is_void:
        raise Conflict("This receipt is already void")
    await reverse_payment(db, cu, p.id, body.reason)
    return _r_out(*await _receipt_row(db, cu, rid))


@router.post("/receipts/{rid}/resend", status_code=204)
async def resend(rid: uuid.UUID, cu: CurrentUser = Depends(require_permission("receipts:read")), db: AsyncSession = Depends(get_db)):
    if not cu.has_admin_scope:
        raise NotFound("Receipt not found")
    r, p, inv, _ = await _receipt_row(db, cu, rid)
    if r.is_void:
        raise Conflict("A void receipt cannot be sent")
    await _notify_guardians(db, inv, p, r)
