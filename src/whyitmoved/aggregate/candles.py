"""Turn a trade stream into closed 1-minute OHLCV candles, and keep a rolling candle history.

Pure code: no I/O and no clock reads. Time is always passed in by the caller.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from whyitmoved.domain import Candle, CandleOrigin, Pair, Trade

MINUTE = timedelta(minutes=1)


def minute_floor(moment: datetime) -> datetime:
    """Return the start of the minute containing ``moment``."""
    return moment.replace(second=0, microsecond=0)


@dataclass(slots=True)
class _OpenMinute:
    """Accumulator for the minute that is still open for one pair."""

    start: datetime
    first: tuple[datetime, int] | None = None
    last: tuple[datetime, int] | None = None
    open: Decimal = Decimal(0)
    close: Decimal = Decimal(0)
    high: Decimal = Decimal(0)
    low: Decimal = Decimal(0)
    volume: Decimal = Decimal(0)
    trade_count: int = 0

    def add(self, trade: Trade, seq: int) -> None:
        key = (trade.trade_time, seq)
        if self.trade_count == 0:
            self.high = self.low = trade.price
        else:
            self.high = max(self.high, trade.price)
            self.low = min(self.low, trade.price)
        if self.first is None or key < self.first:
            self.first = key
            self.open = trade.price
        if self.last is None or key > self.last:
            self.last = key
            self.close = trade.price
        self.volume += trade.size
        self.trade_count += 1


@dataclass(slots=True)
class _PairState:
    current: _OpenMinute | None = None
    last_close: Decimal | None = None
    emitted_first: bool = False


class CandleAggregator:
    """Aggregate trades into closed 1-minute candles, per pair.

    A minute closes when a trade for a later minute arrives, or when ``advance(now)`` is called
    with ``now >= minute_end + close_grace_seconds``. Closed candles are never revised: a trade
    for a closed minute is dropped and counted in ``late_trades``.
    """

    def __init__(self, pairs: Iterable[Pair], close_grace_seconds: float = 0.0) -> None:
        if close_grace_seconds < 0:
            raise ValueError("close_grace_seconds must be >= 0")
        self.pairs = tuple(pairs)
        self.close_grace_seconds = close_grace_seconds
        self.late_trades = 0
        self._states = {pair: _PairState() for pair in self.pairs}
        self._seq = 0

    def add_trade(self, trade: Trade) -> list[Candle]:
        """Add a trade; return the candles it closed, in time order."""
        state = self._states.get(trade.pair)
        if state is None:
            raise ValueError(f"unknown pair {trade.pair}")
        minute = minute_floor(trade.trade_time)
        closed: list[Candle] = []
        if state.current is None:
            state.current = _OpenMinute(minute)
        elif minute < state.current.start:
            self.late_trades += 1
            return closed
        while state.current.start < minute:
            closed.append(self._close_current(trade.pair, state))
        self._seq += 1
        state.current.add(trade, self._seq)
        return closed

    def open_candles(self) -> list[Candle]:
        """Snapshot the open candle of each pair that has trades in it; nothing is closed."""
        out: list[Candle] = []
        for pair, state in self._states.items():
            cur = state.current
            if cur is None or not cur.trade_count:
                continue
            origin = CandleOrigin.TRADES if state.emitted_first else CandleOrigin.PARTIAL
            out.append(
                Candle(
                    pair,
                    cur.start,
                    cur.open,
                    cur.high,
                    cur.low,
                    cur.close,
                    cur.volume,
                    cur.trade_count,
                    origin,
                )
            )
        return out

    def advance(self, now: datetime) -> list[Candle]:
        """Close every minute whose grace period has passed at ``now``, in time order."""
        grace = timedelta(seconds=self.close_grace_seconds)
        closed: list[Candle] = []
        for pair, state in self._states.items():
            while state.current is not None and now >= state.current.start + MINUTE + grace:
                closed.append(self._close_current(pair, state))
        closed.sort(key=lambda c: c.minute_start)
        return closed

    @staticmethod
    def _close_current(pair: Pair, state: _PairState) -> Candle:
        cur = state.current
        assert cur is not None
        if cur.trade_count:
            # The stream usually starts mid-minute, so the first candle may miss trades.
            origin = CandleOrigin.TRADES if state.emitted_first else CandleOrigin.PARTIAL
            candle = Candle(
                pair,
                cur.start,
                cur.open,
                cur.high,
                cur.low,
                cur.close,
                cur.volume,
                cur.trade_count,
                origin,
            )
        else:
            assert state.last_close is not None
            prev = state.last_close
            candle = Candle(
                pair, cur.start, prev, prev, prev, prev, Decimal(0), 0, CandleOrigin.FILLER
            )
        state.emitted_first = True
        state.last_close = candle.close
        state.current = _OpenMinute(cur.start + MINUTE)
        return candle


class CandleHistory:
    """Bounded per-pair history of contiguous closed 1-minute candles."""

    def __init__(self, max_minutes: int) -> None:
        if max_minutes <= 0:
            raise ValueError("max_minutes must be > 0")
        self.max_minutes = max_minutes
        self._data: dict[Pair, deque[Candle]] = {}

    def append(self, candle: Candle) -> None:
        history = self._data.get(candle.pair)
        if history is None:
            history = self._data[candle.pair] = deque(maxlen=self.max_minutes)
        if history and candle.minute_start != history[-1].minute_start + MINUTE:
            raise ValueError(
                f"candle for {candle.pair} at {candle.minute_start} is not contiguous "
                f"with {history[-1].minute_start}"
            )
        history.append(candle)

    def load(self, candles: Iterable[Candle]) -> None:
        """Seed the history from candles (for example read from storage), in time order."""
        for candle in candles:
            self.append(candle)

    def replace(self, pair: Pair, candles: Iterable[Candle]) -> None:
        """Replace the history of ``pair`` with ``candles`` (contiguous, oldest first)."""
        self._data.pop(pair, None)
        self.load(candles)

    def latest(self, pair: Pair, n: int) -> list[Candle]:
        """Return the last ``n`` candles of ``pair``, oldest first."""
        if n <= 0:
            return []
        return list(self._data.get(pair, ()))[-n:]

    def since(self, pair: Pair, start: datetime) -> list[Candle]:
        """Return candles of ``pair`` with ``minute_start >= start``, oldest first."""
        return [c for c in self._data.get(pair, ()) if c.minute_start >= start]

    def count(self, pair: Pair) -> int:
        """Number of candles kept for ``pair``."""
        return len(self._data.get(pair, ()))

    def __len__(self) -> int:
        """Total number of candles across all pairs."""
        return sum(len(h) for h in self._data.values())
