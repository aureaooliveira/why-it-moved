"""remember which pairs still need a replay

Revision ID: 0004
Revises: 0003
Create Date: 2026-01-04 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pending_replays",
        sa.Column("pair", sa.String(), primary_key=True),
        sa.Column("from_minute", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("pending_replays")
