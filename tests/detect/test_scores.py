import math

import pytest

from whyitmoved.detect.detector import robust_price_score, volume_score, window_return


def test_window_return_is_log_return() -> None:
    assert window_return(110.0, 100.0) == pytest.approx(math.log(1.1))
    assert window_return(100.0, 100.0) == 0.0
    assert window_return(90.0, 100.0) < 0


def test_window_return_rejects_non_positive_closes() -> None:
    with pytest.raises(ValueError):
        window_return(0.0, 100.0)
    with pytest.raises(ValueError):
        window_return(100.0, -1.0)


def test_robust_price_score_hand_computed_mad() -> None:
    # baseline sorted: 1 1 2 2 4 6 9 -> median 2; |x - 2| = 1 1 0 0 2 4 7 -> MAD 1
    baseline = [1.0, 2.0, 2.0, 1.0, 4.0, 6.0, 9.0]
    # sigma = 1.4826 * 1; score = |5 - 2| / 1.4826
    assert robust_price_score(5.0, baseline) == pytest.approx(3 / 1.4826)
    assert robust_price_score(5.0, baseline, mad_scale=1.0) == pytest.approx(3.0)
    assert robust_price_score(-1.0, baseline, mad_scale=1.0) == pytest.approx(3.0)


def test_robust_price_score_zero_sigma_or_empty_baseline() -> None:
    assert robust_price_score(1.0, [0.0] * 10) is None
    assert robust_price_score(1.0, []) is None


def test_volume_score() -> None:
    assert volume_score(30.0, [10.0, 20.0, 10.0]) == pytest.approx(3.0)
    assert volume_score(5.0, [10.0, 10.0]) == pytest.approx(0.5)


def test_volume_score_zero_median_or_empty_baseline() -> None:
    assert volume_score(30.0, [0.0, 0.0, 5.0]) is None
    assert volume_score(30.0, []) is None
