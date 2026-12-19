from datetime import UTC, datetime
from decimal import Decimal

import pytest

from whyitmoved.domain import Pair, Side, Trade
from whyitmoved.ingest.stream import TradeDeduplicator

T = datetime(2026, 1, 1, tzinfo=UTC)
BTC = Pair("BTC", "USD")


def trade(trade_id: str, pair: Pair = BTC, exchange: str = "coinbase") -> Trade:
    return Trade(exchange, pair, trade_id, Decimal(1), Decimal(1), Side.BUY, T, T)


def test_detects_duplicates() -> None:
    dedup = TradeDeduplicator()
    assert not dedup.is_duplicate(trade("1"))
    assert dedup.is_duplicate(trade("1"))


def test_key_includes_exchange_and_pair() -> None:
    dedup = TradeDeduplicator()
    assert not dedup.is_duplicate(trade("1"))
    assert not dedup.is_duplicate(trade("1", Pair("ETH", "USD")))
    assert not dedup.is_duplicate(trade("1", exchange="other"))


def test_evicts_oldest_beyond_capacity() -> None:
    dedup = TradeDeduplicator(capacity=2)
    for i in "123":
        dedup.is_duplicate(trade(i))
    assert len(dedup) == 2
    assert not dedup.is_duplicate(trade("1"))  # evicted, seen as new again


def test_lru_refresh_on_hit() -> None:
    dedup = TradeDeduplicator(capacity=2)
    dedup.is_duplicate(trade("1"))
    dedup.is_duplicate(trade("2"))
    dedup.is_duplicate(trade("1"))  # refresh 1
    dedup.is_duplicate(trade("3"))  # evicts 2
    assert dedup.is_duplicate(trade("1"))
    assert not dedup.is_duplicate(trade("2"))


def test_invalid_capacity() -> None:
    with pytest.raises(ValueError):
        TradeDeduplicator(capacity=0)
