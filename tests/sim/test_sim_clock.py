"""Tests for the virtual clock scheduler."""

from __future__ import annotations

import pytest

from tools.sim.clock import Scheduler


def test_events_run_in_time_order() -> None:
    """Callbacks run earliest-first, regardless of insertion order."""
    seen: list[str] = []
    scheduler = Scheduler()
    scheduler.at(2.0, lambda: seen.append("late"))
    scheduler.at(1.0, lambda: seen.append("early"))
    scheduler.at(1.5, lambda: seen.append("middle"))

    while scheduler.peek() is not None:
        scheduler.pop_next()

    assert seen == ["early", "middle", "late"]


def test_ties_keep_insertion_order() -> None:
    """Equal times run in the order they were scheduled."""
    seen: list[int] = []
    scheduler = Scheduler()
    for i in range(5):
        scheduler.at(1.0, lambda i=i: seen.append(i))

    while scheduler.peek() is not None:
        scheduler.pop_next()

    assert seen == [0, 1, 2, 3, 4]


def test_now_never_goes_backwards() -> None:
    """``now`` follows the events in time order and only increases."""
    scheduler = Scheduler()
    assert scheduler.now == 0.0

    for time in (3.0, 1.0, 2.0):
        scheduler.at(time, lambda: None)

    observed: list[float] = []
    while scheduler.peek() is not None:
        scheduler.pop_next()
        observed.append(scheduler.now)

    assert observed == [1.0, 2.0, 3.0]
    assert observed == sorted(observed)


def test_peek_on_empty_returns_none() -> None:
    """An empty scheduler has no next event time."""
    assert Scheduler().peek() is None


def test_peek_does_not_advance_the_clock() -> None:
    """Peeking reports the next time without running or removing events."""
    scheduler = Scheduler()
    scheduler.at(5.0, lambda: None)

    assert scheduler.peek() == 5.0
    assert scheduler.now == 0.0


def test_scheduling_in_the_past_raises() -> None:
    """A callback cannot be placed before the current virtual time."""
    scheduler = Scheduler()
    scheduler.at(1.0, lambda: None)
    scheduler.pop_next()
    assert scheduler.now == 1.0

    with pytest.raises(ValueError):
        scheduler.at(0.5, lambda: None)

    # The current instant itself is not in the past.
    scheduler.at(1.0, lambda: None)
    assert scheduler.peek() == 1.0
