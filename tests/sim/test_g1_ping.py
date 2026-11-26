"""G1: two real Connection stubs exchange a PING over the virtual simulator."""

from __future__ import annotations

import random

import pytest

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_g1_ping_exchange(seed: int) -> None:
    """Both sides count a PING within one virtual second, for three seeds."""
    scheduler = Scheduler()
    client = Connection(
        is_client=True, config=Config(), rng=random.Random(seed), now=scheduler.now
    )
    server = Connection(
        is_client=False, config=Config(), rng=random.Random(seed), now=scheduler.now
    )
    link_cs = SimLink(scheduler, random.Random(seed), lambda data: None, delay=0.025, loss=0.0)
    link_sc = SimLink(scheduler, random.Random(seed + 1000), lambda data: None, delay=0.025)
    sim = Simulation(client, server, link_cs, link_sc, scheduler)

    def both_got_ping(_sim: Simulation) -> bool:
        return client.stats["pings_received"] >= 1 and server.stats["pings_received"] >= 1

    assert sim.run_until(both_got_ping, max_time=1.0) is True
    assert client.stats["pings_received"] >= 1
    assert server.stats["pings_received"] >= 1
