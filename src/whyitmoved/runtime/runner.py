"""The live runner: trades in; candles, moves, sources and attributions out."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from collections.abc import AsyncIterable, Awaitable, Callable
from dataclasses import dataclass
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
from whyitmoved.runtime.bus import CandleClosed, LiveBus, MoveUpdated
from whyitmoved.settings import Settings
from whyitmoved.sources.collector import SourceCollector
from whyitmoved.storage.repositories import (
    AttributionRepository,
    CandleRepository,
    MoveRepository,
    SourceRepository,
    TradeRepository,
)
from whyitmoved.storage.retention import prune_raw_trades

log = logging.getLogger("whyitmoved.runner")

TICK_SECONDS = 1.0
SOURCE_POLL_SECONDS = 30.0
RETENTION_SECONDS = 3600.0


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
    ) -> None:
        self._settings = settings
        self._stream = stream
        self._aggregator = aggregator
        self._detector = detector
        self._collector = collector
        self._repos = repos
        self._bus = bus
        self._clock = clock
        self._pending: list[Trade] = []
        self._open_moves: dict[str, Move] = {}
        self._last_candle: dict[Pair, Candle] = {}
        self._candle_lock = asyncio.Lock()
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
        trade_task = asyncio.create_task(self._trade_loop(), name="trades")
        background = [
            asyncio.create_task(self._periodic(TICK_SECONDS, self._tick), name="tick"),
            asyncio.create_task(
                self._periodic(SOURCE_POLL_SECONDS, self._poll_sources), name="sources"
            ),
            asyncio.create_task(self._periodic(RETENTION_SECONDS, self._prune), name="retention"),
        ]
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

    async def _poll_sources(self) -> None:
        now = self._clock.now()
        new = await self._collector.poll_due(now)
        if new:
            await self.reattribute(new, now)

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
                for candle in self._fill_gaps(closed):
                    self._last_candle[candle.pair] = candle
                    await self._repos.candles.upsert_many([candle])
                    self._bus.publish(CandleClosed(candle))
                    for move in self._detector.on_candle(candle):
                        await self._handle_move(move)

    async def _attribution_for(self, move: Move) -> Attribution:
        cfg = self._settings.attribution
        sources = await self._repos.sources.candidates(
            move.pair.base,
            move.start - timedelta(minutes=cfg.lookback_minutes),
            move.end + timedelta(minutes=cfg.later_coverage_minutes),
        )
        return attribute(move, sources, cfg)

    async def _handle_move(self, move: Move) -> None:
        if move.status is MoveStatus.OPEN:
            self._open_moves[move.id] = move
        else:
            self._open_moves.pop(move.id, None)
        await self._repos.moves.upsert(move)
        attribution = await self._attribution_for(move)
        await self._repos.attributions.replace(attribution)
        self._bus.publish(MoveUpdated(move, attribution))
        self._log_move(move, attribution)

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
