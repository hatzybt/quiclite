"""Regression tests for Stage 1 connection & AckTracker audit findings."""
from __future__ import annotations

import random
from typing import Any

import pytest

from quiclite.core.ack_tracker import AckTracker
from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, HandshakeDone
from quiclite.wire.errors import ERR_IDLE_TIMEOUT, ERR_PROTOCOL_VIOLATION
from quiclite.wire.frames import (
    AckFrame,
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
    encode_header,
    encode_packet,
)


def _handshake_pair(
    client_qlog: list[dict[str, Any]] | None = None,
    server_qlog: list[dict[str, Any]] | None = None,
) -> tuple[Connection, Connection, float]:
    cfg = Config(encrypt=True)
    client = Connection(
        True, cfg, random.Random(1), 0.0, client_qlog.append if client_qlog is not None else None
    )
    server = Connection(
        False, cfg, random.Random(2), 0.0, server_qlog.append if server_qlog is not None else None
    )
    now = 0.0
    for _ in range(4):
        now += 0.05
        for d in client.datagrams_to_send(now):
            server.receive_datagram(d, now)
        for d in server.datagrams_to_send(now):
            client.receive_datagram(d, now)
    while client.next_event() is not None:
        pass
    while server.next_event() is not None:
        pass
    return client, server, now


def test_wire01_high_pn_packet_dropped_without_crashing_ack_encoder() -> None:
    """WIRE-01 / ADR 0009: raw HANDSHAKE packet with pn >= 2^62 is rejected as DecodeError."""
    server = Connection(False, Config(encrypt=True), random.Random(2), 0.0)
    for bad_pn in (1 << 62, (1 << 64) - 1):
        raw_hdr = bytes((FLAG_HANDSHAKE,)) + b"\xaa" * 8 + bad_pn.to_bytes(8, "big")
        server.receive_datagram(raw_hdr + encode_frames([PingFrame()]), 0.1)
    assert server.stats["decode_errors"] == 2
    assert server.datagrams_to_send(0.2) == []


def test_conn01_frame_in_packet_type_enforced() -> None:
    """CONN-01: plaintext HANDSHAKE rejects STREAM/CLOSE on keyed conn; ONE_RTT rejects CRYPTO."""
    client, server, now = _handshake_pair()

    # Plaintext HANDSHAKE carrying STREAM or CLOSE must be dropped.
    bad_stream = encode_packet(
        Header(FLAG_HANDSHAKE, client.cid, 50),
        encode_frames([StreamFrame(0, 0, b"INJECT", fin=True)]),
    )
    bad_close = encode_packet(
        Header(FLAG_HANDSHAKE, client.cid, 51),
        encode_frames([CloseFrame(0, "kill")]),
    )
    server.receive_datagram(bad_stream, now + 0.01)
    server.receive_datagram(bad_close, now + 0.02)
    assert server.closed is False
    assert server.next_event() is None

    # Sealed ONE_RTT carrying CRYPTO must close with ERR_PROTOCOL_VIOLATION.
    assert client.handshake.keys is not None
    pn = client.pn + 5
    hdr = encode_header(Header(FLAG_ONE_RTT, client.cid, pn))
    bad_payload = encode_frames([CryptoFrame(0, b"\x01" + b"\x02" * 32)])
    ct = client.handshake.keys.seal(hdr, pn, bad_payload)
    server.receive_datagram(hdr + ct, now + 0.03)
    assert server.closed is True
    assert server.next_event() == Closed(ERR_PROTOCOL_VIOLATION, "CRYPTO in ONE_RTT")


def test_conn02_post_handshake_plaintext_handshake_cannot_poison_pn_or_spoof_ack() -> None:
    """CONN-02: post-handshake HANDSHAKE packets are ignored before AckTracker/Recovery."""
    client, server, now = _handshake_pair()
    client.send(0, b"real data", fin=True)
    real_pkts = client.datagrams_to_send(now + 0.05)
    assert real_pkts
    real_pn = decode_packet(real_pkts[0])[0].pn

    # Off-path attacker sends plaintext HANDSHAKE(PADDING) with real_pn to poison AckTracker.
    poison = encode_packet(
        Header(FLAG_HANDSHAKE, client.cid, real_pn), encode_frames([PaddingFrame(4)])
    )
    server.receive_datagram(poison, now + 0.06)
    server.receive_datagram(real_pkts[0], now + 0.07)
    assert server.stats["duplicates"] == 0
    evt = server.next_event()
    assert evt is not None and getattr(evt, "data", None) == b"real data"

    # Off-path attacker tries to spoof ACK in plaintext HANDSHAKE.
    bif_before = client.recovery.bytes_in_flight
    spoof_ack = encode_packet(
        Header(FLAG_HANDSHAKE, client.cid, 99),
        encode_frames([AckFrame(real_pn, 0, ((real_pn, real_pn),))]),
    )
    client.receive_datagram(spoof_ack, now + 0.08)
    assert client.recovery.bytes_in_flight == bif_before


