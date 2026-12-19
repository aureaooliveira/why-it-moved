"""Postgres repositories (SQLAlchemy Core, async)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from whyitmoved.domain import Candle, Pair, Side, Trade
from whyitmoved.storage.schema import candles, trades

_CHUNK = 1000


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _trade_row(t: Trade) -> dict[str, Any]:
    return {
        "exchange": t.exchange,
        "pair": str(t.pair),
        "exchange_trade_id": t.trade_id,
        "price": t.price,
        "size": t.size,
        "side": t.side.value,
        "trade_time": t.trade_time,
        "received_at": t.received_time,
    }


def _candle_row(c: Candle) -> dict[str, Any]:
    return {
        "pair": str(c.pair),
        "minute_start": c.minute_start,
        "open": c.open,
        "high": c.high,
        "low": c.low,
        "close": c.close,
        "volume": c.volume,
        "trade_count": c.trade_count,
    }


def _to_trade(row: Any) -> Trade:
    return Trade(
        exchange=row.exchange,
        pair=Pair.parse(row.pair),
        trade_id=row.exchange_trade_id,
        price=row.price,
        size=row.size,
        side=Side(row.side),
        trade_time=_utc(row.trade_time),
        received_time=_utc(row.received_at),
    )


def _to_candle(row: Any) -> Candle:
    return Candle(
        pair=Pair.parse(row.pair),
        minute_start=_utc(row.minute_start),
        open=row.open,
        high=row.high,
        low=row.low,
        close=row.close,
        volume=row.volume,
        trade_count=row.trade_count,
    )


class PostgresTradeRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add_many(self, items: Sequence[Trade]) -> int:
        # Drop duplicates inside the batch so each key is counted once.
        unique: dict[tuple[str, str, str], Trade] = {}
        for t in items:
            unique.setdefault((t.exchange, str(t.pair), t.trade_id), t)
        rows = [_trade_row(t) for t in unique.values()]
        inserted = 0
        async with self._engine.begin() as conn:
            for i in range(0, len(rows), _CHUNK):
                stmt = (
                    insert(trades)
                    .values(rows[i : i + _CHUNK])
                    .on_conflict_do_nothing()
                    .returning(trades.c.id)
                )
                inserted += len((await conn.execute(stmt)).all())
        return inserted

    async def list_range(self, pair: Pair, start: datetime, end: datetime) -> list[Trade]:
        stmt = (
            select(trades)
            .where(
                trades.c.pair == str(pair),
                trades.c.trade_time >= start,
                trades.c.trade_time < end,
            )
            .order_by(trades.c.trade_time, trades.c.id)
        )
        async with self._engine.connect() as conn:
            return [_to_trade(r) for r in (await conn.execute(stmt)).all()]


class PostgresCandleRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def upsert_many(self, items: Sequence[Candle]) -> None:
        # Last occurrence wins, matching sequential upserts.
        unique = {(str(c.pair), c.minute_start): c for c in items}
        rows = [_candle_row(c) for c in unique.values()]
        async with self._engine.begin() as conn:
            for i in range(0, len(rows), _CHUNK):
                stmt = insert(candles).values(rows[i : i + _CHUNK])
                update = {k: stmt.excluded[k] for k in rows[0] if k not in ("pair", "minute_start")}
                stmt = stmt.on_conflict_do_update(
                    index_elements=[candles.c.pair, candles.c.minute_start], set_=update
                )
                await conn.execute(stmt)

    async def list_range(self, pair: Pair, start: datetime, end: datetime) -> list[Candle]:
        stmt = (
            select(candles)
            .where(
                candles.c.pair == str(pair),
                candles.c.minute_start >= start,
                candles.c.minute_start < end,
            )
            .order_by(candles.c.minute_start)
        )
        async with self._engine.connect() as conn:
            return [_to_candle(r) for r in (await conn.execute(stmt)).all()]

    async def latest(self, pair: Pair, n: int) -> list[Candle]:
        if n <= 0:
            return []
        stmt = (
            select(candles)
            .where(candles.c.pair == str(pair))
            .order_by(candles.c.minute_start.desc())
            .limit(n)
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).all()
        return [_to_candle(r) for r in reversed(rows)]
