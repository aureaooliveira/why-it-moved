from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from whyitmoved.aggregate.candles import CandleAggregator
from whyitmoved.domain import Candle, CandleOrigin, Pair, Side, Trade

BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def trade(seconds: float, price: str, size: str = "1", pair: Pair = BTC, tid: str = "1") -> Trade:
    when = T0 + timedelta(seconds=seconds)
    return Trade("coinbase", pair, tid, Decimal(price), Decimal(size), Side.BUY, when, when)


def run(agg: CandleAggregator, trades: list[Trade]) -> list[Candle]:
    out: list[Candle] = []
    for t in trades:
        out.extend(agg.add_trade(t))
    return out


def test_one_minute_candle_emitted_only_after_close() -> None:
    agg = CandleAggregator([BTC], 0)
    assert run(agg, [trade(1, "10", "2"), trade(20, "12", "1"), trade(30, "9", "3")]) == []
    assert agg.advance(T0 + timedelta(seconds=59)) == []
    (candle,) = agg.add_trade(trade(61, "11"))
    assert candle.minute_start == T0
    assert (candle.open, candle.high, candle.low, candle.close) == (10, 12, 9, 9)
    assert candle.volume == Decimal("6")
    assert candle.trade_count == 3


def test_out_of_order_trades_give_same_candle() -> None:
    trades = [trade(5, "10", tid="a"), trade(20, "15", tid="b"), trade(40, "8", tid="c")]
    ordered = run(CandleAggregator([BTC]), [*trades, trade(70, "1")])
    shuffled = run(CandleAggregator([BTC]), [trades[2], trades[0], trades[1], trade(70, "1")])
    assert ordered == shuffled
    assert (ordered[0].open, ordered[0].close) == (10, 8)


def test_late_trade_dropped_and_counted() -> None:
    agg = CandleAggregator([BTC])
    run(agg, [trade(1, "10"), trade(61, "11")])
    assert agg.add_trade(trade(30, "99")) == []
    assert agg.late_trades == 1
    (candle,) = agg.advance(T0 + timedelta(minutes=2))
    assert candle.minute_start == T0 + timedelta(minutes=1)
    assert candle.high == 11


def test_gap_produces_empty_candles_with_previous_close() -> None:
    agg = CandleAggregator([BTC])
    candles = run(agg, [trade(1, "10", "2"), trade(5 * 60 + 1, "20")])
    assert len(candles) == 5
    assert [c.minute_start for c in candles] == [T0 + timedelta(minutes=i) for i in range(5)]
    for empty in candles[1:]:
        assert (empty.open, empty.high, empty.low, empty.close) == (10, 10, 10, 10)
        assert empty.volume == 0
        assert empty.trade_count == 0


def test_advance_respects_grace_period() -> None:
    agg = CandleAggregator([BTC], close_grace_seconds=5)
    agg.add_trade(trade(1, "10"))
    assert agg.advance(T0 + timedelta(seconds=64)) == []
    (candle,) = agg.advance(T0 + timedelta(seconds=65))
    assert candle.minute_start == T0
    assert agg.advance(T0 + timedelta(seconds=65)) == []


def test_advance_fills_empty_minutes_up_to_closing_point() -> None:
    agg = CandleAggregator([BTC])
    agg.add_trade(trade(1, "10"))
    candles = agg.advance(T0 + timedelta(minutes=3))
    assert [c.minute_start for c in candles] == [T0 + timedelta(minutes=i) for i in range(3)]
    assert candles[2].trade_count == 0


def test_no_candle_before_first_trade() -> None:
    agg = CandleAggregator([BTC, ETH])
    assert agg.advance(T0 + timedelta(hours=1)) == []


def test_pairs_are_independent() -> None:
    agg = CandleAggregator([BTC, ETH])
    run(agg, [trade(1, "10"), trade(2, "100", pair=ETH)])
    closed = agg.add_trade(trade(61, "11"))
    assert [c.pair for c in closed] == [BTC]
    assert agg.late_trades == 0
    (eth,) = agg.advance(T0 + timedelta(minutes=1))
    assert eth.pair == ETH and eth.close == 100


def test_first_candle_of_each_pair_is_partial_and_gaps_are_filler() -> None:
    agg = CandleAggregator([BTC, ETH])
    closed = agg.add_trade(trade(1, "10"))
    closed += agg.add_trade(trade(61, "10", pair=ETH))
    closed += agg.add_trade(trade(185, "10"))
    closed += agg.add_trade(trade(246, "10"))
    closed += agg.advance(T0 + timedelta(minutes=5))
    candles = [c for c in closed if c.pair == BTC]
    assert [c.origin for c in closed if c.pair == ETH][0] is CandleOrigin.PARTIAL
    assert [c.origin for c in candles] == [
        CandleOrigin.PARTIAL,
        CandleOrigin.FILLER,
        CandleOrigin.FILLER,
        CandleOrigin.TRADES,
        CandleOrigin.TRADES,
    ]


def test_unknown_pair_rejected() -> None:
    with pytest.raises(ValueError):
        CandleAggregator([BTC]).add_trade(trade(1, "1", pair=ETH))


def test_synthetic_fixture_matches_expected_candles(load_fixture: Callable[[str], Any]) -> None:
    trades = [Trade.from_dict(d) for d in load_fixture("domain/trades_btc_usd_synthetic.json")]
    expected = [Candle.from_dict(d) for d in load_fixture("domain/candles_btc_usd_synthetic.json")]
    agg = CandleAggregator([BTC], close_grace_seconds=2)
    got = run(agg, trades)
    got.extend(agg.advance(datetime(2026, 1, 1, 12, 3, 2, tzinfo=UTC)))
    assert got == expected
