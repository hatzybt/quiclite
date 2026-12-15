"""Unit tests for ``bench/stats.py`` (owner E, task E-W6-02).

The expected values are worked out by hand in the docstrings, so a failure tells you
whether the helper or the test is wrong.
"""
from __future__ import annotations

import pytest

from bench.stats import discard_warmup, median_iqr, percentiles


def test_percentiles_of_known_numbers() -> None:
    """1..10: p50 = 5.5, p95 = 9.55, p99 = 9.91 (linear interpolation, position = 9*q/100)."""
    values = list(range(1, 11))
    result = percentiles(values)
    assert result[50.0] == pytest.approx(5.5)
    assert result[95.0] == pytest.approx(9.55)
    assert result[99.0] == pytest.approx(9.91)


def test_percentiles_of_one_value() -> None:
    """A single sample is every percentile of itself."""
    assert percentiles([7.0], (0, 50, 100)) == {0.0: 7.0, 50.0: 7.0, 100.0: 7.0}


def test_percentiles_do_not_need_sorted_input() -> None:
    """The sample is sorted internally: [30, 10, 20] has p50 = 20."""
    assert percentiles([30, 10, 20], (50,))[50.0] == pytest.approx(20.0)


def test_percentiles_reject_empty_input_and_bad_percentile() -> None:
    with pytest.raises(ValueError):
        percentiles([])
    with pytest.raises(ValueError):
        percentiles([1, 2, 3], (101,))


def test_median_iqr_of_known_numbers() -> None:
    """1..9: median 5, p25 = 3, p75 = 7 (positions 2 and 6 of eight-tenths... exactly)."""
    median, p25, p75 = median_iqr(list(range(1, 10)))
    assert (median, p25, p75) == pytest.approx((5.0, 3.0, 7.0))


def test_median_iqr_of_even_sample() -> None:
    """[1, 2, 3, 4]: median 2.5, p25 1.75, p75 3.25."""
    median, p25, p75 = median_iqr([1.0, 2.0, 3.0, 4.0])
    assert median == pytest.approx(2.5)
    assert p25 == pytest.approx(1.75)
    assert p75 == pytest.approx(3.25)


def test_discard_warmup_drops_only_the_first_run() -> None:
    """30 runs in, 29 measured runs out, in the original order."""
    runs = list(range(30))
    kept = discard_warmup(runs)
    assert len(kept) == 29
    assert kept[0] == 1 and kept[-1] == 29


def test_discard_warmup_copies_and_keeps_the_input() -> None:
    """The input list is not modified, so a caller can still report every run."""
    runs = ["warm", "measured"]
    kept = discard_warmup(runs)
    assert kept == ["measured"]
    assert runs == ["warm", "measured"]


def test_discard_warmup_needs_two_runs() -> None:
    """Nothing would be left to report, so this is a configuration error."""
    with pytest.raises(ValueError):
        discard_warmup([])
    with pytest.raises(ValueError):
        discard_warmup(["only"])
