"""Encryption tests for Connection (task A-W3-01)."""

from __future__ import annotations

import random
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, Event, HandshakeDone, StreamData
from quiclite.wire.header import (
    AEAD_TAG_LEN,
    FLAG_HANDSHAKE,
    FLAG_ONE_RTT,
    HEADER_LEN,
    Header,
    decode_packet,
    encode_packet,
)

STEP = 0.05


def _pair(
    qlog_client: Any = None, qlog_server: Any = None
) -> tuple[Connection, Connection]:
    """A client/server pair with the default encryption on."""
    config = Config()  # encrypt=True
    client = Connection(
        is_client=True, config=config, rng=random.Random(1), now=0.0, qlog=qlog_client
    )
    server = Connection(
        is_client=False, config=config, rng=random.Random(2), now=0.0, qlog=qlog_server
    )
    return client, server


def _drain(conn: Connection, seen: list[Event]) -> None:
    while (event := conn.next_event()) is not None:
        seen.append(event)


def _run_rounds(
    client: Connection, server: Connection, rounds: int, now: float = 0.0
) -> tuple[list[Event], list[Event], float, list[bytes]]:
    """Move datagrams both ways for some rounds and keep every datagram seen."""
    client_events: list[Event] = []
    server_events: list[Event] = []
    datagrams: list[bytes] = []
    for _ in range(rounds):
        now += STEP
        for datagram in client.datagrams_to_send(now):
            datagrams.append(datagram)
            server.receive_datagram(datagram, now)
        for datagram in server.datagrams_to_send(now):
            datagrams.append(datagram)
            client.receive_datagram(datagram, now)
        _drain(client, client_events)
        _drain(server, server_events)
    return client_events, server_events, now, datagrams


def _run_until_handshake(
    client: Connection, server: Connection, max_rounds: int = 10
) -> tuple[list[Event], list[Event], float, list[bytes]]:
    client_events: list[Event] = []
    server_events: list[Event] = []
    datagrams: list[bytes] = []
    now = 0.0
    for _ in range(max_rounds):
        new_client, new_server, now, new_datagrams = _run_rounds(client, server, 1, now)
        client_events.extend(new_client)
        server_events.extend(new_server)
        datagrams.extend(new_datagrams)
        done = [isinstance(event, HandshakeDone) for event in client_events + server_events]
        if done.count(True) >= 2:
            return client_events, server_events, now, datagrams
    raise AssertionError(f"handshake not done after {max_rounds} rounds")


def _settled_handshake() -> tuple[Connection, Connection, float]:
    """Complete the handshake and flush the first ACK exchange."""
    client, server = _pair()
    _, _, now, _ = _run_until_handshake(client, server)
    _, _, now, _ = _run_rounds(client, server, 3, now)
    return client, server, now


def test_encrypted_transfer_delivers_data_without_plaintext_leaks() -> None:
    client, server = _pair()
    _, _, now, handshake_datagrams = _run_until_handshake(client, server)
    _, _, now, settle_datagrams = _run_rounds(client, server, 3, now)

    marker = b"TOPSECRET-MARKER"
    client.send(0, marker)
    _, server_events, _, data_datagrams = _run_rounds(client, server, 2, now)

    assert client.handshake.keys is not None
    assert server.handshake.keys is not None
    assert StreamData(0, marker, False) in server_events
    seen = handshake_datagrams + settle_datagrams + data_datagrams
    assert seen
    assert all(marker not in datagram for datagram in seen)


def test_key_installed_is_qlogged_on_both_sides() -> None:
    client_qlog: list[dict[str, Any]] = []
    server_qlog: list[dict[str, Any]] = []
    client, server = _pair(qlog_client=client_qlog.append, qlog_server=server_qlog.append)

    _run_until_handshake(client, server)

    assert any(event["name"] == "key_installed" for event in client_qlog)
    assert any(event["name"] == "key_installed" for event in server_qlog)


def test_sealed_packet_budget_leaves_room_for_header_and_tag() -> None:
    client, server, now = _settled_handshake()

    client.send(0, b"x" * 5000)
    datagrams = client.datagrams_to_send(now + STEP)

    assert len(datagrams) >= 2
    assert all(decode_packet(datagram)[0].flags == FLAG_ONE_RTT for datagram in datagrams)
    assert all(len(datagram) <= 1200 for datagram in datagrams)
    assert max(len(datagram) for datagram in datagrams) == 1200
    assert all(HEADER_LEN + AEAD_TAG_LEN <= len(datagram) for datagram in datagrams)


