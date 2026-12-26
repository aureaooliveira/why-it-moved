from datetime import timedelta

from replay_factory import (
    BTC,
    MINUTE,
    SMALL_SETTINGS,
    T0,
    make_harness,
    make_trades,
    rss,
    settle,
    stored_candles,
)

from whyitmoved.domain import CandleOrigin, MoveStatus
from whyitmoved.runtime.bus import CandleClosed, MoveUpdated
from whyitmoved.settings import Settings

SHOCK_START = T0 + 40 * MINUTE


async def test_move_is_detected_stored_and_attributed() -> None:
    feed = rss(
        [("Bitcoin jumps as ETF demand grows", "https://news.example/a", SHOCK_START - 3 * MINUTE)]
    )
    h = make_harness(now=SHOCK_START, feed=feed)
    sub = h.bus.subscribe()
    h.start()
    trades = make_trades()
    h.stream.push(*trades)
    await settle()
    await h.finish()

    moves = await h.repos.moves.list(BTC)
    assert moves and moves[-1].start <= SHOCK_START
    move = moves[0]
    attribution = await h.repos.attributions.get(move.id)
    assert attribution is not None
    assert len(attribution.possible_causes) == 1
    (stored,) = await h.repos.sources.get_many([attribution.possible_causes[0].source_id])
    assert stored.url == "https://news.example/a"

    events = []
    while len(sub):
        events.append(sub.get_nowait())
    assert any(isinstance(e, CandleClosed) for e in events)
    updates = [e for e in events if isinstance(e, MoveUpdated)]
    assert updates and updates[-1].attribution == attribution
    assert len(await h.repos.candles.latest(BTC, 1000)) == 41
    assert len(await h.repos.trades.list_range(BTC, T0, T0 + 60 * MINUTE)) == len(trades)


async def test_later_source_triggers_reattribution_into_later_coverage() -> None:
    h = make_harness(now=SHOCK_START)
    h.start()
    h.stream.push(*make_trades())
    await settle()
    (move,) = await h.repos.moves.list(BTC)
    assert (await h.repos.attributions.get(move.id)).later_coverage == ()  # type: ignore[union-attr]

    # Quiet minutes pass with no trades; the clock tick closes them and the move closes.
    h.clock.set(SHOCK_START + 40 * MINUTE)
    await h.clock.advance(1)
    (move,) = await h.repos.moves.list(BTC)
    assert move.status is MoveStatus.CLOSED

    published = move.end + 2 * MINUTE
    h.fetcher.body = rss([("Bitcoin news after the move", "https://news.example/late", published)])
    await h.clock.advance(300)
    await h.stop()

    attribution = await h.repos.attributions.get(move.id)
    assert attribution is not None
    assert len(attribution.later_coverage) == 1
    assert attribution.possible_causes == ()


async def test_warm_up_detects_a_shock_right_after_start() -> None:
    history = stored_candles(1440, T0)
    h = make_harness(Settings(market=SMALL_SETTINGS.market), now=T0)
    await h.repos.candles.upsert_many(history)
    h.start()
    h.stream.push(*make_trades(minutes=0, shock_at=0))
    await settle()
    await h.finish()
    moves = await h.repos.moves.list(BTC)
    assert moves
    assert moves[0].start >= T0 - 15 * MINUTE


async def test_without_stored_history_the_same_shock_is_not_detected() -> None:
    h = make_harness(Settings(market=SMALL_SETTINGS.market), now=T0)
    h.start()
    h.stream.push(*make_trades(minutes=0, shock_at=0))
    await settle()
    await h.finish()
    assert await h.repos.moves.list(BTC) == []


async def test_minutes_close_through_the_clock_tick_without_trades() -> None:
    h = make_harness(now=T0)
    h.start()
    h.stream.push(*make_trades(minutes=2, shock_at=None)[:3])  # all in the first minute
    await settle()
    assert await h.repos.candles.latest(BTC, 10) == []
    h.clock.set(T0 + MINUTE + timedelta(seconds=3))
    await h.clock.advance(1)
    stored = await h.repos.candles.latest(BTC, 10)
    assert [c.minute_start for c in stored] == [T0]
    await h.stop()


async def test_gap_candles_made_by_the_runner_are_fillers() -> None:
    h = make_harness(now=T0)
    first, last = stored_candles(4, T0 + 4 * MINUTE)[::3]
    await h.runner._process_candles([first, last])
    stored = await h.repos.candles.latest(BTC, 10)
    assert [c.minute_start for c in stored] == [T0 + i * MINUTE for i in range(4)]
    assert [c.origin for c in stored] == [
        CandleOrigin.TRADES,
        CandleOrigin.FILLER,
        CandleOrigin.FILLER,
        CandleOrigin.TRADES,
    ]
    assert all(c.trade_count == 0 and c.volume == 0 for c in stored[1:3])


async def test_retention_runs_every_hour() -> None:
    h = make_harness(now=T0 + timedelta(days=30))
    h.start()
    await settle()
    old = make_trades(minutes=0, shock_at=None, start=T0)[0]
    await h.repos.trades.add_many([old])
    await h.clock.advance(3500)
    assert await h.repos.trades.list_range(BTC, T0, T0 + MINUTE) == [old]
    await h.clock.advance(200)
    assert await h.repos.trades.list_range(BTC, T0, T0 + MINUTE) == []
    await h.stop()


async def test_trades_are_flushed_every_second_and_on_shutdown() -> None:
    h = make_harness(now=T0)
    h.start()
    await settle()  # the first tick has run
    first, second = make_trades(minutes=0, shock_at=None)[:2]
    h.stream.push(first)
    await settle()
    assert await h.repos.trades.list_range(BTC, T0, T0 + MINUTE) == []
    await h.clock.advance(1)
    assert await h.repos.trades.list_range(BTC, T0, T0 + MINUTE) == [first]

    h.stream.push(second)
    await settle()
    assert len(await h.repos.trades.list_range(BTC, T0, T0 + MINUTE)) == 1
    await h.stop()
    assert len(await h.repos.trades.list_range(BTC, T0, T0 + MINUTE)) == 2
