"""R7: a blackhole (100 % loss) in the middle of a transfer, and a permanent blackhole.

docs/spec/04-test-catalog.md row R7 asks for two things:

a. lose EVERY datagram for 5 virtual seconds in the middle of a transfer, then restore the
   link: the transfer must still finish byte-exact (recovery probes keep the connection
   alive and the retransmitted STREAM bytes fill the same offsets);
b. lose everything forever: both sides must end in ``Closed`` (idle timeout) and the
   simulator must not spin - the test counts simulation steps to prove there is no busy
   loop.
"""
from __future__ import annotations

import random

import pytest

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, HandshakeDone, StreamData
from quiclite.wire.errors import ERR_IDLE_TIMEOUT
from tools.sim.clock import Scheduler
from tools.sim.link import Filter, SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

DELAY = 0.025
BLACKHOLE = 5.0  # seconds of 100 % loss in scenario (a)
STREAMS = 2
NBYTES = 60_000
# A blackhole pushes the PTO backoff up to the 64 s cap, which is longer than the default
# 30 s idle timeout, so leave slack (same reason tests/sim/test_r3_bulk.py raises it).
IDLE_TIMEOUT = 300.0
MAX_TIME = 300.0
# Scenario (b): a short idle timeout so the idle timer, not the PTO backoff, decides.
BLACKHOLE_IDLE_TIMEOUT = 5.0
BLACKHOLE_MAX_TIME = 300.0
# A busy loop would hit thousands of steps; a healthy run needs only a handful.
MAX_STEPS = 5000
SEEDS = range(4)


class Blackhole:
    """A link filter that drops every datagram inside a time window and counts them."""

    def __init__(self, start: float = 0.0, end: float | None = None) -> None:
        self.start = start
        self.end = end  # None means "never restore"
        self.dropped = 0

    def __call__(self, data: bytes, now: float) -> bytes | None:
        if now >= self.start and (self.end is None or now < self.end):
            self.dropped += 1
            return None
        return data


class StepCounter:
    """A Simulation invariant that counts how many steps the runner took."""

    def __init__(self) -> None:
        self.steps = 0

    def __call__(self, sim: Simulation) -> None:
        self.steps += 1


def _handshake_done(events: list[object]) -> bool:
    return any(isinstance(event, HandshakeDone) for event in events)


def _closed(events: list[object]) -> Closed | None:
    """The first ``Closed`` event in ``events``, or None."""
    return next((event for event in events if isinstance(event, Closed)), None)


def _payloads(seed: int) -> dict[int, bytes]:
    rng = random.Random(seed)
    return {stream_id: rng.randbytes(NBYTES) for stream_id in range(0, STREAMS * 4, 4)}


def _pair(
    seed: int, config: Config, filter_cs: Filter, filter_sc: Filter
) -> tuple[Simulation, _TimerNudge, _TimerNudge, Scheduler, StepCounter]:
    """Two connections on an encrypted simulated link with one filter per direction."""
    client = _TimerNudge(Connection(True, config, random.Random(seed * 8 + 1), 0.0))
    server = _TimerNudge(Connection(False, config, random.Random(seed * 8 + 2), 0.0))
    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler, random.Random(seed * 8 + 3), lambda data: None, delay=DELAY
    )
    link_sc = SimLink(
        scheduler, random.Random(seed * 8 + 4), lambda data: None, delay=DELAY
    )
    link_cs.filters.append(filter_cs)
    link_sc.filters.append(filter_sc)
    sim = Simulation(client, server, link_cs, link_sc, scheduler)
    counter = StepCounter()
    sim.invariants.append(counter)
    return sim, client, server, scheduler, counter


def _transfer_after_blackhole(seed: int) -> tuple[bool, float, dict[int, bytes], int]:
    """Scenario (a): handshake, send data, blackhole for 5 s in the middle, then restore."""
    config = Config(encrypt=False, idle_timeout=IDLE_TIMEOUT)
    # start=inf: drop nothing until the transfer is running (the window is set below).
    client_side = Blackhole(start=float("inf"))
    server_side = Blackhole(start=float("inf"))
    sim, client, server, scheduler, _counter = _pair(
        seed, config, client_side, server_side
    )

    if not sim.run_until(
        lambda s: _handshake_done(s.client_events) and _handshake_done(s.server_events),
        5.0,
    ):
        return False, scheduler.now, {}, 0

    payloads = _payloads(seed)
    stream_ids = [client.conn.open_stream() for _stream in payloads]
    for stream_id, payload in zip(stream_ids, payloads.values(), strict=True):
        client.conn.send(stream_id, payload, fin=True)

    # Let a few packets through, then blackhole both directions for 5 virtual seconds.
    start = scheduler.now + 5 * DELAY
    client_side.start = server_side.start = start
    client_side.end = server_side.end = start + BLACKHOLE

    received: dict[int, bytearray] = {stream_id: bytearray() for stream_id in stream_ids}
    finished: set[int] = set()
    processed = 0

    def done(s: Simulation) -> bool:
        nonlocal processed
        for event in s.server_events[processed:]:
            if isinstance(event, StreamData):
                received.setdefault(event.stream_id, bytearray()).extend(event.data)
                if event.fin:
                    finished.add(event.stream_id)
        processed = len(s.server_events)
        return finished == set(stream_ids)

    ok = sim.run_until(done, MAX_TIME)
    done(sim)  # drain what arrived with the last delivery
    result = {stream_id: bytes(received[stream_id]) for stream_id in stream_ids}
    return ok, scheduler.now, result, client_side.dropped + server_side.dropped


