"""initial schema: jobs, candidates, evaluations, interview_questions

Revision ID: 0001_initial
Revises:
Create Date: 2026-06-15

Creates the full schema from scratch with constraints and indexes that match the
SQLAlchemy models in app/models/db_models.py. Designed so a clean database can be
built with `alembic upgrade head`.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---- jobs ----
    op.create_table(
        "jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("required_skills", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("min_years", sa.Integer(), nullable=False),
        sa.Column("seniority", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("min_years >= 0", name="ck_jobs_min_years_nonneg"),
    )
    op.create_index("ix_jobs_created_at", "jobs", ["created_at"])

    # ---- candidates ----
    op.create_table(
        "candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("email", sa.String(length=200), nullable=False),
        sa.Column("resume_url", sa.String(length=500), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_candidates_email", "candidates", ["email"])

    # ---- evaluations ----
    op.create_table(
        "evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                "pending", "processing", "completed", "failed",
                name="evaluation_status",
            ),
            nullable=False,
        ),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("parsed_resume", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("match_analysis", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("score_detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("report", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["candidate_id"], ["candidates.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "candidate_id", name="uq_evaluations_job_candidate"),
        sa.CheckConstraint(
            "score IS NULL OR (score >= 0 AND score <= 100)",
            name="ck_evaluations_score_range",
        ),
    )
    op.create_index("ix_evaluations_job_id", "evaluations", ["job_id"])
    op.create_index("ix_evaluations_candidate_id", "evaluations", ["candidate_id"])
    op.create_index("ix_evaluations_status", "evaluations", ["status"])
    op.create_index("ix_evaluations_score", "evaluations", ["score"])
    op.create_index("ix_evaluations_job_id_score", "evaluations", ["job_id", "score"])

    # ---- interview_questions ----
    op.create_table(
        "interview_questions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evaluation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("what_good_looks_like", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["evaluation_id"], ["evaluations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "category IN ('technical', 'behavioral', 'gap')",
            name="ck_interview_questions_category",
        ),
    )
    op.create_index(
        "ix_interview_questions_evaluation_id", "interview_questions", ["evaluation_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_interview_questions_evaluation_id", table_name="interview_questions")
    op.drop_table("interview_questions")

    op.drop_index("ix_evaluations_job_id_score", table_name="evaluations")
    op.drop_index("ix_evaluations_score", table_name="evaluations")
    op.drop_index("ix_evaluations_status", table_name="evaluations")
    op.drop_index("ix_evaluations_candidate_id", table_name="evaluations")
    op.drop_index("ix_evaluations_job_id", table_name="evaluations")
    op.drop_table("evaluations")

    op.drop_index("ix_candidates_email", table_name="candidates")
    op.drop_table("candidates")

    op.drop_index("ix_jobs_created_at", table_name="jobs")
    op.drop_table("jobs")

    # Drop the enum type created alongside the evaluations table.
    postgresql.ENUM(name="evaluation_status").drop(op.get_bind(), checkfirst=False)
