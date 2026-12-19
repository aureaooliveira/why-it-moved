from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from candles_factory import BTC, ETH, START, Shock, constant_candles, make_candles

from whyitmoved.aggregate.candles import MINUTE
from whyitmoved.detect.detector import MoveDetector
from whyitmoved.domain import Candle, Direction, Move, MoveKind, MoveStatus
from whyitmoved.settings import DetectorSettings

SETTINGS = DetectorSettings(baseline_minutes=200, min_history_minutes=100)
SHOCK_AT = 150


def run(candles: Iterable[Candle], settings: DetectorSettings = SETTINGS) -> list[Move]:
    detector = MoveDetector(settings)
    moves: list[Move] = []
    for candle in candles:
        moves.extend(detector.on_candle(candle))
    return moves


def final_moves(moves: list[Move]) -> dict[str, Move]:
    return {m.id: m for m in moves}


def test_flat_noise_produces_no_moves() -> None:
    assert run(make_candles(400)) == []


def test_price_shock_produces_one_price_move() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    moves = final_moves(run(candles))
    assert len(moves) == 1
    move = next(iter(moves.values()))
    assert move.kind is MoveKind.PRICE
    assert move.status is MoveStatus.CLOSED
    assert move.direction is Direction.UP
    # The 15-minute alert at the shock reaches 14 minutes back.
    assert move.start == candles[SHOCK_AT - 14].minute_start
    # The 15-minute window keeps alerting until the shock leaves it (last alert at 02:48).
    assert move.end == datetime(2026, 1, 1, 2, 49, tzinfo=UTC)
    first, last = candles[SHOCK_AT - 14], candles[SHOCK_AT + 18]
    expected = (last.close - first.open) / first.open * 100
    assert move.price_change_pct == expected
    assert move.id == "BTC-USD:2026-01-01T02:16:00Z"
    assert move.peak_price_score >= 4


def test_price_shock_down_has_direction_down() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, -0.05),))
    (move,) = final_moves(run(candles)).values()
    assert move.direction is Direction.DOWN
    assert move.price_change_pct < 0


def test_volume_spike_gives_volume_move_without_direction() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 1, 0.0, 30.0),))
    (move,) = final_moves(run(candles)).values()
    assert move.kind is MoveKind.VOLUME
    assert move.direction is None
    assert move.start == candles[SHOCK_AT - 4].minute_start  # the 5-minute window alerts too
    assert move.peak_volume_score >= 5


def test_no_alert_before_min_history() -> None:
    # A huge shock at minute 50 with min_history 100.
    candles = make_candles(99, shocks=(Shock(50, 1, 0.5, 100.0),))
    assert run(candles) == []


def test_no_alert_until_baseline_has_enough_values() -> None:
    settings = replace(SETTINGS, min_history_minutes=100)
    # With 100 candles the 15-minute baseline has 84 values, below 100 - 15.
    candles = make_candles(100, shocks=(Shock(99, 1, 0.5, 100.0),))
    moves = run(candles, settings)
    assert all(m.peak_window_minutes != 15 for m in moves)


def test_constant_price_and_zero_volume_give_no_alert() -> None:
    assert run(constant_candles(300)) == []


def test_constant_price_then_jump_has_no_price_score() -> None:
    candles = constant_candles(150)
    last = candles[-1]
    jump = Candle(
        last.pair,
        last.minute_start + MINUTE,
        last.close,
        last.close * 2,
        last.close,
        last.close * 2,
        Decimal(0),
        0,
    )
    assert run([*candles, jump]) == []


def test_overlapping_windows_merge_into_one_move_with_peaks() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    emitted = run(candles)
    opened = [m for m in emitted if m.status is MoveStatus.OPEN]
    assert len({m.id for m in emitted}) == 1
    # The first candle alerts in all windows; the 15-minute window reaches back furthest.
    assert opened[0].start == candles[SHOCK_AT - 14].minute_start
    assert opened[0].end == candles[SHOCK_AT].minute_start + MINUTE
    assert opened[-1].end > opened[0].end
    assert opened[-1].peak_price_score > opened[0].peak_price_score
    assert opened[-1].peak_window_minutes == 5


