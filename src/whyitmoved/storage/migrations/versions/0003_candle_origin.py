"""record the origin of each candle

Revision ID: 0003
Revises: 0002
Create Date: 2026-01-03 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "candles",
        sa.Column("origin", sa.String(), nullable=False, server_default="trades"),
    )
    op.execute("UPDATE candles SET origin = 'filler' WHERE trade_count = 0")


def downgrade() -> None:
    op.drop_column("candles", "origin")
