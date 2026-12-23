"""Додати стан перевірок джерел

Revision ID: 8b4e6d0a52c7
Revises: 3f1a9c2b7d10
Create Date: 2026-11-12 19:26:00
"""

import sqlalchemy as sa

from alembic import op

revision = "8b4e6d0a52c7"
down_revision = "3f1a9c2b7d10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_regions",
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("region", sa.String(length=64), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["region"],
            ["regions.slug"],
            name=op.f("fk_source_regions_region_regions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("source", "region", name=op.f("pk_source_regions")),
    )


def downgrade() -> None:
    op.drop_table("source_regions")
