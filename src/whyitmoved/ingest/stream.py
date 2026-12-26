"""Trade stream: reconnecting WebSocket loop around an ``ExchangeAdapter``.

Depends only on the connection protocols below, so tests use a fake connector.
Gaps after a reconnect are not filled here: the runner's repair task replaces the flat candles
they leave with exchange history. An interruption shorter than a minute leaves no flat candle,
so it is not detected.
"""

from __future__ import annotations

import logging
import random
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from whyitmoved.domain import Pair, Trade
from whyitmoved.exchanges.base import ExchangeAdapter, ExchangeError, ExchangeMessageError

logger = logging.getLogger("whyitmoved.ingest")


class ConnectionClosed(ConnectionError):
    """Raised by ``recv`` when the connection is closed."""


class WebSocketConnection(Protocol):
    async def send(self, message: str) -> None: ...

    async def recv(self) -> str | bytes: ...

    async def close(self) -> None: ...


class WebSocketConnector(Protocol):
    async def connect(self, url: str) -> WebSocketConnection: ...


@dataclass
class StreamStats:
    received: int = 0
    emitted: int = 0
    duplicates: int = 0
    malformed: int = 0
    reconnects: int = 0


class TradeDeduplicator:
    """Bounded LRU set of ``(exchange_id, pair, exchange_trade_id)`` keys."""

    def __init__(self, capacity: int = 100_000) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be > 0")
        self.capacity = capacity
        self._seen: OrderedDict[tuple[str, str, str], None] = OrderedDict()

    def __len__(self) -> int:
        return len(self._seen)

    def is_duplicate(self, trade: Trade) -> bool:
        """Return True if ``trade`` was seen before; otherwise remember it."""
        key = (trade.exchange, str(trade.pair), trade.trade_id)
        if key in self._seen:
            self._seen.move_to_end(key)
            return True
        self._seen[key] = None
        if len(self._seen) > self.capacity:
            self._seen.popitem(last=False)
        return False


class TradeStream:
    """Async iterator of deduplicated trades that survives disconnects."""

    def __init__(
        self,
        adapter: ExchangeAdapter,
        pairs: Sequence[Pair],
        connector: WebSocketConnector,
        *,
        sleep: Callable[[float], Awaitable[None]],
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        rng: random.Random | None = None,
        backoff_base: float = 1.0,
        backoff_factor: float = 2.0,
        backoff_cap: float = 60.0,
        reset_after: float = 60.0,
        deduplicator: TradeDeduplicator | None = None,
    ) -> None:
        self._adapter = adapter
        self._pairs = list(pairs)
        self._pair_set = frozenset(pairs)
        self._connector = connector
        self._clock = clock
        self._now = now
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._base = backoff_base
        self._factor = backoff_factor
        self._cap = backoff_cap
        self._reset_after = reset_after
        self._dedup = deduplicator or TradeDeduplicator()
        self._attempt = 0
        self.stats = StreamStats()

    def __aiter__(self) -> AsyncIterator[Trade]:
        return self._run()

    def _next_delay(self) -> float:
        ceiling = min(self._cap, self._base * self._factor**self._attempt)
        self._attempt += 1
        return self._rng.uniform(0, ceiling)

    async def _run(self) -> AsyncIterator[Trade]:
        while True:
            connected_at: float | None = None
            connection: WebSocketConnection | None = None
            try:
                connection = await self._connector.connect(self._adapter.websocket_url)
                connected_at = self._clock()
                for message in self._adapter.subscribe_messages(self._pairs):
                    await connection.send(message)
                while True:
                    raw = await connection.recv()
                    for trade in self._handle(raw):
                        yield trade
            except (OSError, TimeoutError, ExchangeError) as exc:
                logger.warning("stream disconnected: %s", exc)
            finally:
                if connection is not None:
                    try:
                        await connection.close()
                    except Exception:
                        logger.debug("error closing connection", exc_info=True)
            if connected_at is not None and self._clock() - connected_at >= self._reset_after:
                self._attempt = 0
            self.stats.reconnects += 1
            await self._sleep(self._next_delay())

    def _handle(self, raw: str | bytes) -> list[Trade]:
        self.stats.received += 1
        try:
            trades = self._adapter.parse_message(raw, self._now())
        except ExchangeMessageError as exc:
            self.stats.malformed += 1
            logger.warning("malformed message dropped: %s", exc)
            return []
        out: list[Trade] = []
        for trade in trades:
            if trade.pair not in self._pair_set:
                continue
            if self._dedup.is_duplicate(trade):
                self.stats.duplicates += 1
                continue
            self.stats.emitted += 1
            out.append(trade)
        return out
