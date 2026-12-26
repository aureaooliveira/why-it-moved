"""Postgres repositories (SQLAlchemy Core, async)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from whyitmoved.domain import (
    CANDLE_ORIGIN_RANK,
    Attribution,
    AttributionEntry,
    Candle,
    CandleOrigin,
    Direction,
    Move,
    MoveKind,
    MoveStatus,
    Pair,
    PublishTime,
    Side,
    Source,
    SourceKind,
    TimePrecision,
    Timing,
    Trade,
)
from whyitmoved.storage.schema import attributions, candles, moves, pending_replays, sources, trades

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
        "origin": c.origin.value,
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
        origin=CandleOrigin(row.origin),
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

    async def delete_before(self, cutoff: datetime) -> int:
        stmt = delete(trades).where(trades.c.trade_time < cutoff).returning(trades.c.id)
        async with self._engine.begin() as conn:
            return len((await conn.execute(stmt)).all())


def _rank_expr(column: Any) -> Any:
    return case({o.value: r for o, r in CANDLE_ORIGIN_RANK.items()}, value=column, else_=0)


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
                # filler/partial never replace trades/exchange; filler never replaces partial.
                stmt = stmt.on_conflict_do_update(
                    index_elements=[candles.c.pair, candles.c.minute_start],
                    set_=update,
                    where=_rank_expr(stmt.excluded.origin) >= _rank_expr(candles.c.origin),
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


_GROUPS = ("possible_causes", "later_coverage", "unknown_time", "market_context")


def _move_row(m: Move) -> dict[str, Any]:
    return {
        "id": m.id,
        "pair": str(m.pair),
        "kind": m.kind.value,
        "status": m.status.value,
        "start": m.start,
        "end": m.end,
        "direction": m.direction.value if m.direction else None,
        "price_change_pct": m.price_change_pct,
        "peak_price_score": m.peak_price_score,
        "peak_volume_score": m.peak_volume_score,
        "peak_window_minutes": m.peak_window_minutes,
    }


def _to_move(row: Any) -> Move:
    return Move(
        id=row.id,
        pair=Pair.parse(row.pair),
        kind=MoveKind(row.kind),
        status=MoveStatus(row.status),
        start=_utc(row.start),
        end=_utc(row.end),
        direction=Direction(row.direction) if row.direction is not None else None,
        price_change_pct=row.price_change_pct,
        peak_price_score=row.peak_price_score,
        peak_volume_score=row.peak_volume_score,
        peak_window_minutes=row.peak_window_minutes,
    )


def _source_row(s: Source) -> dict[str, Any]:
    return {
        "id": s.id,
        "kind": s.kind.value,
        "feed_id": s.feed_id,
        "title": s.title,
        "summary": s.summary,
        "url": s.url,
        "published_at": s.publish_time.timestamp,
        "publish_precision": s.publish_time.precision.value,
        "fetched_at": s.fetched_time,
        "assets": sorted(s.mentioned_assets),
        "market_wide": s.market_wide,
    }


def _to_source(row: Any) -> Source:
    published = _utc(row.published_at) if row.published_at is not None else None
    return Source(
        id=row.id,
        kind=SourceKind(row.kind),
        feed_id=row.feed_id,
        title=row.title,
        summary=row.summary,
        url=row.url,
        publish_time=PublishTime(published, TimePrecision(row.publish_precision)),
        fetched_time=_utc(row.fetched_at),
        mentioned_assets=frozenset(row.assets),
        market_wide=row.market_wide,
    )


class PostgresMoveRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def upsert(self, move: Move) -> None:
        row = _move_row(move)
        stmt = insert(moves).values(row)
        update: dict[str, Any] = {k: stmt.excluded[k] for k in row if k != "id"}
        update["updated_at"] = func.now()
        stmt = stmt.on_conflict_do_update(index_elements=[moves.c.id], set_=update)
        async with self._engine.begin() as conn:
            await conn.execute(stmt)

    async def get(self, move_id: str) -> Move | None:
        async with self._engine.connect() as conn:
            row = (await conn.execute(select(moves).where(moves.c.id == move_id))).first()
        return _to_move(row) if row else None

    async def list(
        self,
        pair: Pair | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
    ) -> list[Move]:
        stmt = select(moves)
        if pair is not None:
            stmt = stmt.where(moves.c.pair == str(pair))
        if start is not None:
            stmt = stmt.where(moves.c.start >= start)
        if end is not None:
            stmt = stmt.where(moves.c.start < end)
        stmt = stmt.order_by(moves.c.start.desc(), moves.c.id.desc()).limit(max(limit, 0))
        async with self._engine.connect() as conn:
            return [_to_move(r) for r in (await conn.execute(stmt)).all()]

    async def list_recent_closed(self, since: datetime) -> list[Move]:
        stmt = (
            select(moves)
            .where(moves.c.status == MoveStatus.CLOSED.value, moves.c.end >= since)
            .order_by(moves.c.start.desc(), moves.c.id.desc())
        )
        async with self._engine.connect() as conn:
            return [_to_move(r) for r in (await conn.execute(stmt)).all()]


class PostgresSourceRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add_many(self, items: Sequence[Source]) -> list[Source]:
        added: list[Source] = []
        seen: set[str] = set()
        async with self._engine.begin() as conn:
            for s in items:
                if s.url in seen:
                    continue
                seen.add(s.url)
                stmt = (
                    insert(sources)
                    .values(_source_row(s))
                    .on_conflict_do_nothing()
                    .returning(sources.c.id)
                )
                if (await conn.execute(stmt)).first() is not None:
                    added.append(s)
        return added

    async def get_many(self, ids: Sequence[str]) -> list[Source]:
        if not ids:
            return []
        stmt = select(sources).where(sources.c.id.in_(list(ids))).order_by(sources.c.id)
        async with self._engine.connect() as conn:
            return [_to_source(r) for r in (await conn.execute(stmt)).all()]

    async def candidates(self, asset: str, start: datetime, end: datetime) -> list[Source]:
        exact = TimePrecision.EXACT.value
        timing = or_(
            (sources.c.publish_precision == exact) & sources.c.published_at.between(start, end),
            (sources.c.publish_precision != exact) & sources.c.fetched_at.between(start, end),
        )
        stmt = (
            select(sources)
            .where(or_(sources.c.assets.contains([asset]), sources.c.market_wide), timing)
            .order_by(sources.c.id)
        )
        async with self._engine.connect() as conn:
            return [_to_source(r) for r in (await conn.execute(stmt)).all()]


class PostgresReplayMarkerRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def mark(self, pair: Pair, from_minute: datetime) -> None:
        stmt = insert(pending_replays).values(pair=str(pair), from_minute=from_minute)
        earliest = func.least(pending_replays.c.from_minute, stmt.excluded.from_minute)
        stmt = stmt.on_conflict_do_update(
            index_elements=[pending_replays.c.pair], set_={"from_minute": earliest}
        )
        async with self._engine.begin() as conn:
            await conn.execute(stmt)

    async def get(self, pair: Pair) -> datetime | None:
        stmt = select(pending_replays.c.from_minute).where(pending_replays.c.pair == str(pair))
        async with self._engine.connect() as conn:
            value = (await conn.execute(stmt)).scalar_one_or_none()
        return _utc(value) if value is not None else None

    async def clear(self, pair: Pair) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(delete(pending_replays).where(pending_replays.c.pair == str(pair)))


class PostgresAttributionRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def replace(self, attribution: Attribution) -> None:
        rows = [
            {
                "move_id": attribution.move_id,
                "source_id": entry.source_id,
                "group_name": group,
                "relation": entry.timing.value,
                "rank": rank,
            }
            for group in _GROUPS
            for rank, entry in enumerate(getattr(attribution, group))
        ]
        async with self._engine.begin() as conn:
            await conn.execute(
                delete(attributions).where(attributions.c.move_id == attribution.move_id)
            )
            if rows:
                await conn.execute(insert(attributions).values(rows))

    async def get(self, move_id: str) -> Attribution | None:
        stmt = (
            select(attributions)
            .where(attributions.c.move_id == move_id)
            .order_by(attributions.c.rank)
        )
        async with self._engine.connect() as conn:
            found = (await conn.execute(stmt)).all()
        if not found:
            return None
        groups: dict[str, list[AttributionEntry]] = {g: [] for g in _GROUPS}
        for r in found:
            groups[r.group_name].append(AttributionEntry(r.source_id, Timing(r.relation)))
        return Attribution(move_id=move_id, **{g: tuple(e) for g, e in groups.items()})
