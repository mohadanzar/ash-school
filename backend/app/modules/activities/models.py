import uuid
from datetime import date, datetime

from sqlalchemy import (
    ARRAY,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, uuid_pk


class ActivityCategory(Base):
    __tablename__ = "activity_categories"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)


class Sport(Base):
    __tablename__ = "sports"
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    sport_type: Mapped[str] = mapped_column(String(15), default="individual")  # individual|team
    min_grade_id: Mapped[int | None] = mapped_column(ForeignKey("grades.id"))
    max_grade_id: Mapped[int | None] = mapped_column(ForeignKey("grades.id"))


class ActivityEvent(Base, TimestampMixin):
    __tablename__ = "activity_events"
    id: Mapped[uuid.UUID] = uuid_pk()
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("activity_categories.id"))
    event_type: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    venue: Mapped[str | None] = mapped_column(String(150))
    eligible_grade_ids: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger))
    coordinator_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teachers.id"))
    registration_deadline: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(15), default="planned")


class EventSportItem(Base):
    __tablename__ = "event_sport_items"
    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity_events.id", ondelete="CASCADE"), index=True
    )
    sport_id: Mapped[int] = mapped_column(ForeignKey("sports.id"))
    grade_id: Mapped[int] = mapped_column(ForeignKey("grades.id"))
    gender_category: Mapped[str] = mapped_column(String(10), default="mixed")  # boys|girls|mixed
    max_participants: Mapped[int | None] = mapped_column(SmallInteger)


class EventParticipant(Base, TimestampMixin):
    __tablename__ = "event_participants"
    __table_args__ = (
        UniqueConstraint("event_id", "sport_item_id", "enrollment_id", name="uq_participant"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity_events.id", ondelete="CASCADE"), index=True
    )
    sport_item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("event_sport_items.id"))
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="participant")
    team_name: Mapped[str | None] = mapped_column(String(100))
    result_position: Mapped[int | None] = mapped_column(SmallInteger)
    score: Mapped[float | None] = mapped_column(Numeric(8, 2))
    parental_consent: Mapped[bool] = mapped_column(Boolean, default=False)


class ScienceProject(Base, TimestampMixin):
    __tablename__ = "science_projects"
    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("activity_events.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(20), default="working_model")
    guide_teacher_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teachers.id"))
    score: Mapped[float | None] = mapped_column(Numeric(6, 2))
    award: Mapped[str | None] = mapped_column(String(100))
    media_url: Mapped[str | None] = mapped_column(Text)


class ScienceProjectMember(Base):
    __tablename__ = "science_project_members"
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("science_projects.id", ondelete="CASCADE"), primary_key=True
    )
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), primary_key=True)


class StudentAchievement(Base, TimestampMixin):
    __tablename__ = "student_achievements"
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), index=True)
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("activity_events.id"))
    category_id: Mapped[int] = mapped_column(ForeignKey("activity_categories.id"))
    title: Mapped[str] = mapped_column(String(200))
    level: Mapped[str] = mapped_column(String(15), default="school")
    position: Mapped[str | None] = mapped_column(String(30))
    certificate_url: Mapped[str | None] = mapped_column(Text)
    achieved_on: Mapped[date | None] = mapped_column(Date)


class StudentTalentProfile(Base, TimestampMixin):
    __tablename__ = "student_talent_profiles"
    __table_args__ = (
        UniqueConstraint("student_id", "academic_year_id", "sport_id", name="uq_talent"),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), index=True)
    academic_year_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("academic_years.id"))
    sport_id: Mapped[int] = mapped_column(ForeignKey("sports.id"))
    skill_level: Mapped[str] = mapped_column(String(15), default="beginner")
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    strengths: Mapped[str | None] = mapped_column(Text)
    recommended_for_training: Mapped[bool] = mapped_column(Boolean, default=False)
    coach_notes: Mapped[str | None] = mapped_column(Text)
    assessed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("teachers.id"))


class FitnessRecord(Base):
    __tablename__ = "fitness_records"
    id: Mapped[uuid.UUID] = uuid_pk()
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), index=True)
    recorded_on: Mapped[date] = mapped_column(Date)
    height_cm: Mapped[float | None] = mapped_column(Numeric(5, 1))
    weight_kg: Mapped[float | None] = mapped_column(Numeric(5, 1))
    endurance_score: Mapped[int | None] = mapped_column(SmallInteger)
    flexibility_score: Mapped[int | None] = mapped_column(SmallInteger)
    notes: Mapped[str | None] = mapped_column(Text)
