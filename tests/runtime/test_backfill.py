import asyncio
from dataclasses import replace

from history_factory import DAY_MINUTES, FakeHistory, exchange_history
from replay_factory import (
    BTC,
    MINUTE,
    SMALL_SETTINGS,
    T0,
    Harness,
    make_harness,
    make_trades,
    rss,
    settle,
)

from whyitmoved.domain import CandleOrigin, MoveStatus, Pair
from whyitmoved.runtime.bus import CandleClosed, HistoryUpdated, MoveUpdated
from whyitmoved.settings import HistorySettings, MarketSettings, Settings

ETH = Pair("ETH", "USD")
SETTINGS = replace(SMALL_SETTINGS, history=HistorySettings(backfill_days=1))
TWO_PAIRS = replace(SETTINGS, market=MarketSettings(pairs=(BTC, ETH)))
SHOCK = T0 - 40 * MINUTE


def drain(h: Harness, sub) -> list:  # type: ignore[no-untyped-def]
    events = []
    while len(sub):
        events.append(sub.get_nowait())
    return events


async def run_to_idle(h: Harness) -> None:
    h.start()
    await settle(1000)


async def test_empty_database_stores_the_week_and_flags_past_moves() -> None:
    history = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=40)})
    h = make_harness(SETTINGS, now=T0, history=history, feed=rss([]))
    sub = h.bus.subscribe()
    await run_to_idle(h)
    await h.stop()

    stored = await h.repos.candles.list_range(BTC, T0 - 2 * DAY_MINUTES * MINUTE, T0)
    assert len(stored) == DAY_MINUTES
    assert {c.origin for c in stored} == {CandleOrigin.EXCHANGE}
    moves = await h.repos.moves.list(BTC)
    assert any(SHOCK - 15 * MINUTE <= m.start <= SHOCK + 15 * MINUTE for m in moves)
    assert await h.repos.attributions.get(moves[0].id) is not None
    assert await h.repos.replays.get(BTC) is None

    events = drain(h, sub)
    assert not [e for e in events if isinstance(e, MoveUpdated)]
    updated = [e for e in events if isinstance(e, HistoryUpdated)]
    assert len(updated) == 1
    assert updated[0].pair == BTC and updated[0].end == T0
    assert T0 - DAY_MINUTES * MINUTE <= updated[0].start <= SHOCK


async def test_stored_fillers_are_replaced_and_only_they_are_requested() -> None:
    candles = exchange_history(BTC)
    gap = {
        c.minute_start for c in candles if T0 - 100 * MINUTE <= c.minute_start < T0 - 90 * MINUTE
    }
    h = make_harness(SETTINGS, now=T0, history=FakeHistory({BTC: candles}))
    await h.repos.candles.upsert_many(
        [replace(c, origin=CandleOrigin.TRADES) for c in candles if c.minute_start not in gap]
    )
    await h.repos.candles.upsert_many(
        [
            replace(
                c,
                open=c.close,
                high=c.close,
                low=c.close,
                volume=c.volume * 0,
                origin=CandleOrigin.FILLER,
            )
            for c in candles
            if c.minute_start in gap
        ]
    )
    await run_to_idle(h)
    await h.stop()

    assert h.runner._history.calls == [(BTC, T0 - 101 * MINUTE, T0 - 89 * MINUTE)]  # type: ignore[union-attr]
    stored = {
        c.minute_start: c
        for c in await h.repos.candles.list_range(BTC, T0 - 2 * DAY_MINUTES * MINUTE, T0)
    }
    assert all(stored[m].origin is CandleOrigin.EXCHANGE for m in gap)
    assert all(stored[m].volume > 0 for m in gap)


