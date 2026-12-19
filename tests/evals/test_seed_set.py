import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from whyitmoved.evals.cases import load_cases
from whyitmoved.evals.report import run_eval
from whyitmoved.settings import AttributionSettings, DetectorSettings

SEED_DIR = Path(__file__).parent.parent.parent / "evals" / "cases"


@pytest.fixture(scope="module")
def report() -> dict[str, Any]:
    return run_eval(load_cases(SEED_DIR), DetectorSettings(), AttributionSettings())


def _case(report: dict[str, Any], case_id: str) -> dict[str, Any]:
    return next(c for c in report["cases"] if c["case_id"] == case_id)


def test_clear_hit(report: dict[str, Any]) -> None:
    c = _case(report, "btc_clear_hit")
    assert (c["detected"], c["hit_at_1"], c["hit_at_3"], c["cause_recall"]) == (True,) * 3 + (1.0,)


def test_cause_published_after_the_move_is_later_coverage(report: dict[str, Any]) -> None:
    c = _case(report, "eth_late_cause")
    assert c["detected"] is True
    assert (c["hit_at_1"], c["hit_at_3"], c["cause_recall"]) == (False, False, 0.0)
    assert c["expected_in_later_coverage"] == 1


def test_unknown_time_source(report: dict[str, Any]) -> None:
    c = _case(report, "sol_unknown_time")
    assert c["detected"] is True
    assert (c["hit_at_1"], c["cause_recall"]) == (False, 0.0)
    assert c["expected_in_unknown_time"] == 1


def test_market_wide_noise_does_not_count(report: dict[str, Any]) -> None:
    c = _case(report, "xrp_market_noise")
    assert (c["detected"], c["hit_at_1"], c["cause_recall"]) == (True, True, 1.0)


def test_no_move_detected(report: dict[str, Any]) -> None:
    c = _case(report, "doge_no_move")
    assert (c["detected"], c["hit_at_1"], c["hit_at_3"], c["cause_recall"]) == (
        False,
        False,
        False,
        0.0,
    )


def test_aggregates_are_hand_computed(report: dict[str, Any]) -> None:
    # 5 cases: 4 detected; hits at 1 and 3 in btc and xrp; recall 1.0 in those two.
    assert report["aggregate"] == {
        "cases": 5,
        "detected": 4,
        "detection_recall": 0.8,
        "hit_at_1": 0.4,
        "hit_at_3": 0.4,
        "cause_recall": 0.4,
        "expected_in_later_coverage": 1,
        "expected_in_unknown_time": 1,
    }


def test_report_contents_and_determinism(report: dict[str, Any]) -> None:
    assert report["method"] == "rules"
    assert report["settings"]["detector"]["min_history_minutes"] == 360
    assert report["settings"]["attribution"]["lookback_minutes"] == 120
    again = run_eval(load_cases(SEED_DIR), DetectorSettings(), AttributionSettings())
    assert json.dumps(again, sort_keys=True) == json.dumps(report, sort_keys=True)


def test_market_wide_source_near_the_move_changes_nothing() -> None:
    cases = load_cases(SEED_DIR)
    plain = run_eval(cases, DetectorSettings(), AttributionSettings())
    noisy = []
    for case in cases:
        sources = tuple(
            replace(s, mentioned_assets=frozenset({case.pair.base})) if s.market_wide else s
            for s in case.sources
        )
        noisy.append(replace(case, sources=sources))
    # The market-wide story now mentions XRP; it must still not count.
    assert run_eval(noisy, DetectorSettings(), AttributionSettings()) == plain
