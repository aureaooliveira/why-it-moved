"""Deterministic attribution engine.

Groups the sources around a move into possible causes (published before or during the move),
later coverage (published after it), unknown time and market context. Pure: no I/O, no clock.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from whyitmoved.domain import Attribution, AttributionEntry, Move, Source, Timing
from whyitmoved.settings import AttributionSettings

_SortKey = tuple[int, datetime | timedelta, str]
_Ranked = tuple[_SortKey, AttributionEntry]


def _timing(move: Move, source: Source, settings: AttributionSettings) -> Timing | None:
    """Timing relation of a source to the move, or None when it is excluded."""
    lookback = timedelta(minutes=settings.lookback_minutes)
    coverage = timedelta(minutes=settings.later_coverage_minutes)
    published = source.publish_time.timestamp
    if published is None or not source.publish_time.is_known:
        if move.start - lookback <= source.fetched_time <= move.end + coverage:
            return Timing.UNKNOWN
        return None
    if move.start - lookback <= published < move.start:
        return Timing.BEFORE
    if move.start <= published <= move.end:
        return Timing.DURING
    if move.end < published <= move.end + coverage:
        return Timing.AFTER
    return None


def _sort_key(move: Move, source: Source, timing: Timing) -> _SortKey:
    """Rank key; the leading int orders market context: before/during, after, unknown."""
    published = source.publish_time.timestamp
    if timing is Timing.UNKNOWN or published is None:
        return (2, source.fetched_time, source.id)
    if timing is Timing.AFTER:
        return (1, published, source.id)
    return (0, abs(published - move.start), source.id)


def _ordered(items: list[_Ranked]) -> tuple[AttributionEntry, ...]:
    return tuple(entry for _, entry in sorted(items, key=lambda item: item[0]))  # type: ignore[type-var]


def attribute(move: Move, sources: Iterable[Source], settings: AttributionSettings) -> Attribution:
    """Group ``sources`` into possible causes, later coverage, unknown time and market context.

    Only sources published before or during the move are possible causes; anything published
    later is later coverage. Market-wide sources are only ever market context.
    """
    possible_causes: list[_Ranked] = []
    later_coverage: list[_Ranked] = []
    unknown_time: list[_Ranked] = []
    market_context: list[_Ranked] = []

    for source in sources:
        asset_specific = move.pair.base in source.mentioned_assets
        if not asset_specific and not source.market_wide:
            continue
        timing = _timing(move, source, settings)
        if timing is None:
            continue
        item: _Ranked = (_sort_key(move, source, timing), AttributionEntry(source.id, timing))
        if not asset_specific:
            market_context.append(item)
        elif timing is Timing.UNKNOWN:
            unknown_time.append(item)
        elif timing is Timing.AFTER:
            later_coverage.append(item)
        else:
            possible_causes.append(item)

    return Attribution(
        move_id=move.id,
        possible_causes=_ordered(possible_causes),
        later_coverage=_ordered(later_coverage),
        unknown_time=_ordered(unknown_time),
        market_context=_ordered(market_context),
    )
