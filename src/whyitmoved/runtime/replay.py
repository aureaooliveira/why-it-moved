"""Replay stored candles through a fresh detector to flag moves in past history.

The detector needs candles in time order without gaps, so changed history is replayed by a new
detector instead of being pushed into the live one. Replayed moves are stored with their
attributions but never published as live ``MoveUpdated`` events.
"""

from __future__ import annotations

import asyncio
import dataclasses
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from whyitmoved.aggregate.candles import MINUTE
from whyitmoved.attribute.engine import attribute
from whyitmoved.detect.detector import MoveDetector
from whyitmoved.domain import Attribution, Candle, CandleOrigin, Move, MoveStatus, Pair
from whyitmoved.settings import Settings
from whyitmoved.storage.repositories import (
    AttributionRepository,
    CandleRepository,
    MoveRepository,
    SourceRepository,
)

YIELD_EVERY = 500  # candles processed between two hand-backs to the event loop
_ALL_MOVES = 1_000_000


@dataclass(frozen=True, slots=True)
class ReplayResult:
    """What the runner needs to continue after a replay."""

    detector: MoveDetector
    open_moves: list[Move]
    last_candle: datetime | None  # minute_start of the last candle processed


def _fill_gaps(candles: list[Candle]) -> list[Candle]:
    """Candles without time gaps: a missing minute becomes a flat filler (in memory only)."""
    out: list[Candle] = []
    for candle in candles:
        if out:
            last = out[-1]
            start = last.minute_start + MINUTE
            while start < candle.minute_start:
                c = last.close
                out.append(
                    Candle(candle.pair, start, c, c, c, c, Decimal(0), 0, CandleOrigin.FILLER)
                )
                start += MINUTE
        out.append(candle)
    return out


async def replay_candles(
    pair: Pair,
    from_minute: datetime,
    settings: Settings,
    candles: CandleRepository,
    moves: MoveRepository,
    sources: SourceRepository,
    attributions: AttributionRepository,
) -> ReplayResult:
    """Detect the moves of ``pair`` from ``from_minute`` up to the last stored candle."""
    cfg = settings.detector
    needed = cfg.baseline_minutes + max(cfg.windows_minutes)
    detector = MoveDetector(cfg)
    latest = await candles.latest(pair, 1)
    if not latest:
        return ReplayResult(detector, [], None)
    stored = await candles.list_range(
        pair, from_minute - timedelta(minutes=needed), latest[-1].minute_start + MINUTE
    )
    series = _fill_gaps(stored)
    if not series:
        return ReplayResult(detector, [], None)

    final: dict[str, Move] = {}
    for index, candle in enumerate(series):
        # Detection needs a full baseline before the candle, and starts at ``from_minute``.
        if candle.minute_start < from_minute or index < needed:
            detector.warm_up([candle])
        else:
            for move in detector.on_candle(candle):
                final[move.id] = move
        if index % YIELD_EVERY == YIELD_EVERY - 1:
            await asyncio.sleep(0)

    open_moves = detector.open_moves(pair)
    final.update((m.id, m) for m in open_moves)
    await _store(pair, final, {m.id for m in open_moves}, settings, moves, sources, attributions)
    return ReplayResult(detector, open_moves, series[-1].minute_start)


async def _store(
    pair: Pair,
    final: dict[str, Move],
    open_ids: set[str],
    settings: Settings,
    moves: MoveRepository,
    sources: SourceRepository,
    attributions: AttributionRepository,
) -> None:
    stored = await moves.list(pair, limit=_ALL_MOVES)
    stored_ids = {m.id for m in stored}
    for move in sorted(final.values(), key=lambda m: (m.start, m.id)):
        if move.id not in stored_ids and any(
            o.start <= move.end and o.end >= move.start for o in stored
        ):
            continue  # overlaps a stored move with another id: the stored one stays
        await moves.upsert(move)
        await attributions.replace(await _attribution_for(move, settings, sources))
    for old in stored:
        if old.status is MoveStatus.OPEN and old.id not in open_ids and old.id not in final:
            await moves.upsert(dataclasses.replace(old, status=MoveStatus.CLOSED))


async def _attribution_for(
    move: Move, settings: Settings, sources: SourceRepository
) -> Attribution:
    cfg = settings.attribution
    found = await sources.candidates(
        move.pair.base,
        move.start - timedelta(minutes=cfg.lookback_minutes),
        move.end + timedelta(minutes=cfg.later_coverage_minutes),
    )
    return attribute(move, found, cfg)
