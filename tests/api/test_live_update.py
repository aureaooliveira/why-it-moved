from datetime import timedelta
from decimal import Decimal

from whyitmoved.domain import Candle
from whyitmoved.runtime.bus import CandleProgress, LiveBus

from .test_live import BTC, ETH, NOW, build, candle, wait_for_subscribers


def publish(client, bus: LiveBus, *events) -> None:  # type: ignore[no-untyped-def]
    """Publish all events in one step of the app's loop, before the sender can run."""
    client.portal.call(lambda: [bus.publish(e) for e in events])


def progress(pair, price: str = "101") -> CandleProgress:  # type: ignore[no-untyped-def]
    p = Decimal(price)
    return CandleProgress(Candle(pair, NOW + timedelta(minutes=2), p, p, p, p, Decimal(2), 2))


def test_candle_update_has_the_fields_of_a_candle_message() -> None:
    bus = LiveBus()
    with build(bus) as client, client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        publish(client, bus, candle(BTC, 1), progress(BTC, "101"), progress(BTC, "102"))
        closed, update = ws.receive_json(), ws.receive_json()
    assert closed["type"] == "candle"
    assert update["type"] == "candle_update"
    assert set(update["data"]) == set(closed["data"])
    assert update["data"]["pair"] == "BTC-USD"
    assert update["data"]["close"] == "102"  # the newest wins


def test_closed_candles_and_moves_come_before_the_update() -> None:
    bus = LiveBus()
    with build(bus) as client, client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        publish(client, bus, progress(ETH), candle(BTC, 1), candle(ETH, 1))
        kinds = [ws.receive_json()["type"] for _ in range(3)]
    assert kinds == ["candle", "candle", "candle_update"]


def test_update_is_dropped_when_its_minute_closes() -> None:
    bus = LiveBus()
    with build(bus) as client, client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        publish(client, bus, progress(BTC), candle(BTC, 2), candle(ETH, 0))
        got = [ws.receive_json(), ws.receive_json()]
    assert [m["type"] for m in got] == ["candle", "candle"]


def test_updates_follow_the_pair_subscription() -> None:
    bus = LiveBus()
    with build(bus) as client, client.websocket_connect("/api/live") as ws:
        wait_for_subscribers(bus, 1)
        ws.send_json({"subscribe": ["ETH-USD"]})
        ws.send_text("not json")  # the error reply proves the subscribe was applied
        assert ws.receive_json()["type"] == "error"
        publish(client, bus, progress(BTC), progress(ETH))
        update = ws.receive_json()
    assert (update["type"], update["data"]["pair"]) == ("candle_update", "ETH-USD")
