import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from whyitmoved.domain import Pair, Side
from whyitmoved.exchanges import ExchangeAdapter, ExchangeError, ExchangeMessageError
from whyitmoved.exchanges.coinbase import CoinbaseAdapter

FIXTURES = Path(__file__).parent.parent / "fixtures" / "coinbase"
RECEIVED = datetime(2026, 1, 1, 12, 0, 5, tzinfo=UTC)
adapter = CoinbaseAdapter()


def raw(name: str) -> str:
    return (FIXTURES / f"{name}_synthetic.json").read_text(encoding="utf-8")


def test_satisfies_protocol() -> None:
    typed: ExchangeAdapter = adapter
    assert isinstance(typed, ExchangeAdapter)
    assert adapter.websocket_url == "wss://ws-feed.exchange.coinbase.com"


def test_fixture_names_are_synthetic() -> None:
    assert all("synthetic" in p.name for p in FIXTURES.iterdir())


def test_subscribe_messages() -> None:
    pairs = [Pair("BTC", "USD"), Pair("ETH", "USD")]
    (message,) = adapter.subscribe_messages(pairs)
    assert json.loads(message) == {
        "type": "subscribe",
        "product_ids": ["BTC-USD", "ETH-USD"],
        "channels": ["matches"],
    }


@pytest.mark.parametrize(
    ("name", "pair", "price", "side"),
    [
        ("match_btc_usd", Pair("BTC", "USD"), "50000.10", Side.BUY),
        ("match_eth_usd", Pair("ETH", "USD"), "3000.55", Side.SELL),
        ("match_sol_usd", Pair("SOL", "USD"), "150.25", Side.BUY),
        ("match_xrp_usd", Pair("XRP", "USD"), "0.5231", Side.SELL),
        ("match_doge_usd", Pair("DOGE", "USD"), "0.1234", Side.BUY),
    ],
)
def test_match_parses(name: str, pair: Pair, price: str, side: Side) -> None:
    (trade,) = adapter.parse_message(raw(name), RECEIVED)
    assert trade.exchange == "coinbase"
    assert trade.pair == pair
    assert trade.price == Decimal(price)
    assert trade.size == Decimal("1.5")
    assert trade.side is side  # maker side is inverted
    assert trade.trade_time == datetime(2026, 1, 1, 12, 0, 1, 123456, tzinfo=UTC)
    assert trade.received_time == RECEIVED
    assert trade.trade_id.isdigit()


def test_last_match_parses_from_bytes() -> None:
    (trade,) = adapter.parse_message(raw("last_match_btc_usd").encode(), RECEIVED)
    assert trade.trade_id == "12"
    assert trade.side is Side.SELL
    assert trade.trade_time == datetime(2026, 1, 1, 12, 0, 2, 1, tzinfo=UTC)


@pytest.mark.parametrize("name", ["subscriptions", "heartbeat"])
def test_non_trade_messages_are_empty(name: str) -> None:
    assert adapter.parse_message(raw(name), RECEIVED) == []


def test_unknown_type_is_empty() -> None:
    assert adapter.parse_message('{"type": "ticker"}', RECEIVED) == []


def test_error_raises() -> None:
    with pytest.raises(ExchangeError, match="Failed to subscribe"):
        adapter.parse_message(raw("error"), RECEIVED)


@pytest.mark.parametrize("name", ["match_missing_price", "match_bad_size"])
def test_malformed_trade_raises(name: str) -> None:
    with pytest.raises(ExchangeMessageError):
        adapter.parse_message(raw(name), RECEIVED)


@pytest.mark.parametrize("text", ["not json", "[]", '{"type": "match", "side": "bogus"}'])
def test_garbage_raises(text: str) -> None:
    with pytest.raises(ExchangeMessageError):
        adapter.parse_message(text, RECEIVED)


@pytest.mark.parametrize("text", ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "DOGE-USD"])
def test_symbol_round_trip(text: str) -> None:
    pair = adapter.from_exchange_symbol(text)
    assert adapter.to_exchange_symbol(pair) == text
