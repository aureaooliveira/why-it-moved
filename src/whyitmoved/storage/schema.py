"""SQLAlchemy Core tables."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY

metadata = MetaData()

trades = Table(
    "trades",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("exchange", String, nullable=False),
    Column("pair", String, nullable=False),
    Column("exchange_trade_id", String, nullable=False),
    Column("price", Numeric, nullable=False),
    Column("size", Numeric, nullable=False),
    Column("side", String, nullable=False),
    Column("trade_time", DateTime(timezone=True), nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("exchange", "pair", "exchange_trade_id", name="uq_trades_exchange_pair_id"),
    Index("ix_trades_pair_trade_time", "pair", "trade_time"),
)

candles = Table(
    "candles",
    metadata,
    Column("pair", String, primary_key=True),
    Column("minute_start", DateTime(timezone=True), primary_key=True),
    Column("open", Numeric, nullable=False),
    Column("high", Numeric, nullable=False),
    Column("low", Numeric, nullable=False),
    Column("close", Numeric, nullable=False),
    Column("volume", Numeric, nullable=False),
    Column("trade_count", Integer, nullable=False),
    Column("origin", String, nullable=False, server_default="trades"),
)

pending_replays = Table(
    "pending_replays",
    metadata,
    Column("pair", String, primary_key=True),
    Column("from_minute", DateTime(timezone=True), nullable=False),
)

moves = Table(
    "moves",
    metadata,
    Column("id", Text, primary_key=True),
    Column("pair", String, nullable=False),
    Column("kind", String, nullable=False),
    Column("status", String, nullable=False),
    Column("start", DateTime(timezone=True), nullable=False),
    Column("end", DateTime(timezone=True), nullable=False),
    Column("direction", String, nullable=True),
    Column("price_change_pct", Numeric, nullable=False),
    Column("peak_price_score", Numeric, nullable=False),
    Column("peak_volume_score", Numeric, nullable=False),
    Column("peak_window_minutes", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Index("ix_moves_pair_start", "pair", "start"),
    Index("ix_moves_status_end", "status", "end"),
)

sources = Table(
    "sources",
    metadata,
    Column("id", Text, primary_key=True),
    Column("kind", String, nullable=False),
    Column("feed_id", String, nullable=False),
    Column("title", Text, nullable=False),
    Column("summary", Text, nullable=True),
    Column("url", Text, nullable=False, unique=True),
    Column("published_at", DateTime(timezone=True), nullable=True),
    Column("publish_precision", String, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("assets", ARRAY(Text), nullable=False),
    Column("market_wide", Boolean, nullable=False),
    Index("ix_sources_assets", "assets", postgresql_using="gin"),
    Index("ix_sources_published_at", "published_at"),
    Index("ix_sources_fetched_at", "fetched_at"),
)

attributions = Table(
    "attributions",
    metadata,
    Column("move_id", Text, ForeignKey("moves.id"), primary_key=True),
    Column("source_id", Text, ForeignKey("sources.id"), primary_key=True),
    Column("group_name", String, nullable=False),
    Column("relation", String, nullable=False),
    Column("rank", Integer, nullable=False),
    CheckConstraint(
        "group_name IN ('possible_causes', 'later_coverage', 'unknown_time', 'market_context')",
        name="ck_attributions_group_name",
    ),
    CheckConstraint(
        "relation IN ('before', 'during', 'after', 'unknown')", name="ck_attributions_relation"
    ),
)
