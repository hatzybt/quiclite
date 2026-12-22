"""Sending is gated by the NewReno congestion window (owner A, task A-W4-01)."""
from __future__ import annotations

import random
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config
from quiclite.wire.frames import AckFrame, StreamFrame, decode_frames, encode_frames
from quiclite.wire.header import FLAG_ONE_RTT, Header, decode_packet, encode_packet


class _NoHandshake:
    """Minimal Handshake stand-in so cwnd tests send STREAM data starting at pn=0."""

    keys = object()  # only compared with None when Config.encrypt is False
    done = True

    def start(self) -> list[Any]:
        return []

    def on_crypto(self, frame: Any) -> list[Any]:
        return []

    def on_one_rtt_received(self) -> None:
        return None

    def has_pending(self) -> bool:
        return False

    def pop_crypto(self, max_bytes: int) -> list[Any]:
        return []

    def on_frames_lost(self, frames: Any) -> None:
        return None

    def probe_frames(self) -> list[Any]:
        return []

    def take_key_installed(self) -> bool:
        return False

    def take_done(self) -> bool:
        return False


def _client(qlog: list[dict[str, Any]] | None = None) -> Connection:
    client = Connection(True, Config(encrypt=False), random.Random(1), 0.0, qlog)
    client.handshake = _NoHandshake()  # type: ignore[assignment]
    return client


def _stream_packets(datagrams: list[bytes]) -> list[bytes]:
    """Only the datagrams that carry STREAM data."""
    packets = []
    for datagram in datagrams:
        _header, body = decode_packet(datagram)
        if any(isinstance(frame, StreamFrame) for frame in decode_frames(body)):
            packets.append(datagram)
    return packets


def _fill_window(client: Connection, now: float) -> list[bytes]:
    client.send(client.open_stream(), b"x" * 1_000_000)
    return client.datagrams_to_send(now)


def test_first_send_is_limited_to_the_initial_window() -> None:
    client = _client()
    first = _fill_window(client, now=0.0)

    assert len(_stream_packets(first)) == 10  # 10 x 1200 bytes = the initial cwnd
    assert client.recovery.bytes_in_flight == 12000
    assert client.recovery.cwnd == 12000
    assert client.recovery.can_send(1200) is False


def test_acks_release_more_data() -> None:
    client = _client()
    first = _fill_window(client, now=0.0)
    assert len(_stream_packets(first)) == 10

    # A plaintext ONE_RTT ACK for pn 0..9 (the ten packets just sent).
    ack = encode_packet(
        Header(FLAG_ONE_RTT, client.cid, 100),
        encode_frames([AckFrame(9, 0, ((0, 9),))]),
    )
    client.receive_datagram(ack, 0.02)

    more = client.datagrams_to_send(0.03)
    assert _stream_packets(more), "the ack did not open the congestion window"
    assert client.recovery.cwnd > 12000


def test_probe_is_sent_even_when_the_window_is_full() -> None:
    client = _client()
    first = _fill_window(client, now=0.0)
    assert len(_stream_packets(first)) == 10
    assert client.recovery.can_send(1200) is False

    pto = client.recovery.next_timeout()
    assert pto is not None
    client.handle_timeout(pto)
    probes = client.datagrams_to_send(pto)

    assert _stream_packets(probes), "a PTO probe must bypass the full window"


def test_metrics_are_emitted_when_a_value_changes() -> None:
    events: list[dict[str, Any]] = []
    client = _client(events.append)
    _fill_window(client, now=0.0)

    metrics = [event for event in events if event["name"] == "metrics"]
    assert metrics
    assert set(metrics[-1]["data"]) == {
        "cwnd",
        "ssthresh",
        "smoothed_rtt",
        "bytes_in_flight",
    }
    assert metrics[-1]["data"]["cwnd"] == client.recovery.cwnd
