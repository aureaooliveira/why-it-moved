"""Load the missing minutes of a pair's recent history from the exchange into storage.

A minute is missing when no candle is stored for it, or when the stored one is a ``filler`` or
``partial``. The minutes next to a gap can be incomplete, so one minute on each side is fetched
too. Each block is stored as it arrives, after the pair is marked as needing a replay.
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal

from whyitmoved.aggregate.candles import MINUTE
from whyitmoved.domain import Candle, CandleOrigin, Pair
from whyitmoved.exchanges.history import HistoricalCandles
from whyitmoved.storage.repositories import CandleRepository, ReplayMarkerRepository

log = logging.getLogger("whyitmoved.backfill")

_INCOMPLETE = (CandleOrigin.FILLER, CandleOrigin.PARTIAL)


def _minutes(start: datetime, end: datetime) -> list[datetime]:
    out: list[datetime] = []
    moment = start
    while moment < end:
        out.append(moment)
        moment += MINUTE
    return out


def missing_minutes(stored: list[Candle], start: datetime, end: datetime) -> set[datetime]:
    """Minutes of ``[start, end)`` without a complete stored candle."""
    complete = {c.minute_start for c in stored if c.origin not in _INCOMPLETE}
    return {m for m in _minutes(start, end) if m not in complete}


def fetch_ranges(
    missing: set[datetime], start: datetime, end: datetime
) -> list[tuple[datetime, datetime]]:
    """Contiguous ``[from, to)`` ranges covering ``missing`` plus one minute on each side."""
    wanted: set[datetime] = set()
    for minute in missing:
        for near in (minute - MINUTE, minute, minute + MINUTE):
            if start <= near < end:
                wanted.add(near)
    ranges: list[tuple[datetime, datetime]] = []
    for minute in sorted(wanted):
        if ranges and ranges[-1][1] == minute:
            ranges[-1] = (ranges[-1][0], minute + MINUTE)
        else:
            ranges.append((minute, minute + MINUTE))
    return ranges


def _differs(new: Candle, stored: Candle | None) -> bool:
    if stored is None or stored.origin in _INCOMPLETE:
        return True
    return (new.open, new.high, new.low, new.close, new.volume) != (
        stored.open,
        stored.high,
        stored.low,
        stored.close,
        stored.volume,
    )


async def load_history(
    pair: Pair,
    start: datetime,
    end: datetime,
    history: HistoricalCandles,
    candles: CandleRepository,
    replays: ReplayMarkerRepository,
) -> int:
    """Fetch and store the missing minutes of ``[start, end)``; return the ranges count.

    Before candles are stored the pair is marked as needing a replay from the earliest changed
    minute, so a stop at any point is finished by the next start. Raises whatever the exchange
    or the storage raises; blocks stored before that stay stored.
    """
    stored = await candles.list_range(pair, start, end)
    missing = missing_minutes(stored, start, end)
    ranges = fetch_ranges(missing, start, end)
    by_minute = {c.minute_start: c for c in stored}
    for range_start, range_end in reversed(ranges):  # newest first
        async for block in history.fetch_candles(pair, range_start, range_end):
            await _store(
                pair,
                [c for c in block if _differs(c, by_minute.get(c.minute_start))],
                candles,
                replays,
            )
        await _store_omitted(pair, range_start, range_end, missing, candles, replays)
    return len(ranges)


async def _store(
    pair: Pair, changed: list[Candle], candles: CandleRepository, replays: ReplayMarkerRepository
) -> None:
    if not changed:
        return
    await replays.mark(pair, min(c.minute_start for c in changed))
    await candles.upsert_many(changed)


async def _store_omitted(
    pair: Pair,
    range_start: datetime,
    range_end: datetime,
    missing: set[datetime],
    candles: CandleRepository,
    replays: ReplayMarkerRepository,
) -> None:
    """Minutes the exchange left out of a successful response had no trades: store them flat."""
    stored = {
        c.minute_start: c for c in await candles.list_range(pair, range_start - MINUTE, range_end)
    }
    previous: Decimal | None = None
    flat: list[Candle] = []
    for minute in _minutes(range_start - MINUTE, range_end):
        found = stored.get(minute)
        if found is not None and found.origin is not CandleOrigin.FILLER:
            previous = found.close
        elif minute in missing and minute >= range_start and previous is not None:
            price = previous
            flat.append(
                Candle(
                    pair, minute, price, price, price, price, Decimal(0), 0, CandleOrigin.EXCHANGE
                )
            )
    await _store(pair, flat, candles, replays)
