"""R6: the encrypted handshake survives a lost first datagram (owner D, task D-W4-01).

Two separate scenarios are covered with 20 seeds each:

* the client's first datagram (ClientHello) is dropped;
* the server's first reply (ServerHello) is dropped.

Both sides must emit HandshakeDone. Recovery needs roughly one PTO, so the
3-second budget also proves that the handshake never hangs.
"""
from __future__ import annotations

import random

import pytest

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, HandshakeDone
from tools.sim.clock import Scheduler
from tools.sim.link import Filter, SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

DELAY = 0.025
MAX_TIME = 3.0
SEEDS = range(20)


def _drop_first() -> tuple[Filter, list[float]]:
    """Return a link filter that drops exactly one datagram and records its time."""
    dropped_at: list[float] = []

    def drop(data: bytes, now: float) -> bytes | None:
        if not dropped_at:
            dropped_at.append(now)
            return None
        return data

    return drop, dropped_at


def _handshake_done(events: list[object]) -> bool:
    return any(isinstance(event, HandshakeDone) for event in events)


def _run_handshake(seed: int, lossy_side: str) -> tuple[bool, float, list[float]]:
    config = Config()  # encrypted by default
    client = _TimerNudge(Connection(True, config, random.Random(seed * 8 + 1), 0.0))
    server = _TimerNudge(Connection(False, config, random.Random(seed * 8 + 2), 0.0))

    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler, random.Random(seed * 8 + 3), lambda data: None, delay=DELAY
    )
    link_sc = SimLink(
        scheduler, random.Random(seed * 8 + 4), lambda data: None, delay=DELAY
    )

    drop, dropped_at = _drop_first()
    if lossy_side == "client datagram":
        link_cs.filters.append(drop)
    elif lossy_side == "server reply":
        link_sc.filters.append(drop)
    else:
        raise AssertionError(f"unknown lossy side: {lossy_side}")

    sim = Simulation(client, server, link_cs, link_sc, scheduler)
    completed = sim.run_until(
        lambda s: _handshake_done(s.client_events) and _handshake_done(s.server_events),
        MAX_TIME,
    )
    return completed, scheduler.now, dropped_at


@pytest.mark.parametrize("lossy_side", ["client datagram", "server reply"])
@pytest.mark.parametrize("seed", SEEDS)
def test_r6_handshake_recovers_after_one_lost_datagram(seed: int, lossy_side: str) -> None:
    completed, elapsed, dropped_at = _run_handshake(seed, lossy_side)

    assert len(dropped_at) == 1, f"seed {seed}: expected exactly one dropped datagram"
    assert completed is True, f"seed {seed}: handshake did not finish within 3 s"
    assert elapsed > 0.5, f"seed {seed}: handshake finished suspiciously early"
    assert elapsed <= MAX_TIME, f"seed {seed}: handshake took {elapsed:.3f} s"
