from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from whyitmoved.domain import Candle, Pair
from whyitmoved.storage.repositories import CandleRepository

BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")
START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


async def test_round_trip_is_exact(
    candle_repo: CandleRepository, fixture_candles: list[Candle]
) -> None:
    await candle_repo.upsert_many(fixture_candles)
    stored = await candle_repo.list_range(BTC, START, START + timedelta(hours=1))
    assert stored == fixture_candles
    assert str(stored[0].volume) == "0.26500000"
    assert stored[0].minute_start.utcoffset() == timedelta(0)


async def test_upsert_replaces_existing(
    candle_repo: CandleRepository, fixture_candles: list[Candle]
) -> None:
    await candle_repo.upsert_many(fixture_candles)
    changed = replace(
        fixture_candles[0], high=Decimal("60000"), close=Decimal("55000"), trade_count=9
    )
    await candle_repo.upsert_many([changed])
    stored = await candle_repo.list_range(BTC, START, START + timedelta(hours=1))
    assert len(stored) == 3
    assert stored[0] == changed


async def test_range_is_half_open_ordered_and_filtered_by_pair(
    candle_repo: CandleRepository, fixture_candles: list[Candle]
) -> None:
    base = fixture_candles[0]
    minute = lambda pair, i: replace(base, pair=pair, minute_start=START + timedelta(minutes=i))  # noqa: E731
    await candle_repo.upsert_many(
        [minute(BTC, 3), minute(BTC, 1), minute(BTC, 0), minute(BTC, 5), minute(ETH, 2)]
    )
    result = await candle_repo.list_range(BTC, START, START + timedelta(minutes=5))
    assert [c.minute_start for c in result] == [START + timedelta(minutes=m) for m in (0, 1, 3)]


async def test_latest_returns_newest_in_time_order(
    candle_repo: CandleRepository, fixture_candles: list[Candle]
) -> None:
    await candle_repo.upsert_many(fixture_candles)
    result = await candle_repo.latest(BTC, 2)
    assert result == fixture_candles[1:]
    assert len(await candle_repo.latest(BTC, 10)) == 3
    assert await candle_repo.latest(BTC, 0) == []
    assert await candle_repo.latest(ETH, 2) == []
