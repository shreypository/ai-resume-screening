"""shortlists table (smart shortlists)

Revision ID: 0004_shortlists
Revises: 0003_chat_messages
Create Date: 2026-06-15

Adds the `shortlists` table for Phase 6 smart shortlists. A shortlist stores a
name + natural-language query owned by a recruiter; the ranked candidates are
generated on read, so nothing here caches results.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_shortlists"
down_revision = "0003_chat_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shortlists",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shortlists_owner_id", "shortlists", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_shortlists_owner_id", table_name="shortlists")
    op.drop_table("shortlists")
