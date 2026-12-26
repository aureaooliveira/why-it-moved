"""In-process publish/subscribe for live events, with bounded per-subscriber queues."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime

from whyitmoved.domain import Attribution, Candle, Move, Pair

DEFAULT_QUEUE_SIZE = 1000


@dataclass(frozen=True, slots=True)
class CandleClosed:
    candle: Candle


@dataclass(frozen=True, slots=True)
class MoveUpdated:
    move: Move
    attribution: Attribution


@dataclass(frozen=True, slots=True)
class HistoryUpdated:
    """Stored history of ``pair`` changed from ``start`` up to ``end`` (exclusive)."""

    pair: Pair
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class CandleProgress:
    """The candle still open for a pair. Only the latest one per pair is kept per subscriber."""

    candle: Candle


Event = CandleClosed | MoveUpdated | HistoryUpdated | CandleProgress


class Subscription:
    """One subscriber's bounded queue. ``dropped`` counts events lost to a full queue.

    ``CandleProgress`` events stay outside the queue: only the newest one per pair is kept, it
    is delivered after the queued events, and it never counts as dropped.
    """

    def __init__(self, maxsize: int = DEFAULT_QUEUE_SIZE) -> None:
        if maxsize <= 0:
            raise ValueError("maxsize must be > 0")
        self._queue: asyncio.Queue[Event] = asyncio.Queue(maxsize)
        self._progress: dict[Pair, CandleProgress] = {}
        self._wakeup = asyncio.Event()
        self.dropped = 0

    def put(self, event: Event) -> None:
        """Enqueue ``event``; when the queue is full, drop the oldest event first."""
        if isinstance(event, CandleProgress):
            pair = event.candle.pair
            self._progress.pop(pair, None)
            self._progress[pair] = event
            self._wakeup.set()
            return
        if isinstance(event, CandleClosed):
            waiting = self._progress.get(event.candle.pair)
            if waiting is not None and waiting.candle.minute_start <= event.candle.minute_start:
                del self._progress[event.candle.pair]
        if self._queue.full():
            self._queue.get_nowait()
            self.dropped += 1
        self._queue.put_nowait(event)
        self._wakeup.set()

    async def get(self) -> Event:
        """Wait for and return the next event."""
        while True:
            try:
                return self.get_nowait()
            except asyncio.QueueEmpty:
                self._wakeup.clear()
                await self._wakeup.wait()

    def get_nowait(self) -> Event:
        """Return the next event; raise ``asyncio.QueueEmpty`` when there is none."""
        if not self._queue.empty():
            return self._queue.get_nowait()
        if self._progress:
            return self._progress.pop(next(iter(self._progress)))
        raise asyncio.QueueEmpty

    def __len__(self) -> int:
        return self._queue.qsize()


class LiveBus:
    """Fan out events to every subscriber. Publishing never blocks."""

    def __init__(self) -> None:
        self._subscriptions: list[Subscription] = []

    def subscribe(self, maxsize: int = DEFAULT_QUEUE_SIZE) -> Subscription:
        subscription = Subscription(maxsize)
        self._subscriptions.append(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        if subscription in self._subscriptions:
            self._subscriptions.remove(subscription)

    def publish(self, event: Event) -> None:
        for subscription in list(self._subscriptions):
            subscription.put(event)
