import asyncio
import dataclasses
from datetime import datetime
from decimal import Decimal

from replay_factory import BTC, MINUTE, SMALL_SETTINGS, T0, stored_candles

from whyitmoved.detect.detector import MoveDetector
from whyitmoved.domain import (
    Candle,
    MoveStatus,
    PublishTime,
    Source,
    SourceKind,
    TimePrecision,
)
from whyitmoved.runtime.bus import LiveBus
from whyitmoved.runtime.replay import replay_candles
from whyitmoved.storage.memory import (
    InMemoryAttributionRepository,
    InMemoryCandleRepository,
    InMemoryMoveRepository,
    InMemorySourceRepository,
)

SETTINGS = SMALL_SETTINGS
N = 200
END = T0 + N * MINUTE
SHOCK_INDEX = 170
SHOCK_START = END - (N - SHOCK_INDEX) * MINUTE
NEEDED = 135  # baseline_minutes + largest window


def shocked(candles: list[Candle], index: int = SHOCK_INDEX) -> list[Candle]:
    """Make candle ``index`` a +3% move on 20x volume and carry the price shift forward."""
    out = list(candles)
    factor = Decimal("1.03")
    for i in range(index, len(out)):
        c = out[i]
        volume = c.volume * 20 if i == index else c.volume
        out[i] = dataclasses.replace(
            c,
            open=c.open * factor,
            high=c.high * factor,
            low=c.low * factor,
            close=c.close * factor,
            volume=volume,
        )
    return out


class Repos:
    def __init__(self) -> None:
        self.candles = InMemoryCandleRepository()
        self.moves = InMemoryMoveRepository()
        self.sources = InMemorySourceRepository()
        self.attributions = InMemoryAttributionRepository()

    async def replay(self, pair=BTC, from_minute: datetime = T0):  # type: ignore[no-untyped-def]
        return await replay_candles(
            pair,
            from_minute,
            SETTINGS,
            self.candles,
            self.moves,
            self.sources,
            self.attributions,
        )


def source(sid: str, published: datetime) -> Source:
    return Source(
        sid,
        SourceKind.NEWS,
        "f",
        "Bitcoin news",
        None,
        "https://news.example/" + sid,
        PublishTime(published, TimePrecision.EXACT),
        published,
        frozenset({"BTC"}),
        False,
    )


async def seeded(candles: list[Candle] | None = None) -> Repos:
    repos = Repos()
    await repos.candles.upsert_many(candles or shocked(stored_candles(N, END)))
    return repos


async def test_shock_is_stored_as_a_closed_move() -> None:
    repos = await seeded()
    result = await repos.replay()
    (move,) = await repos.moves.list(BTC)
    assert move.status is MoveStatus.CLOSED
    assert move.start <= SHOCK_START < move.end
    assert move.end >= SHOCK_START + MINUTE
    assert move.peak_price_score > 0 and move.peak_volume_score > 0
    assert move.price_change_pct > 2
    assert result.open_moves == []
    assert result.last_candle == END - MINUTE


async def test_replay_twice_is_idempotent() -> None:
    repos = await seeded()
    await repos.sources.add_many([source("a", SHOCK_START - 3 * MINUTE)])
    await repos.replay()
    first = await repos.moves.list(BTC)
    first_attr = [await repos.attributions.get(m.id) for m in first]
    await repos.replay()
    assert await repos.moves.list(BTC) == first
    assert [await repos.attributions.get(m.id) for m in first] == first_attr
    assert first_attr[0] is not None and len(first_attr[0].possible_causes) == 1


async def test_attribution_groups_possible_causes_and_later_coverage() -> None:
    repos = await seeded()
    await repos.sources.add_many(
        [source("before", SHOCK_START - 5 * MINUTE), source("after", END - MINUTE)]
    )
    await repos.replay()
    (move,) = await repos.moves.list(BTC)
    attribution = await repos.attributions.get(move.id)
    assert attribution is not None
    assert [e.source_id for e in attribution.possible_causes] == ["before"]
    assert [e.source_id for e in attribution.later_coverage] == ["after"]


async def test_same_id_updates_the_stored_move() -> None:
    repos = await seeded()
    await repos.replay()
    (move,) = await repos.moves.list(BTC)
    await repos.moves.upsert(dataclasses.replace(move, peak_price_score=Decimal(1)))
    await repos.replay()
    (again,) = await repos.moves.list(BTC)
    assert again == move


