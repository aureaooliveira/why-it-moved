"""Domain models shared by every why-it-moved module.

Standard library only, no I/O. All datetimes are timezone-aware UTC. A source is only ever a
"possible cause" of a move when it was published before or during the move; anything published
later is "later coverage".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

_SYMBOL_RE = re.compile(r"^[A-Z0-9]+$")


class Side(StrEnum):
    """Aggressor (taker) side of a trade."""

    BUY = "buy"
    SELL = "sell"


class MoveKind(StrEnum):
    PRICE = "price"
    VOLUME = "volume"


class MoveStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class Direction(StrEnum):
    UP = "up"
    DOWN = "down"


class TimePrecision(StrEnum):
    EXACT = "exact"
    DAY = "day"
    AMBIGUOUS = "ambiguous"
    MISSING = "missing"


class SourceKind(StrEnum):
    NEWS = "news"
    OFFICIAL = "official"


class CandleOrigin(StrEnum):
    """Where a candle came from, which decides whether it may replace a stored one."""

    TRADES = "trades"  # built from live trades
    PARTIAL = "partial"  # built from live trades, known to be incomplete
    EXCHANGE = "exchange"  # read from the exchange's history; trade count unknown
    FILLER = "filler"  # flat candle for a minute with no data, not confirmed by the exchange


#: A candle never replaces a stored one of higher rank.
CANDLE_ORIGIN_RANK: dict[CandleOrigin, int] = {
    CandleOrigin.FILLER: 0,
    CandleOrigin.PARTIAL: 1,
    CandleOrigin.TRADES: 2,
    CandleOrigin.EXCHANGE: 2,
}


def candle_replaces(new: CandleOrigin, stored: CandleOrigin) -> bool:
    """Whether a candle of origin ``new`` may replace a stored one of origin ``stored``."""
    return CANDLE_ORIGIN_RANK[new] >= CANDLE_ORIGIN_RANK[stored]


class Timing(StrEnum):
    """Timing relation of a source to a move."""

    BEFORE = "before"
    DURING = "during"
    AFTER = "after"
    UNKNOWN = "unknown"


# ---------------------------------------------------------------- helpers


def _require_utc(value: datetime, name: str) -> None:
    if not isinstance(value, datetime):
        raise ValueError(f"{name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{name} must be timezone-aware UTC")


def _require_symbol(value: str, name: str) -> None:
    if not isinstance(value, str) or not _SYMBOL_RE.match(value):
        raise ValueError(f"{name} must be an uppercase symbol such as 'BTC', got {value!r}")


def _dt_to_str(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _dt_from_str(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _dec(value: str | Decimal) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal: {value!r}") from exc


def _require_decimal(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")


# ---------------------------------------------------------------- models


@dataclass(frozen=True, slots=True)
class Pair:
    """A trading pair with an explicit quote asset, e.g. ``BTC-USD``."""

    base: str
    quote: str

    def __post_init__(self) -> None:
        _require_symbol(self.base, "base")
        _require_symbol(self.quote, "quote")

    def __str__(self) -> str:
        return f"{self.base}-{self.quote}"

    @classmethod
    def parse(cls, text: str) -> Pair:
        parts = text.split("-")
        if len(parts) != 2:
            raise ValueError(f"pair must look like 'BTC-USD', got {text!r}")
        return cls(parts[0], parts[1])

    def to_dict(self) -> str:
        return str(self)

    @classmethod
    def from_dict(cls, data: str) -> Pair:
        return cls.parse(data)


@dataclass(frozen=True, slots=True)
class Trade:
    exchange: str
    pair: Pair
    trade_id: str
    price: Decimal
    size: Decimal
    side: Side
    trade_time: datetime
    received_time: datetime

    def __post_init__(self) -> None:
        _require_decimal(self.price, "price")
        _require_decimal(self.size, "size")
        if self.price <= 0:
            raise ValueError("trade price must be > 0")
        if self.size <= 0:
            raise ValueError("trade size must be > 0")
        _require_utc(self.trade_time, "trade_time")
        _require_utc(self.received_time, "received_time")

    def to_dict(self) -> dict[str, Any]:
        return {
            "exchange": self.exchange,
            "pair": self.pair.to_dict(),
            "trade_id": self.trade_id,
            "price": str(self.price),
            "size": str(self.size),
            "side": self.side.value,
            "trade_time": _dt_to_str(self.trade_time),
            "received_time": _dt_to_str(self.received_time),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Trade:
        return cls(
            exchange=data["exchange"],
            pair=Pair.from_dict(data["pair"]),
            trade_id=data["trade_id"],
            price=_dec(data["price"]),
            size=_dec(data["size"]),
            side=Side(data["side"]),
            trade_time=_dt_from_str(data["trade_time"]),
            received_time=_dt_from_str(data["received_time"]),
        )


@dataclass(frozen=True, slots=True)
class Candle:
    pair: Pair
    minute_start: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    trade_count: int
    origin: CandleOrigin = CandleOrigin.TRADES

    def __post_init__(self) -> None:
        _require_utc(self.minute_start, "minute_start")
        if self.minute_start.second != 0 or self.minute_start.microsecond != 0:
            raise ValueError("minute_start must be aligned to the minute")
        for name in ("open", "high", "low", "close", "volume"):
            _require_decimal(getattr(self, name), name)
        if self.high < max(self.open, self.close):
            raise ValueError("candle high must be >= max(open, close)")
        if self.low > min(self.open, self.close):
            raise ValueError("candle low must be <= min(open, close)")
        if self.volume < 0:
            raise ValueError("candle volume must be >= 0")
        if self.trade_count < 0:
            raise ValueError("candle trade_count must be >= 0")

    def to_dict(self) -> dict[str, Any]:
        return {
            "pair": self.pair.to_dict(),
            "minute_start": _dt_to_str(self.minute_start),
            "open": str(self.open),
            "high": str(self.high),
            "low": str(self.low),
            "close": str(self.close),
            "volume": str(self.volume),
            "trade_count": self.trade_count,
            "origin": self.origin.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Candle:
        return cls(
            pair=Pair.from_dict(data["pair"]),
            minute_start=_dt_from_str(data["minute_start"]),
            open=_dec(data["open"]),
            high=_dec(data["high"]),
            low=_dec(data["low"]),
            close=_dec(data["close"]),
            volume=_dec(data["volume"]),
            trade_count=int(data["trade_count"]),
            origin=CandleOrigin(data.get("origin", CandleOrigin.TRADES.value)),
        )


@dataclass(frozen=True, slots=True)
class Move:
    id: str
    pair: Pair
    kind: MoveKind
    status: MoveStatus
    start: datetime
    end: datetime
    direction: Direction | None
    price_change_pct: Decimal
    peak_price_score: Decimal
    peak_volume_score: Decimal
    peak_window_minutes: int

    def __post_init__(self) -> None:
        _require_utc(self.start, "start")
        _require_utc(self.end, "end")
        if self.end < self.start:
            raise ValueError("move end must be >= start")
        if self.kind is MoveKind.VOLUME and self.direction is not None:
            raise ValueError("a volume move has no direction")
        if self.peak_window_minutes <= 0:
            raise ValueError("peak_window_minutes must be > 0")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "pair": self.pair.to_dict(),
            "kind": self.kind.value,
            "status": self.status.value,
            "start": _dt_to_str(self.start),
            "end": _dt_to_str(self.end),
            "direction": self.direction.value if self.direction else None,
            "price_change_pct": str(self.price_change_pct),
            "peak_price_score": str(self.peak_price_score),
            "peak_volume_score": str(self.peak_volume_score),
            "peak_window_minutes": self.peak_window_minutes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Move:
        direction = data["direction"]
        return cls(
            id=data["id"],
            pair=Pair.from_dict(data["pair"]),
            kind=MoveKind(data["kind"]),
            status=MoveStatus(data["status"]),
            start=_dt_from_str(data["start"]),
            end=_dt_from_str(data["end"]),
            direction=Direction(direction) if direction is not None else None,
            price_change_pct=_dec(data["price_change_pct"]),
            peak_price_score=_dec(data["peak_price_score"]),
            peak_volume_score=_dec(data["peak_volume_score"]),
            peak_window_minutes=int(data["peak_window_minutes"]),
        )


@dataclass(frozen=True, slots=True)
class PublishTime:
    """When a source was published. Only ``exact`` is a known time."""

    timestamp: datetime | None
    precision: TimePrecision

    def __post_init__(self) -> None:
        if self.timestamp is not None:
            _require_utc(self.timestamp, "timestamp")
        if self.precision is TimePrecision.EXACT and self.timestamp is None:
            raise ValueError("an exact publish time needs a timestamp")

    @property
    def is_known(self) -> bool:
        return self.precision is TimePrecision.EXACT

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": _dt_to_str(self.timestamp) if self.timestamp else None,
            "precision": self.precision.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PublishTime:
        ts = data["timestamp"]
        return cls(_dt_from_str(ts) if ts is not None else None, TimePrecision(data["precision"]))


@dataclass(frozen=True, slots=True)
class Source:
    id: str
    kind: SourceKind
    feed_id: str
    title: str
    summary: str | None
    url: str
    publish_time: PublishTime
    fetched_time: datetime
    mentioned_assets: frozenset[str]
    market_wide: bool

    def __post_init__(self) -> None:
        _require_utc(self.fetched_time, "fetched_time")
        for symbol in self.mentioned_assets:
            _require_symbol(symbol, "mentioned asset")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "feed_id": self.feed_id,
            "title": self.title,
            "summary": self.summary,
            "url": self.url,
            "publish_time": self.publish_time.to_dict(),
            "fetched_time": _dt_to_str(self.fetched_time),
            "mentioned_assets": sorted(self.mentioned_assets),
            "market_wide": self.market_wide,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Source:
        return cls(
            id=data["id"],
            kind=SourceKind(data["kind"]),
            feed_id=data["feed_id"],
            title=data["title"],
            summary=data.get("summary"),
            url=data["url"],
            publish_time=PublishTime.from_dict(data["publish_time"]),
            fetched_time=_dt_from_str(data["fetched_time"]),
            mentioned_assets=frozenset(data["mentioned_assets"]),
            market_wide=bool(data["market_wide"]),
        )


@dataclass(frozen=True, slots=True)
class AttributionEntry:
    """A source id and its timing relation to the move."""

    source_id: str
    timing: Timing

    def to_dict(self) -> dict[str, Any]:
        return {"source_id": self.source_id, "timing": self.timing.value}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AttributionEntry:
        return cls(data["source_id"], Timing(data["timing"]))


_GROUPS = ("possible_causes", "later_coverage", "unknown_time", "market_context")


@dataclass(frozen=True, slots=True)
class Attribution:
    """Ordered source groups for one move."""

    move_id: str
    possible_causes: tuple[AttributionEntry, ...]
    later_coverage: tuple[AttributionEntry, ...]
    unknown_time: tuple[AttributionEntry, ...]
    market_context: tuple[AttributionEntry, ...]

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"move_id": self.move_id}
        for group in _GROUPS:
            data[group] = [entry.to_dict() for entry in getattr(self, group)]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Attribution:
        groups = {
            group: tuple(AttributionEntry.from_dict(e) for e in data[group]) for group in _GROUPS
        }
        return cls(move_id=data["move_id"], **groups)
