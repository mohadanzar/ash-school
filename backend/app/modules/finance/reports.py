"""Financial reports (json | csv | pdf)."""
import csv
import io
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import ValidationFailed
from app.core.permissions import CurrentUser, require_permission
from app.core.year import current_year_id
from app.modules.administration.models import AcademicYear, Grade, Section
from app.modules.finance.common import balance, d
from app.modules.finance.models import (
    Budget,
    Expense,
    ExpenseCategory,
    FeeInvoice,
    FeePayment,
    FeeRefund,
    Receipt,
)
from app.modules.students.models import Enrollment

router = APIRouter(tags=["finance-reports"])
Perm = require_permission("reports:view_financial")
COUNTED = ("received", "cleared")


def render(title: str, columns: list[str], rows: list[list], fmt: str, extra: dict | None = None):
    if fmt == "json":
        return {"title": title, "columns": columns, "rows": rows, **(extra or {})}
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(columns)
        w.writerows(rows)
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{title.lower().replace(" ", "-")}.csv"'})
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), title=title)
    t = Table([columns] + [[("" if c is None else str(c)) for c in r] for r in rows], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                           ("FONTSIZE", (0, 0), (-1, -1), 8)]))
    doc.build([Paragraph(title, getSampleStyleSheet()["Title"]), Spacer(1, 6), t])
    return Response(out.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{title.lower().replace(" ", "-")}.pdf"'})


Fmt = Query(default="json", pattern="^(json|csv|pdf)$", alias="format")


@router.get("/reports/finance/collection-summary")
async def collection_summary(from_: date = Query(alias="from"), to: date = Query(), fmt: str = Fmt,
                             cu: CurrentUser = Depends(Perm), db: AsyncSession = Depends(get_db)):
    if to < from_:
        raise ValidationFailed("'to' is before 'from'")
    rows = (await db.execute(select(FeePayment.payment_date, FeePayment.payment_mode, func.count(), func.sum(FeePayment.amount))
                             .where(FeePayment.payment_date.between(from_, to), FeePayment.status.in_(COUNTED))
                             .group_by(FeePayment.payment_date, FeePayment.payment_mode)
                             .order_by(FeePayment.payment_date, FeePayment.payment_mode))).all()
    data = [[str(day), mode, n, d(total)] for day, mode, n, total in rows]
    by_mode: dict[str, float] = {}
    for _, mode, _, total in data:
        by_mode[mode] = round(by_mode.get(mode, 0) + total, 2)
    return render("Collection summary", ["date", "mode", "payments", "amount"], data, fmt,
                  {"total": round(sum(r[3] for r in data), 2), "by_mode": by_mode})


@router.get("/reports/finance/outstanding")
async def outstanding(fmt: str = Fmt, cu: CurrentUser = Depends(Perm), db: AsyncSession = Depends(get_db)):
    today = date.today()
    buckets = {"not_due": 0.0, "0-30": 0.0, "31-60": 0.0, "60+": 0.0}
    counts = dict.fromkeys(buckets, 0)
    invs = (await db.execute(select(FeeInvoice).where(FeeInvoice.status.in_(["pending", "partial", "overdue"])))).scalars()
    for i in invs:
        bal = balance(i)
        if bal <= 0:
            continue
        age = (today - i.due_date).days
        key = "not_due" if age <= 0 else "0-30" if age <= 30 else "31-60" if age <= 60 else "60+"
        buckets[key] = round(buckets[key] + bal, 2)
        counts[key] += 1
    rows = [[k, counts[k], v] for k, v in buckets.items()]
    return render("Outstanding dues ageing", ["bucket (days overdue)", "invoices", "amount"], rows, fmt,
                  {"total": round(sum(buckets.values()), 2)})


@router.get("/reports/finance/income-expense")
async def income_expense(year: uuid.UUID | None = None, fmt: str = Fmt, cu: CurrentUser = Depends(Perm),
                         db: AsyncSession = Depends(get_db)):
    ay = await db.get(AcademicYear, year or await current_year_id(db))
    if ay is None:
        raise ValidationFailed("Unknown academic year")
    inc: dict[str, float] = {}
    for day, amt in (await db.execute(select(FeePayment.payment_date, FeePayment.amount).where(
            FeePayment.payment_date.between(ay.start_date, ay.end_date), FeePayment.status.in_(COUNTED)))).all():
        inc[day.strftime("%Y-%m")] = inc.get(day.strftime("%Y-%m"), 0) + d(amt)
    for day, amt in (await db.execute(select(FeeRefund.refunded_on, FeeRefund.amount).where(
            FeeRefund.refunded_on.between(ay.start_date, ay.end_date)))).all():
        inc[day.strftime("%Y-%m")] = inc.get(day.strftime("%Y-%m"), 0) - d(amt)
    exp: dict[str, float] = {}
    for day, amt in (await db.execute(select(Expense.expense_date, Expense.amount).where(
            Expense.expense_date.between(ay.start_date, ay.end_date), Expense.status == "approved"))).all():
        exp[day.strftime("%Y-%m")] = exp.get(day.strftime("%Y-%m"), 0) + d(amt)
    months = sorted(set(inc) | set(exp))
    rows = [[m, round(inc.get(m, 0), 2), round(exp.get(m, 0), 2), round(inc.get(m, 0) - exp.get(m, 0), 2)] for m in months]
    return render("Income vs expense", ["month", "income", "expense", "net"], rows, fmt,
                  {"total_income": round(sum(inc.values()), 2), "total_expense": round(sum(exp.values()), 2)})


@router.get("/reports/finance/grade-wise")
async def grade_wise(fmt: str = Fmt, cu: CurrentUser = Depends(Perm), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Grade.name, Grade.level_order, FeeInvoice)
        .join(Section, Section.grade_id == Grade.id).join(Enrollment, Enrollment.section_id == Section.id)
        .join(FeeInvoice, FeeInvoice.enrollment_id == Enrollment.id).where(FeeInvoice.status != "cancelled"))).all()
    agg: dict[str, list] = {}
    for name, order, inv in rows:
        a = agg.setdefault(name, [order, 0.0, 0.0, 0.0])
        a[1] += d(inv.total_amount)
        a[2] += d(inv.paid_amount)
        a[3] += balance(inv)
    data = [[n, round(v[1], 2), round(v[2], 2), round(v[3], 2)] for n, v in sorted(agg.items(), key=lambda kv: kv[1][0])]
    return render("Grade-wise collection", ["grade", "billed", "collected", "outstanding"], data, fmt)


