"""Додати знімки графіків

Revision ID: c6d8f0a2b4e1
Revises: 8b4e6d0a52c7
Create Date: 2026-11-13 20:44:00
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c6d8f0a2b4e1"
down_revision = "8b4e6d0a52c7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schedule_snapshots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["region"],
            ["regions.slug"],
            name=op.f("fk_schedule_snapshots_region_regions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_schedule_snapshots")),
    )
    op.create_index(
        "ix_schedule_snapshots_source_region_id",
        "schedule_snapshots",
        ["source", "region", "id"],
    )


def downgrade() -> None:
    op.drop_table("schedule_snapshots")