def test_conn03_protocol_error_never_leaks_from_receive_datagram() -> None:
    """CONN-03: malformed CRYPTO, low-order X25519, and conflicting STREAM never crash."""
    server = Connection(False, Config(encrypt=True), random.Random(2), 0.0)
    bad_crypto = encode_packet(
        Header(FLAG_HANDSHAKE, b"\x11" * 8, 0), encode_frames([CryptoFrame(0, b"\x01short")])
    )
    low_x25519 = encode_packet(
        Header(FLAG_HANDSHAKE, b"\x11" * 8, 1), encode_frames([CryptoFrame(0, b"\x01" + bytes(32))])
    )
    server.receive_datagram(bad_crypto, 0.1)
    server.receive_datagram(low_x25519, 0.2)
    assert server.handshake.keys is None
    assert server.stats["packets_received"] == 0

    # Sealed conflicting OOO STREAM closes with ERR_PROTOCOL_VIOLATION instead of raising.
    client, server2, now = _handshake_pair()
    assert client.handshake.keys is not None
    pn = client.pn + 1
    hdr1 = encode_header(Header(FLAG_ONE_RTT, client.cid, pn))
    ct1 = client.handshake.keys.seal(hdr1, pn, encode_frames([StreamFrame(0, 5, b"aaaaa")]))
    server2.receive_datagram(hdr1 + ct1, now + 0.01)

    hdr2 = encode_header(Header(FLAG_ONE_RTT, client.cid, pn + 1))
    ct2 = client.handshake.keys.seal(hdr2, pn + 1, encode_frames([StreamFrame(0, 5, b"bbbbb")]))
    server2.receive_datagram(hdr2 + ct2, now + 0.02)
    assert server2.closed is True
    event = server2.next_event()
    assert isinstance(event, Closed) and event.error_code == ERR_PROTOCOL_VIOLATION


def test_conn04_ack_tracker_bounded_ranges_and_duplicate_no_rearm() -> None:
    """CONN-04: AckTracker caps tracked ranges and duplicate PN does not re-arm ACK."""
    tracker = AckTracker()
    tracker.on_packet_received(10, 0.1, True)
    tracker.on_ack_sent()
    tracker.on_packet_received(10, 0.2, True)
    assert tracker.should_send_ack() is False

    for i in range(1000):
        tracker.on_packet_received(i * 2, float(i), True)
    assert len(tracker._ranges) <= 256
    # Evicted oldest PNs still report as duplicate (replay-safe).
    assert tracker.is_duplicate(0) is True
    assert tracker.is_duplicate(2) is True


def test_conn05_cid_checked_and_server_does_not_latch_on_invalid_first_packet() -> None:
    """CONN-05: mismatched CID is dropped; server latches CID only on valid packet."""
    server = Connection(False, Config(encrypt=True), random.Random(2), 0.0)
    bad_first = encode_packet(Header(FLAG_HANDSHAKE, b"\xba\xad" * 4, 0), b"\xff")
    server.receive_datagram(bad_first, 0.1)
    assert server.cid == b"\x00" * 8
    assert server._received_packet is False

    client = Connection(True, Config(encrypt=True), random.Random(1), 0.0)
    wrong_cid = encode_packet(
        Header(FLAG_HANDSHAKE, b"\xde\xad" * 4, 0), encode_frames([PingFrame()])
    )
    client.receive_datagram(wrong_cid, 0.1)
    assert client.stats["packets_received"] == 0


