import asyncio

import pytest
from replay_factory import BTC, T0, stored_candles

from whyitmoved.domain import Attribution
from whyitmoved.runtime.bus import CandleClosed, LiveBus, MoveUpdated


def candle_event(i: int) -> CandleClosed:
    return CandleClosed(stored_candles(i + 1, T0)[0])


async def test_delivers_to_every_subscriber() -> None:
    bus = LiveBus()
    a, b = bus.subscribe(), bus.subscribe()
    event = candle_event(0)
    bus.publish(event)
    assert await a.get() == event
    assert await b.get() == event


async def test_delivers_move_updates() -> None:
    from decimal import Decimal

    from whyitmoved.domain import Direction, Move, MoveKind, MoveStatus

    move = Move(
        "BTC-USD:x",
        BTC,
        MoveKind.PRICE,
        MoveStatus.OPEN,
        T0,
        T0,
        Direction.UP,
        Decimal(1),
        Decimal(5),
        Decimal(1),
        1,
    )
    attribution = Attribution(move.id, (), (), (), ())
    bus = LiveBus()
    sub = bus.subscribe()
    bus.publish(MoveUpdated(move, attribution))
    event = sub.get_nowait()
    assert isinstance(event, MoveUpdated)
    assert event.move == move and event.attribution == attribution


async def test_full_queue_drops_oldest_and_counts() -> None:
    bus = LiveBus()
    slow = bus.subscribe(maxsize=2)
    fast = bus.subscribe(maxsize=10)
    events = [candle_event(i) for i in range(4)]
    for event in events:
        bus.publish(event)
    assert slow.dropped == 2
    assert [slow.get_nowait(), slow.get_nowait()] == events[2:]
    assert fast.dropped == 0
    assert len(fast) == 4


async def test_unsubscribed_gets_nothing() -> None:
    bus = LiveBus()
    sub = bus.subscribe()
    bus.unsubscribe(sub)
    bus.unsubscribe(sub)
    bus.publish(candle_event(0))
    with pytest.raises(asyncio.QueueEmpty):
        sub.get_nowait()


def test_default_queue_size_is_1000_and_must_be_positive() -> None:
    bus = LiveBus()
    sub = bus.subscribe()
    for _ in range(1001):
        bus.publish(candle_event(0))
    assert sub.dropped == 1
    with pytest.raises(ValueError):
        bus.subscribe(maxsize=0)
