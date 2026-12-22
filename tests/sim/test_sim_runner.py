"""Tests for the simulation runner."""

from __future__ import annotations

import random

import pytest

from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation


class FakeConnection:
    """A tiny Connection look-alike: sends one datagram, counts received ones."""

    def __init__(
        self,
        outgoing: tuple[bytes, ...] = (),
        events: tuple[object, ...] = (),
        log: list[tuple[str, float]] | None = None,
    ) -> None:
        self.outgoing = list(outgoing)
        self.events = list(events)
        self.log = log if log is not None else []
        self.received: list[tuple[bytes, float]] = []
        self.handled: list[float] = []
        self.timeout: float | None = None

    def datagrams_to_send(self, now: float) -> list[bytes]:
        if self.outgoing:
            return [self.outgoing.pop(0)]
        return []

    def receive_datagram(self, data: bytes, now: float) -> None:
        self.received.append((data, now))
        self.log.append(("recv", now))

    def next_timeout(self) -> float | None:
        return self.timeout

    def handle_timeout(self, now: float) -> None:
        self.handled.append(now)
        self.log.append(("timeout", now))
        self.timeout = None

    def next_event(self) -> object | None:
        if self.events:
            return self.events.pop(0)
        return None


def make_simulation(
    client: FakeConnection,
    server: FakeConnection,
    delay: float = 0.25,
) -> Simulation:
    """Build a Simulation with two lossless links using one scheduler."""
    scheduler = Scheduler()
    link_cs = SimLink(scheduler, random.Random(1), lambda data: None, delay=delay)
    link_sc = SimLink(scheduler, random.Random(2), lambda data: None, delay=delay)
    return Simulation(client, server, link_cs, link_sc, scheduler)


def test_client_datagram_is_delivered_to_server_at_scheduler_time() -> None:
    """The runner sends through the right link and passes scheduler.now."""
    client = FakeConnection(outgoing=(b"hello",))
    server = FakeConnection()
    sim = make_simulation(client, server)

    assert sim.run_until(lambda s: bool(s.server.received), max_time=2.0) is True
    assert server.received == [(b"hello", 0.25)]
    assert sim.scheduler.now == 0.25


def test_server_datagram_is_delivered_to_client() -> None:
    """The reverse link also routes to the other connection."""
    client = FakeConnection()
    server = FakeConnection(outgoing=(b"reply",))
    sim = make_simulation(client, server)

    assert sim.run_until(lambda s: bool(s.client.received), max_time=2.0) is True
    assert client.received == [(b"reply", 0.25)]
    assert server.received == []


def test_both_links_can_carry_datagrams_in_one_run() -> None:
    """Both directions work in the same simulation."""
    client = FakeConnection(outgoing=(b"c2s",))
    server = FakeConnection(outgoing=(b"s2c",))
    sim = make_simulation(client, server)

    assert sim.run_until(lambda s: len(s.client.received) + len(s.server.received) == 2, 2.0)
    assert client.received == [(b"s2c", 0.25)]
    assert server.received == [(b"c2s", 0.25)]


def test_next_timeout_is_handled_at_the_earliest_time() -> None:
    """A timeout advances the clock and calls handle_timeout on that side."""
    client = FakeConnection()
    server = FakeConnection()
    client.timeout = 0.5
    server.timeout = 0.2
    sim = make_simulation(client, server)

    assert sim.run_until(lambda s: len(s.client.handled) + len(s.server.handled) == 2, 2.0)
    assert server.handled == [0.2]
    assert client.handled == [0.5]
    assert sim.scheduler.now == 0.5


def test_scheduled_delivery_wins_a_tie_with_a_timeout() -> None:
    """At equal times the scheduler event is popped before the timeout."""
    log: list[tuple[str, float]] = []
    client = FakeConnection(outgoing=(b"ping",), log=log)
    server = FakeConnection(log=log)
    server.timeout = 0.25
    sim = make_simulation(client, server)

    assert sim.run_until(lambda s: len(log) >= 2, 2.0) is True
    assert log == [("recv", 0.25), ("timeout", 0.25)]


