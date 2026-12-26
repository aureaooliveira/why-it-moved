"""Deterministic move detector: robust price and volume scores over rolling windows.

Pure code: no I/O, no randomness and no clock reads. The detector receives closed 1-minute
candles per pair in time order and returns the moves a candle opened, updated or closed.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from statistics import median

from whyitmoved.aggregate.candles import MINUTE, CandleHistory
from whyitmoved.domain import Candle, Direction, Move, MoveKind, MoveStatus, Pair
from whyitmoved.settings import DetectorSettings


def window_return(close_now: float, close_before: float) -> float:
    """Log return ``ln(close_now / close_before)`` over a window."""
    if close_now <= 0 or close_before <= 0:
        raise ValueError("closes must be > 0")
    return math.log(close_now / close_before)


def robust_price_score(
    value: float, baseline: Sequence[float], mad_scale: float = 1.4826
) -> float | None:
    """``|value - median| / (mad_scale * MAD)`` over the baseline, or None when sigma is 0."""
    if not baseline:
        return None
    m = median(baseline)
    sigma = mad_scale * median(abs(x - m) for x in baseline)
    if sigma == 0:
        return None
    return abs(value - m) / sigma


def volume_score(value: float, baseline: Sequence[float]) -> float | None:
    """``value / median(baseline)``, or None when the median is 0 (or there is no baseline)."""
    if not baseline:
        return None
    m = median(baseline)
    if m == 0:
        return None
    return value / m


@dataclass(slots=True)
class _Alert:
    window: int
    start: datetime
    end: datetime
    price_alert: bool
    price_score: float | None
    volume_score: float | None


@dataclass(slots=True)
class _OpenMove:
    id: str
    start: datetime
    end: datetime
    has_price_alert: bool = False
    peak_price: float = 0.0
    peak_volume: float = 0.0
    peak_window: int = 1
    peak_norm: float = -1.0


@dataclass(slots=True)
class _PairState:
    # Baseline series per window: values at the previous minutes, oldest first.
    returns: dict[int, deque[float]] = field(default_factory=dict)
    volumes: dict[int, deque[float]] = field(default_factory=dict)
    moves: list[_OpenMove] = field(default_factory=list)
    quiet: int = 0  # consecutive closed candles without an alert while moves are open


class MoveDetector:
    """Detect unusual price and volume moves, per pair, from closed candles."""

    def __init__(self, settings: DetectorSettings) -> None:
        self.settings = settings
        self._max_window = max(settings.windows_minutes)
        self._history = CandleHistory(settings.baseline_minutes + self._max_window + 2)
        self._states: dict[Pair, _PairState] = {}

    def warm_up(self, candles: Iterable[Candle]) -> None:
        """Seed history and baselines from stored candles, in time order. Emits no moves."""
        for candle in candles:
            self._ingest(candle, detect=False)

    def on_candle(self, candle: Candle) -> list[Move]:
        """Process a closed candle; return the moves it opened, updated or closed."""
        return self._ingest(candle, detect=True)

    def adopt(self, pair: Pair, other: MoveDetector) -> None:
        """Take over everything ``other`` knows about ``pair``: baselines, history, open moves."""
        state = other._states.get(pair)
        if state is None:
            self._states.pop(pair, None)
        else:
            self._states[pair] = state
        self._history.replace(pair, other._history.latest(pair, self._history.max_minutes))

    def open_moves(self, pair: Pair) -> list[Move]:
        """The moves of ``pair`` that are currently open, as they stand now."""
        state = self._states.get(pair)
        if state is None:
            return []
        return [self._to_move(pair, m, MoveStatus.OPEN) for m in state.moves]

    # ------------------------------------------------------------------ internals

    def _ingest(self, candle: Candle, detect: bool) -> list[Move]:
        s = self.settings
        pair = candle.pair
        state = self._states.setdefault(pair, _PairState())
        for w in s.windows_minutes:
            state.returns.setdefault(w, deque(maxlen=s.baseline_minutes))
            state.volumes.setdefault(w, deque(maxlen=s.baseline_minutes))
        self._history.append(candle)
        n = self._history.count(pair)
        recent = self._history.latest(pair, self._max_window + 1)

        alerts: list[_Alert] = []
        for w in s.windows_minutes:
            r_now: float | None = None
            v_now: float | None = None
            if n >= w + 1:
                r_now = window_return(float(candle.close), float(recent[-1 - w].close))
            if n >= w:
                v_now = float(sum((c.volume for c in recent[-w:]), Decimal(0)))
            if detect and n >= s.min_history_minutes:
                alert = self._score(state, w, candle, r_now, v_now)
                if alert is not None:
                    alerts.append(alert)
            if r_now is not None:
                state.returns[w].append(r_now)
            if v_now is not None:
                state.volumes[w].append(v_now)

        if not detect:
            return []
        return self._merge(pair, state, alerts)

    def _score(
        self,
        state: _PairState,
        w: int,
        candle: Candle,
        r_now: float | None,
        v_now: float | None,
    ) -> _Alert | None:
        s = self.settings
        need = s.min_history_minutes - w
        p_score: float | None = None
        v_score: float | None = None
        if r_now is not None and len(state.returns[w]) >= need:
            p_score = robust_price_score(r_now, state.returns[w], s.mad_scale)
        if v_now is not None and len(state.volumes[w]) >= need:
            v_score = volume_score(v_now, state.volumes[w])
        price_alert = p_score is not None and p_score >= s.price_score_threshold
        volume_alert = v_score is not None and v_score >= s.volume_score_threshold
        if not (price_alert or volume_alert):
            return None
        end = candle.minute_start + MINUTE
        return _Alert(w, end - w * MINUTE, end, price_alert, p_score, v_score)

    def _merge(self, pair: Pair, state: _PairState, alerts: list[_Alert]) -> list[Move]:
        if not alerts:
            if not state.moves:
                return []
            state.quiet += 1
            if state.quiet < self.settings.close_after_quiet_minutes:
                return []
            closed = [self._to_move(pair, m, MoveStatus.CLOSED) for m in state.moves]
            state.moves = []
            state.quiet = 0
            return closed
        state.quiet = 0
        touched: list[_OpenMove] = []
        # Earliest start first, so the move id is the earliest start of the opening candle.
        for alert in sorted(alerts, key=lambda a: a.start):
            move = next((m for m in state.moves if _touches(m, alert)), None)
            if move is None:
                move = _OpenMove(f"{pair}:{_iso(alert.start)}", alert.start, alert.end)
                state.moves.append(move)
            else:
                move.start = min(move.start, alert.start)
                move.end = max(move.end, alert.end)
            self._update_peaks(move, alert)
            if move not in touched:
                touched.append(move)
        return [self._to_move(pair, m, MoveStatus.OPEN) for m in touched]

    def _update_peaks(self, move: _OpenMove, alert: _Alert) -> None:
        s = self.settings
        move.has_price_alert = move.has_price_alert or alert.price_alert
        p = alert.price_score or 0.0
        v = alert.volume_score or 0.0
        move.peak_price = max(move.peak_price, p)
        move.peak_volume = max(move.peak_volume, v)
        norm = max(p / s.price_score_threshold, v / s.volume_score_threshold)
        if norm > move.peak_norm:
            move.peak_norm = norm
            move.peak_window = alert.window

    def _to_move(self, pair: Pair, m: _OpenMove, status: MoveStatus) -> Move:
        candles = [
            c for c in self._history.since(pair, m.start) if c.minute_start + MINUTE <= m.end
        ]
        open_price = candles[0].open
        close_price = candles[-1].close
        pct = (close_price - open_price) / open_price * 100
        kind = MoveKind.PRICE if m.has_price_alert else MoveKind.VOLUME
        direction: Direction | None = None
        if kind is MoveKind.PRICE and pct != 0:
            direction = Direction.UP if pct > 0 else Direction.DOWN
        return Move(
            id=m.id,
            pair=pair,
            kind=kind,
            status=status,
            start=m.start,
            end=m.end,
            direction=direction,
            price_change_pct=pct,
            peak_price_score=Decimal(str(m.peak_price)),
            peak_volume_score=Decimal(str(m.peak_volume)),
            peak_window_minutes=m.peak_window,
        )


def _touches(move: _OpenMove, alert: _Alert) -> bool:
    return alert.start <= move.end and alert.end >= move.start


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")
