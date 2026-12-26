import asyncio
from dataclasses import replace
from decimal import Decimal

import pytest
from replay_factory import MINUTE, T0, stored_candles

from whyitmoved.runtime.bus import CandleClosed, CandleProgress, LiveBus


def closed(minute: int) -> CandleClosed:
    return CandleClosed(stored_candles(1, T0 + (minute + 1) * MINUTE)[0])


def progress(price: int, minute: int = 0) -> CandleProgress:
    candle = stored_candles(1, T0 + (minute + 1) * MINUTE)[0]
    p = Decimal(price)
    return CandleProgress(replace(candle, open=p, high=p, low=p, close=p))


async def test_progress_keeps_only_the_newest_per_pair_outside_the_queue() -> None:
    bus = LiveBus()
    sub = bus.subscribe(maxsize=2)
    for i in range(10):
        bus.publish(progress(100 + i))
    assert len(sub) == 0 and sub.dropped == 0
    assert await sub.get() == progress(109)
    with pytest.raises(asyncio.QueueEmpty):
        sub.get_nowait()


async def test_progress_never_pushes_out_closed_candles_and_comes_after_them() -> None:
    bus = LiveBus()
    sub = bus.subscribe(maxsize=2)
    bus.publish(progress(1, minute=5))
    bus.publish(closed(0))
    bus.publish(closed(1))
    for i in range(50):
        bus.publish(progress(i, minute=5))
    assert sub.dropped == 0
    assert [sub.get_nowait(), sub.get_nowait()] == [closed(0), closed(1)]
    assert sub.get_nowait() == progress(49, minute=5)


async def test_closed_candle_removes_progress_of_the_same_or_an_earlier_minute() -> None:
    bus = LiveBus()
    sub = bus.subscribe()
    bus.publish(progress(1, minute=0))
    bus.publish(closed(0))
    assert sub.get_nowait() == closed(0)
    with pytest.raises(asyncio.QueueEmpty):
        sub.get_nowait()
    later = progress(2, minute=1)
    bus.publish(later)
    bus.publish(closed(0))  # an earlier minute leaves the progress of a later one alone
    assert sub.get_nowait() == closed(0)
    assert sub.get_nowait() == later


async def test_get_waits_for_progress() -> None:
    bus = LiveBus()
    sub = bus.subscribe()
    waiter = asyncio.create_task(sub.get())
    await asyncio.sleep(0)
    assert not waiter.done()
    bus.publish(progress(3))
    assert await asyncio.wait_for(waiter, 1) == progress(3)
