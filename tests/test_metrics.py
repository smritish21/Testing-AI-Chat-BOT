import pytest

from evalkit.metrics import pass_hat_k, wilson_interval


def test_pass_hat_k_basics():
    assert pass_hat_k(4, 4, 4) == 1.0
    assert pass_hat_k(4, 3, 4) == 0.0
    assert pass_hat_k(4, 2, 1) == 0.5
    assert pass_hat_k(4, 3, 2) == pytest.approx(3 / 6)  # C(3,2)/C(4,2)


def test_pass_hat_k_needs_enough_runs():
    with pytest.raises(ValueError):
        pass_hat_k(2, 2, 3)


def test_wilson_interval_contains_rate_and_narrows_with_n():
    lo, hi = wilson_interval(8, 10)
    assert lo < 0.8 < hi
    lo2, hi2 = wilson_interval(80, 100)
    assert (hi2 - lo2) < (hi - lo)
