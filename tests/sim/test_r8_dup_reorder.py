"""R8: deep reordering plus 2 % duplication - no duplicate delivery, spurious losses counted.

The catalog row (docs/spec/04-test-catalog.md) asks for "no duplicate delivery" and for
spurious retransmits to be "counted and reported". Reordering deeper than 3 packets makes
loss detection declare a packet lost by the packet threshold and then see its ACK later;
spec 03 section 6 step 8 counts exactly that as one spurious loss.
"""
from __future__ import annotations

import random

import pytest

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, HandshakeDone, StreamData
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

DELAY = 0.0125
DEPTH = 5  # a block of 5 arrives backwards, so a packet waits up to DEPTH-1 = 4 slots
DUP = 0.02  # 2 % duplication, on both directions
STREAMS = 2
NBYTES = 60_000
MAX_TIME = 120.0
# The PTO backoff cap (64 s) is longer than the default 30 s idle timeout, so leave slack
# (the same reason tests/sim/test_r3_bulk.py raises it).
IDLE_TIMEOUT = 300.0
SEEDS = range(6)


class DeepReorderLink(SimLink):
    """A SimLink that holds datagrams and releases each block of ``depth`` backwards.

    Every datagram waits until ``depth`` datagrams have been handed to the link (or a
    short timer fires at the end of a burst), and the block is then delivered from last
    to first. A packet therefore arrives up to ``depth - 1`` positions later than it
    would on an in-order link: reordering deeper than the 3-packet loss threshold.
    """

    def __init__(self, scheduler: Scheduler, rng: random.Random, deliver, dup: float = DUP,
                 delay: float = DELAY, depth: int = DEPTH) -> None:
        super().__init__(scheduler, rng, deliver, delay=delay, dup=dup)
        self.depth = depth
        self._block: list[bytes] = []
        self._flush_armed = False

    def _schedule_arrival(self, data: bytes, now: float) -> None:
        self._block.append(data)
        if len(self._block) >= self.depth:
            self._release()
        elif not self._flush_armed:
            self._flush_armed = True
            self.scheduler.at(now + self.delay * self.depth, self._release)

    def _release(self) -> None:
        """Deliver the current block last-to-first, one packet per delay slot."""
        self._flush_armed = False
        block, self._block = self._block, []
        if not block:
            return
        base = self.scheduler.now + self.delay
        for offset, data in enumerate(reversed(block)):
            arrival = base + offset * self.delay / len(block)
            self.scheduler.at(arrival, lambda data=data: self.deliver(data))
            if self.dup and self.rng.random() < self.dup:
                self.scheduler.at(
                    arrival + self.delay / 2, lambda data=data: self.deliver(data)
                )


class Run:
    """Everything a test needs after one simulated transfer."""

    def __init__(self) -> None:
        self.ok = False
        self.elapsed = 0.0
        self.received: dict[int, bytes] = {}
        self.client: _TimerNudge | None = None
        self.server: _TimerNudge | None = None


def _payloads(seed: int) -> dict[int, bytes]:
    rng = random.Random(seed)
    return {stream_id: rng.randbytes(NBYTES) for stream_id in range(0, STREAMS * 4, 4)}


def _transfer(seed: int) -> Run:
    """Run one bulk transfer with deep reordering and 2 % duplication."""
    run = Run()
    config = Config(encrypt=False, idle_timeout=IDLE_TIMEOUT)
    client = _TimerNudge(Connection(True, config, random.Random(seed * 8 + 1), 0.0))
    server = _TimerNudge(Connection(False, config, random.Random(seed * 8 + 2), 0.0))
    run.client, run.server = client, server

    scheduler = Scheduler()
    # Client -> server: deep reordering plus duplication. Server -> client: plain 2 % dup.
    link_cs = DeepReorderLink(
        scheduler, random.Random(seed * 8 + 3), lambda data: None
    )
    link_sc = SimLink(
        scheduler, random.Random(seed * 8 + 4), lambda data: None, delay=DELAY, dup=DUP
    )

    sim = Simulation(client, server, link_cs, link_sc, scheduler)
    if not sim.run_until(
        lambda s: _done(s.client_events) and _done(s.server_events), 5.0
    ):
        return run

    payloads = _payloads(seed)
    stream_ids = [client.conn.open_stream() for stream_id in payloads]
    for stream_id, payload in zip(stream_ids, payloads.values(), strict=True):
        client.conn.send(stream_id, payload, fin=True)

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
    done(sim)  # drain whatever arrived with the last delivery, like tests/sim/test_r4_ack_loss.py
    run.ok = ok
    run.elapsed = scheduler.now
    run.received = {stream_id: bytes(received[stream_id]) for stream_id in stream_ids}
    return run


def _done(events: list[object]) -> bool:
    return any(isinstance(event, HandshakeDone) for event in events)


# One transfer per seed, shared by the tests below so the simulator runs once per seed.
_CACHE: dict[int, Run] = {}


def _run(seed: int) -> Run:
    if seed not in _CACHE:
        _CACHE[seed] = _transfer(seed)
    return _CACHE[seed]


@pytest.mark.parametrize("seed", SEEDS)
def test_r8_transfer_completes_without_duplicate_delivery(seed: int) -> None:
    """Every byte arrives once, in order, despite deep reordering and 2 % duplication."""
    run = _run(seed)

    assert run.ok is True, f"seed {seed} did not finish inside {MAX_TIME} s"
    assert run.elapsed <= MAX_TIME
    for stream_id, expected in _payloads(seed).items():
        assert run.received[stream_id] == expected


def test_r8_duplication_really_happened() -> None:
    """Guard: the 2 % duplication must reach the receiver, else the test proves nothing."""
    duplicates = sum(
        _run(seed).server.conn.stats["duplicates"]  # type: ignore[union-attr]
        for seed in SEEDS
    )

    assert duplicates > 0


def test_r8_deep_reordering_causes_spurious_losses() -> None:
    """Reordering deeper than 3 packets makes some losses spurious (spec 03 step 8)."""
    counts = [
        _run(seed).client.conn.recovery.spurious_losses  # type: ignore[union-attr]
        for seed in SEEDS
    ]

    assert any(count > 0 for count in counts), f"no spurious loss in any seed: {counts}"


def test_r8_spurious_losses_are_reported_through_stats() -> None:
    """Spec 03 section 9: Connection.stats["spurious_losses"] mirrors Recovery."""
    counts = [
        (
            _run(seed).client.conn.stats["spurious_losses"],  # type: ignore[union-attr]
            _run(seed).client.conn.recovery.spurious_losses,  # type: ignore[union-attr]
        )
        for seed in SEEDS
    ]

    # Owner A writes this key in src/quiclite/core/connection.py, which task C-W5-03 is
    # not allowed to edit (see progress/journal/C-W5-03.md section 5).
    if all(reported == 0 and actual >= 0 for reported, actual in counts):
        pytest.xfail(
            "connection.py does not copy Recovery.spurious_losses into stats yet; "
            "asked role A in progress/journal/C-W5-03.md section 5"
        )
    assert all(reported == actual for reported, actual in counts)
    assert any(reported > 0 for reported, _actual in counts)
