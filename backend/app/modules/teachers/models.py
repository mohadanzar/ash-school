import uuid
from datetime import date, time

from sqlalchemy import (
    ARRAY,
    Boolean,
    Date,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, uuid_pk


class Teacher(Base, TimestampMixin):
    __tablename__ = "teachers"
    id: Mapped[uuid.UUID] = uuid_pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff.id"), unique=True)
    # subject_teacher | specialist | consultant. Class coordinator is set on sections.
    teacher_category: Mapped[str] = mapped_column(String(20), default="subject_teacher")
    highest_qualification: Mapped[str | None] = mapped_column(String(100))
    experience_years: Mapped[float | None] = mapped_column(Numeric(4, 1))
    bio: Mapped[str | None] = mapped_column(Text)
    max_periods_per_week: Mapped[int | None] = mapped_column(SmallInteger)


class TeacherQualification(Base):
    __tablename__ = "teacher_qualifications"
    id: Mapped[uuid.UUID] = uuid_pk()
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"))
    degree: Mapped[str] = mapped_column(String(100))
    institution: Mapped[str | None] = mapped_column(String(150))
    year: Mapped[int | None] = mapped_column(SmallInteger)
    certificate_url: Mapped[str | None] = mapped_column(Text)


class TeacherGradeEligibility(Base):
    __tablename__ = "teacher_grade_eligibility"
    teacher_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("teachers.id", ondelete="CASCADE"), primary_key=True
    )
    grade_id: Mapped[int] = mapped_column(ForeignKey("grades.id"), primary_key=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)


class TeacherSpecialization(Base):
    __tablename__ = "teacher_specializations"
    id: Mapped[uuid.UUID] = uuid_pk()
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id", ondelete="CASCADE"))
    specialization: Mapped[str] = mapped_column(String(100))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subjects.id"))
    is_consultant: Mapped[bool] = mapped_column(Boolean, default=False)
    consultant_fee_per_session: Mapped[float | None] = mapped_column(Numeric(10, 2))
    available_days: Mapped[list[str] | None] = mapped_column(ARRAY(String(30)))


class TeachingAssignment(Base, TimestampMixin):
    __tablename__ = "teaching_assignments"
    __table_args__ = (UniqueConstraint("section_id", "subject_id", name="uq_section_subject"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"), index=True)


class ConsultantSession(Base, TimestampMixin):
    __tablename__ = "consultant_sessions"
    id: Mapped[uuid.UUID] = uuid_pk()
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    section_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sections.id"))
    session_date: Mapped[date] = mapped_column(Date)
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    topic: Mapped[str | None] = mapped_column(String(200))
    fee: Mapped[float | None] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(String(15), default="scheduled")
    notes: Mapped[str | None] = mapped_column(Text)
