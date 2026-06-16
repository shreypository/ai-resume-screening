"""phase 7 productionization: audit logs, admin flag, storage key, queued status

Revision ID: 0005_phase7
Revises: 0004_shortlists
Create Date: 2026-06-16

Adds the infrastructure schema for Phase 7:

  * ``users.is_admin``            — admin flag (set from ADMIN_EMAILS).
  * ``candidates.storage_key``    — opaque key from the StorageProvider.
  * ``audit_logs``                — immutable action trail.
  * ``evaluation_status`` enum gains the ``queued`` value (background queue).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_phase7"
down_revision = "0004_shortlists"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # New 'queued' status for the background job queue. IF NOT EXISTS keeps the
    # migration idempotent across re-runs.
    op.execute("ALTER TYPE evaluation_status ADD VALUE IF NOT EXISTS 'queued'")

    op.add_column(
        "users",
        sa.Column("is_admin", sa.Boolean(), nullable=False,
                  server_default=sa.false()),
    )
    op.add_column(
        "candidates",
        sa.Column("storage_key", sa.String(length=700), nullable=True),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True),
                  server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_email", sa.String(length=320), nullable=False,
                  server_default=""),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("resource", sa.String(length=120), nullable=False,
                  server_default=""),
        sa.Column("resource_id", sa.String(length=120), nullable=True),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
    op.create_index("ix_audit_logs_timestamp", "audit_logs", ["timestamp"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])


def downgrade() -> None:
    # NOTE: Postgres cannot drop a single enum value; the 'queued' value is left
    # in place on downgrade (harmless — no row is required to use it).
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_index("ix_audit_logs_timestamp", table_name="audit_logs")
    op.drop_index("ix_audit_logs_user_id", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_column("candidates", "storage_key")
    op.drop_column("users", "is_admin")
