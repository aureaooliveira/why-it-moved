"""SQLAlchemy Core tables for trades and candles."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
)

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
)
