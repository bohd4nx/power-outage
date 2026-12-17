"""Прибрати рядки дзеркала: усі області читають власні провайдери

Revision ID: a7d2e5f1c9b3
Revises: c6d8f0a2b4e1
Create Date: 2026-12-16 23:00:00
"""

from alembic import op

revision = "a7d2e5f1c9b3"
down_revision = "c6d8f0a2b4e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("schedule_snapshots", "source_regions"):
        op.execute(f"DELETE FROM {table} WHERE source = 'oeoutagedata'")


def downgrade() -> None:
    pass
