"""In-memory repositories with the same behaviour as the Postgres ones."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from whyitmoved.domain import Candle, Pair, Trade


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


class InMemoryCandleRepository:
    def __init__(self) -> None:
        self._candles: dict[tuple[str, datetime], Candle] = {}

    async def upsert_many(self, candles: Sequence[Candle]) -> None:
        for candle in candles:
            self._candles[(str(candle.pair), candle.minute_start)] = candle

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
