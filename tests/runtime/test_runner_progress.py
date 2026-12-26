from dataclasses import replace
from datetime import timedelta

from replay_factory import BTC, SMALL_SETTINGS, T0, make_harness, make_trades, settle

from whyitmoved.runtime.bus import CandleClosed, CandleProgress
from whyitmoved.settings import AggregatorSettings


def drain(sub) -> list:  # type: ignore[no-untyped-def]
    events = []
    while True:
        try:
            events.append(sub.get_nowait())
        except Exception:
            return events


def with_interval(seconds: float):  # type: ignore[no-untyped-def]
    return replace(SMALL_SETTINGS, aggregator=AggregatorSettings(live_update_seconds=seconds))


async def test_progress_is_published_once_per_interval_and_only_when_changed() -> None:
    h = make_harness(with_interval(1.0), now=T0)
    sub = h.bus.subscribe()
    h.start()
    trades = make_trades(minutes=1, shock_at=None)
    h.stream.push(trades[0])
    await settle()
    await h.clock.advance(1)
    first = drain(sub)
    assert [type(e) for e in first] == [CandleProgress]
    await h.clock.advance(3)  # nothing changed
    assert drain(sub) == []
    h.stream.push(trades[1], trades[2])
    await settle()
    await h.clock.advance(1)
    (update,) = drain(sub)
    assert isinstance(update, CandleProgress)
    assert update.candle.trade_count == 3
    await h.stop()


async def test_open_candles_are_never_stored_or_detected() -> None:
    h = make_harness(with_interval(1.0), now=T0)
    sub = h.bus.subscribe()
    h.start()
    trades = make_trades(minutes=3, shock_at=None)
    for trade in trades[:-1]:
        h.stream.push(trade)
        await settle()
        await h.clock.advance(1)
    events = drain(sub)
    assert any(isinstance(e, CandleProgress) for e in events)
    stored = await h.repos.candles.latest(BTC, 1000)
    closed = [e.candle for e in events if isinstance(e, CandleClosed)]
    assert stored == closed
    last_open = trades[-2].trade_time.replace(second=0)
    assert all(c.minute_start < last_open for c in stored)
    await h.stop()


async def test_progress_of_a_closed_minute_is_not_delivered_after_it_closes() -> None:
    h = make_harness(with_interval(1.0), now=T0)
    sub = h.bus.subscribe()
    h.start()
    trades = make_trades(minutes=1, shock_at=None)
    h.stream.push(trades[0])
    await settle()
    await h.clock.advance(1)
    h.clock.set(T0 + timedelta(minutes=1, seconds=5))
    await h.clock.advance(1)  # the tick closes minute 0
    events = drain(sub)
    closed_index = next(i for i, e in enumerate(events) if isinstance(e, CandleClosed))
    assert not any(
        isinstance(e, CandleProgress) and e.candle.minute_start == T0 for e in events[closed_index:]
    )
    await h.stop()


async def test_zero_turns_live_updates_off() -> None:
    h = make_harness(with_interval(0), now=T0)
    sub = h.bus.subscribe()
    h.start()
    h.stream.push(*make_trades(minutes=2, shock_at=None))
    await settle()
    await h.clock.advance(10)
    events = drain(sub)
    assert events and not any(isinstance(e, CandleProgress) for e in events)
    await h.stop()
