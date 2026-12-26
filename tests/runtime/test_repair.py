"""Repair of the flat candles an outage leaves behind, with a fake clock and fake exchange."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta

from history_factory import FakeHistory, exchange_history
from replay_factory import (
    BTC,
    MINUTE,
    SMALL_SETTINGS,
    T0,
    FakeClock,
    Harness,
    make_harness,
    settle,
)

from whyitmoved.domain import Candle, CandleOrigin, Pair, Side, Trade
from whyitmoved.runtime.bus import HistoryUpdated
from whyitmoved.settings import HistorySettings, Settings

SETTINGS = replace(SMALL_SETTINGS, history=HistorySettings(backfill_days=1))
SHOCK = T0 + 10 * MINUTE
OUTAGE = range(6, 14)  # minutes without live trades


class RecordingHistory(FakeHistory):
    """A ``FakeHistory`` that notes when each request was made."""

    clock: FakeClock | None = None

    def __init__(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        self.times: list[datetime] = []

    def fetch_candles(self, pair: Pair, start: datetime, end: datetime):  # type: ignore[no-untyped-def]
        assert self.clock is not None
        self.times.append(self.clock.now())
        return super().fetch_candles(pair, start, end)


def trades_for(candles: list[Candle]) -> list[Trade]:
    """Three trades per candle that rebuild it closely: price at its close, same volume."""
    out = []
    for c in candles:
        for k in range(3):
            when = c.minute_start + timedelta(seconds=10 * (k + 1))
            out.append(
                Trade(
                    "coinbase",
                    BTC,
                    f"{c.minute_start.isoformat()}-{k}",
                    c.close,
                    c.volume / 3,
                    Side.BUY,
                    when,
                    when,
                )
            )
    return out


def series() -> list[Candle]:
    return exchange_history(BTC, shock_minutes_before_end=20, end=T0 + 30 * MINUTE)


def live(first: int, stop: int) -> list[Trade]:
    wanted = [c for c in series() if T0 + first * MINUTE <= c.minute_start < T0 + stop * MINUTE]
    return trades_for(wanted)


def make(history: FakeHistory, settings: Settings = SETTINGS) -> Harness:
    h = make_harness(settings, now=T0, history=history)
    if isinstance(history, RecordingHistory):
        history.clock = h.clock
    return h


async def outage(h: Harness, history: FakeHistory) -> int:
    """Start, run live minutes 0-5, then an outage of 8 minutes.

    Returns the number of history requests made so far.
    """
    h.start()
    await settle(1000)
    h.stream.push(*live(0, 6))
    await h.clock.advance(6 * 60 + 5)
    await h.clock.advance(8 * 60)
    return len(history.calls)


async def resume(h: Harness, minutes: int = 3) -> None:
    h.stream.push(*live(14, 14 + minutes))
    await h.clock.advance(minutes * 60 + 4 * 60)


async def test_outage_is_repaired_and_the_move_inside_it_is_flagged() -> None:
    history = RecordingHistory({BTC: series()})
    h = make(history)
    sub = h.bus.subscribe()
    before = await outage(h, history)
    assert len(history.calls) == before  # no request while the outage lasts
    await resume(h)
    assert len(history.calls) > before

    minutes = {
        c.minute_start: c
        for c in await h.repos.candles.list_range(BTC, T0 + 5 * MINUTE, T0 + 17 * MINUTE)
    }
    for m in OUTAGE:
        assert minutes[T0 + m * MINUTE].origin is CandleOrigin.EXCHANGE
    assert minutes[T0 + 14 * MINUTE].origin is CandleOrigin.TRADES
    moves = await h.repos.moves.list(BTC, start=T0 - 30 * MINUTE)
    assert moves and any(m.start <= SHOCK <= m.end for m in moves)
    assert len({m.id for m in moves}) == len(moves)
    events = []
    while len(sub):
        events.append(sub.get_nowait())
    updated = [e for e in events if isinstance(e, HistoryUpdated) and e.end > T0]
    assert updated and min(e.start for e in updated) <= SHOCK
    await h.stop()


async def test_repair_does_not_duplicate_moves_or_repeat_requests() -> None:
    history = FakeHistory({BTC: series()})
    h = make(history)
    await outage(h, history)
    await resume(h)
    moves = await h.repos.moves.list(BTC, start=T0 + 5 * MINUTE)
    calls = len(history.calls)
    await h.clock.advance(10 * 60)
    assert len(history.calls) == calls
    assert await h.repos.moves.list(BTC, start=T0 + 5 * MINUTE) == moves
    await h.stop()


async def test_a_minute_confirmed_empty_is_requested_once() -> None:
    empty = T0 + 8 * MINUTE
    history = FakeHistory({BTC: series()}, omit={empty})
    h = make(history)
    await outage(h, history)
    await resume(h)
    first = len(history.calls)
    stored = {
        c.minute_start: c for c in await h.repos.candles.list_range(BTC, T0, T0 + 14 * MINUTE)
    }
    assert stored[empty].origin is CandleOrigin.EXCHANGE and stored[empty].volume == 0
    await h.clock.advance(10 * 60)
    assert len(history.calls) == first
    await h.stop()


async def test_failures_wait_longer_and_never_stop_the_live_pipeline() -> None:
    history = RecordingHistory({BTC: series()})
    h = make(history)
    await outage(h, history)
    history.fail = {BTC}
    start = len(history.times)
    await resume(h)
    await h.clock.advance(20 * 60)
    attempts = history.times[start:]
    assert len(attempts) >= 3
    gaps = [(b - a).total_seconds() for a, b in zip(attempts, attempts[1:], strict=False)]
    assert all(gap >= 60 * 2**i for i, gap in enumerate(gaps))
    assert gaps[-1] > gaps[0]

    live_candles = await h.repos.candles.list_range(BTC, T0 + 14 * MINUTE, T0 + 20 * MINUTE)
    assert [c.origin for c in live_candles][:3] == [CandleOrigin.TRADES] * 3

    history.fail = set()
    await h.clock.advance(31 * 60)
    stored = await h.repos.candles.list_range(BTC, T0 + 6 * MINUTE, T0 + 14 * MINUTE)
    assert {c.origin for c in stored} == {CandleOrigin.EXCHANGE}
    await h.stop()


async def test_live_candles_are_stored_while_a_repair_runs() -> None:
    gate = asyncio.Event()
    history = FakeHistory({BTC: series()})
    h = make(history)
    await outage(h, history)
    history.gate = gate
    await resume(h)
    h.stream.push(*live(17, 19))
    await h.clock.advance(3 * 60)
    stored = await h.repos.candles.list_range(BTC, T0 + 17 * MINUTE, T0 + 19 * MINUTE)
    assert len(stored) == 2
    gate.set()
    await h.clock.advance(60)
    assert await h.repos.replays.get(BTC) is None
    await h.stop()


async def test_no_repair_when_the_backfill_is_off() -> None:
    off = Settings(market=SMALL_SETTINGS.market, history=HistorySettings(backfill_days=0))
    history = FakeHistory({BTC: series()})
    h = make(history, off)
    await outage(h, history)
    await resume(h)
    assert history.calls == []
    await h.stop()