def test_events_are_drained_into_both_lists() -> None:
    """Every event returned by next_event ends up in the matching list."""
    client = FakeConnection(events=("c1", "c2"))
    server = FakeConnection(events=("s1",))
    sim = make_simulation(client, server)

    assert sim.run_until(lambda s: len(s.client_events) + len(s.server_events) == 3, 2.0)
    assert sim.client_events == ["c1", "c2"]
    assert sim.server_events == ["s1"]


def test_returns_false_when_time_passes_max_time() -> None:
    """The run stops with False once virtual time is beyond max_time."""
    client = FakeConnection(outgoing=(b"late",))
    server = FakeConnection()
    sim = make_simulation(client, server, delay=0.5)

    # The 0.5 delivery still runs; the check at the top of the next
    # iteration sees that time passed 0.1 and stops with False.
    assert sim.run_until(lambda s: False, max_time=0.1) is False
    assert sim.scheduler.now == 0.5
    assert server.received == [(b"late", 0.5)]


def test_returns_false_when_nothing_is_left_to_do() -> None:
    """No events and no timeouts means the run cannot make progress."""
    sim = make_simulation(FakeConnection(), FakeConnection())

    assert sim.run_until(lambda s: False, max_time=10.0) is False
    assert sim.scheduler.now == 0.0


def test_watchdog_raises_on_a_zero_time_busy_loop() -> None:
    """A timeout stuck at the same virtual time raises instead of spinning."""

    class StuckConnection(FakeConnection):
        def __init__(self, scheduler: Scheduler) -> None:
            super().__init__()
            self.scheduler = scheduler

        def next_timeout(self) -> float | None:
            return self.scheduler.now

        def handle_timeout(self, now: float) -> None:
            self.handled.append(now)

    scheduler = Scheduler()
    client = StuckConnection(scheduler)
    sim = Simulation(
        client,
        FakeConnection(),
        SimLink(scheduler, random.Random(3), lambda data: None),
        SimLink(scheduler, random.Random(4), lambda data: None),
        scheduler,
    )

    with pytest.raises(RuntimeError, match="busy loop"):
        sim.run_until(lambda s: False, max_time=100.0)
    assert len(client.handled) == 1000


def test_per_instance_watchdog_and_drain_and_advance_to() -> None:
    """Per-instance watchdog_limit, advance_to, and drain_* bound events without globals."""
    client = FakeConnection(outgoing=(b"a", b"b"), events=("c1",))
    server = FakeConnection(events=("s1",))
    scheduler = Scheduler()
    sim = Simulation(
        client,
        server,
        SimLink(scheduler, random.Random(1), delay=0.1),
        SimLink(scheduler, random.Random(2), delay=0.1),
        scheduler,
        watchdog_limit=50,
        pace=True,
        timer_epsilon=1e-9,
    )

    assert sim.advance_to(0.5) is True
    assert sim.scheduler.now >= 0.5
    assert sim.drain_client_events() == ["c1"]
    assert sim.drain_client_events() == []
    assert sim.drain_server_events() == ["s1"]
    assert sim.drain_server_events() == []
    assert [d for d, _t in server.received] == [b"a", b"b"]


def test_from_hops_supports_four_hop_chain() -> None:
    """from_hops drives N>2 endpoints without copying the event loop."""
    scheduler = Scheduler()
    a, b, c = FakeConnection(outgoing=(b"m1",)), FakeConnection(), FakeConnection()
    l_ab = SimLink(scheduler, random.Random(1), delay=0.1)
    l_bc = SimLink(scheduler, random.Random(2), delay=0.1)
    l_ba = SimLink(scheduler, random.Random(3), delay=0.1)

    def deliver_b(data: bytes) -> None:
        b.receive_datagram(data, scheduler.now)
        b.outgoing.append(data + b"-fwd")

    l_ab.deliver = deliver_b
    l_bc.deliver = lambda data: c.receive_datagram(data, scheduler.now)
    sim = Simulation.from_hops([(a, l_ab), (b, l_bc), (c, l_ba)], scheduler)

    assert sim.run_until(lambda _s: bool(c.received), max_time=1.0) is True
    assert c.received == [(b"m1-fwd", pytest.approx(0.2))]