def test_flipped_ciphertext_bit_is_dropped_and_connection_survives() -> None:
    server_qlog: list[dict[str, Any]] = []
    client, server = _pair(qlog_server=server_qlog.append)
    _, _, now, _ = _run_until_handshake(client, server)
    _, _, now, _ = _run_rounds(client, server, 3, now)

    client.send(0, b"first")
    packets = client.datagrams_to_send(now + STEP)
    assert len(packets) == 1
    assert decode_packet(packets[0])[0].flags == FLAG_ONE_RTT

    corrupt = bytearray(packets[0])
    corrupt[-1] ^= 0x01  # flip one bit in the AEAD tag
    server.receive_datagram(bytes(corrupt), now + STEP)

    assert server.stats["auth_failures"] == 1
    assert any(event["name"] == "auth_failure" for event in server_qlog)
    assert server.next_event() is None

    # The untouched packet still arrives, so the connection kept working.
    for datagram in packets:
        server.receive_datagram(datagram, now + STEP)
    events: list[Event] = []
    _drain(server, events)
    assert StreamData(0, b"first", False) in events

    client.send(0, b"second")
    _, server_events, now, _ = _run_rounds(client, server, 2, now + STEP)
    assert StreamData(0, b"second", False) in server_events


def test_replayed_sealed_packet_is_a_duplicate_and_delivers_once() -> None:
    client, server, now = _settled_handshake()

    client.send(0, b"once")
    packets = client.datagrams_to_send(now + STEP)
    assert len(packets) == 1
    sealed = packets[0]
    assert decode_packet(sealed)[0].flags == FLAG_ONE_RTT

    before = server.stats["packets_received"]
    server.receive_datagram(sealed, now + STEP)
    server.receive_datagram(sealed, now + 2 * STEP)

    assert server.stats["duplicates"] == 1
    assert server.stats["packets_received"] == before + 1
    events: list[Event] = []
    _drain(server, events)
    assert events.count(StreamData(0, b"once", False)) == 1


def test_one_rtt_packet_before_keys_exist_is_dropped() -> None:
    client, _ = _pair()
    packet = encode_packet(Header(flags=FLAG_ONE_RTT, cid=client.cid, pn=0), b"\x00" * 16)

    client.receive_datagram(packet, 0.0)

    assert client.stats["packets_received"] == 0
    assert client.stats["auth_failures"] == 0
    assert client.next_event() is None


def test_server_data_and_pto_probes_wait_for_handshake_done() -> None:
    """AUD-07: server must not send 0-RTT ONE_RTT stream data or ONE_RTT PTO probes."""
    client, server = _pair()
    client_hello = client.datagrams_to_send(0.0)[0]
    server.receive_datagram(client_hello, 0.025)
    assert server.handshake.keys is not None
    assert server._handshake_done_emitted is False

    # Queuing server stream data before client's first ONE_RTT must only send HANDSHAKE.
    sid = server.open_stream()
    server.send(sid, b"wait-until-1rtt", fin=True)
    initial_out = server.datagrams_to_send(0.025)
    assert len(initial_out) == 1
    assert decode_packet(initial_out[0])[0].flags == FLAG_HANDSHAKE

    # If ServerHello is lost and server PTO fires, probes must stay FLAG_HANDSHAKE.
    t_pto = server.next_timeout()
    assert t_pto is not None
    server.handle_timeout(t_pto + 1e-6)
    probes = server.datagrams_to_send(t_pto + 1e-6)
    assert len(probes) == 2
    assert all(decode_packet(d)[0].flags == FLAG_HANDSHAKE for d in probes)

    # Once the client receives ServerHello and sends a ONE_RTT packet, server delivers data.
    client.receive_datagram(probes[0], t_pto + 0.025)
    client_1rtt = client.datagrams_to_send(t_pto + 0.025)
    assert client_1rtt
    assert decode_packet(client_1rtt[0])[0].flags == FLAG_ONE_RTT
    server.receive_datagram(client_1rtt[0], t_pto + 0.05)
    assert server._handshake_done_emitted is True

    server_data = server.datagrams_to_send(t_pto + 0.05)
    assert server_data
    assert all(decode_packet(d)[0].flags == FLAG_ONE_RTT for d in server_data)
    for d in server_data:
        client.receive_datagram(d, t_pto + 0.075)
    events: list[Event] = []
    _drain(client, events)
    assert StreamData(sid, b"wait-until-1rtt", True) in events
