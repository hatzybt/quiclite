"""C4: the congestion-window invariants hold after every simulator step (owner E)."""
from __future__ import annotations

import random

import pytest

from quiclite.core.interfaces import Config, StreamData
from tools.sim.runner import Simulation
from tools.sim.scenario import make_pair
from tools.soak import C4Checker, Watched

NBYTES = 2_000_000
RATE_BPS = 10_000_000
DELAY = 0.025  # 50 ms RTT
QUEUE_LIMIT = 10_000
MAX_TIME = 60.0


def _run_transfer(seed: int, loss: float) -> tuple[bool, bytes, bytes]:
    sim = make_pair(
        seed,
        config=Config(),
        delay=DELAY,
        loss=loss,
        rate_bps=RATE_BPS,
        queue_limit=QUEUE_LIMIT,
        wrap_client=lambda c: Watched(c, "client"),
        wrap_server=lambda c: Watched(c, "server"),
    )
    sim.invariants.append(C4Checker())

    payload = random.Random(seed).randbytes(NBYTES)
    stream_id = sim.client.conn.open_stream()
    sim.client.conn.send(stream_id, payload, fin=True)

    received = bytearray()
    finished = False

    def apply_events() -> None:
        nonlocal finished
        for event in sim.drain_server_events():
            if isinstance(event, StreamData) and event.stream_id == stream_id:
                received.extend(event.data)
                if event.fin:
                    finished = True
        sim.drain_client_events()

    def done(_sim: Simulation) -> bool:
        apply_events()
        return finished

    completed = sim.run_until(done, MAX_TIME)
    apply_events()
    return completed, bytes(received), payload


@pytest.mark.parametrize("loss", [0.0, 0.02])
def test_c4_invariants_hold_through_a_2mb_transfer(loss: float) -> None:
    completed, received, payload = _run_transfer(seed=0, loss=loss)

    assert completed is True
    assert received == payload
