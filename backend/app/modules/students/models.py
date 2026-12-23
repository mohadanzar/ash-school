import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, SoftDeleteMixin, TimestampMixin, uuid_pk


class Student(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "students"
    id: Mapped[uuid.UUID] = uuid_pk()
    admission_number: Mapped[str] = mapped_column(String(30), unique=True)
    first_name: Mapped[str] = mapped_column(String(80))
    middle_name: Mapped[str | None] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    gender: Mapped[str] = mapped_column(String(10))
    date_of_birth: Mapped[date] = mapped_column(Date)
    blood_group: Mapped[str | None] = mapped_column(String(5))
    religion: Mapped[str | None] = mapped_column(String(50))
    community: Mapped[str | None] = mapped_column(String(50))
    nationality: Mapped[str | None] = mapped_column(String(50), default="Indian")
    mother_tongue: Mapped[str | None] = mapped_column(String(50))
    aadhaar_number: Mapped[str | None] = mapped_column(String(255))  # encrypted at app level
    address_line1: Mapped[str | None] = mapped_column(String(200))
    address_line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    photo_url: Mapped[str | None] = mapped_column(Text)
    medical_conditions: Mapped[str | None] = mapped_column(Text)
    allergies: Mapped[str | None] = mapped_column(Text)
    special_needs: Mapped[str | None] = mapped_column(Text)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(100))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(20))
    transport_required: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    admission_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(15), default="active")


class AdmissionApplication(Base, TimestampMixin):
    __tablename__ = "admission_applications"
    id: Mapped[uuid.UUID] = uuid_pk()
    application_number: Mapped[str] = mapped_column(String(30), unique=True)
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    applying_grade_id: Mapped[int] = mapped_column(ForeignKey("grades.id"))
    child_first_name: Mapped[str] = mapped_column(String(80))
    child_last_name: Mapped[str] = mapped_column(String(80))
    child_gender: Mapped[str | None] = mapped_column(String(10))
    child_dob: Mapped[date | None] = mapped_column(Date)
    guardian_name: Mapped[str] = mapped_column(String(150))
    guardian_phone: Mapped[str] = mapped_column(String(20))
    guardian_email: Mapped[str | None] = mapped_column(String(150))
    guardian_relation: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(Text)
    previous_school: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="submitted")
    interview_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_notes: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id"))
    application_fee_paid: Mapped[bool] = mapped_column(Boolean, default=False)


class Guardian(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "guardians"
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(20))
    alternate_phone: Mapped[str | None] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(150))
    occupation: Mapped[str | None] = mapped_column(String(100))
    annual_income: Mapped[float | None] = mapped_column(Numeric(12, 2))
    address: Mapped[str | None] = mapped_column(Text)


class StudentGuardian(Base):
    __tablename__ = "student_guardians"
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), primary_key=True)
    guardian_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("guardians.id"), primary_key=True)
    relationship: Mapped[str] = mapped_column(String(20))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    is_emergency_contact: Mapped[bool] = mapped_column(Boolean, default=False)
    can_pickup: Mapped[bool] = mapped_column(Boolean, default=True)
    has_fee_responsibility: Mapped[bool] = mapped_column(Boolean, default=False)


class StudentDocument(Base, TimestampMixin):
    __tablename__ = "student_documents"
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(30))
    file_url: Mapped[str] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)


class PreviousSchool(Base):
    __tablename__ = "previous_schools"
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), index=True)
    school_name: Mapped[str] = mapped_column(String(200))
    last_grade: Mapped[str | None] = mapped_column(String(30))
    from_year: Mapped[int | None] = mapped_column(SmallInteger)
    to_year: Mapped[int | None] = mapped_column(SmallInteger)
    tc_number: Mapped[str | None] = mapped_column(String(50))
    remarks: Mapped[str | None] = mapped_column(Text)


class Enrollment(Base, TimestampMixin):
    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "academic_year_id", name="uq_enrollment_student_year"),
        UniqueConstraint("section_id", "roll_number", name="uq_enrollment_roll"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), index=True)
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id"), index=True)
    roll_number: Mapped[int | None] = mapped_column(SmallInteger)
    enrolled_on: Mapped[date] = mapped_column(Date)
    # active | promoted | repeated | transferred | withdrawn | graduated
    status: Mapped[str] = mapped_column(String(15), default="active")
    outcome_notes: Mapped[str | None] = mapped_column(Text)
    promoted_to_enrollment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("enrollments.id"))
