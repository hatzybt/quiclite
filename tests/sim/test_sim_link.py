"""Tests for the simulated network link."""

from __future__ import annotations

import random

from tools.sim.clock import Scheduler
from tools.sim.link import SimLink


def _drain(scheduler: Scheduler) -> None:
    """Run every scheduled event to completion."""
    while scheduler.peek() is not None:
        scheduler.pop_next()


def _delivered_indices(seed: int, count: int, loss: float) -> list[int]:
    """Return the indices delivered by a seeded link over ``count`` packets."""
    scheduler = Scheduler()
    delivered: list[int] = []
    link = SimLink(
        scheduler,
        random.Random(seed),
        lambda data: delivered.append(int(data)),
        loss=loss,
    )
    for index in range(count):
        link.send(str(index).encode(), 0.0)
    _drain(scheduler)
    return delivered


def test_loss_zero_delivers_everything_after_exactly_delay() -> None:
    """With no loss every packet arrives at send time plus delay."""
    scheduler = Scheduler()
    arrivals: list[tuple[bytes, float]] = []
    link = SimLink(
        scheduler,
        random.Random(1),
        lambda data: arrivals.append((data, scheduler.now)),
        delay=0.25,
    )

    for data in (b"a", b"b", b"c"):
        link.send(data, 1.0)

    assert scheduler.peek() == 1.25
    _drain(scheduler)
    assert arrivals == [(b"a", 1.25), (b"b", 1.25), (b"c", 1.25)]
    assert scheduler.peek() is None


def test_loss_one_delivers_nothing() -> None:
    """With total loss no packet is scheduled for delivery."""
    scheduler = Scheduler()
    delivered: list[bytes] = []
    link = SimLink(scheduler, random.Random(2), delivered.append, loss=1.0)

    for _ in range(100):
        link.send(b"packet", 0.0)

    _drain(scheduler)
    assert delivered == []
    assert scheduler.peek() is None


def test_same_seed_gives_same_drops_twice() -> None:
    """Repeating a seeded run drops exactly the same packets."""
    first = _delivered_indices(seed=11, count=200, loss=0.3)
    second = _delivered_indices(seed=11, count=200, loss=0.3)

    assert first == second
    assert 0 < len(first) < 200
    assert first != _delivered_indices(seed=12, count=200, loss=0.3)


def test_loss_zero_point_zero_five_drops_about_five_percent() -> None:
    """At loss 0.05 roughly 5 percent of 10,000 packets are dropped."""
    delivered = _delivered_indices(seed=1234, count=10_000, loss=0.05)
    dropped = 10_000 - len(delivered)

    assert 400 < dropped < 600


def test_filter_returning_none_drops() -> None:
    """A filter returning None drops the packet before any scheduling."""
    scheduler = Scheduler()
    delivered: list[bytes] = []
    link = SimLink(scheduler, random.Random(3), delivered.append)
    link.filters.append(lambda data, now: None)

    for index in range(5):
        link.send(bytes([index]), 0.0)

    _drain(scheduler)
    assert delivered == []
    assert scheduler.peek() is None


def test_filter_returning_other_bytes_changes_delivery() -> None:
    """A filter's replacement bytes are what gets delivered, with its now."""
    scheduler = Scheduler()
    delivered: list[bytes] = []
    seen: list[tuple[bytes, float]] = []
    link = SimLink(scheduler, random.Random(4), delivered.append, delay=0.1)

    def shout(data: bytes, now: float) -> bytes | None:
        seen.append((data, now))
        return data.upper() + b"!"

    link.filters.append(shout)
    link.send(b"hello", 2.0)
    _drain(scheduler)

    assert seen == [(b"hello", 2.0)]
    assert delivered == [b"HELLO!"]
