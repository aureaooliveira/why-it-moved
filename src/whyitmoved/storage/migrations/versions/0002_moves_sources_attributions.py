"""create moves, sources and attributions

Revision ID: 0002
Revises: 0001
Create Date: 2026-01-02 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "moves",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("pair", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("direction", sa.String(), nullable=True),
        sa.Column("price_change_pct", sa.Numeric(), nullable=False),
        sa.Column("peak_price_score", sa.Numeric(), nullable=False),
        sa.Column("peak_volume_score", sa.Numeric(), nullable=False),
        sa.Column("peak_window_minutes", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_moves_pair_start", "moves", ["pair", "start"])
    op.create_index("ix_moves_status_end", "moves", ["status", "end"])
    op.create_table(
        "sources",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("feed_id", sa.String(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=False, unique=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("publish_precision", sa.String(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assets", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("market_wide", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_sources_assets", "sources", ["assets"], postgresql_using="gin")
    op.create_index("ix_sources_published_at", "sources", ["published_at"])
    op.create_index("ix_sources_fetched_at", "sources", ["fetched_at"])
    op.create_table(
        "attributions",
        sa.Column("move_id", sa.Text(), sa.ForeignKey("moves.id"), primary_key=True),
        sa.Column("source_id", sa.Text(), sa.ForeignKey("sources.id"), primary_key=True),
        sa.Column("group_name", sa.String(), nullable=False),
        sa.Column("relation", sa.String(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "group_name IN ('possible_causes', 'later_coverage', 'unknown_time', 'market_context')",
            name="ck_attributions_group_name",
        ),
        sa.CheckConstraint(
            "relation IN ('before', 'during', 'after', 'unknown')",
            name="ck_attributions_relation",
        ),
    )


def downgrade() -> None:
    op.drop_table("attributions")
    op.drop_index("ix_sources_fetched_at", table_name="sources")
    op.drop_index("ix_sources_published_at", table_name="sources")
    op.drop_index("ix_sources_assets", table_name="sources")
    op.drop_table("sources")
    op.drop_index("ix_moves_status_end", table_name="moves")
    op.drop_index("ix_moves_pair_start", table_name="moves")
    op.drop_table("moves")
