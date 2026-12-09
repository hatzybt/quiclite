"""Timer tests for Connection: next_timeout and handle_timeout (task A-W2-05)."""

from __future__ import annotations

import random

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config
from quiclite.wire.errors import ERR_IDLE_TIMEOUT
from quiclite.wire.frames import decode_frames, is_ack_eliciting
from quiclite.wire.header import decode_packet


def _conn(config: Config | None = None) -> Connection:
    if config is None:
        config = Config(encrypt=False)
    return Connection(is_client=True, config=config, rng=random.Random(1), now=0.0)


def test_pto_timeout_sets_probe_needed_and_sends_probes() -> None:
    conn = _conn()
    conn.datagrams_to_send(0.0)  # the ClientHello is ack-eliciting and now in flight

    deadline = conn.next_timeout()
    assert deadline is not None
    conn.handle_timeout(deadline)

    assert conn.recovery.probe_needed is True
    probes = conn.datagrams_to_send(deadline)
    assert len(probes) == 2
    for datagram in probes:
        _, body = decode_packet(datagram)
        assert any(is_ack_eliciting(frame) for frame in decode_frames(body))
    assert conn.recovery.probe_needed is False


def test_idle_timeout_closes_once_at_deadline() -> None:
    conn = _conn(config=Config(encrypt=False, idle_timeout=1.0))
    assert conn.next_timeout() == 1.0

    conn.handle_timeout(0.999)  # not yet: the connection stays open
    assert conn.closed is False

    conn.handle_timeout(1.0)  # the idle deadline is reached
    assert conn.closed is True
    assert conn.next_event() == Closed(ERR_IDLE_TIMEOUT, "idle timeout")
    assert conn.next_event() is None

    conn.handle_timeout(2.0)  # a closed connection ignores further timeouts
    assert conn.next_event() is None


def test_next_timeout_is_none_after_close() -> None:
    conn = _conn()
    conn.close(0, "bye")
    conn.datagrams_to_send(1.0)
    assert conn.closed is True

    assert conn.next_timeout() is None
    conn.handle_timeout(2.0)
    assert conn.next_event() is None
