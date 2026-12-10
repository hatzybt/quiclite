"""C4: the congestion-window invariants hold after every simulator step (owner E)."""
from __future__ import annotations

import random

import pytest

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData
from tools.sim import runner as sim_runner
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

NBYTES = 2_000_000
RATE_BPS = 10_000_000
DELAY = 0.025  # 50 ms RTT
QUEUE_LIMIT = 10_000
MAX_TIME = 60.0


def _run_transfer(seed: int, loss: float) -> tuple[bool, bytes, bytes]:
    config = Config()
    client = _TimerNudge(Connection(True, config, random.Random(seed * 8 + 1), 0.0))
    server = _TimerNudge(Connection(False, config, random.Random(seed * 8 + 2), 0.0))

    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler,
        random.Random(seed * 8 + 3),
        lambda data: None,
        delay=DELAY,
        loss=loss,
        rate_bps=RATE_BPS,
        queue_limit=QUEUE_LIMIT,
    )
    link_sc = SimLink(
        scheduler,
        random.Random(seed * 8 + 4),
        lambda data: None,
        delay=DELAY,
        loss=loss,
        rate_bps=RATE_BPS,
        queue_limit=QUEUE_LIMIT,
    )
    sim = Simulation(client, server, link_cs, link_sc, scheduler)

    def check_c4(simulation: Simulation) -> None:
        for name, side in (("client", simulation.client), ("server", simulation.server)):
            recovery = side.conn.recovery  # type: ignore[attr-defined]
            assert recovery.bytes_in_flight <= recovery.cwnd + 1200, (
                f"seed {seed} loss {loss} {name}: "
                f"bytes_in_flight={recovery.bytes_in_flight} cwnd={recovery.cwnd}"
            )
            assert recovery.cwnd >= 2400, (
                f"seed {seed} loss {loss} {name}: cwnd={recovery.cwnd}"
            )

    sim.invariants.append(check_c4)

    payload = random.Random(seed).randbytes(NBYTES)
    stream_id = client.conn.open_stream()
    client.conn.send(stream_id, payload, fin=True)

    received = bytearray()
    finished = False
    processed = 0

    def apply_events() -> None:
        nonlocal processed, finished
        while processed < len(sim.server_events):
            event = sim.server_events[processed]
            processed += 1
            if isinstance(event, StreamData) and event.stream_id == stream_id:
                received.extend(event.data)
                if event.fin:
                    finished = True

    def done(_sim: Simulation) -> bool:
        apply_events()
        return finished

    old_watchdog = sim_runner.WATCHDOG_LIMIT
    sim_runner.WATCHDOG_LIMIT = 1_000_000
    try:
        completed = sim.run_until(done, MAX_TIME)
    finally:
        sim_runner.WATCHDOG_LIMIT = old_watchdog
    apply_events()
    return completed, bytes(received), payload


@pytest.mark.parametrize("loss", [0.0, 0.02])
def test_c4_invariants_hold_through_a_2mb_transfer(loss: float) -> None:
    completed, received, payload = _run_transfer(seed=0, loss=loss)

    assert completed is True
    assert received == payload
