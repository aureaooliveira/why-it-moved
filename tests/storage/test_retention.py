from dataclasses import replace
from datetime import UTC, datetime, timedelta

from whyitmoved.domain import Candle, Pair, Trade
from whyitmoved.storage.repositories import CandleRepository, TradeRepository
from whyitmoved.storage.retention import prune_raw_trades

BTC = Pair("BTC", "USD")
NOW = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)


async def test_prune_deletes_only_older_trades_and_keeps_candles(
    trade_repo: TradeRepository,
    candle_repo: CandleRepository,
    fixture_trades: list[Trade],
    fixture_candles: list[Candle],
) -> None:
    cutoff = NOW - timedelta(days=7)
    base = fixture_trades[0]
    old = [
        replace(base, trade_id=f"old-{i}", trade_time=cutoff - timedelta(seconds=1 + i))
        for i in range(2)
    ]
    at_cutoff = replace(base, trade_id="edge", trade_time=cutoff)
    recent = replace(base, trade_id="recent", trade_time=NOW)
    await trade_repo.add_many([*old, at_cutoff, recent])
    await candle_repo.upsert_many(fixture_candles)

    assert await prune_raw_trades(trade_repo, NOW, 7) == 2

    left = await trade_repo.list_range(BTC, cutoff - timedelta(days=1), NOW + timedelta(days=1))
    assert [t.trade_id for t in left] == ["edge", "recent"]
    assert await candle_repo.latest(BTC, 10) == fixture_candles
    assert await prune_raw_trades(trade_repo, NOW, 7) == 0
