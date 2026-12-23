import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, uuid_pk

# ------------------------------------------------------------------ attendance


class AttendanceRecord(Base, TimestampMixin):
    __tablename__ = "attendance_records"
    __table_args__ = (UniqueConstraint("enrollment_id", "attendance_date", name="uq_att_day"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), index=True)
    attendance_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(15))  # present|absent|late|half_day|excused
    remarks: Mapped[str | None] = mapped_column(String(255))
    marked_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AttendanceSubmission(Base):
    __tablename__ = "attendance_submissions"
    __table_args__ = (UniqueConstraint("section_id", "attendance_date", name="uq_att_submit"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id"))
    attendance_date: Mapped[date] = mapped_column(Date)
    submitted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ------------------------------------------------------------------ timetable


class Period(Base):
    __tablename__ = "periods"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(40))
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    period_type: Mapped[str] = mapped_column(String(10), default="class")  # class|break|lunch|assembly
    sort_order: Mapped[int] = mapped_column(SmallInteger)


class TimetableEntry(Base, TimestampMixin):
    __tablename__ = "timetable_entries"
    __table_args__ = (
        UniqueConstraint("section_id", "day_of_week", "period_id", name="uq_tt_section_slot"),
        UniqueConstraint(
            "teacher_id", "day_of_week", "period_id", "academic_year_id", name="uq_tt_teacher_slot"
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id"), index=True)
    day_of_week: Mapped[int] = mapped_column(SmallInteger)  # 1 Mon .. 7 Sun
    period_id: Mapped[int] = mapped_column(ForeignKey("periods.id"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"), index=True)
    room: Mapped[str | None] = mapped_column(String(30))


class TimetableSubstitution(Base, TimestampMixin):
    __tablename__ = "timetable_substitutions"
    __table_args__ = (UniqueConstraint("timetable_entry_id", "substitution_date", name="uq_sub_day"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    timetable_entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("timetable_entries.id"))
    substitution_date: Mapped[date] = mapped_column(Date)
    substitute_teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    reason: Mapped[str | None] = mapped_column(String(255))


# ------------------------------------------------------------------ exams & grades


class ExamType(Base):
    __tablename__ = "exam_types"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    weightage: Mapped[float | None] = mapped_column(Numeric(5, 2))
    sort_order: Mapped[int] = mapped_column(SmallInteger, default=0)


class GradingScheme(Base):
    __tablename__ = "grading_schemes"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)


class GradingSchemeBand(Base):
    __tablename__ = "grading_scheme_bands"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    grading_scheme_id: Mapped[int] = mapped_column(
        ForeignKey("grading_schemes.id", ondelete="CASCADE")
    )
    grade_code: Mapped[str] = mapped_column(String(5))
    min_percent: Mapped[float] = mapped_column(Numeric(5, 2))
    max_percent: Mapped[float] = mapped_column(Numeric(5, 2))
    grade_point: Mapped[float | None] = mapped_column(Numeric(3, 1))
    description: Mapped[str | None] = mapped_column(String(100))


class Exam(Base, TimestampMixin):
    __tablename__ = "exams"
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    exam_type_id: Mapped[int] = mapped_column(ForeignKey("exam_types.id"))
    grade_id: Mapped[int] = mapped_column(ForeignKey("grades.id"))
    name: Mapped[str] = mapped_column(String(100))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    grading_scheme_id: Mapped[int] = mapped_column(ForeignKey("grading_schemes.id"))
    # draft | scheduled | ongoing | marks_entry | published
    status: Mapped[str] = mapped_column(String(15), default="draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExamSubject(Base):
    __tablename__ = "exam_subjects"
    __table_args__ = (UniqueConstraint("exam_id", "subject_id", name="uq_exam_subject"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    exam_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    exam_date: Mapped[date | None] = mapped_column(Date)
    start_time: Mapped[time | None] = mapped_column(Time)
    end_time: Mapped[time | None] = mapped_column(Time)
    max_marks: Mapped[float] = mapped_column(Numeric(5, 2))
    pass_marks: Mapped[float | None] = mapped_column(Numeric(5, 2))


class ExamMark(Base, TimestampMixin):
    __tablename__ = "exam_marks"
    __table_args__ = (UniqueConstraint("exam_subject_id", "enrollment_id", name="uq_mark"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    exam_subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exam_subjects.id"), index=True)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), index=True)
    marks_obtained: Mapped[float | None] = mapped_column(Numeric(5, 2))
    is_absent: Mapped[bool] = mapped_column(Boolean, default=False)
    grade_code: Mapped[str | None] = mapped_column(String(5))
    remark: Mapped[str | None] = mapped_column(Text)
    entered_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


# ------------------------------------------------------------------ report cards


class ReportCard(Base, TimestampMixin):
    __tablename__ = "report_cards"
    __table_args__ = (UniqueConstraint("enrollment_id", "term_name", name="uq_report_term"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), index=True)
    term_name: Mapped[str] = mapped_column(String(50))
    total_marks: Mapped[float | None] = mapped_column(Numeric(7, 2))
    marks_obtained: Mapped[float | None] = mapped_column(Numeric(7, 2))
    percentage: Mapped[float | None] = mapped_column(Numeric(5, 2))
    overall_grade: Mapped[str | None] = mapped_column(String(10))
    rank_in_section: Mapped[int | None] = mapped_column(SmallInteger)
    attendance_days_present: Mapped[int | None] = mapped_column(SmallInteger)
    attendance_days_total: Mapped[int | None] = mapped_column(SmallInteger)
    coordinator_remarks: Mapped[str | None] = mapped_column(Text)
    principal_remarks: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str] = mapped_column(String(15), default="pending")  # promoted|retained|pending
    status: Mapped[str] = mapped_column(String(15), default="draft")  # draft|approved|published
    pdf_url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReportCardItem(Base):
    __tablename__ = "report_card_items"
    id: Mapped[uuid.UUID] = uuid_pk()
    report_card_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("report_cards.id", ondelete="CASCADE"), index=True
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    marks_obtained: Mapped[float | None] = mapped_column(Numeric(5, 2))
    max_marks: Mapped[float | None] = mapped_column(Numeric(5, 2))
    grade_code: Mapped[str | None] = mapped_column(String(5))
    remark: Mapped[str | None] = mapped_column(Text)


class CoScholasticAssessment(Base):
    __tablename__ = "co_scholastic_assessments"
    __table_args__ = (UniqueConstraint("enrollment_id", "term_name", "area", name="uq_cosch"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"))
    term_name: Mapped[str] = mapped_column(String(50))
    area: Mapped[str] = mapped_column(String(30))
    grade_code: Mapped[str | None] = mapped_column(String(10))
    remark: Mapped[str | None] = mapped_column(Text)
    assessed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


# ------------------------------------------------------------------ assignments & materials


class Assignment(Base, TimestampMixin):
    __tablename__ = "assignments"
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id"), index=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teachers.id"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    assigned_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    max_marks: Mapped[float | None] = mapped_column(Numeric(5, 2))
    attachment_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(15), default="draft")  # draft|published|closed


class AssignmentSubmission(Base, TimestampMixin):
    __tablename__ = "assignment_submissions"
    __table_args__ = (UniqueConstraint("assignment_id", "enrollment_id", name="uq_asg_sub"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assignments.id", ondelete="CASCADE"), index=True
    )
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"))
    status: Mapped[str] = mapped_column(String(15), default="pending")  # pending|submitted|late|checked
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    file_url: Mapped[str | None] = mapped_column(Text)
    marks_obtained: Mapped[float | None] = mapped_column(Numeric(5, 2))
    teacher_feedback: Mapped[str | None] = mapped_column(Text)


class StudyMaterial(Base, TimestampMixin):
    __tablename__ = "study_materials"
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("academic_years.id"))
    grade_id: Mapped[int] = mapped_column(ForeignKey("grades.id"))
    section_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sections.id"))
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    material_type: Mapped[str] = mapped_column(String(15), default="pdf")
    file_url: Mapped[str | None] = mapped_column(Text)
    external_url: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
