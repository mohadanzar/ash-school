import uuid
from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, uuid_pk


class AiInsight(Base):
    __tablename__ = "ai_insights"
    id: Mapped[uuid.UUID] = uuid_pk()
    # student_performance | attendance_risk | class_analysis | financial
    insight_type: Mapped[str] = mapped_column(String(30), index=True)
    subject_type: Mapped[str | None] = mapped_column(String(15))  # student|section|grade|school
    subject_id: Mapped[uuid.UUID | None] = mapped_column()
    academic_year_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("academic_years.id"))
    severity: Mapped[str] = mapped_column(String(10), default="info")  # info|watch|alert
    summary: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSONB)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    model_version: Mapped[str | None] = mapped_column(String(50))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(15), default="new")  # new|reviewed|dismissed


class AttendancePrediction(Base):
    __tablename__ = "attendance_predictions"
    __table_args__ = (UniqueConstraint("enrollment_id", "prediction_date", name="uq_att_pred"),)
    id: Mapped[uuid.UUID] = uuid_pk()
    enrollment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("enrollments.id"), index=True)
    prediction_date: Mapped[date] = mapped_column(Date)
    horizon_days: Mapped[int] = mapped_column(SmallInteger, default=14)
    absence_risk_score: Mapped[float] = mapped_column(Numeric(4, 3))
    risk_level: Mapped[str] = mapped_column(String(10))  # low|medium|high
    top_factors: Mapped[dict | None] = mapped_column(JSONB)
    model_version: Mapped[str | None] = mapped_column(String(50))


class MlModelRun(Base):
    __tablename__ = "ml_model_runs"
    id: Mapped[uuid.UUID] = uuid_pk()
    model_name: Mapped[str] = mapped_column(String(60))
    version: Mapped[str] = mapped_column(String(50))
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    metrics: Mapped[dict | None] = mapped_column(JSONB)
    training_rows: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(15), default="completed")


class AiConversation(Base):
    __tablename__ = "ai_conversations"
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AiMessage(Base):
    __tablename__ = "ai_messages"
    id: Mapped[uuid.UUID] = uuid_pk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(10))  # user|assistant|tool
    content: Mapped[str] = mapped_column(Text)
    tool_name: Mapped[str | None] = mapped_column(String(60))
    tool_args: Mapped[dict | None] = mapped_column(JSONB)
    sources: Mapped[list | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
