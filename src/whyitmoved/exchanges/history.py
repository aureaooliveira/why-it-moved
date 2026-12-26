"""Historical 1-minute candles from an exchange's public REST API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Protocol, runtime_checkable

from whyitmoved.domain import Candle, Pair


@runtime_checkable
class HistoricalCandles(Protocol):
    """Reads past 1-minute candles of an exchange."""

    def fetch_candles(
        self, pair: Pair, start: datetime, end: datetime
    ) -> AsyncIterator[list[Candle]]:
        """Yield blocks of candles with ``start <= minute_start < end``, newest block first.

        Candles inside a block are in time order. Minutes the exchange omitted are not filled
        in, and the minute still in progress is never requested or returned.
        """
        ...
