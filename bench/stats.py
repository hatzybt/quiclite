"""Small statistics helpers for the benchmark runner (owner E, task E-W6-02).

Every experiment reports the same summaries - the "Rules for credible numbers" in
``docs/spec/00-original-plan.md`` ask for the median and the p25..p75 range after discarding
one warm-up run - so the arithmetic lives here, in pure functions that are easy to test with
hand-made numbers.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

T = TypeVar("T")


def percentiles(values: Sequence[float], qs: Sequence[float] = (50, 95, 99)) -> dict[float, float]:
    """Percentiles of ``values`` with linear interpolation (the numpy default).

    ``qs`` are percentages (50 = median). Returns ``{q: value}`` in the order given.
    Raises ValueError for an empty sample or a percentile outside 0..100.
    """
    if not values:
        raise ValueError("percentiles needs at least one value")
    ordered = sorted(values)
    last = len(ordered) - 1
    out: dict[float, float] = {}
    for q in qs:
        if not 0 <= q <= 100:
            raise ValueError(f"percentile out of range: {q}")
        position = last * q / 100
        low = int(position)
        # Interpolate between ordered[low] and the next sample, so p50 of an even
        # number of samples is the average of the two middle ones.
        high = min(low + 1, last)
        fraction = position - low
        out[float(q)] = ordered[low] + (ordered[high] - ordered[low]) * fraction
    return out


def median_iqr(values: Sequence[float]) -> tuple[float, float, float]:
    """Return ``(median, p25, p75)`` - the pair the "credible numbers" rule reports."""
    if not values:
        raise ValueError("median_iqr needs at least one value")
    p = percentiles(values, (25, 50, 75))
    return (p[50.0], p[25.0], p[75.0])


def discard_warmup(runs: Sequence[T]) -> list[T]:
    """Drop the first run of a cell (the warm-up the rules ask us to throw away).

    A warm-up only exists if something is left to measure after it, so a cell with a
    single run is a configuration error and raises instead of silently returning [].
    """
    if len(runs) < 2:
        raise ValueError("a cell needs at least one measured run besides the warm-up")
    return list(runs[1:])