async def test_second_start_with_complete_history_makes_no_request() -> None:
    history = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=40)})
    first = make_harness(SETTINGS, now=T0, history=history)
    await run_to_idle(first)
    await first.stop()
    assert history.calls

    again = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=40)})
    second = make_harness(SETTINGS, now=T0, history=again, repos=first.repos)
    sub = second.bus.subscribe()
    await run_to_idle(second)
    await second.stop()
    assert again.calls == []
    assert not [e for e in drain(second, sub) if isinstance(e, HistoryUpdated)]


async def test_minutes_the_exchange_omitted_become_flat_candles_once() -> None:
    candles = exchange_history(BTC)
    omitted = {T0 - 50 * MINUTE, T0 - 49 * MINUTE}
    first_minute = candles[0].minute_start
    history = FakeHistory({BTC: candles}, omit=omitted | {first_minute})
    h = make_harness(SETTINGS, now=T0, history=history)
    await run_to_idle(h)
    await h.stop()

    stored = {c.minute_start: c for c in await h.repos.candles.list_range(BTC, first_minute, T0)}
    before = stored[T0 - 51 * MINUTE]
    for minute in omitted:
        flat = stored[minute]
        assert flat.origin is CandleOrigin.EXCHANGE and flat.trade_count == 0 and flat.volume == 0
        assert flat.open == flat.high == flat.low == flat.close == before.close
    assert first_minute not in stored  # no earlier price: left out

    again = FakeHistory({BTC: candles}, omit=omitted | {first_minute})
    second = make_harness(SETTINGS, now=T0, history=again, repos=h.repos)
    await run_to_idle(second)
    await second.stop()
    assert [(s, e) for _, s, e in again.calls] == [(first_minute, first_minute + 2 * MINUTE)]


async def test_trades_during_the_backfill_are_kept_in_order_and_not_detected_early() -> None:
    gate = asyncio.Event()
    history = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=40)}, gate=gate)
    h = make_harness(SETTINGS, now=T0, history=history)
    sub = h.bus.subscribe()
    await run_to_idle(h)
    h.stream.push(*make_trades(minutes=3, shock_at=None, start=T0))
    await settle()
    live = [c.candle.minute_start for c in drain(h, sub) if isinstance(c, CandleClosed)]
    assert live == [T0, T0 + MINUTE, T0 + 2 * MINUTE]
    assert await h.repos.moves.list(BTC) == []  # nothing is detected before the replay

    gate.set()
    await settle(1000)
    h.clock.set(T0 + 5 * MINUTE)
    await h.clock.advance(1)
    await h.stop()

    stored = await h.repos.candles.list_range(BTC, T0 - 2 * DAY_MINUTES * MINUTE, T0 + 10 * MINUTE)
    minutes = [c.minute_start for c in stored]
    assert minutes == sorted(set(minutes))
    assert minutes[-1] >= T0 + 3 * MINUTE
    assert len(await h.repos.trades.list_range(BTC, T0, T0 + 10 * MINUTE)) == 12
    assert [c.origin for c in stored if T0 <= c.minute_start < T0 + 3 * MINUTE] != []
    assert await h.repos.moves.list(BTC)  # the replayed shock


async def test_move_open_at_the_end_of_the_history_continues_live() -> None:
    history = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=1)})
    h = make_harness(SETTINGS, now=T0, history=history)
    sub = h.bus.subscribe()
    await run_to_idle(h)
    (opened,) = [m for m in await h.repos.moves.list(BTC) if m.status is MoveStatus.OPEN]
    assert not [e for e in drain(h, sub) if isinstance(e, MoveUpdated)]

    h.stream.push(*make_trades(minutes=0, shock_at=None, start=T0)[:1])
    await settle()
    h.clock.set(T0 + 45 * MINUTE)
    await h.clock.advance(1)
    await h.stop()

    updates = [e for e in drain(h, sub) if isinstance(e, MoveUpdated)]
    assert opened.id in {e.move.id for e in updates}
    closed = await h.repos.moves.get(opened.id)
    assert closed is not None and closed.status is MoveStatus.CLOSED


