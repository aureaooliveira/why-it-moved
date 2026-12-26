"""The live runner: trades in; candles, moves, sources and attributions out."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from collections.abc import AsyncIterable, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Protocol

from whyitmoved.aggregate.candles import MINUTE, CandleAggregator
from whyitmoved.attribute.engine import attribute
from whyitmoved.detect.detector import MoveDetector
from whyitmoved.domain import (
    Attribution,
    Candle,
    CandleOrigin,
    Move,
    MoveStatus,
    Pair,
    Source,
    Trade,
)
from whyitmoved.exchanges.history import HistoricalCandles
from whyitmoved.runtime.backfill import load_history
from whyitmoved.runtime.bus import (
    CandleClosed,
    CandleProgress,
    HistoryUpdated,
    LiveBus,
    MoveUpdated,
)
from whyitmoved.runtime.replay import ReplayResult, replay_candles
from whyitmoved.settings import Settings
from whyitmoved.sources.collector import SourceCollector
from whyitmoved.storage.memory import InMemoryReplayMarkerRepository
from whyitmoved.storage.repositories import (
    AttributionRepository,
    CandleRepository,
    MoveRepository,
    ReplayMarkerRepository,
    SourceRepository,
    TradeRepository,
)
from whyitmoved.storage.retention import prune_raw_trades

log = logging.getLogger("whyitmoved.runner")

TICK_SECONDS = 1.0
SOURCE_POLL_SECONDS = 30.0
RETENTION_SECONDS = 3600.0
REPAIR_SECONDS = 60.0
REPAIR_DELAY = timedelta(minutes=2)  # a minute must have ended this long ago to be repaired
REPAIR_FIRST_WAIT = 60.0  # seconds to wait after the first failed repair of a pair
REPAIR_MAX_WAIT = 1800.0


class Clock(Protocol):
    def now(self) -> datetime: ...

    async def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


@dataclass(frozen=True, slots=True)
class RunnerRepositories:
    trades: TradeRepository
    candles: CandleRepository
    moves: MoveRepository
    sources: SourceRepository
    attributions: AttributionRepository
    replays: ReplayMarkerRepository = field(default_factory=InMemoryReplayMarkerRepository)


class Runner:
    def __init__(
        self,
        settings: Settings,
        stream: AsyncIterable[Trade],
        aggregator: CandleAggregator,
        detector: MoveDetector,
        collector: SourceCollector,
        repos: RunnerRepositories,
        bus: LiveBus,
        clock: Clock,
        history: HistoricalCandles | None = None,
    ) -> None:
        self._settings = settings
        self._stream = stream
        self._aggregator = aggregator
        self._detector = detector
        self._collector = collector
        self._repos = repos
        self._bus = bus
        self._clock = clock
        self._history = history
        # Pairs whose live candles are stored and published but not detected until the replay
        # has caught up; the candles closed in the meantime wait in ``_buffered``.
        self._backfilling: set[Pair] = set()
        self._buffered: dict[Pair, list[Candle]] = {}
        # Failed repairs per pair: the failure count and the earliest time of the next attempt.
        self._repair_failures: dict[Pair, tuple[int, datetime]] = {}
        self._first_poll_done = asyncio.Event()
        self._pending: list[Trade] = []
        self._open_moves: dict[str, Move] = {}
        self._last_candle: dict[Pair, Candle] = {}
        self._candle_lock = asyncio.Lock()
        self._last_progress: dict[Pair, Candle] = {}
        self._stop = asyncio.Event()

    @property
    def repos(self) -> RunnerRepositories:
        return self._repos

    # ------------------------------------------------------------------ lifecycle

    def stop(self) -> None:
        """Ask ``run`` to shut down."""
        self._stop.set()

    async def run(self, *, install_signal_handlers: bool = False) -> None:
        """Run until the stream ends, ``stop`` is called, or SIGINT/SIGTERM arrives."""
        loop = asyncio.get_running_loop()
        installed: list[signal.Signals] = []
        if install_signal_handlers:
            for sig in (signal.SIGINT, signal.SIGTERM):
                with contextlib.suppress(NotImplementedError, RuntimeError):
                    loop.add_signal_handler(sig, self.stop)
                    installed.append(sig)
        await self.warm_up()
        backfills = self._start_backfills()
        if backfills:
            backfills.append(
                asyncio.create_task(
                    self._periodic(REPAIR_SECONDS, self._repair_tick), name="repair"
                )
            )
        trade_task = asyncio.create_task(self._trade_loop(), name="trades")
        background = [
            asyncio.create_task(self._periodic(TICK_SECONDS, self._tick), name="tick"),
            asyncio.create_task(
                self._periodic(SOURCE_POLL_SECONDS, self._poll_sources), name="sources"
            ),
            asyncio.create_task(self._periodic(RETENTION_SECONDS, self._prune), name="retention"),
            *backfills,
        ]
        live_seconds = self._settings.aggregator.live_update_seconds
        if live_seconds > 0:
            background.append(
                asyncio.create_task(
                    self._periodic(live_seconds, self._publish_progress), name="progress"
                )
            )
        stopper = asyncio.create_task(self._stop.wait(), name="stop")
        try:
            await asyncio.wait({trade_task, stopper}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (trade_task, stopper, *background):
                task.cancel()
            await asyncio.gather(trade_task, stopper, *background, return_exceptions=True)
            for sig in installed:
                loop.remove_signal_handler(sig)
            await self.flush_trades()
        if trade_task.done() and not trade_task.cancelled():
            error = trade_task.exception()
            if error is not None:
                raise error

    # ------------------------------------------------------------------ startup

    async def warm_up(self) -> None:
        """Seed the detector with the stored candles of the baseline period."""
        n = self._settings.detector.baseline_minutes
        for pair in self._settings.market.pairs:
            stored = await self._repos.candles.latest(pair, n)
            if not stored:
                continue
            self._detector.warm_up(stored)
            self._last_candle[pair] = stored[-1]
            log.info("warmed up %s with %d candles", pair, len(stored))

    # ------------------------------------------------------------------ loops

    async def _periodic(self, interval: float, action: Callable[[], Awaitable[None]]) -> None:
        while True:
            try:
                await action()
            except Exception:
                log.exception("%s failed", getattr(action, "__name__", "task"))
            await self._clock.sleep(interval)

    async def _trade_loop(self) -> None:
        async for trade in self._stream:
            self._pending.append(trade)
            await self._process_candles(self._aggregator.add_trade(trade))

    async def _tick(self) -> None:
        await self._process_candles(self._aggregator.advance(self._clock.now()))
        await self.flush_trades()

    async def _publish_progress(self) -> None:
        """Publish the open candle of each pair that changed since the last update.

        Open candles only go to the bus: never to storage or the detector.
        """
        for candle in self._aggregator.open_candles():
            if self._last_progress.get(candle.pair) != candle:
                self._last_progress[candle.pair] = candle
                self._bus.publish(CandleProgress(candle))

    async def _poll_sources(self) -> None:
        now = self._clock.now()
        try:
            new = await self._collector.poll_due(now)
            if new:
                await self.reattribute(new, now)
        finally:
            self._first_poll_done.set()

    async def _prune(self) -> None:
        deleted = await prune_raw_trades(
            self._repos.trades, self._clock.now(), self._settings.retention.raw_trades_days
        )
        log.info("retention pruned %d raw trades", deleted)

    # ------------------------------------------------------------------ trades

    async def flush_trades(self) -> None:
        """Write the pending trades to storage."""
        if not self._pending:
            return
        batch, self._pending = self._pending, []
        try:
            await self._repos.trades.add_many(batch)
        except Exception:
            self._pending = batch + self._pending  # retried by the next flush
            raise

    # ------------------------------------------------------------------ candles and moves

    def _fill_gaps(self, candle: Candle) -> list[Candle]:
        """The candles to process for ``candle``: flat fillers for any gap, then the candle."""
        last = self._last_candle.get(candle.pair)
        if last is None:
            return [candle]
        if candle.minute_start <= last.minute_start:
            return []
        out: list[Candle] = []
        start = last.minute_start + MINUTE
        while start < candle.minute_start:
            c = last.close
            out.append(Candle(candle.pair, start, c, c, c, c, Decimal(0), 0, CandleOrigin.FILLER))
            start += MINUTE
        out.append(candle)
        return out

    async def _process_candles(self, candles: list[Candle]) -> None:
        if not candles:
            return
        async with self._candle_lock:
            for closed in candles:
                if closed.pair in self._backfilling:
                    await self._repos.candles.upsert_many([closed])
                    self._bus.publish(CandleClosed(closed))
                    self._buffered.setdefault(closed.pair, []).append(closed)
                else:
                    await self._process_closed(closed, publish=True)

    async def _process_closed(self, closed: Candle, *, publish: bool) -> None:
        for candle in self._fill_gaps(closed):
            self._last_candle[candle.pair] = candle
            await self._repos.candles.upsert_many([candle])
            if publish:
                self._bus.publish(CandleClosed(candle))
            for move in self._detector.on_candle(candle):
                await self._handle_move(move, publish=publish)

    async def _attribution_for(self, move: Move) -> Attribution:
        cfg = self._settings.attribution
        sources = await self._repos.sources.candidates(
            move.pair.base,
            move.start - timedelta(minutes=cfg.lookback_minutes),
            move.end + timedelta(minutes=cfg.later_coverage_minutes),
        )
        return attribute(move, sources, cfg)

    async def _handle_move(self, move: Move, *, publish: bool = True) -> None:
        if move.status is MoveStatus.OPEN:
            self._open_moves[move.id] = move
        else:
            self._open_moves.pop(move.id, None)
        await self._repos.moves.upsert(move)
        attribution = await self._attribution_for(move)
        await self._repos.attributions.replace(attribution)
        if publish:
            self._bus.publish(MoveUpdated(move, attribution))
        self._log_move(move, attribution)

    # ------------------------------------------------------------------ history backfill

    def _start_backfills(self) -> list[asyncio.Task[None]]:
        days = self._settings.history.backfill_days
        if self._history is None or days <= 0:
            return []
        self._backfilling = set(self._settings.market.pairs)
        return [
            asyncio.create_task(self._backfill_pair(pair), name=f"backfill-{pair}")
            for pair in self._settings.market.pairs
        ]

    async def _backfill_pair(self, pair: Pair) -> None:
        """Startup: load the missing history of ``pair`` and hand over to live detection."""
        end = self._clock.now().astimezone(UTC).replace(second=0, microsecond=0)
        start = end - timedelta(days=self._settings.history.backfill_days)
        await self._load_and_hand_over(pair, start, end)

    async def _repair_tick(self) -> None:
        """Repair the flat or partial candles that an outage left behind, once per minute."""
        if self._history is None or self._settings.history.backfill_days <= 0:
            return
        for pair in self._settings.market.pairs:
            try:
                await self._repair_pair(pair)
            except Exception:
                log.exception("repair of %s failed", pair)

    async def _repair_pair(self, pair: Pair) -> None:
        now = self._clock.now().astimezone(UTC)
        if pair in self._backfilling:
            return  # a startup backfill or a repair of this pair is running
        waiting = self._repair_failures.get(pair)
        if waiting is not None and now < waiting[1]:
            return
        end = now.replace(second=0, microsecond=0) - REPAIR_DELAY
        start = end - timedelta(days=self._settings.history.backfill_days)
        stored = await self._repos.candles.list_range(pair, start, now + MINUTE)
        live = [c.minute_start for c in stored if c.origin is CandleOrigin.TRADES]
        # Nothing is requested for the minutes after the last live candle: the outage may
        # still be going on.
        end = min(end, max(live)) if live else start
        incomplete = [
            c.minute_start
            for c in stored
            if c.origin in (CandleOrigin.FILLER, CandleOrigin.PARTIAL)
            and start <= c.minute_start < end
        ]
        if incomplete:
            # Only the incomplete minutes are looked for, not those that slid out of the period.
            start = min(incomplete) - MINUTE
        elif await self._repos.replays.get(pair) is None:
            return
        self._backfilling.add(pair)
        ok = await self._load_and_hand_over(pair, start, end)
        if ok:
            self._repair_failures.pop(pair, None)
            return
        count = (waiting[0] if waiting else 0) + 1
        wait = min(REPAIR_FIRST_WAIT * 2 ** (count - 1), REPAIR_MAX_WAIT)
        self._repair_failures[pair] = (count, now + timedelta(seconds=wait))
        log.warning("repair of %s failed %d times; next attempt in %.0f s", pair, count, wait)

    async def _load_and_hand_over(self, pair: Pair, start: datetime, end: datetime) -> bool:
        """Load ``[start, end)``, replay it, then hand over to live detection.

        Returns whether the exchange history was loaded without an error. The pair must be in
        ``_backfilling``; ``_start_live`` takes it out.
        """
        assert self._history is not None
        loaded = True
        from_minute: datetime | None = None
        result: ReplayResult | None = None
        try:
            await load_history(
                pair, start, end, self._history, self._repos.candles, self._repos.replays
            )
        except Exception as exc:
            loaded = False
            log.warning("history of %s is incomplete: %r", pair, exc)
        try:
            from_minute = await self._repos.replays.get(pair)
            if from_minute is not None:
                result = await self._replay(pair, from_minute)
        except Exception:
            log.exception("replay of %s failed; it is retried at the next start", pair)
        try:
            await self._start_live(pair, result)
        except Exception:
            log.exception("could not hand %s over to live detection", pair)
            self._backfilling.discard(pair)
            self._buffered.pop(pair, None)
            return loaded
        if result is None or from_minute is None:
            return loaded
        try:
            await self._repos.replays.clear(pair)
            await self._first_poll_done.wait()
            await self._attribute_replayed(pair, from_minute)
            self._bus.publish(HistoryUpdated(pair, from_minute, end))
            log.info("history of %s loaded from %s", pair, from_minute)
        except Exception:
            log.exception("finishing the history of %s failed", pair)
        return loaded

    async def _replay(self, pair: Pair, from_minute: datetime) -> ReplayResult:
        repos = self._repos
        return await replay_candles(
            pair,
            from_minute,
            self._settings,
            repos.candles,
            repos.moves,
            repos.sources,
            repos.attributions,
        )

    async def _start_live(self, pair: Pair, result: ReplayResult | None) -> None:
        """Under the candle lock: switch to the replayed detector and catch up on live candles."""
        async with self._candle_lock:
            if result is not None and result.last_candle is not None:
                self._detector.adopt(pair, result.detector)
                for move_id in [i for i, m in self._open_moves.items() if m.pair == pair]:
                    del self._open_moves[move_id]
                self._open_moves.update((m.id, m) for m in result.open_moves)
                last = await self._repos.candles.list_range(
                    pair, result.last_candle, result.last_candle + MINUTE
                )
                if last:
                    self._last_candle[pair] = last[0]
            for candle in self._buffered.pop(pair, []):
                known = self._last_candle.get(pair)
                if known is None or candle.minute_start > known.minute_start:
                    await self._process_closed(candle, publish=False)
            self._backfilling.discard(pair)

    async def _attribute_replayed(self, pair: Pair, from_minute: datetime) -> None:
        """Attribute the replayed moves; the sources are known once the first poll is done."""
        earliest = from_minute - timedelta(minutes=max(self._settings.detector.windows_minutes))
        for move in await self._repos.moves.list(pair, start=earliest, limit=1_000_000):
            attribution = await self._attribution_for(move)
            if attribution != await self._repos.attributions.get(move.id):
                await self._repos.attributions.replace(attribution)

    # ------------------------------------------------------------------ sources

    async def reattribute(self, new_sources: list[Source], now: datetime) -> None:
        """Re-attribute the open and recently closed moves that the new sources may affect."""
        since = now - timedelta(minutes=self._settings.attribution.later_coverage_minutes)
        closed = await self._repos.moves.list_recent_closed(since)
        async with self._candle_lock:
            moves = {m.id: m for m in closed}
            moves.update(self._open_moves)
            for move in sorted(moves.values(), key=lambda m: (m.start, m.id)):
                if not any(
                    s.market_wide or move.pair.base in s.mentioned_assets for s in new_sources
                ):
                    continue
                attribution = await self._attribution_for(move)
                if attribution == await self._repos.attributions.get(move.id):
                    continue
                await self._repos.attributions.replace(attribution)
                self._bus.publish(MoveUpdated(move, attribution))
                self._log_move(move, attribution)

    @staticmethod
    def _log_move(move: Move, attribution: Attribution) -> None:
        log.info(
            "move_update pair=%s kind=%s status=%s price_score=%s volume_score=%s "
            "possible_causes=%d later_coverage=%d unknown_time=%d market_context=%d",
            move.pair,
            move.kind.value,
            move.status.value,
            move.peak_price_score,
            move.peak_volume_score,
            len(attribution.possible_causes),
            len(attribution.later_coverage),
            len(attribution.unknown_time),
            len(attribution.market_context),
        )
