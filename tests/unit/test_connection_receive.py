"""Receive-path tests for Connection in plaintext mode (task A-W2-02)."""

from __future__ import annotations

import random

from quiclite.core.connection import Connection
from quiclite.core.crypto.handshake import Handshake
from quiclite.core.interfaces import Closed, Config, HandshakeDone, StreamData
from quiclite.wire.frames import (
    AckFrame,
    CloseFrame,
    CryptoFrame,
    Frame,
    PingFrame,
    StreamFrame,
    encode_frames,
)
from quiclite.wire.header import FLAG_HANDSHAKE, FLAG_ONE_RTT, Header, encode_packet


def _conn(is_client: bool = True, config: Config | None = None) -> Connection:
    if config is None:
        config = Config(encrypt=False)
    return Connection(is_client=is_client, config=config, rng=random.Random(1), now=0.0)


def _packet(
    frames: list[Frame], pn: int = 0, flags: int = FLAG_HANDSHAKE, cid: bytes = b"\x00" * 8
) -> bytes:
    """Build a HANDSHAKE/ONE_RTT datagram from real frame encoders."""
    return encode_packet(Header(flags=flags, cid=cid, pn=pn), encode_frames(frames))


def _client_hello() -> CryptoFrame:
    return Handshake(is_client=True, rng=random.Random(1)).start()[0]


def _server_hello() -> CryptoFrame:
    peer = Handshake(is_client=False, rng=random.Random(2))
    return peer.on_crypto(_client_hello())[0]


def test_stream_frame_becomes_stream_data_event() -> None:
    conn = _conn()
    conn.receive_datagram(
        _packet([StreamFrame(0, 0, b"hello")], pn=1, flags=FLAG_ONE_RTT, cid=conn.cid), 1.0
    )

    assert conn.next_event() == StreamData(0, b"hello", False)
    assert conn.next_event() is None
    assert conn.stats["packets_received"] == 1
    assert conn.ack_tracker.should_send_ack() is True  # STREAM is ack-eliciting


def test_out_of_order_stream_frames_are_delivered_in_order() -> None:
    conn = _conn()
    conn.receive_datagram(
        _packet([StreamFrame(0, 5, b"world")], pn=2, flags=FLAG_ONE_RTT, cid=conn.cid), 1.0
    )
    assert conn.next_event() is None

    conn.receive_datagram(
        _packet([StreamFrame(0, 0, b"hello")], pn=3, flags=FLAG_ONE_RTT, cid=conn.cid), 1.0
    )
    assert conn.next_event() == StreamData(0, b"helloworld", False)
    assert conn.next_event() is None


def test_duplicate_datagram_is_ignored() -> None:
    conn = _conn()
    datagram = _packet([StreamFrame(0, 0, b"hi")], pn=5, flags=FLAG_ONE_RTT, cid=conn.cid)
    conn.receive_datagram(datagram, 1.0)
    conn.receive_datagram(datagram, 2.0)

    assert conn.stats["packets_received"] == 1
    assert conn.stats["duplicates"] == 1
    assert conn.next_event() == StreamData(0, b"hi", False)
    assert conn.next_event() is None


def test_garbage_and_bad_frames_are_ignored() -> None:
    conn = _conn()
    conn.receive_datagram(b"not a quiclite packet", 0.0)
    bad_frames = encode_packet(Header(flags=FLAG_HANDSHAKE, cid=conn.cid, pn=1), b"\xff")
    conn.receive_datagram(bad_frames, 1.0)

    assert conn.stats["decode_errors"] == 1
    assert conn.stats["packets_received"] == 0
    assert conn.next_event() is None


def test_ping_is_ack_eliciting_but_emits_no_app_event() -> None:
    conn = _conn()
    conn.receive_datagram(_packet([PingFrame()], pn=7, cid=conn.cid), 1.0)

    assert conn.stats["pings_received"] == 1
    assert conn.stats["packets_received"] == 1
    assert conn.ack_tracker.should_send_ack() is True
    assert conn.next_event() is None


def test_client_crypto_installs_keys_and_emits_handshake_done() -> None:
    conn = _conn()
    conn.datagrams_to_send(0.0)  # flush the initial ClientHello queued on construction
    conn.receive_datagram(_packet([_server_hello()], pn=3, cid=conn.cid), 1.0)

    assert conn.handshake.keys is not None
    assert conn.next_event() == HandshakeDone()
    assert conn.next_event() is None
    assert conn.crypto_queue == []


def test_server_crypto_queues_reply_and_one_rtt_finishes_handshake() -> None:
    server = _conn(is_client=False)
    server.receive_datagram(_packet([_client_hello()], pn=1, cid=b"\x11" * 8), 1.0)

    assert server.handshake.keys is not None
    assert any(isinstance(frame, CryptoFrame) for frame in server.crypto_queue)
    assert server.next_event() is None  # the server waits for ONE_RTT

    server.receive_datagram(
        _packet([PingFrame()], pn=2, flags=FLAG_ONE_RTT, cid=b"\x11" * 8), 2.0
    )
    assert server.next_event() == HandshakeDone()
    assert server.next_event() is None


def test_ack_heals_and_requeues_lost_crypto_frames() -> None:
    conn = _conn(is_client=False)
    lost_crypto = CryptoFrame(0, b"lost")
    conn.recovery.on_packet_sent(1, 0.0, 100, True, [lost_crypto])
    conn.recovery.on_packet_sent(2, 0.0, 100, True, [])
    conn.recovery.on_packet_sent(3, 0.0, 100, True, [])
    conn.recovery.on_packet_sent(4, 0.0, 100, True, [StreamFrame(0, 0, b"ok")])

    ack = AckFrame(largest=4, delay_us=0, ranges=((4, 4),))
    conn.receive_datagram(_packet([ack], pn=10), 1.0)

    assert conn.crypto_queue == [lost_crypto]
    assert conn.stats["packets_received"] == 1
    # pn 1 was lost and pn 4 acked; pn 2 and 3 are still in flight (200 bytes).
    assert conn.recovery.bytes_in_flight == 200


def test_close_emits_one_event_and_later_datagrams_are_ignored() -> None:
    conn = _conn()
    close_pkt = _packet(
        [CloseFrame(7, "bye"), CloseFrame(9, "again")], pn=1, flags=FLAG_ONE_RTT, cid=conn.cid
    )
    conn.receive_datagram(close_pkt, 1.0)

    assert conn.closed is True
    assert conn.next_event() == Closed(7, "bye")
    assert conn.next_event() is None

    conn.receive_datagram(
        _packet([StreamFrame(0, 0, b"ignored")], pn=2, flags=FLAG_ONE_RTT, cid=conn.cid), 2.0
    )
    assert conn.next_event() is None
    assert conn.stats["packets_received"] == 1


def test_receive_window_exceeded_packet_is_not_acked() -> None:
    config = Config(encrypt=False, conn_recv_window=4, stream_recv_window=4)
    conn = _conn(config=config)
    conn.receive_datagram(
        _packet([StreamFrame(0, 0, b"12345")], pn=9, flags=FLAG_ONE_RTT, cid=conn.cid), 1.0
    )

    assert conn.next_event() is None
    assert conn.stats["packets_received"] == 0
    assert conn.ack_tracker.is_duplicate(9) is False