@router.get("/reports/finance/budget-vs-actual")
async def budget_vs_actual(year: uuid.UUID | None = None, fmt: str = Fmt, cu: CurrentUser = Depends(Perm),
                           db: AsyncSession = Depends(get_db)):
    yid = year or await current_year_id(db)
    planned = {c: d(a) for c, a in (await db.execute(select(Budget.category_id, Budget.planned_amount).where(
        Budget.academic_year_id == yid))).all()}
    actual = {c: d(a) for c, a in (await db.execute(select(Expense.category_id, func.sum(Expense.amount)).where(
        Expense.academic_year_id == yid, Expense.status == "approved").group_by(Expense.category_id))).all()}
    names = {i: n for i, n in (await db.execute(select(ExpenseCategory.id, ExpenseCategory.name))).all()}
    rows = []
    for c in sorted(set(planned) | set(actual), key=lambda x: names.get(x, "")):
        p, a = planned.get(c, 0.0), actual.get(c, 0.0)
        rows.append([names.get(c), p, a, round(p - a, 2), round(a * 100 / p, 1) if p else None])
    return render("Budget vs actual", ["category", "planned", "actual", "remaining", "used %"], rows, fmt)


@router.get("/reports/finance/day-book")
async def day_book(date_: date | None = Query(default=None, alias="date"), fmt: str = Fmt, cu: CurrentUser = Depends(Perm),
                   db: AsyncSession = Depends(get_db)):
    day = date_ or date.today()
    rows: list[list] = []
    for p, rn in (await db.execute(select(FeePayment, Receipt.receipt_number).outerjoin(Receipt, Receipt.payment_id == FeePayment.id)
                                   .where(FeePayment.payment_date == day, FeePayment.status.in_(COUNTED))
                                   .order_by(FeePayment.created_at))).all():
        rows.append(["receipt", rn, p.payment_mode, d(p.amount), 0.0])
    for e in (await db.execute(select(Expense).where(Expense.expense_date == day, Expense.status == "approved"))).scalars():
        rows.append(["expense", e.description or "", e.payment_mode or "", 0.0, d(e.amount)])
    for r in (await db.execute(select(FeeRefund).where(FeeRefund.refunded_on == day))).scalars():
        rows.append(["refund", r.reason or "", r.mode or "", 0.0, d(r.amount)])
    cash_in = sum(r[3] for r in rows if r[2] == "cash")
    cash_out = sum(r[4] for r in rows if r[2] == "cash")
    return render(f"Day book {day}", ["type", "reference", "mode", "in", "out"], rows, fmt,
                  {"date": str(day), "total_in": round(sum(r[3] for r in rows), 2), "total_out": round(sum(r[4] for r in rows), 2),
                   "cash_in_hand_movement": round(cash_in - cash_out, 2)})
