"""Repository protocols for trades and candles."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from whyitmoved.domain import Candle, Pair, Trade


class TradeRepository(Protocol):
    async def add_many(self, trades: Sequence[Trade]) -> int:
        """Insert trades, ignoring duplicates by (exchange, pair, trade_id).

        Returns the number of newly inserted trades.
        """
        ...

    async def list_range(self, pair: Pair, start: datetime, end: datetime) -> list[Trade]:
        """Trades of ``pair`` with ``start <= trade_time < end``, in time order."""
        ...


class CandleRepository(Protocol):
    async def upsert_many(self, candles: Sequence[Candle]) -> None:
        """Insert candles, replacing any existing (pair, minute_start)."""
        ...

    async def list_range(self, pair: Pair, start: datetime, end: datetime) -> list[Candle]:
        """Candles of ``pair`` with ``start <= minute_start < end``, in time order."""
        ...

    async def latest(self, pair: Pair, n: int) -> list[Candle]:
        """The ``n`` most recent candles of ``pair``, in time order (oldest first)."""
        ...
