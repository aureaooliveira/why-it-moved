from whyitmoved.domain import Attribution, AttributionEntry, Timing
from whyitmoved.evals.metrics import aggregate, case_metrics


def _entries(*ids: str, timing: Timing = Timing.BEFORE) -> tuple[AttributionEntry, ...]:
    return tuple(AttributionEntry(i, timing) for i in ids)


def _attribution(
    causes: tuple[str, ...] = (),
    later: tuple[str, ...] = (),
    unknown: tuple[str, ...] = (),
    market: tuple[str, ...] = (),
) -> Attribution:
    return Attribution(
        "m",
        _entries(*causes),
        _entries(*later, timing=Timing.AFTER),
        _entries(*unknown, timing=Timing.UNKNOWN),
        _entries(*market),
    )


def test_not_detected_is_a_miss() -> None:
    m = case_metrics("c", None, ["a"])
    assert (m.detected, m.hit_at_1, m.hit_at_3, m.cause_recall) == (False, False, False, 0.0)


def test_hit_at_1_and_3() -> None:
    first = case_metrics("c", _attribution(("a", "x", "y")), ["a"])
    assert (first.hit_at_1, first.hit_at_3) == (True, True)
    third = case_metrics("c", _attribution(("x", "y", "a")), ["a"])
    assert (third.hit_at_1, third.hit_at_3) == (False, True)
    fourth = case_metrics("c", _attribution(("x", "y", "z", "a")), ["a"])
    assert (fourth.hit_at_1, fourth.hit_at_3, fourth.cause_recall) == (False, False, 1.0)


def test_cause_recall_is_a_fraction_of_expected() -> None:
    m = case_metrics("c", _attribution(("a", "x")), ["a", "b"])
    assert m.cause_recall == 0.5


def test_diagnostic_counts() -> None:
    m = case_metrics("c", _attribution(later=("a",), unknown=("b",)), ["a", "b", "c"])
    assert (m.expected_in_later_coverage, m.expected_in_unknown_time) == (1, 1)
    assert m.cause_recall == 0.0


def test_market_wide_sources_never_count() -> None:
    # A market-wide source that mentions the asset can land in possible causes: skip it.
    attribution = _attribution(("wide", "a"), market=("wide2",))
    m = case_metrics("c", attribution, ["a"], market_wide_ids={"wide", "wide2"})
    assert m.hit_at_1 is True
    assert m.cause_recall == 1.0


def test_aggregate() -> None:
    results = [
        case_metrics("1", _attribution(("a",)), ["a"]),
        case_metrics("2", _attribution(("x", "y", "a")), ["a"]),
        case_metrics("3", None, ["a"]),
        case_metrics("4", _attribution(later=("a",)), ["a"]),
    ]
    assert aggregate(results) == {
        "cases": 4,
        "detected": 3,
        "detection_recall": 0.75,
        "hit_at_1": 0.25,
        "hit_at_3": 0.5,
        "cause_recall": 0.5,
        "expected_in_later_coverage": 1,
        "expected_in_unknown_time": 0,
    }


def test_aggregate_of_nothing() -> None:
    assert aggregate([])["cases"] == 0
