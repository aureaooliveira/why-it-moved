from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from whyitmoved.domain import Pair, Trade
from whyitmoved.storage.repositories import TradeRepository

BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")
START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
END = datetime(2026, 1, 1, 13, 0, tzinfo=UTC)


async def test_round_trip_is_exact(
    trade_repo: TradeRepository, fixture_trades: list[Trade]
) -> None:
    assert await trade_repo.add_many(fixture_trades) == len(fixture_trades)
    stored = await trade_repo.list_range(BTC, START, END)
    assert stored == fixture_trades
    assert [t.price for t in stored] == [t.price for t in fixture_trades]
    assert str(stored[0].size) == "0.01500000"
    assert all(t.trade_time.utcoffset() == timedelta(0) for t in stored)


async def test_duplicates_are_stored_once(
    trade_repo: TradeRepository, fixture_trades: list[Trade]
) -> None:
    assert await trade_repo.add_many(fixture_trades) == 3
    assert await trade_repo.add_many(fixture_trades) == 0
    assert len(await trade_repo.list_range(BTC, START, END)) == 3


async def test_add_many_counts_only_new_rows(
    trade_repo: TradeRepository, fixture_trades: list[Trade]
) -> None:
    await trade_repo.add_many(fixture_trades[:2])
    extra = replace(fixture_trades[0], trade_id="2000")
    assert await trade_repo.add_many([*fixture_trades, extra]) == 2


async def test_duplicates_inside_one_batch(
    trade_repo: TradeRepository, fixture_trades: list[Trade]
) -> None:
    assert await trade_repo.add_many([fixture_trades[0], fixture_trades[0]]) == 1


async def test_same_id_on_other_exchange_or_pair_is_distinct(
    trade_repo: TradeRepository, fixture_trades: list[Trade]
) -> None:
    first = fixture_trades[0]
    others = [replace(first, exchange="other"), replace(first, pair=ETH)]
    assert await trade_repo.add_many([first, *others]) == 3


async def test_range_is_half_open_ordered_and_filtered_by_pair(
    trade_repo: TradeRepository, fixture_trades: list[Trade]
) -> None:
    first = fixture_trades[0]
    at = lambda i, pair, when: replace(first, trade_id=str(i), pair=pair, trade_time=when)  # noqa: E731
    trades = [
        at(1, BTC, START + timedelta(minutes=30)),
        at(2, BTC, START),
        at(3, BTC, END),
        at(4, BTC, START - timedelta(seconds=1)),
        at(5, ETH, START + timedelta(minutes=1)),
    ]
    await trade_repo.add_many(trades)
    result = await trade_repo.list_range(BTC, START, END)
    assert [t.trade_id for t in result] == ["2", "1"]
    assert Decimal("50000.10") == first.price
