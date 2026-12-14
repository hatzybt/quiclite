"""R5: tail loss (the FIN packet) fires PTO, doubles on repeats, then completes."""
from __future__ import annotations

import random

import pytest

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, HandshakeDone, StreamData
from quiclite.core.recovery.loss import K_GRANULARITY
from quiclite.wire.frames import StreamFrame, decode_frames
from quiclite.wire.header import FLAG_ONE_RTT, decode_packet
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

DELAY = 0.025
NBYTES = 20_000
MAX_TIME = 60.0


def _done(events: list[object]) -> bool:
    return any(isinstance(event, HandshakeDone) for event in events)


def _tail_dropper(state: dict[str, object]):
    """Drop the FIN datagram and everything the sender emits after it."""

    def drop(data: bytes, now: float) -> bytes | None:
        header, body = decode_packet(data)
        if header.flags == FLAG_ONE_RTT:
            try:
                frames = decode_frames(body)
            except Exception:  # noqa: BLE001 - encrypted noise is not a tail packet
                frames = []
            for frame in frames:
                if (
                    not state.get("seen")
                    and isinstance(frame, StreamFrame)
                    and frame.fin
                    and frame.offset + len(frame.data) == NBYTES
                ):
                    state["seen"] = True
                    state["active"] = True
                    state["fin_pn"] = header.pn
        return None if state["active"] else data

    return drop


def _received(events: list[object]) -> tuple[bytes, bool]:
    payload = bytearray()
    fin = False
    for event in events:
        if isinstance(event, StreamData):
            payload.extend(event.data)
            fin = fin or event.fin
    return bytes(payload), fin


def _make_pair(seed: int = 5) -> tuple[Simulation, _TimerNudge, _TimerNudge]:
    config = Config(encrypt=False, idle_timeout=30.0)
    client = _TimerNudge(Connection(True, config, random.Random(seed), 0.0))
    server = _TimerNudge(Connection(False, config, random.Random(seed + 1), 0.0))
    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler, random.Random(seed + 2), lambda data: None, delay=DELAY
    )
    link_sc = SimLink(
        scheduler, random.Random(seed + 3), lambda data: None, delay=DELAY
    )
    sim = Simulation(client, server, link_cs, link_sc, scheduler)
    return sim, client, server


def test_tail_loss_pto_interval_and_backoff_then_completes() -> None:
    sim, client, _server = _make_pair()
    assert sim.run_until(
        lambda s: _done(s.client_events) and _done(s.server_events), 5.0
    )

    payload = (bytes(range(256)) * (NBYTES // 256 + 1))[:NBYTES]
    stream_id = client.conn.open_stream()
    client.conn.send(stream_id, payload, fin=True)

    state: dict[str, object] = {"active": False, "fin_pn": None}
    sim.link_cs.filters.append(_tail_dropper(state))

    # Let every data packet except the FIN be delivered and acknowledged.
    assert sim.run_until(
        lambda s: bool(state["active"]), MAX_TIME
    )
    fin_pn = int(state["fin_pn"])
    assert sim.run_until(
        lambda s: s.client.conn.recovery.largest_acked >= fin_pn - 1
        and s.client.conn.recovery.loss_time is None,
        MAX_TIME,
    )

    recovery = client.conn.recovery
    base = (
        recovery.smoothed_rtt
        + max(4 * recovery._rtt.rttvar, K_GRANULARITY)
        + client.conn.config.max_ack_delay
    )
    last_send = recovery.last_ack_eliciting_time
    assert last_send is not None
    assert recovery.pto_count == 0
    assert recovery.next_timeout() == pytest.approx(last_send + base)

    # First PTO: two probes are dropped too, so the interval doubles.
    assert sim.run_until(lambda s: s.client.conn.recovery.pto_count >= 1, MAX_TIME)
    last_send = recovery.last_ack_eliciting_time
    assert last_send is not None
    assert recovery.next_timeout() == pytest.approx(last_send + 2 * base)

    # Second PTO: the next interval doubles again.
    assert sim.run_until(lambda s: s.client.conn.recovery.pto_count >= 2, MAX_TIME)
    last_send = recovery.last_ack_eliciting_time
    assert last_send is not None
    assert recovery.next_timeout() == pytest.approx(last_send + 4 * base)

    # Third PTO: still doubling.
    assert sim.run_until(lambda s: s.client.conn.recovery.pto_count >= 3, MAX_TIME)
    last_send = recovery.last_ack_eliciting_time
    assert last_send is not None
    assert recovery.next_timeout() == pytest.approx(last_send + 8 * base)

    # Stop blackholing the tail. A correct transport retransmits the lost FIN,
    # so the 20 KB must arrive byte-exact and the FIN must be reported.
    state["active"] = False
    assert sim.run_until(
        lambda s: (lambda data, fin: data == payload and fin)(*_received(s.server_events)),
        MAX_TIME,
    )
    data, fin = _received(sim.server_events)
    assert data == payload
    assert fin is True
