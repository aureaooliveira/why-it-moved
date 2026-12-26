"""In-memory repositories with the same behaviour as the Postgres ones."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from whyitmoved.domain import (
    Attribution,
    Candle,
    Move,
    MoveStatus,
    Pair,
    Source,
    Trade,
    candle_replaces,
)


class InMemoryTradeRepository:
    def __init__(self) -> None:
        self._trades: dict[tuple[str, str, str], Trade] = {}

    async def add_many(self, trades: Sequence[Trade]) -> int:
        inserted = 0
        for trade in trades:
            key = (trade.exchange, str(trade.pair), trade.trade_id)
            if key not in self._trades:
                self._trades[key] = trade
                inserted += 1
        return inserted

    async def list_range(self, pair: Pair, start: datetime, end: datetime) -> list[Trade]:
        found = [t for t in self._trades.values() if t.pair == pair and start <= t.trade_time < end]
        return sorted(found, key=lambda t: t.trade_time)

    async def delete_before(self, cutoff: datetime) -> int:
        old = [key for key, t in self._trades.items() if t.trade_time < cutoff]
        for key in old:
            del self._trades[key]
        return len(old)


class InMemoryCandleRepository:
    def __init__(self) -> None:
        self._candles: dict[tuple[str, datetime], Candle] = {}

    async def upsert_many(self, candles: Sequence[Candle]) -> None:
        for candle in candles:
            key = (str(candle.pair), candle.minute_start)
            stored = self._candles.get(key)
            if stored is None or candle_replaces(candle.origin, stored.origin):
                self._candles[key] = candle

    async def list_range(self, pair: Pair, start: datetime, end: datetime) -> list[Candle]:
        found = [
            c for c in self._candles.values() if c.pair == pair and start <= c.minute_start < end
        ]
        return sorted(found, key=lambda c: c.minute_start)

    async def latest(self, pair: Pair, n: int) -> list[Candle]:
        if n <= 0:
            return []
        own = sorted(
            (c for c in self._candles.values() if c.pair == pair), key=lambda c: c.minute_start
        )
        return own[-n:]


class InMemoryMoveRepository:
    def __init__(self) -> None:
        self._moves: dict[str, Move] = {}

    async def upsert(self, move: Move) -> None:
        self._moves[move.id] = move

    async def get(self, move_id: str) -> Move | None:
        return self._moves.get(move_id)

    async def list(
        self,
        pair: Pair | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
    ) -> list[Move]:
        found = [
            m
            for m in self._moves.values()
            if (pair is None or m.pair == pair)
            and (start is None or m.start >= start)
            and (end is None or m.start < end)
        ]
        found.sort(key=lambda m: (m.start, m.id), reverse=True)
        return found[: max(limit, 0)]

    async def list_recent_closed(self, since: datetime) -> list[Move]:
        found = [
            m for m in self._moves.values() if m.status is MoveStatus.CLOSED and m.end >= since
        ]
        return sorted(found, key=lambda m: (m.start, m.id), reverse=True)


class InMemorySourceRepository:
    def __init__(self) -> None:
        self._sources: dict[str, Source] = {}
        self._urls: set[str] = set()

    async def add_many(self, sources: Sequence[Source]) -> list[Source]:
        added: list[Source] = []
        for source in sources:
            if source.url in self._urls or source.id in self._sources:
                continue
            self._urls.add(source.url)
            self._sources[source.id] = source
            added.append(source)
        return added

    async def get_many(self, ids: Sequence[str]) -> list[Source]:
        return [self._sources[i] for i in sorted(set(ids)) if i in self._sources]

    async def candidates(self, asset: str, start: datetime, end: datetime) -> list[Source]:
        found = []
        for s in self._sources.values():
            if asset not in s.mentioned_assets and not s.market_wide:
                continue
            when = s.publish_time.timestamp if s.publish_time.is_known else s.fetched_time
            if when is not None and start <= when <= end:
                found.append(s)
        return sorted(found, key=lambda s: s.id)


class InMemoryReplayMarkerRepository:
    def __init__(self) -> None:
        self._marks: dict[Pair, datetime] = {}

    async def mark(self, pair: Pair, from_minute: datetime) -> None:
        current = self._marks.get(pair)
        self._marks[pair] = from_minute if current is None else min(current, from_minute)

    async def get(self, pair: Pair) -> datetime | None:
        return self._marks.get(pair)

    async def clear(self, pair: Pair) -> None:
        self._marks.pop(pair, None)


class InMemoryAttributionRepository:
    def __init__(self) -> None:
        self._items: dict[str, Attribution] = {}

    async def replace(self, attribution: Attribution) -> None:
        self._items[attribution.move_id] = attribution

    async def get(self, move_id: str) -> Attribution | None:
        return self._items.get(move_id)
