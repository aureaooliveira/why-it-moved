from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from whyitmoved.domain import (
    Attribution,
    AttributionEntry,
    Candle,
    CandleOrigin,
    Direction,
    Move,
    MoveKind,
    MoveStatus,
    Pair,
    PublishTime,
    Side,
    Source,
    SourceKind,
    TimePrecision,
    Timing,
    Trade,
)

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
BTC = Pair("BTC", "USD")


def make_trade(**kw: Any) -> Trade:
    args: dict[str, Any] = {
        "exchange": "coinbase",
        "pair": BTC,
        "trade_id": "1",
        "price": Decimal("100"),
        "size": Decimal("1"),
        "side": Side.BUY,
        "trade_time": T0,
        "received_time": T0,
    }
    return Trade(**{**args, **kw})


def make_candle(**kw: Any) -> Candle:
    args: dict[str, Any] = {
        "pair": BTC,
        "minute_start": T0,
        "open": Decimal("10"),
        "high": Decimal("12"),
        "low": Decimal("9"),
        "close": Decimal("11"),
        "volume": Decimal("1"),
        "trade_count": 1,
    }
    return Candle(**{**args, **kw})


def make_move(**kw: Any) -> Move:
    args: dict[str, Any] = {
        "id": "m1",
        "pair": BTC,
        "kind": MoveKind.PRICE,
        "status": MoveStatus.OPEN,
        "start": T0,
        "end": T0 + timedelta(minutes=5),
        "direction": Direction.UP,
        "price_change_pct": Decimal("2.5"),
        "peak_price_score": Decimal("6"),
        "peak_volume_score": Decimal("3"),
        "peak_window_minutes": 5,
    }
    return Move(**{**args, **kw})


def make_source(**kw: Any) -> Source:
    args: dict[str, Any] = {
        "id": "s1",
        "kind": SourceKind.NEWS,
        "feed_id": "f",
        "title": "t",
        "summary": None,
        "url": "https://example.com",
        "publish_time": PublishTime(T0, TimePrecision.EXACT),
        "fetched_time": T0,
        "mentioned_assets": frozenset({"BTC"}),
        "market_wide": False,
    }
    return Source(**{**args, **kw})


def make_attribution() -> Attribution:
    e = AttributionEntry
    return Attribution(
        "m1",
        (e("a", Timing.BEFORE), e("b", Timing.DURING)),
        (e("c", Timing.AFTER),),
        (e("d", Timing.UNKNOWN),),
        (e("e", Timing.BEFORE),),
    )


def test_pair_canonical_form_and_validation() -> None:
    assert str(BTC) == "BTC-USD"
    assert Pair.parse("BTC-USDT") != Pair.parse("BTC-USD")
    for base, quote in (("btc", "USD"), ("BTC", ""), ("BTC", "us d")):
        with pytest.raises(ValueError):
            Pair(base, quote)
    with pytest.raises(ValueError):
        Pair.parse("BTCUSD")


def test_naive_and_non_utc_datetimes_rejected() -> None:
    naive = datetime(2026, 1, 1)
    plus_one = datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1)))
    for bad in (naive, plus_one):
        with pytest.raises(ValueError, match="UTC"):
            make_trade(trade_time=bad)
        with pytest.raises(ValueError, match="UTC"):
            make_trade(received_time=bad)
        with pytest.raises(ValueError, match="UTC"):
            make_candle(minute_start=bad)
        with pytest.raises(ValueError, match="UTC"):
            make_move(start=bad)
        with pytest.raises(ValueError, match="UTC"):
            make_source(fetched_time=bad)
        with pytest.raises(ValueError, match="UTC"):
            PublishTime(bad, TimePrecision.DAY)


@pytest.mark.parametrize("field", ["price", "size"])
@pytest.mark.parametrize("value", [Decimal("0"), Decimal("-1")])
def test_trade_price_and_size_must_be_positive(field: str, value: Decimal) -> None:
    with pytest.raises(ValueError, match="> 0"):
        make_trade(**{field: value})
    assert make_trade(**{field: Decimal("0.00000001")})


def test_candle_rules() -> None:
    with pytest.raises(ValueError, match="high"):
        make_candle(high=Decimal("10.5"))
    with pytest.raises(ValueError, match="low"):
        make_candle(low=Decimal("10.5"))
    with pytest.raises(ValueError, match="volume"):
        make_candle(volume=Decimal("-1"))
    with pytest.raises(ValueError, match="minute"):
        make_candle(minute_start=T0.replace(second=1))
    with pytest.raises(ValueError, match="minute"):
        make_candle(minute_start=T0.replace(microsecond=1))
    assert make_candle(high=Decimal("11"), low=Decimal("10"))


def test_candle_without_trades_is_valid() -> None:
    p = Decimal("10")
    assert make_candle(open=p, high=p, low=p, close=p, volume=Decimal("0"), trade_count=0)


def test_candle_origin_defaults_to_trades_and_round_trips() -> None:
    data = make_candle().to_dict()
    assert data["origin"] == "trades"
    del data["origin"]
    assert Candle.from_dict(data).origin is CandleOrigin.TRADES
    for origin in CandleOrigin:
        candle = make_candle(origin=origin)
        assert Candle.from_dict(candle.to_dict()) == candle


def test_move_end_must_not_precede_start() -> None:
    with pytest.raises(ValueError, match="end"):
        make_move(end=T0 - timedelta(seconds=1))
    assert make_move(end=T0)


def test_volume_move_has_no_direction() -> None:
    assert make_move(kind=MoveKind.VOLUME, direction=None)
    with pytest.raises(ValueError, match="direction"):
        make_move(kind=MoveKind.VOLUME)


def test_exact_publish_time_needs_timestamp() -> None:
    with pytest.raises(ValueError, match="timestamp"):
        PublishTime(None, TimePrecision.EXACT)
    assert PublishTime(None, TimePrecision.MISSING)


@pytest.mark.parametrize("precision", list(TimePrecision))
def test_publish_time_known_only_when_exact(precision: TimePrecision) -> None:
    ts = T0 if precision is not TimePrecision.MISSING else None
    assert PublishTime(ts, precision).is_known is (precision is TimePrecision.EXACT)


def test_models_are_immutable() -> None:
    cases: list[tuple[Any, str]] = [
        (BTC, "base"),
        (make_trade(), "price"),
        (make_candle(), "open"),
        (make_move(), "end"),
        (PublishTime(None, TimePrecision.MISSING), "precision"),
        (make_source(), "title"),
        (make_attribution(), "move_id"),
        (AttributionEntry("a", Timing.BEFORE), "timing"),
    ]
    for obj, field in cases:
        with pytest.raises((FrozenInstanceError, AttributeError)):
            setattr(obj, field, None)


@pytest.mark.parametrize(
    "obj",
    [
        BTC,
        make_trade(),
        make_candle(),
        make_move(),
        make_move(kind=MoveKind.VOLUME, direction=None),
        PublishTime(T0, TimePrecision.EXACT),
        PublishTime(None, TimePrecision.MISSING),
        make_source(summary="s"),
        make_source(publish_time=PublishTime(None, TimePrecision.MISSING), market_wide=True),
        AttributionEntry("a", Timing.DURING),
        make_attribution(),
    ],
)
def test_round_trip(obj: Any) -> None:
    assert type(obj).from_dict(obj.to_dict()) == obj


def test_serialisation_formats() -> None:
    data = make_trade(price=Decimal("1.50")).to_dict()
    assert data["price"] == "1.50"
    assert data["trade_time"] == "2026-01-01T12:00:00Z"
    assert data["side"] == "buy"
    assert data["pair"] == "BTC-USD"
