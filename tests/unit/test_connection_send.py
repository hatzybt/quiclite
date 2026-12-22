"""Send-path and qlog tests for Connection in plaintext mode (task A-W2-03)."""

from __future__ import annotations

import random
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.crypto.handshake import Handshake
from quiclite.core.interfaces import Config
from quiclite.wire.frames import (
    CloseFrame,
    CryptoFrame,
    PaddingFrame,
    PingFrame,
    StreamFrame,
    decode_frames,
    encode_frames,
)
from quiclite.wire.header import (
    FLAG_HANDSHAKE,
    FLAG_ONE_RTT,
    Header,
    decode_packet,
    encode_packet,
)


def _conn(
    is_client: bool = True, config: Config | None = None, qlog: Any = None
) -> Connection:
    if config is None:
        config = Config(encrypt=False)
    return Connection(
        is_client=is_client, config=config, rng=random.Random(1), now=0.0, qlog=qlog
    )


def _packet(
    frames: list[Any], pn: int = 0, cid: bytes = b"\x00" * 8, flags: int = FLAG_HANDSHAKE
) -> bytes:
    """A plaintext datagram built with the real wire encoders."""
    return encode_packet(Header(flags=flags, cid=cid, pn=pn), encode_frames(frames))


def _client_hello() -> CryptoFrame:
    return Handshake(is_client=True, rng=random.Random(1)).start()[0]


def test_first_client_datagram_is_exactly_1200_bytes() -> None:
    conn = _conn()
    datagrams = conn.datagrams_to_send(1.0)

    assert len(datagrams) == 1
    assert len(datagrams[0]) == 1200
    header, body = decode_packet(datagrams[0])
    assert header.flags == FLAG_HANDSHAKE
    assert header.pn == 0
    assert any(isinstance(frame, PaddingFrame) for frame in decode_frames(body))
    assert conn.datagrams_to_send(2.0) == []  # only the first one is padded


def test_queued_crypto_goes_in_a_padded_handshake_packet() -> None:
    conn = _conn()
    conn.handshake.on_frames_lost([CryptoFrame(0, b"hello")])
    datagram = conn.datagrams_to_send(1.0)[0]
    header, body = decode_packet(datagram)

    assert header.flags == FLAG_HANDSHAKE
    assert len(datagram) == 1200
    assert CryptoFrame(0, b"hello") in decode_frames(body)
    assert conn.handshake.has_pending() is False


def test_pn_increases_by_one_for_each_packet() -> None:
    conn = _conn()
    conn.receive_datagram(_packet([PingFrame()], pn=0, cid=conn.cid), 1.0)
    first = conn.datagrams_to_send(1.0)
    conn.receive_datagram(_packet([PingFrame()], pn=1, cid=conn.cid), 2.0)
    second = conn.datagrams_to_send(2.0)

    assert [decode_packet(d)[0].pn for d in first + second] == [0, 1]


def test_ack_only_packets_are_not_tracked_by_recovery() -> None:
    server = _conn(is_client=False)
    server.receive_datagram(_packet([PingFrame()], pn=0), 1.0)
    packets = server.datagrams_to_send(1.0)

    assert len(packets) == 1
    assert decode_frames(decode_packet(packets[0])[1])[0].__class__.__name__ == "AckFrame"
    assert server.recovery.bytes_in_flight == 0


def test_stream_data_waits_for_handshake_and_packets_fit_the_mtu() -> None:
    server = _conn(is_client=False)
    server.send(0, b"x" * 5000)
    assert server.datagrams_to_send(1.0) == []  # no 0-RTT

    # The ClientHello installs keys and queues the ServerHello reply, but stream data waits
    # until the client confirms with a ONE_RTT packet (spec 03 §3 step 2d & §4 step 10).
    server.receive_datagram(_packet([_client_hello()], pn=1, cid=b"\x11" * 8), 2.0)
    hs_packets = server.datagrams_to_send(2.0)
    assert len(hs_packets) == 1
    assert decode_packet(hs_packets[0])[0].flags == FLAG_HANDSHAKE

    server.receive_datagram(
        _packet([PingFrame()], pn=2, cid=b"\x11" * 8, flags=FLAG_ONE_RTT), 2.5
    )
    packets = server.datagrams_to_send(2.5)
    assert 0 < len(packets) <= 20
    assert all(len(datagram) <= 1200 for datagram in packets)

    # Once handshake is complete, waiting stream data goes out in ONE_RTT packets.
    data_packets = [d for d in packets if decode_packet(d)[0].flags == FLAG_ONE_RTT]
    assert data_packets
    assert any(
        isinstance(frame, StreamFrame)
        for datagram in data_packets
        for frame in decode_frames(decode_packet(datagram)[1])
    )
    assert server.recovery.bytes_in_flight > 0  # STREAM is ack-eliciting


def test_qlog_packet_sent_has_the_fixed_fields() -> None:
    events: list[dict[str, Any]] = []
    conn = _conn(is_client=False, qlog=events.append)
    conn.receive_datagram(_packet([PingFrame()], pn=0), 1.0)
    sent_datagrams = conn.datagrams_to_send(1.0)

    sent = [event for event in events if event["name"] == "packet_sent"]
    assert len(sent) == 1
    assert sent[0]["t"] == 1.0
    data = sent[0]["data"]
    assert set(data) == {"pn", "size", "ack_eliciting", "frames", "stream_ids"}
    assert data["pn"] == 0
    assert data["size"] == len(sent_datagrams[0])
    assert data["ack_eliciting"] is False
    assert data["frames"] == ["ACK"]
    assert data["stream_ids"] == []
    assert any(event["name"] == "packet_received" for event in events)


def test_qlog_stream_packet_reports_stream_ids() -> None:
    events: list[dict[str, Any]] = []
    server = _conn(is_client=False, qlog=events.append)
    server.receive_datagram(_packet([_client_hello()], pn=0), 1.0)
    server.datagrams_to_send(1.0)  # send the ServerHello first
    server.receive_datagram(_packet([PingFrame()], pn=1, flags=FLAG_ONE_RTT), 1.5)
    server.send(0, b"hello")
    server.datagrams_to_send(2.0)

    stream_events = [
        event
        for event in events
        if event["name"] == "packet_sent" and "STREAM" in event["data"]["frames"]
    ]
    assert stream_events
    assert stream_events[0]["data"]["stream_ids"] == [0]
    assert stream_events[0]["data"]["ack_eliciting"] is True


def test_open_stream_and_send_reach_the_stream_manager() -> None:
    conn = _conn()
    stream_id = conn.open_stream()
    assert stream_id == 0
    conn.send(stream_id, b"abc", fin=True)
    assert conn.streams.has_pending() is True


def test_close_sends_one_close_packet_then_goes_silent() -> None:
    conn = _conn()
    conn.close(7, "bye")
    conn.close(9, "ignored")

    datagrams = conn.datagrams_to_send(1.0)
    assert len(datagrams) == 1
    assert decode_frames(decode_packet(datagrams[0])[1]) == [CloseFrame(7, "bye")]
    assert conn.closed is True
    assert conn.datagrams_to_send(2.0) == []