def test_conn06_atomic_receive_window_and_stop_after_close_frame() -> None:
    """CONN-06: ReceiveWindowExceeded mutates nothing; CloseFrame stops trailing frames."""
    cfg = Config(encrypt=False, conn_recv_window=4, stream_recv_window=4)
    conn = Connection(True, cfg, random.Random(1), 0.0)
    pkt = encode_packet(
        Header(FLAG_ONE_RTT, conn.cid, 1),
        encode_frames([StreamFrame(0, 0, b"abcd"), StreamFrame(0, 4, b"efgh")]),
    )
    conn.receive_datagram(pkt, 0.1)
    assert conn.streams.read_ready() == []
    assert conn.stats["packets_received"] == 0

    qlog: list[dict[str, Any]] = []
    conn2 = Connection(False, Config(encrypt=False), random.Random(2), 0.0, qlog=qlog.append)
    pkt2 = encode_packet(
        Header(FLAG_ONE_RTT, b"\x11" * 8, 1),
        encode_frames([CloseFrame(7, "bye"), StreamFrame(0, 0, b"after", fin=True)]),
    )
    conn2.receive_datagram(pkt2, 0.2)
    assert conn2.closed is True
    assert conn2.next_event() == Closed(7, "bye")
    assert conn2.next_event() is None
    names = [e["name"] for e in qlog]
    assert names.index("packet_received") < names.index("connection_closed")


def test_conn07_early_handle_timeout_does_not_fire_spurious_probes() -> None:
    """CONN-07: calling handle_timeout before deadline must not trigger PTO probes."""
    conn = Connection(True, Config(encrypt=False, idle_timeout=1.0), random.Random(1), 0.0)
    conn.handle_timeout(0.999)
    assert conn.recovery.probe_needed is False
    assert conn.recovery.pto_count == 0
    assert conn.closed is False


def test_conn08_close_size_cap_idle_code_rejected_and_prekey_flags() -> None:
    """CONN-08: long close reason fits MTU, ERR_IDLE_TIMEOUT rejected, pre-key ACK is HANDSHAKE."""
    client, _server, now = _handshake_pair()
    with pytest.raises(ValueError):
        client.close(ERR_IDLE_TIMEOUT, "local only")

    client.close(0, "A" * 2000)
    close_pkts = client.datagrams_to_send(now + 0.05)
    assert len(close_pkts) == 1
    assert len(close_pkts[0]) <= client.config.max_datagram_size

    # Client ACK before keys installed uses FLAG_HANDSHAKE, not plaintext FLAG_ONE_RTT.
    c2 = Connection(True, Config(encrypt=True), random.Random(3), 0.0)
    c2.datagrams_to_send(0.0)  # flush ClientHello
    c2.receive_datagram(
        encode_packet(Header(FLAG_HANDSHAKE, c2.cid, 0), encode_frames([PingFrame()])), 0.1
    )
    ack_pkts = c2.datagrams_to_send(0.1)
    assert len(ack_pkts) == 1
    assert decode_packet(ack_pkts[0])[0].flags == FLAG_HANDSHAKE
    assert any(isinstance(f, AckFrame) for f in decode_frames(decode_packet(ack_pkts[0])[1]))

    # Exact-fit FIN-only frame fits StreamManager.oldest_unacked(5) (offset=100 -> 2B varint).
    c3 = Connection(True, Config(encrypt=False), random.Random(4), 0.0)
    sid = c3.open_stream()
    c3.send(sid, b"x" * 100, fin=True)
    c3.streams.pop_frames(1200)
    c3.streams.on_frames_acked([StreamFrame(sid, 0, b"x" * 100, fin=False)])
    assert c3.streams.oldest_unacked(5) == StreamFrame(sid, 100, b"", fin=True)
    assert c3.streams.oldest_unacked(4) is None


def test_conn09_server_logs_key_installed_on_client_hello() -> None:
    """CONN-09: server emits key_installed when ClientHello installs keys, before ONE_RTT."""
    server_qlog: list[dict[str, Any]] = []
    client = Connection(True, Config(encrypt=True), random.Random(1), 0.0)
    server = Connection(False, Config(encrypt=True), random.Random(2), 0.0, server_qlog.append)
    server.receive_datagram(client.datagrams_to_send(0.0)[0], 0.05)
    assert any(e["name"] == "key_installed" for e in server_qlog)
    assert server.next_event() is None  # HandshakeDone still waits for ONE_RTT
    # Verify HandshakeDone arrives after client sends ONE_RTT.
    for d in server.datagrams_to_send(0.05):
        client.receive_datagram(d, 0.10)
    for d in client.datagrams_to_send(0.10):
        server.receive_datagram(d, 0.15)
    assert server.next_event() == HandshakeDone()