async def test_stopping_between_storing_and_replaying_loses_nothing() -> None:
    candles = exchange_history(BTC, shock_minutes_before_end=40)
    stalled = FakeHistory({BTC: candles}, stall_after_blocks=1)
    first = make_harness(SETTINGS, now=T0, history=stalled)
    await run_to_idle(first)
    await first.stop()
    assert await first.repos.replays.get(BTC) is not None
    assert await first.repos.moves.list(BTC) == []

    second = make_harness(SETTINGS, now=T0, history=FakeHistory({BTC: candles}), repos=first.repos)
    await run_to_idle(second)
    await second.stop()
    assert await second.repos.moves.list(BTC)
    assert await second.repos.replays.get(BTC) is None


async def test_a_pending_replay_is_finished_even_when_the_history_is_complete() -> None:
    candles = exchange_history(BTC, shock_minutes_before_end=40)
    h = make_harness(SETTINGS, now=T0, history=FakeHistory({BTC: candles}))
    await h.repos.candles.upsert_many(candles)
    await h.repos.replays.mark(BTC, T0 - 200 * MINUTE)
    await run_to_idle(h)
    await h.stop()
    assert h.runner._history.calls == []  # type: ignore[union-attr]
    assert await h.repos.moves.list(BTC)
    assert await h.repos.replays.get(BTC) is None


async def test_one_pair_failing_does_not_affect_the_others() -> None:
    history = FakeHistory(
        {BTC: exchange_history(BTC), ETH: exchange_history(ETH, shock_minutes_before_end=40)},
        fail={BTC},
    )
    h = make_harness(TWO_PAIRS, now=T0, history=history)
    sub = h.bus.subscribe()
    await run_to_idle(h)
    h.stream.push(*make_trades(minutes=2, shock_at=None, start=T0))
    await settle()

    assert (
        len(await h.repos.candles.list_range(ETH, T0 - 2 * DAY_MINUTES * MINUTE, T0)) == DAY_MINUTES
    )
    assert await h.repos.moves.list(ETH)
    live = [e for e in drain(h, sub) if isinstance(e, CandleClosed) and e.candle.pair == BTC]
    assert [e.candle.minute_start for e in live] == [T0, T0 + MINUTE]
    await h.stop()
    assert await h.repos.replays.get(BTC) is None


async def test_failing_source_poll_does_not_block_the_history() -> None:
    history = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=40)})
    h = make_harness(SETTINGS, now=T0, history=history)

    async def broken(*_: object) -> None:
        raise RuntimeError("feed is down")

    h.fetcher.fetch = broken  # type: ignore[method-assign]
    sub = h.bus.subscribe()
    await run_to_idle(h)
    await h.stop()
    assert [e for e in drain(h, sub) if isinstance(e, HistoryUpdated)]


async def test_replayed_moves_get_sources_from_the_first_poll() -> None:
    feed = rss(
        [("Bitcoin jumps as ETF demand grows", "https://news.example/a", SHOCK - 3 * MINUTE)]
    )
    history = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=40)})
    h = make_harness(SETTINGS, now=T0, history=history, feed=feed)
    await run_to_idle(h)
    await h.stop()
    (move, *_) = await h.repos.moves.list(BTC)
    attribution = await h.repos.attributions.get(move.id)
    assert attribution is not None and len(attribution.possible_causes) == 1


async def test_disabled_backfill_behaves_as_before() -> None:
    history = FakeHistory({BTC: exchange_history(BTC, shock_minutes_before_end=40)})
    off = Settings(market=SMALL_SETTINGS.market, history=HistorySettings(backfill_days=0))
    h = make_harness(off, now=T0, history=history)
    sub = h.bus.subscribe()
    await run_to_idle(h)
    await h.stop()
    assert history.calls == []
    assert await h.repos.candles.latest(BTC, 10) == []
    assert not [e for e in drain(h, sub) if isinstance(e, HistoryUpdated)]
