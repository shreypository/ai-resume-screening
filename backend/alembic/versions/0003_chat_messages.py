"""chat_messages table (recruiter ↔ assistant chat)

Revision ID: 0003_chat_messages
Revises: 0002_users_and_ownership
Create Date: 2026-06-15

Adds persistence for the AI Resume Chat (Phase 5, Feature 2). Each row is one
turn (user or assistant) tied to an evaluation; cascades when the evaluation is
deleted.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_chat_messages"
down_revision = "0002_users_and_ownership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evaluation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_chat_messages_role"),
        sa.ForeignKeyConstraint(["evaluation_id"], ["evaluations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chat_messages_evaluation_id", "chat_messages", ["evaluation_id"])
    op.create_index(
        "ix_chat_messages_eval_created", "chat_messages",
        ["evaluation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_chat_messages_eval_created", table_name="chat_messages")
    op.drop_index("ix_chat_messages_evaluation_id", table_name="chat_messages")
    op.drop_table("chat_messages")
