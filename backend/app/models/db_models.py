"""ORM tables: jobs, candidates, evaluations, interview_questions."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Enum, Float, ForeignKey, Index, Integer,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class EvaluationStatus(str, enum.Enum):
    pending = "pending"      # legacy; kept for back-compat with pre-Phase-7 rows
    queued = "queued"        # accepted, waiting for a worker (Phase 7, F2)
    processing = "processing"
    completed = "completed"
    failed = "failed"


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    # Unique, indexed login identifier.
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Admin flag — set from ADMIN_EMAILS on register/login (Phase 7, F7).
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    jobs: Mapped[list["Job"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        # A role cannot require negative experience.
        CheckConstraint("min_years >= 0", name="ck_jobs_min_years_nonneg"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    # Owning recruiter — every job belongs to exactly one user.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    required_skills: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    min_years: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    seniority: Mapped[str] = mapped_column(String(50), default="mid", nullable=False)
    # list_jobs orders by created_at DESC -> index it.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    owner: Mapped["User"] = relationship(back_populates="jobs")
    evaluations: Mapped[list["Evaluation"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    full_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    # candidates are frequently looked up / deduplicated by email -> index it.
    email: Mapped[str] = mapped_column(String(200), default="", nullable=False, index=True)
    resume_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    # Opaque key returned by the StorageProvider (Phase 7, F1). Nullable so
    # pre-Phase-7 candidates remain valid; resume_url stays as the display name.
    storage_key: Mapped[str | None] = mapped_column(String(700), nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    evaluations: Mapped[list["Evaluation"]] = relationship(back_populates="candidate", cascade="all, delete-orphan")


class Evaluation(Base):
    __tablename__ = "evaluations"
    __table_args__ = (
        # One candidate is evaluated at most once per job.
        UniqueConstraint("job_id", "candidate_id", name="uq_evaluations_job_candidate"),
        # Score is a 0-100 rubric value (NULL until the pipeline completes).
        CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= 100)",
            name="ck_evaluations_score_range",
        ),
        # Ranked dashboard: filter by job_id, order by score -> composite index.
        Index("ix_evaluations_job_id_score", "job_id", "score"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )

    status: Mapped[EvaluationStatus] = mapped_column(
        Enum(EvaluationStatus, name="evaluation_status"),
        default=EvaluationStatus.pending, nullable=False, index=True,
    )
    score: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)  # indexable for ranking

    # rich agent outputs stored as jsonb
    parsed_resume: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    match_analysis: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    score_detail: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    job: Mapped["Job"] = relationship(back_populates="evaluations")
    candidate: Mapped["Candidate"] = relationship(back_populates="evaluations")
    questions: Mapped[list["InterviewQuestionRow"]] = relationship(back_populates="evaluation", cascade="all, delete-orphan")


class InterviewQuestionRow(Base):
    __tablename__ = "interview_questions"
    __table_args__ = (
        # Category mirrors the QuestionCategory enum produced by the interviewer agent.
        CheckConstraint(
            "category IN ('technical', 'behavioral', 'gap')",
            name="ck_interview_questions_category",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    what_good_looks_like: Mapped[str] = mapped_column(Text, default="", nullable=False)

    evaluation: Mapped["Evaluation"] = relationship(back_populates="questions")


class ChatMessage(Base):
    """One turn in the recruiter ↔ assistant chat about a candidate.

    Persisted so chat history survives reloads (Phase 5, Feature 2). Ordered by
    created_at within an evaluation; cascades with its evaluation.
    """

    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_chat_messages_role"),
        Index("ix_chat_messages_eval_created", "evaluation_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    evaluation: Mapped["Evaluation"] = relationship()


class Shortlist(Base):
    """A named, query-driven smart shortlist owned by a recruiter (Phase 6, F6).

    The candidate ranking is generated on read (combined similarity + score +
    skills), so a shortlist stores only its name + natural-language query; it
    never goes stale as new candidates are screened.
    """

    __tablename__ = "shortlists"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AuditLog(Base):
    """An immutable record of a security/business-relevant action (Phase 7, F4).

    Written best-effort from the API layer (see ``services.audit_service``).
    ``user_id`` is nullable + ON DELETE SET NULL so the audit trail survives the
    deletion of the acting user. ``metadata`` is free-form JSON context.
    """

    __tablename__ = "audit_logs"
    __table_args__ = (
        # Admin viewer filters by action and orders by time -> index both.
        Index("ix_audit_logs_timestamp", "timestamp"),
        Index("ix_audit_logs_action", "action"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Denormalized so the trail is readable even after the user is gone.
    user_email: Mapped[str] = mapped_column(String(320), default="", nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # SQLAlchemy reserves the attribute name "metadata" on declarative classes,
    # so the Python attribute is `meta` while the column stays "metadata".
    meta: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
