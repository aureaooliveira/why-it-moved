"""Repository protocols for trades and candles."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from whyitmoved.domain import Attribution, Candle, Move, Pair, Source, Trade


class TradeRepository(Protocol):
    async def add_many(self, trades: Sequence[Trade]) -> int:
        """Insert trades, ignoring duplicates by (exchange, pair, trade_id).

        Returns the number of newly inserted trades.
        """
        ...

    async def list_range(self, pair: Pair, start: datetime, end: datetime) -> list[Trade]:
        """Trades of ``pair`` with ``start <= trade_time < end``, in time order."""
        ...

    async def delete_before(self, cutoff: datetime) -> int:
        """Delete trades with ``trade_time < cutoff``. Returns the number deleted."""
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


class MoveRepository(Protocol):
    async def upsert(self, move: Move) -> None:
        """Insert the move, or update the existing move with the same id."""
        ...

    async def get(self, move_id: str) -> Move | None: ...

    async def list(
        self,
        pair: Pair | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
    ) -> list[Move]:
        """Moves with ``start <= move.start < end`` (each bound optional), newest start first."""
        ...

    async def list_recent_closed(self, since: datetime) -> list[Move]:
        """Closed moves whose end is at or after ``since``, newest start first."""
        ...


class SourceRepository(Protocol):
    async def add_many(self, sources: Sequence[Source]) -> list[Source]:
        """Insert sources, idempotent by URL. Returns only the newly stored sources."""
        ...

    async def get_many(self, ids: Sequence[str]) -> list[Source]:
        """The stored sources with the given ids (unknown ids are skipped), ordered by id."""
        ...

    async def candidates(self, asset: str, start: datetime, end: datetime) -> list[Source]:
        """Sources mentioning ``asset`` or market-wide that could relate to ``[start, end]``.

        A source with an exact publish time qualifies when that time is in ``[start, end]``.
        A source without an exact publish time qualifies when ``fetched_time`` is in
        ``[start, end]``. Ordered by id.
        """
        ...


class ReplayMarkerRepository(Protocol):
    """Remembers that a pair's candles changed and must be replayed from some minute."""

    async def mark(self, pair: Pair, from_minute: datetime) -> None:
        """Record that ``pair`` needs a replay from ``from_minute``; an earlier minute wins."""
        ...

    async def get(self, pair: Pair) -> datetime | None:
        """The minute to replay from, or ``None`` when no replay is pending."""
        ...

    async def clear(self, pair: Pair) -> None:
        """Forget the pending replay of ``pair``."""
        ...


class AttributionRepository(Protocol):
    async def replace(self, attribution: Attribution) -> None:
        """Atomically replace every stored row of ``attribution.move_id``."""
        ...

    async def get(self, move_id: str) -> Attribution | None:
        """The stored attribution, each group ordered by rank, or ``None`` if there is none."""
        ...
