"""A fake ``HistoricalCandles`` and synthetic history for the backfill tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import datetime
from decimal import Decimal

from replay_factory import MINUTE, T0, stored_candles

from whyitmoved.domain import Candle, CandleOrigin, Pair
from whyitmoved.exchanges.base import ExchangeError

BLOCK = 300
DAY_MINUTES = 1440


def exchange_history(
    pair: Pair, *, shock_minutes_before_end: int | None = None, end: datetime = T0
) -> list[Candle]:
    """One day of quiet exchange candles ending at ``end``, with an optional shock.

    The shock is a +3% jump with a big volume ``shock_minutes_before_end`` minutes before ``end``.
    """
    out: list[Candle] = []
    shock_start = (
        None if shock_minutes_before_end is None else end - shock_minutes_before_end * MINUTE
    )
    jump = Decimal(1)
    for c in stored_candles(DAY_MINUTES, end):
        if c.minute_start == shock_start:
            jump = Decimal("1.03")
            c = replace(
                c,
                high=c.high * jump,
                close=c.close * jump,
                volume=c.volume * 20,
            )
        elif jump != 1:
            c = replace(
                c, open=c.open * jump, high=c.high * jump, low=c.low * jump, close=c.close * jump
            )
        out.append(replace(c, pair=pair, origin=CandleOrigin.EXCHANGE, trade_count=0))
    return out


class FakeHistory:
    """Serves candles per pair in blocks, newest first; can omit minutes, fail or stall."""

    def __init__(
        self,
        candles: dict[Pair, list[Candle]],
        *,
        omit: set[datetime] | None = None,
        fail: set[Pair] | None = None,
        stall_after_blocks: int | None = None,
        gate: asyncio.Event | None = None,
    ) -> None:
        self.candles = candles
        self.omit = omit or set()
        self.fail = fail or set()
        self.stall_after_blocks = stall_after_blocks
        self.gate = gate
        self.calls: list[tuple[Pair, datetime, datetime]] = []

    async def fetch_candles(
        self, pair: Pair, start: datetime, end: datetime
    ) -> AsyncIterator[list[Candle]]:
        self.calls.append((pair, start, end))
        if self.gate is not None:
            await self.gate.wait()
        if pair in self.fail:
            raise ExchangeError("exchange unreachable")
        wanted = [
            c
            for c in self.candles.get(pair, [])
            if start <= c.minute_start < end and c.minute_start not in self.omit
        ]
        blocks = [wanted[max(0, i - BLOCK) : i] for i in range(len(wanted), 0, -BLOCK)]
        for number, block in enumerate(blocks):
            if self.stall_after_blocks is not None and number >= self.stall_after_blocks:
                await asyncio.Event().wait()
            yield block
