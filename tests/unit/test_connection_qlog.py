"""qlog completeness tests (owner A, task A-W6-01).

Spec 02 (see docs/spec/02-contracts.md, section "qlog") lists eight event names and
the exact ``data`` keys each one carries. This module runs one small encrypted
transfer over the simulator with 5 % link loss, adds one corrupted datagram (the
only way an ``auth_failure`` can happen) and one close, then checks the whole
table against what the two Connections really wrote.
"""
from __future__ import annotations

import random
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData
from tools.sim import runner as sim_runner
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

LOSS = 0.05  # the loss rate the task asks for
DELAY = 0.025
PAYLOAD_BYTES = 60_000  # about 50 sealed packets, so a few packets really get lost
MAX_TIME = 60.0
WATCHDOG_LIMIT = 1_000_000

# docs/spec/02-contracts.md, section "qlog": name -> the exact data keys.
EVENT_KEYS: dict[str, set[str]] = {
    "packet_sent": {"pn", "size", "ack_eliciting", "frames", "stream_ids"},
    "packet_received": {"pn", "size"},
    "packet_lost": {"pn", "reason"},
    "metrics": {"cwnd", "ssthresh", "smoothed_rtt", "bytes_in_flight"},
    "stream_data": {"stream_id", "nbytes", "fin"},
    "key_installed": set(),
    "auth_failure": {"pn"},
    "connection_closed": {"error_code", "reason"},
}


def _build(seed: int) -> tuple[Simulation, Scheduler, list[dict[str, Any]], list[dict[str, Any]]]:
    """Two encrypted Connections over two lossy links, with separate qlogs."""
    config = Config(encrypt=True)
    client_qlog: list[dict[str, Any]] = []
    server_qlog: list[dict[str, Any]] = []
    client = _TimerNudge(
        Connection(True, config, random.Random(seed * 8 + 1), 0.0, client_qlog.append)
    )
    server = _TimerNudge(
        Connection(False, config, random.Random(seed * 8 + 2), 0.0, server_qlog.append)
    )
    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler, random.Random(seed * 8 + 3), lambda data: None, delay=DELAY, loss=LOSS
    )
    link_sc = SimLink(
        scheduler, random.Random(seed * 8 + 4), lambda data: None, delay=DELAY, loss=LOSS
    )
    return (
        Simulation(client, server, link_cs, link_sc, scheduler),
        scheduler,
        client_qlog,
        server_qlog,
    )


def _run_with_loss(
    seed: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Scheduler, Simulation]:
    """Run the 5 % loss transfer, corrupt one packet, then close the client."""
    sim, scheduler, client_qlog, server_qlog = _build(seed)
    client = sim.client
    server = sim.server
    assert isinstance(client, _TimerNudge) and isinstance(server, _TimerNudge)

    stream_id = client.conn.open_stream()
    client.conn.send(stream_id, random.Random(seed).randbytes(PAYLOAD_BYTES), fin=True)

    def transfer_done(sim_obj: Simulation) -> bool:
        for event in sim_obj.server_events:
            if isinstance(event, StreamData) and event.stream_id == stream_id and event.fin:
                return True
        return False

    old_watchdog = sim_runner.WATCHDOG_LIMIT
    sim_runner.WATCHDOG_LIMIT = WATCHDOG_LIMIT
    try:
        sim.run_until(transfer_done, MAX_TIME)

        # Everything below must happen right away: the server closes itself after
        # ``idle_timeout`` (30 s by default) and would then ignore new datagrams.
        now = scheduler.now
        # 1. auth_failure: only a broken AEAD tag can produce it, never a plain drop.
        corrupt_id = client.conn.open_stream()
        client.conn.send(corrupt_id, b"corrupt me", fin=False)
        sealed = client.conn.datagrams_to_send(now)[0]
        broken = sealed[:-1] + bytes([sealed[-1] ^ 0x01])
        server.conn.receive_datagram(broken, now)

        # 2. connection_closed: a graceful close reaches the peer as a CLOSE frame.
        assert not server.conn.closed, "the server timed out before the close was sent"
        client.conn.close(0, "bye")
        for datagram in client.conn.datagrams_to_send(now):
            server.conn.receive_datagram(datagram, now)
    finally:
        sim_runner.WATCHDOG_LIMIT = old_watchdog

    return client_qlog, server_qlog, scheduler, sim


def test_every_qlog_event_name_is_emitted_with_the_listed_keys() -> None:
    """Every name in the spec table appears, and every event has t, name, data."""
    client_qlog, server_qlog, _scheduler, _sim = _run_with_loss(seed=7)
    events = [*client_qlog, *server_qlog]

    # 1. Shape: three keys on every line, as spec 02 requires.
    for event in events:
        assert set(event) == {"t", "name", "data"}, event
        assert isinstance(event["name"], str)
        assert isinstance(event["t"], (int, float))
        assert isinstance(event["data"], dict)

    # 2. Every listed name was emitted at least once, with no unknown names.
    seen = {event["name"] for event in events}
    missing = set(EVENT_KEYS) - seen
    unknown = seen - set(EVENT_KEYS)
    assert seen == set(EVENT_KEYS), f"missing={missing} unknown={unknown}"

    # 3. Every event carries exactly the data keys the table lists.
    for event in events:
        assert set(event["data"]) == EVENT_KEYS[event["name"]], event

    # 4. packet_lost only uses the two reasons from the table.
    reasons = {event["data"]["reason"] for event in events if event["name"] == "packet_lost"}
    assert reasons
    assert reasons <= {"packet_threshold", "time_threshold"}, reasons


def test_packet_lost_is_logged_for_both_loss_detectors() -> None:
    """The reason matches the loss detector's own condition (spec 03 section 6)."""
    conn = Connection(True, Config(), random.Random(1), 0.0)
    conn.recovery.largest_acked = 9
    assert conn._loss_reason(0) == "packet_threshold"  # 3 or more newer packets acked
    assert conn._loss_reason(6) == "packet_threshold"
    assert conn._loss_reason(7) == "time_threshold"  # only 2 newer packets: time threshold
    assert conn._loss_reason(9) == "time_threshold"
