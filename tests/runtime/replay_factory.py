"""Synthetic replay for the runner tests: trades, stored candles, RSS bodies, fake clock/stream."""

from __future__ import annotations

import asyncio
import heapq
import random
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime

from whyitmoved.aggregate.candles import CandleAggregator
from whyitmoved.detect.detector import MoveDetector
from whyitmoved.domain import Candle, Pair, Side, Trade
from whyitmoved.exchanges.history import HistoricalCandles
from whyitmoved.runtime.bus import LiveBus
from whyitmoved.runtime.runner import Runner, RunnerRepositories
from whyitmoved.settings import DetectorSettings, MarketSettings, Settings
from whyitmoved.sources.collector import SourceCollector
from whyitmoved.sources.http import FetchResult
from whyitmoved.sources.mentions import AssetMatcher
from whyitmoved.sources.registry import SourceEntry
from whyitmoved.storage.memory import (
    InMemoryAttributionRepository,
    InMemoryCandleRepository,
    InMemoryMoveRepository,
    InMemoryReplayMarkerRepository,
    InMemorySourceRepository,
    InMemoryTradeRepository,
)

BTC = Pair("BTC", "USD")
T0 = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)

SMALL_SETTINGS = Settings(
    market=MarketSettings(pairs=(BTC,)),
    detector=DetectorSettings(baseline_minutes=120, min_history_minutes=30),
)


def make_trades(
    minutes: int = 40, *, shock_at: int | None = 40, start: datetime = T0, seed: int = 7
) -> list[Trade]:
    """Three trades per minute for ``minutes`` minutes, then a shock minute (price +3%, big
    volume) when ``shock_at`` is set, then one trade in the next minute that closes it."""
    rng = random.Random(seed)
    price = 30000.0
    trades: list[Trade] = []
    last = minutes if shock_at is None else max(minutes, shock_at + 1)
    for minute in range(last + 1):
        shocked = shock_at is not None and minute == shock_at
        count = 1 if minute == last and shock_at is not None else 3
        for k in range(count):
            price *= 1.03 if shocked and k == 0 else 1 + rng.gauss(0, 0.0005)
            size = 1 + 0.2 * rng.random()
            when = start + timedelta(minutes=minute, seconds=10 * (k + 1))
            trades.append(
                Trade(
                    "coinbase",
                    BTC,
                    f"t{len(trades)}",
                    Decimal(f"{price:.2f}"),
                    Decimal(f"{size * (20 if shocked else 1):.4f}"),
                    Side.BUY,
                    when,
                    when,
                )
            )
    return trades


def stored_candles(n: int, end: datetime) -> list[Candle]:
    """``n`` contiguous quiet candles, the last one closing at ``end``."""
    rng = random.Random(1)
    price = 30000.0
    out = []
    for i in range(n):
        start = end - (n - i) * MINUTE
        o = price
        price *= 1 + rng.gauss(0, 0.0005)
        hi, lo = max(o, price), min(o, price)
        out.append(
            Candle(
                BTC,
                start,
                Decimal(f"{o:.2f}"),
                Decimal(f"{hi:.2f}"),
                Decimal(f"{lo:.2f}"),
                Decimal(f"{price:.2f}"),
                Decimal(f"{3 * (1 + 0.2 * rng.random()):.4f}"),
                3,
            )
        )
    return out


def rss(items: list[tuple[str, str, datetime]]) -> bytes:
    body = "".join(
        f"<item><title>{title}</title><link>{link}</link><description>x</description>"
        f"<pubDate>{format_datetime(when, usegmt=True)}</pubDate></item>"
        for title, link, when in items
    )
    return (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>'
        f"<link>https://news.example/</link><description>x</description>{body}</channel></rss>"
    ).encode()


class FakeFetcher:
    def __init__(self, body: bytes | None = None) -> None:
        self.body = body if body is not None else rss([])

    async def fetch(self, entry, etag, last_modified) -> FetchResult:
        return FetchResult(200, self.body)


class FakeClock:
    """Manual time: ``set`` jumps, ``advance`` runs every sleeper that becomes due, in order."""

    def __init__(self, now: datetime) -> None:
        self._now = now
        self._sleepers: list[tuple[datetime, int, asyncio.Future[None]]] = []
        self._seq = 0

    def now(self) -> datetime:
        return self._now

    def set(self, moment: datetime) -> None:
        self._now = moment

    async def sleep(self, seconds: float) -> None:
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._seq += 1
        heapq.heappush(self._sleepers, (self._now + timedelta(seconds=seconds), self._seq, future))
        await future

    async def advance(self, seconds: float) -> None:
        target = self._now + timedelta(seconds=seconds)
        await settle()
        while self._sleepers and self._sleepers[0][0] <= target:
            wake, _, future = heapq.heappop(self._sleepers)
            self._now = max(self._now, wake)
            if not future.done():
                future.set_result(None)
            await settle(5)
        self._now = target
        await settle()


async def settle(rounds: int = 50) -> None:
    for _ in range(rounds):
        await asyncio.sleep(0)


class QueueStream:
    """A trade stream fed by the test; ``end`` finishes it."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[Trade | None] = asyncio.Queue()

    def push(self, *trades: Trade) -> None:
        for trade in trades:
            self._queue.put_nowait(trade)

    def end(self) -> None:
        self._queue.put_nowait(None)

    async def __aiter__(self) -> AsyncIterator[Trade]:
        while True:
            item = await self._queue.get()
            if item is None:
                return
            yield item


@dataclass
class Harness:
    settings: Settings
    clock: FakeClock
    stream: QueueStream
    fetcher: FakeFetcher
    repos: RunnerRepositories
    bus: LiveBus
    runner: Runner
    task: asyncio.Task[None] | None = field(default=None)

    def start(self) -> None:
        self.task = asyncio.create_task(self.runner.run())

    async def finish(self) -> None:
        """End the stream and wait for the runner to shut down."""
        self.stream.end()
        assert self.task is not None
        await asyncio.wait_for(self.task, 10)

    async def stop(self) -> None:
        self.runner.stop()
        assert self.task is not None
        await asyncio.wait_for(self.task, 10)


def make_harness(
    settings: Settings = SMALL_SETTINGS,
    *,
    now: datetime = T0,
    feed: bytes | None = None,
    history: HistoricalCandles | None = None,
    repos: RunnerRepositories | None = None,
) -> Harness:
    clock = FakeClock(now)
    stream = QueueStream()
    fetcher = FakeFetcher(feed)
    repos = repos or RunnerRepositories(
        trades=InMemoryTradeRepository(),
        candles=InMemoryCandleRepository(),
        moves=InMemoryMoveRepository(),
        sources=InMemorySourceRepository(),
        attributions=InMemoryAttributionRepository(),
        replays=InMemoryReplayMarkerRepository(),
    )
    entry = SourceEntry(
        "news", "News", "news", "rss", "https://news.example/feed", "https://news.example/t", 5
    )
    collector = SourceCollector([entry], fetcher, AssetMatcher.from_file(), repos.sources, settings)
    bus = LiveBus()
    runner = Runner(
        settings,
        stream,
        CandleAggregator(settings.market.pairs, settings.aggregator.close_grace_seconds),
        MoveDetector(settings.detector),
        collector,
        repos,
        bus,
        clock,
        history,
    )
    return Harness(settings, clock, stream, fetcher, repos, bus, runner)
