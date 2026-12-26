"""Response models of the HTTP API.

Field names are snake_case, decimals are strings and datetimes are ISO 8601 UTC with ``Z``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel

from whyitmoved.domain import Attribution, Candle, CandleOrigin, Move, Pair, Source

NOTE = (
    "Possible causes are sources published before or during the move. "
    "They are not confirmed causes. This is not investment advice."
)


def iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def dec(value: Decimal) -> str:
    return str(value)


class Health(BaseModel):
    status: str


class PairOut(BaseModel):
    symbol: str
    base: str
    quote: str
    exchange: str

    @classmethod
    def build(cls, pair: Pair, exchange: str) -> PairOut:
        return cls(symbol=str(pair), base=pair.base, quote=pair.quote, exchange=exchange)


class CandleOut(BaseModel):
    minute_start: str
    open: str
    high: str
    low: str
    close: str
    volume: str
    trade_count: int | None

    @classmethod
    def build(cls, c: Candle) -> CandleOut:
        return cls(
            minute_start=iso(c.minute_start),
            open=dec(c.open),
            high=dec(c.high),
            low=dec(c.low),
            close=dec(c.close),
            volume=dec(c.volume),
            trade_count=None if c.origin is CandleOrigin.EXCHANGE else c.trade_count,
        )


class CandlesOut(BaseModel):
    pair: str
    start: str
    end: str
    candles: list[CandleOut]


class GroupCounts(BaseModel):
    possible_causes: int
    later_coverage: int
    unknown_time: int
    market_context: int


_GROUPS = ("possible_causes", "later_coverage", "unknown_time", "market_context")


def group_counts(attribution: Attribution | None) -> GroupCounts:
    return GroupCounts(**{g: len(getattr(attribution, g)) if attribution else 0 for g in _GROUPS})


class MoveOut(BaseModel):
    id: str
    pair: str
    kind: str
    status: str
    start: str
    end: str
    direction: str | None
    price_change_pct: str
    peak_price_score: str
    peak_volume_score: str
    peak_window_minutes: int

    @classmethod
    def build(cls, m: Move) -> MoveOut:
        return cls(
            id=m.id,
            pair=str(m.pair),
            kind=m.kind.value,
            status=m.status.value,
            start=iso(m.start),
            end=iso(m.end),
            direction=m.direction.value if m.direction else None,
            price_change_pct=dec(m.price_change_pct),
            peak_price_score=dec(m.peak_price_score),
            peak_volume_score=dec(m.peak_volume_score),
            peak_window_minutes=m.peak_window_minutes,
        )


class MoveListItem(MoveOut):
    counts: GroupCounts


class SourceEntryOut(BaseModel):
    source_id: str
    title: str
    url: str
    feed_id: str
    kind: str
    publish_time: str | None
    precision: str
    relation: str
    rank: int

    @classmethod
    def build(cls, s: Source, relation: str, rank: int) -> SourceEntryOut:
        ts = s.publish_time.timestamp
        return cls(
            source_id=s.id,
            title=s.title,
            url=s.url,
            feed_id=s.feed_id,
            kind=s.kind.value,
            publish_time=iso(ts) if ts is not None else None,
            precision=s.publish_time.precision.value,
            relation=relation,
            rank=rank,
        )


class MoveDetail(MoveOut):
    possible_causes: list[SourceEntryOut]
    later_coverage: list[SourceEntryOut]
    unknown_time: list[SourceEntryOut]
    market_context: list[SourceEntryOut]
    note: str


class LiveCandleOut(CandleOut):
    pair: str

    @classmethod
    def build_live(cls, c: Candle) -> LiveCandleOut:
        return cls(pair=str(c.pair), **CandleOut.build(c).model_dump())
