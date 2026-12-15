"""Додати оголошення та ознаку знятого графіка до source_regions

Revision ID: d7a9e1c3b5f2
Revises: c6d8f0a2b4e1
Create Date: 2026-12-15 22:40:00
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "d7a9e1c3b5f2"
down_revision = "c6d8f0a2b4e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "source_regions",
        sa.Column(
            "schedule_withdrawn",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "source_regions",
        sa.Column(
            "notice_kinds", postgresql.ARRAY(sa.String(length=32)), nullable=True
        ),
    )
    op.add_column("source_regions", sa.Column("notice_text", sa.Text(), nullable=True))
    op.add_column(
        "source_regions", sa.Column("notice_hash", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "source_regions", sa.Column("notice_applies_on", sa.Date(), nullable=True)
    )
    op.add_column(
        "source_regions",
        sa.Column("notice_first_seen_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "source_regions",
        sa.Column("notice_last_seen_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("source_regions", "notice_last_seen_at")
    op.drop_column("source_regions", "notice_first_seen_at")
    op.drop_column("source_regions", "notice_applies_on")
    op.drop_column("source_regions", "notice_hash")
    op.drop_column("source_regions", "notice_text")
    op.drop_column("source_regions", "notice_kinds")
    op.drop_column("source_regions", "schedule_withdrawn")
