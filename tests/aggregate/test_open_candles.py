from datetime import UTC, datetime, timedelta
from decimal import Decimal

from whyitmoved.aggregate.candles import CandleAggregator
from whyitmoved.domain import CandleOrigin, Pair, Side, Trade

BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def trade(seconds: float, price: str, size: str = "1") -> Trade:
    when = T0 + timedelta(seconds=seconds)
    return Trade("coinbase", BTC, "1", Decimal(price), Decimal(size), Side.BUY, when, when)


def test_open_candles_snapshot_does_not_close_or_change_anything() -> None:
    agg = CandleAggregator([BTC, ETH], 0)
    assert agg.open_candles() == []
    agg.add_trade(trade(1, "10", "2"))
    agg.add_trade(trade(20, "12", "1"))
    (snapshot,) = agg.open_candles()  # ETH has no trades, so it is left out
    assert (snapshot.pair, snapshot.minute_start) == (BTC, T0)
    assert (snapshot.open, snapshot.high, snapshot.close) == (10, 12, 12)
    assert (snapshot.volume, snapshot.trade_count) == (3, 2)
    assert snapshot.origin is CandleOrigin.PARTIAL
    assert agg.open_candles() == [snapshot]
    (closed,) = agg.add_trade(trade(61, "11"))
    assert (closed.open, closed.close, closed.trade_count) == (10, 12, 2)
    (next_open,) = agg.open_candles()
    assert next_open.minute_start == T0 + timedelta(minutes=1)
    assert next_open.origin is CandleOrigin.TRADES


def test_a_minute_without_trades_has_no_open_candle() -> None:
    agg = CandleAggregator([BTC], 0)
    agg.add_trade(trade(1, "10"))
    assert len(agg.advance(T0 + timedelta(minutes=2))) == 2
    assert agg.open_candles() == []
