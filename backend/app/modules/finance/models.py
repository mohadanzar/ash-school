import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, uuid_pk


class FeeCategory(Base):
    __tablename__ = "fee_categories"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    is_recurring: Mapped[bool] = mapped_column(Boolean, default=False)
    is_refundable: Mapped[bool] = mapped_column(Boolean, default=False)


class FeeStructure(Base, TimestampMixin):
    __tablename__ = "fee_structures"
    __table_args__ = (UniqueConstraint("academic_year_id", "grade_id", name="uq_fee_structure"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    grade_id: Mapped[int] = mapped_column(ForeignKey("grades.id"))
    name: Mapped[str | None] = mapped_column(String(100))


class FeeStructureItem(Base):
    __tablename__ = "fee_structure_items"
    id: Mapped[uuid.UUID] = uuid_pk()
    fee_structure_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fee_structures.id", ondelete="CASCADE"), index=True
    )
    fee_category_id: Mapped[int] = mapped_column(ForeignKey("fee_categories.id"))
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    # one_time | monthly | quarterly | half_yearly | annual
    frequency: Mapped[str] = mapped_column(String(15), default="one_time")
    due_day: Mapped[int | None] = mapped_column(SmallInteger)
    due_date: Mapped[date | None] = mapped_column(Date)


class FeeConcession(Base):
    __tablename__ = "fee_concessions"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    concession_type: Mapped[str] = mapped_column(String(10), default="percent")  # percent|fixed
    value: Mapped[float] = mapped_column(Numeric(12, 2))
    applies_to_category_id: Mapped[int | None] = mapped_column(ForeignKey("fee_categories.id"))


class StudentFeeAssignment(Base, TimestampMixin):
    __tablename__ = "student_fee_assignments"
    __table_args__ = (UniqueConstraint("enrollment_id", name="uq_fee_assign_enrollment"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"))
    fee_structure_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_structures.id"))
    concession_id: Mapped[int | None] = mapped_column(ForeignKey("fee_concessions.id"))
    concession_amount: Mapped[float | None] = mapped_column(Numeric(12, 2))
    concession_reason: Mapped[str | None] = mapped_column(String(255))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10), default="active")


class FeeInvoice(Base, TimestampMixin):
    __tablename__ = "fee_invoices"
    __table_args__ = (
        Index("ix_invoice_status_due", "status", "due_date"),
        UniqueConstraint("enrollment_id", "billing_period", name="uq_invoice_period"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    invoice_number: Mapped[str] = mapped_column(String(30), unique=True)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), index=True)
    billing_period: Mapped[str] = mapped_column(String(30))
    issue_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2))
    concession_total: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    fine_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2))
    paid_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    balance: Mapped[float] = mapped_column(
        Numeric(12, 2), Computed("total_amount - paid_amount", persisted=True)
    )
    # pending | partial | paid | overdue | cancelled
    status: Mapped[str] = mapped_column(String(15), default="pending")
    last_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FeeInvoiceItem(Base):
    __tablename__ = "fee_invoice_items"
    id: Mapped[uuid.UUID] = uuid_pk()
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fee_invoices.id", ondelete="CASCADE"), index=True
    )
    fee_category_id: Mapped[int] = mapped_column(ForeignKey("fee_categories.id"))
    description: Mapped[str | None] = mapped_column(String(200))
    amount: Mapped[float] = mapped_column(Numeric(12, 2))


class FeePayment(Base, TimestampMixin):
    __tablename__ = "fee_payments"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_payment_positive"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_invoices.id"), index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    payment_date: Mapped[date] = mapped_column(Date)
    payment_mode: Mapped[str] = mapped_column(String(15))  # cash|cheque|upi|bank_transfer|card_pos|dd
    reference_number: Mapped[str | None] = mapped_column(String(60))
    bank_name: Mapped[str | None] = mapped_column(String(100))
    paid_by_guardian_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("guardians.id"))
    collected_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(15), default="received")  # received|cleared|bounced|reversed
    remarks: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)


class Receipt(Base):
    __tablename__ = "receipts"
    id: Mapped[uuid.UUID] = uuid_pk()
    receipt_number: Mapped[str] = mapped_column(String(30), unique=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_payments.id"), unique=True)
    issued_on: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    pdf_url: Mapped[str | None] = mapped_column(Text)
    is_void: Mapped[bool] = mapped_column(Boolean, default=False)
    void_reason: Mapped[str | None] = mapped_column(Text)


class FeeRefund(Base, TimestampMixin):
    __tablename__ = "fee_refunds"
    id: Mapped[uuid.UUID] = uuid_pk()
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_payments.id"))
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    reason: Mapped[str | None] = mapped_column(Text)
    refunded_on: Mapped[date] = mapped_column(Date)
    mode: Mapped[str | None] = mapped_column(String(15))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(15), default="completed")


class Vendor(Base, TimestampMixin):
    __tablename__ = "vendors"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(150))
    contact_person: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(150))
    address: Mapped[str | None] = mapped_column(Text)
    gstin: Mapped[str | None] = mapped_column(String(20))


class ExpenseCategory(Base):
    __tablename__ = "expense_categories"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("expense_categories.id"))


class Expense(Base, TimestampMixin):
    __tablename__ = "expenses"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_expense_positive"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("expense_categories.id"))
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vendors.id"))
    expense_date: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    description: Mapped[str | None] = mapped_column(Text)
    payment_mode: Mapped[str | None] = mapped_column(String(15))
    reference_number: Mapped[str | None] = mapped_column(String(60))
    bill_url: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("activity_events.id"))
    status: Mapped[str] = mapped_column(String(20), default="pending_approval")
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("academic_year_id", "category_id", name="uq_budget"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("expense_categories.id"))
    planned_amount: Mapped[float] = mapped_column(Numeric(12, 2))
