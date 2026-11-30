"""Extra seeded tests for reordering, duplication and jitter on SimLink."""

from __future__ import annotations

import random
from collections import Counter

from tools.sim.clock import Scheduler
from tools.sim.link import SimLink


def _drain(scheduler: Scheduler) -> None:
    """Run every scheduled event to completion."""
    while scheduler.peek() is not None:
        scheduler.pop_next()


def _arrivals(seed: int, count: int, **kwargs: float) -> list[tuple[int, float]]:
    """Return (packet index, arrival time) pairs for a seeded link run."""
    scheduler = Scheduler()
    arrivals: list[tuple[int, float]] = []
    link = SimLink(
        scheduler,
        random.Random(seed),
        lambda data: arrivals.append((int(data), scheduler.now)),
        **kwargs,
    )
    for index in range(count):
        link.send(str(index).encode(), 0.0)
    _drain(scheduler)
    return arrivals


def _out_of_order(arrivals: list[tuple[int, float]]) -> int:
    """Count arrivals that come after a higher-numbered packet was received."""
    highest = -1
    count = 0
    for index, _time in arrivals:
        if index < highest:
            count += 1
        else:
            highest = index
    return count


def test_reorder_about_five_percent_of_ten_thousand() -> None:
    """At reorder=0.05 about 5 % of 10,000 packets arrive out of order."""
    arrived = _arrivals(seed=1234, count=10_000, reorder=0.05)

    assert len(arrived) == 10_000
    assert 400 < _out_of_order(arrived) < 600


def test_dup_about_two_percent_of_ten_thousand() -> None:
    """At dup=0.02 about 2 % of 10,000 packets are delivered twice."""
    arrived = _arrivals(seed=1234, count=10_000, dup=0.02)

    counts = Counter(index for index, _time in arrived)
    duplicated = sum(1 for times in counts.values() if times > 1)

    assert 150 < duplicated < 250
    assert len(arrived) > 10_000


def test_same_seed_gives_same_reorder_dup_and_jitter() -> None:
    """A fixed seed reproduces the exact arrival order and times, with jitter."""
    first = _arrivals(seed=99, count=500, jitter=0.01, reorder=0.1, dup=0.05)
    second = _arrivals(seed=99, count=500, jitter=0.01, reorder=0.1, dup=0.05)

    assert first == second
    assert first != _arrivals(seed=100, count=500, jitter=0.01, reorder=0.1, dup=0.05)
