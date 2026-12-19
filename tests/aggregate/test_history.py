from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from whyitmoved.aggregate.candles import CandleHistory
from whyitmoved.domain import Candle, Pair

BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def candle(minute: int, pair: Pair = BTC) -> Candle:
    p = Decimal(100 + minute)
    return Candle(pair, T0 + timedelta(minutes=minute), p, p, p, p, Decimal(1), 1)


def test_keeps_at_most_max_minutes() -> None:
    history = CandleHistory(3)
    history.load(candle(i) for i in range(5))
    assert history.count(BTC) == 3
    assert [c.minute_start for c in history.latest(BTC, 10)] == [
        T0 + timedelta(minutes=i) for i in (2, 3, 4)
    ]


def test_rejects_non_contiguous_append() -> None:
    history = CandleHistory(10)
    history.append(candle(0))
    with pytest.raises(ValueError):
        history.append(candle(2))
    with pytest.raises(ValueError):
        history.append(candle(0))
    assert history.count(BTC) == 1


def test_accessors_and_len() -> None:
    history = CandleHistory(10)
    history.load([candle(i) for i in range(4)])
    history.append(candle(7, ETH))
    assert len(history) == 5
    assert history.count(ETH) == 1
    assert [c.minute_start.minute for c in history.latest(BTC, 2)] == [2, 3]
    assert history.latest(BTC, 0) == []
    assert history.latest(Pair("SOL", "USD"), 3) == []
    assert [c.minute_start.minute for c in history.since(BTC, T0 + timedelta(minutes=2))] == [2, 3]


def test_invalid_max_minutes() -> None:
    with pytest.raises(ValueError):
        CandleHistory(0)