def test_move_id_stays_when_start_is_extended() -> None:
    settings = replace(SETTINGS, windows_minutes=(1, 5), volume_score_threshold=1000.0)
    shocks = (Shock(SHOCK_AT, 1, 0.0028), Shock(SHOCK_AT + 1, 1, 0.0030))
    moves = run(make_candles(260, shocks=shocks), settings)
    opened = [m for m in moves if m.status is MoveStatus.OPEN]
    first_start = datetime(2026, 1, 1, 2, 30, tzinfo=UTC)
    assert opened[0].start == first_start
    assert opened[0].id == "BTC-USD:2026-01-01T02:30:00Z"
    assert any(m.start < first_start for m in opened)
    assert {m.id for m in moves} == {opened[0].id}


def test_move_closes_after_quiet_period_and_is_returned_once() -> None:
    candles = make_candles(300, shocks=(Shock(SHOCK_AT, 1, 0.0, 30.0),))
    moves = run(candles)
    closed = [m for m in moves if m.status is MoveStatus.CLOSED]
    assert len(closed) == 1
    last_open = [m for m in moves if m.status is MoveStatus.OPEN][-1]
    assert closed[0].id == last_open.id
    assert closed[0].end == last_open.end


@pytest.mark.parametrize("quiet", [1, 5, 10])
def test_close_after_quiet_minutes_controls_closing_candle(quiet: int) -> None:
    settings = replace(SETTINGS, close_after_quiet_minutes=quiet)
    detector = MoveDetector(settings)
    candles = make_candles(300, shocks=(Shock(SHOCK_AT, 1, 0.0, 30.0),))
    closing_index = None
    last_alert_index = None
    for i, candle in enumerate(candles):
        for move in detector.on_candle(candle):
            if move.status is MoveStatus.OPEN:
                last_alert_index = i
            else:
                closing_index = i
    assert last_alert_index is not None and closing_index == last_alert_index + quiet


def test_pairs_are_independent() -> None:
    btc = make_candles(260, pair=BTC, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    eth = make_candles(260, pair=ETH, seed=2, base_price=2000.0)
    detector = MoveDetector(SETTINGS)
    moves: list[Move] = []
    for b, e in zip(btc, eth, strict=True):
        moves.extend(detector.on_candle(b))
        moves.extend(detector.on_candle(e))
    assert moves
    assert {m.pair for m in moves} == {BTC}


def test_warm_up_seeds_history_without_emitting() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    full = run(candles)
    detector = MoveDetector(SETTINGS)
    detector.warm_up(candles[:SHOCK_AT])
    moves: list[Move] = []
    for candle in candles[SHOCK_AT:]:
        moves.extend(detector.on_candle(candle))
    assert moves == full


def test_deterministic() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    assert run(candles) == run(candles)


@pytest.mark.parametrize(
    ("change", "loosened"),
    [
        ({"price_score_threshold": 1000.0}, "price"),
        ({"volume_score_threshold": 1000.0}, "volume"),
    ],
)
def test_raising_a_threshold_removes_the_alert(change: dict[str, float], loosened: str) -> None:
    shock = Shock(SHOCK_AT, 5, 0.05) if loosened == "price" else Shock(SHOCK_AT, 1, 0.0, 30.0)
    candles = make_candles(260, shocks=(shock,))
    assert run(candles)
    assert run(candles, replace(SETTINGS, **change)) == []


def test_lowering_thresholds_creates_more_moves() -> None:
    candles = make_candles(400)
    assert run(candles) == []
    loose = replace(SETTINGS, price_score_threshold=2.5, volume_score_threshold=1.1)
    assert run(candles, loose)


def test_mad_scale_changes_the_score() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    base = max(m.peak_price_score for m in run(candles))
    wide = max(m.peak_price_score for m in run(candles, replace(SETTINGS, mad_scale=2.0)))
    assert wide < base


def test_larger_min_history_delays_alerts() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    assert run(candles, replace(SETTINGS, min_history_minutes=200, baseline_minutes=250)) == []


def test_windows_setting_limits_windows() -> None:
    candles = make_candles(260, shocks=(Shock(SHOCK_AT, 5, 0.05),))
    moves = run(candles, replace(SETTINGS, windows_minutes=(1,)))
    assert {m.peak_window_minutes for m in moves} == {1}


def test_golden_scenario(load_fixture: Callable[[str], Any]) -> None:
    data = load_fixture("detect/btc_usd_shock_synthetic.json")
    candles = [Candle.from_dict(d) for d in data["candles"]]
    emitted = run(candles, DetectorSettings(**data["settings"]))
    got = [m.to_dict() for m in final_moves(emitted).values()]
    assert got == data["expected_moves"]
    assert candles[0].minute_start == START