async def test_overlapping_move_with_another_id_is_not_stored() -> None:
    repos = await seeded()
    await repos.replay()
    (move,) = await repos.moves.list(BTC)
    other = dataclasses.replace(move, id="BTC-USD:other")
    repos2 = await seeded()
    await repos2.moves.upsert(other)
    await repos2.replay()
    assert await repos2.moves.list(BTC) == [other]
    assert await repos2.attributions.get(move.id) is None


async def test_stale_open_move_is_closed_keeping_its_values() -> None:
    repos = await seeded()
    await repos.replay()
    (move,) = await repos.moves.list(BTC)
    stale = dataclasses.replace(
        move,
        id="BTC-USD:stale",
        status=MoveStatus.OPEN,
        start=T0 + 10 * MINUTE,
        end=T0 + 12 * MINUTE,
    )
    await repos.moves.upsert(stale)
    await repos.replay()
    got = await repos.moves.get("BTC-USD:stale")
    assert got == dataclasses.replace(stale, status=MoveStatus.CLOSED)


async def test_move_active_at_last_candle_is_open_and_detector_continues() -> None:
    quiet = stored_candles(N + 40, END + 40 * MINUTE)
    candles = shocked(quiet, N - 1)  # shock in the last stored candle
    repos = await seeded(candles[:N])
    result = await repos.replay()
    (move,) = await repos.moves.list(BTC)
    assert move.status is MoveStatus.OPEN
    assert [m.id for m in result.open_moves] == [move.id]
    closed = []
    for candle in candles[N:]:
        closed += result.detector.on_candle(candle)
    assert [(m.id, m.status) for m in closed if m.status is MoveStatus.CLOSED] == [
        (move.id, MoveStatus.CLOSED)
    ]


async def test_continuing_matches_one_detector_over_everything() -> None:
    candles = shocked(stored_candles(N + 30, END + 30 * MINUTE), 120)
    candles = shocked(candles, N - 2)
    repos = await seeded(candles[:N])
    result = await repos.replay()
    tail = []
    for candle in candles[N:]:
        tail += result.detector.on_candle(candle)

    single = MoveDetector(SETTINGS.detector)
    single.warm_up(candles[:NEEDED])
    expected = []
    for candle in candles[NEEDED:]:
        expected += single.on_candle(candle)
    stored = {m.id: m for m in await repos.moves.list(BTC)}
    final = dict(stored)
    for move in tail:
        final[move.id] = move
    want = {}
    for move in expected:
        want[move.id] = move
    assert final == want


async def test_missing_minutes_are_flat_fillers_in_memory_only() -> None:
    candles = shocked(stored_candles(N, END))
    gap = [c for c in candles if not (T0 + 20 * MINUTE <= c.minute_start < T0 + 25 * MINUTE)]
    repos = await seeded(gap)
    await repos.replay()
    assert len(await repos.candles.list_range(BTC, T0, END)) == len(gap)
    (move,) = await repos.moves.list(BTC)
    assert move.start <= SHOCK_START < move.end


async def test_no_detection_without_a_full_baseline() -> None:
    n = NEEDED
    end = T0 + n * MINUTE
    repos = await seeded(shocked(stored_candles(n, end), n - 5))
    result = await repos.replay()
    assert await repos.moves.list(BTC) == []
    assert result.open_moves == []

    # With the baseline complete before the shock, the same shock is flagged.
    n = NEEDED + 10
    repos = await seeded(shocked(stored_candles(n, T0 + n * MINUTE), n - 5))
    await repos.replay()
    assert len(await repos.moves.list(BTC)) == 1


async def test_nothing_is_published_live() -> None:
    repos = await seeded()
    bus = LiveBus()
    sub = bus.subscribe()
    await repos.replay()
    assert len(sub) == 0


async def test_empty_history() -> None:
    repos = Repos()
    result = await repos.replay()
    assert result.last_candle is None and result.open_moves == []


async def test_other_tasks_run_during_a_long_replay() -> None:
    n = 3000
    repos = await seeded(stored_candles(n, T0 + n * MINUTE))
    ticks = 0
    done = False

    async def ticker() -> None:
        nonlocal ticks
        while not done:
            ticks += 1
            await asyncio.sleep(0)

    task = asyncio.create_task(ticker())
    await repos.replay()
    done = True
    await task
    assert ticks >= n // 500