@pytest.mark.parametrize("seed", SEEDS)
def test_r7_transfer_survives_five_second_blackhole(seed: int) -> None:
    """100 % loss for 5 s in the middle of a transfer, then restore: data still arrives."""
    ok, elapsed, received, dropped = _transfer_after_blackhole(seed)

    assert dropped > 0, f"seed {seed}: the blackhole did not drop anything"
    assert ok is True, f"seed {seed}: transfer did not finish within {MAX_TIME} s"
    assert elapsed > BLACKHOLE, f"seed {seed}: finished before the blackhole ended"
    for stream_id, expected in _payloads(seed).items():
        assert received[stream_id] == expected


def _permanent_blackhole(
    seed: int,
) -> tuple[Closed | None, Closed | None, float, int, int]:
    """Scenario (b): every datagram is lost forever.

    Returns (client close, server close, virtual time, simulation steps, dropped datagrams).
    """
    config = Config(encrypt=False, idle_timeout=BLACKHOLE_IDLE_TIMEOUT)
    blackhole_cs = Blackhole()  # start=0, end=None: never restored
    blackhole_sc = Blackhole()
    sim, client, server, scheduler, counter = _pair(
        seed, config, blackhole_cs, blackhole_sc
    )
    client.conn.send(client.conn.open_stream(), b"x" * 100, fin=True)

    sim.run_until(
        lambda s: _closed(s.client_events) is not None
        and _closed(s.server_events) is not None,
        BLACKHOLE_MAX_TIME,
    )
    return (
        _closed(sim.client_events),
        _closed(sim.server_events),
        scheduler.now,
        counter.steps,
        blackhole_cs.dropped + blackhole_sc.dropped,
    )


@pytest.mark.parametrize("seed", SEEDS)
def test_r7_permanent_blackhole_ends_in_idle_timeout_without_busy_loop(seed: int) -> None:
    """With 100 % loss forever both sides idle out, and the simulator keeps stepping slowly."""
    client_close, server_close, elapsed, steps, dropped = _permanent_blackhole(seed)

    assert dropped > 0, f"seed {seed}: the blackhole did not drop anything"
    assert client_close is not None, f"seed {seed}: client never closed"
    assert server_close is not None, f"seed {seed}: server never closed"
    # A blackhole must not look like a protocol error: both sides time out, nothing is sent.
    for close in (client_close, server_close):
        assert close.error_code == ERR_IDLE_TIMEOUT, f"seed {seed}: {close}"
        assert close.reason == "idle timeout", f"seed {seed}: {close}"
    # The idle timeout is 5 s; the PTO backoff may push the last probe a little past it.
    assert BLACKHOLE_IDLE_TIMEOUT <= elapsed <= BLACKHOLE_MAX_TIME, elapsed
    # A busy loop would count hundreds of thousands of steps at the same virtual time.
    assert steps < MAX_STEPS, f"seed {seed}: {steps} simulation steps looks like a busy loop"


def test_r7_post_handshake_permanent_blackhole_idles_out() -> None:
    """AUD-06 / ADR 0012: established 50 ms RTT connection idles out near 30 s, not forever."""
    config = Config(encrypt=True, idle_timeout=30.0)
    client_side = Blackhole(start=float("inf"))
    server_side = Blackhole(start=float("inf"))
    sim, client, _server, scheduler, counter = _pair(7, config, client_side, server_side)

    sid = client.conn.open_stream()
    client.conn.send(sid, b"hello", fin=False)
    assert sim.run_until(
        lambda s: any(isinstance(e, StreamData) for e in s.server_events)
        and client.conn.recovery.smoothed_rtt < 0.1,
        5.0,
    )

    blackhole_start = scheduler.now
    client_side.start = server_side.start = blackhole_start
    client.conn.send(sid, b"lost-forever", fin=True)

    closed_both = sim.run_until(
        lambda s: _closed(s.client_events) is not None and _closed(s.server_events) is not None,
        120.0,
    )
    assert closed_both is True
    client_close = _closed(sim.client_events)
    server_close = _closed(sim.server_events)
    assert client_close == Closed(ERR_IDLE_TIMEOUT, "idle timeout")
    assert server_close == Closed(ERR_IDLE_TIMEOUT, "idle timeout")
    assert blackhole_start + 29.0 <= scheduler.now <= blackhole_start + 35.0
    assert counter.steps < MAX_STEPS
