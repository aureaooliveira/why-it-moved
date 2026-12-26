import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from whyitmoved.api.app import Repositories, create_app
from whyitmoved.domain import Attribution, Candle, Direction, Move, MoveKind, MoveStatus, Pair
from whyitmoved.runtime.bus import CandleClosed, Event, HistoryUpdated, LiveBus, MoveUpdated
from whyitmoved.settings import ApiSettings, MarketSettings, Settings
from whyitmoved.storage.memory import (
    InMemoryAttributionRepository,
    InMemoryCandleRepository,
    InMemoryMoveRepository,
    InMemorySourceRepository,
)

NOW = datetime(2026, 1, 1, 13, 0, tzinfo=UTC)
BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")


def build(bus: LiveBus | None, ping: float = 30.0) -> TestClient:
    settings = Settings(
        market=MarketSettings(pairs=(BTC, ETH)), api=ApiSettings(live_ping_seconds=ping)
    )
    repos = Repositories(
        candles=InMemoryCandleRepository(),
        moves=InMemoryMoveRepository(),
        sources=InMemorySourceRepository(),
        attributions=InMemoryAttributionRepository(),
    )
    return TestClient(create_app(settings, repos, bus=bus))


def candle(pair: Pair, minute: int) -> CandleClosed:
    price = Decimal(100)
    start = NOW + timedelta(minutes=minute)
    return CandleClosed(Candle(pair, start, price, price, price, price, Decimal(1), 1))


def move_event(pair: Pair) -> MoveUpdated:
    move = Move(
        f"{pair}:x",
        pair,
        MoveKind.PRICE,
        MoveStatus.OPEN,
        NOW,
        NOW,
        Direction.UP,
        Decimal(1),
        Decimal(5),
        Decimal(1),
        1,
    )
    return MoveUpdated(move, Attribution(move.id, (), (), (), ()))


def publish(client: TestClient, bus: LiveBus, *events: Event) -> None:
    """Publish from the app's event loop thread (the bus is not thread-safe)."""
    for event in events:
        client.portal.call(bus.publish, event)  # type: ignore[union-attr]


def wait_for_subscribers(bus: LiveBus, count: int) -> None:
    deadline = time.monotonic() + 5
    while len(bus._subscriptions) != count:
        assert time.monotonic() < deadline, "subscriber count never reached"
        time.sleep(0.01)


@pytest.fixture
def bus() -> LiveBus:
    return LiveBus()


@pytest.fixture
def client(bus: LiveBus) -> Iterator[TestClient]:
    with build(bus) as c:
        yield c


def test_receives_candles_and_moves_in_order(client: TestClient, bus: LiveBus) -> None:
    with client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        publish(client, bus, candle(BTC, 0), move_event(BTC), candle(ETH, 1))
        first, second, third = ws.receive_json(), ws.receive_json(), ws.receive_json()
    assert first["type"] == "candle"
    assert first["data"]["pair"] == "BTC-USD"
    assert first["data"]["close"] == "100"
    assert second["type"] == "move"
    assert second["data"]["pair"] == "BTC-USD"
    assert second["data"]["counts"]["possible_causes"] == 0
    assert (third["type"], third["data"]["pair"]) == ("candle", "ETH-USD")


def test_history_message_is_sent_once_with_pair_start_and_end(
    client: TestClient, bus: LiveBus
) -> None:
    event = HistoryUpdated(BTC, NOW - timedelta(days=1), NOW)
    with client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        ws.send_json({"subscribe": ["BTC-USD"]})
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        publish(client, bus, HistoryUpdated(ETH, NOW, NOW), event, candle(BTC, 0))
        history, after = ws.receive_json(), ws.receive_json()
    assert history == {
        "type": "history",
        "data": {"pair": "BTC-USD", "start": "2025-12-31T13:00:00Z", "end": "2026-01-01T13:00:00Z"},
    }
    assert after["type"] == "candle"


def test_subscribe_filters_pairs_and_rejects_unknown_ones(client: TestClient, bus: LiveBus) -> None:
    with client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        ws.send_json({"subscribe": ["BTC-USD", "DOGE-USD"]})
        error = ws.receive_json()
        assert error["type"] == "error"
        assert "DOGE-USD" in error["message"]
        ws.send_json({"subscribe": ["ETH-USD"]})
        ws.send_text("not json")  # the error reply proves the subscribe was applied
        assert ws.receive_json()["type"] == "error"
        publish(client, bus, candle(BTC, 0), candle(ETH, 1), move_event(BTC), move_event(ETH))
        got = [ws.receive_json(), ws.receive_json()]
    assert [(m["type"], m["data"]["pair"]) for m in got] == [
        ("candle", "ETH-USD"),
        ("move", "ETH-USD"),
    ]


def test_slow_client_gets_lagged_and_others_are_unaffected(
    client: TestClient, bus: LiveBus
) -> None:
    with client.websocket_connect("/api/live") as slow, client.websocket_connect("/api/live") as ok:
        wait_for_subscribers(bus, 2)
        sub = bus._subscriptions[0]
        sub.dropped = 4  # as if this client's queue had overflowed four times
        publish(client, bus, candle(BTC, 0))
        assert ok.receive_json()["type"] == "candle"
        assert slow.receive_json() == {"type": "lagged", "dropped": 4}
        assert slow.receive_json()["type"] == "candle"
        publish(client, bus, candle(BTC, 1))
        assert slow.receive_json()["type"] == "candle"  # no repeated lagged message
        assert ok.receive_json()["type"] == "candle"


def test_real_queue_overflow_is_reported(client: TestClient, bus: LiveBus) -> None:
    with client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        sub = bus._subscriptions[0]
        # Fill the queue without yielding to the loop, so that the oldest events are dropped.
        client.portal.call(  # type: ignore[union-attr]
            lambda: [sub.put(candle(BTC, i)) for i in range(sub._queue.maxsize + 2)]
        )
        assert ws.receive_json() == {"type": "lagged", "dropped": 2}


def test_disconnect_removes_the_subscription(bus: LiveBus) -> None:
    with build(bus) as client:
        for _ in range(5):
            with client.websocket_connect("/api/live"):
                wait_for_subscribers(bus, 1)
            wait_for_subscribers(bus, 0)
    assert bus._subscriptions == []


def test_ping_is_sent_on_the_configured_interval(bus: LiveBus) -> None:
    with build(bus, ping=0.05) as client, client.websocket_connect("/api/live") as ws:
        assert ws.receive_json() == {"type": "ping"}
        assert ws.receive_json() == {"type": "ping"}


def test_without_a_bus_the_endpoint_closes_with_1011() -> None:
    with (
        build(None) as client,
        client.websocket_connect("/api/live") as ws,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        ws.receive_json()
    assert exc.value.code == 1011
    assert exc.value.reason
