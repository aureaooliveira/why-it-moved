"""Replay a case: detect moves from its candles, pick the labelled one, attribute sources."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from whyitmoved.attribute.engine import attribute
from whyitmoved.detect.detector import MoveDetector
from whyitmoved.domain import Attribution, Move
from whyitmoved.evals.cases import EvalCase
from whyitmoved.settings import AttributionSettings, DetectorSettings


@dataclass(frozen=True, slots=True)
class Replay:
    """The detected move that matches the case window, and its attribution (None: not detected)."""

    move: Move | None
    attribution: Attribution | None


def _overlap(move: Move, case: EvalCase) -> timedelta:
    return min(move.end, case.window_end) - max(move.start, case.window_start)


def detect_moves(case: EvalCase, settings: DetectorSettings) -> list[Move]:
    """Final state of every move the detector reports while replaying the case candles."""
    detector = MoveDetector(settings)
    latest: dict[str, Move] = {}
    for candle in case.candles:
        for move in detector.on_candle(candle):
            latest[move.id] = move
    return list(latest.values())


def pick_move(case: EvalCase, moves: list[Move]) -> Move | None:
    """The move with the largest overlap with the expected window; ties go to the earliest."""
    overlapping = [m for m in moves if _overlap(m, case) > timedelta(0)]
    if not overlapping:
        return None
    return min(overlapping, key=lambda m: (-_overlap(m, case), m.start, m.id))


def replay_case(
    case: EvalCase, detector: DetectorSettings, attribution: AttributionSettings
) -> Replay:
    move = pick_move(case, detect_moves(case, detector))
    if move is None:
        return Replay(None, None)
    return Replay(move, attribute(move, case.sources, attribution))
