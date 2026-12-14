"""Close edge cases from the simulator: loss, packets after close, handshake close."""
from __future__ import annotations

import random

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, HandshakeDone
from quiclite.wire.frames import PingFrame, encode_frames
from quiclite.wire.header import FLAG_ONE_RTT, Header, encode_packet
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation

DELAY = 0.025
MAX_TIME = 120.0


def make_pair(seed: int = 1, loss: float = 0.0) -> Simulation:
    """Two plaintext connections on a lossy simulated link (no real sockets)."""
    config = Config(encrypt=False, idle_timeout=5.0)
    client = Connection(True, config, random.Random(seed), 0.0)
    server = Connection(False, config, random.Random(seed + 100), 0.0)
    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler, random.Random(seed + 1), lambda data: None, delay=DELAY, loss=loss
    )
    link_sc = SimLink(
        scheduler, random.Random(seed + 2), lambda data: None, delay=DELAY, loss=loss
    )
    return Simulation(client, server, link_cs, link_sc, scheduler)


def has_event(events: list[object], kind: type) -> bool:
    return any(isinstance(event, kind) for event in events)


def test_close_during_20_percent_loss_ends_closed_or_idle() -> None:
    sim = make_pair(seed=7, loss=0.2)

    connected = sim.run_until(
        lambda s: has_event(s.client_events, HandshakeDone)
        and has_event(s.server_events, HandshakeDone),
        MAX_TIME,
    )
    assert connected, "handshake did not finish at 20 % loss"

    sim.client.close(0, "bye")

    # A lost CONNECTION_CLOSE cannot be retransmitted (the sender is already
    # closed), so the server may learn about it only through its idle timer.
    finished = sim.run_until(lambda s: s.server.closed, MAX_TIME)
    assert finished, "server neither closed nor idle-timed-out"
    assert sim.client.closed
    # The sans-I/O spec emits Closed only on the receiving side; the io/ API
    # synthesises the local Closed event for the closing app (api.py).
    assert has_event(sim.server_events, Closed)


def test_packets_arriving_after_close_are_ignored() -> None:
    sim = make_pair(seed=3)
    assert sim.run_until(
        lambda s: has_event(s.client_events, HandshakeDone), MAX_TIME
    )

    sim.client.close(0, "done")
    assert sim.run_until(lambda s: s.client.closed, MAX_TIME)

    before = dict(sim.client.stats)
    stale = encode_packet(
        Header(flags=FLAG_ONE_RTT, cid=sim.client.cid, pn=9999),
        encode_frames([PingFrame()]),
    )
    sim.client.receive_datagram(stale, sim.scheduler.now)

    assert sim.client.stats == before
    assert sim.client.datagrams_to_send(sim.scheduler.now) == []


def test_close_during_handshake_gives_closed_without_hang() -> None:
    sim = make_pair(seed=11)

    sim.client.close(0, "cancel")
    finished = sim.run_until(lambda s: s.client.closed and s.server.closed, 10.0)

    assert finished, "closing during the handshake hung"
    assert has_event(sim.server_events, Closed)
    assert not has_event(sim.client_events, HandshakeDone)
