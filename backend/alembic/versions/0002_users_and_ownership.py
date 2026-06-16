"""users table + job ownership

Revision ID: 0002_users_and_ownership
Revises: 0001_initial
Create Date: 2026-06-15

Adds the `users` table and a NOT NULL `jobs.owner_id` foreign key. This assumes a
greenfield deployment (no pre-existing jobs to backfill); on a populated database
add the column nullable, backfill owners, then alter to NOT NULL.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_users_and_ownership"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.add_column("jobs", sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False))
    op.create_index("ix_jobs_owner_id", "jobs", ["owner_id"])
    op.create_foreign_key(
        "fk_jobs_owner_id_users", "jobs", "users",
        ["owner_id"], ["id"], ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("fk_jobs_owner_id_users", "jobs", type_="foreignkey")
    op.drop_index("ix_jobs_owner_id", table_name="jobs")
    op.drop_column("jobs", "owner_id")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
