"""CONNECTION_CLOSE on encrypted real traffic (task A-W3-02)."""

from __future__ import annotations

import random

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, Event, HandshakeDone
from quiclite.wire.header import AEAD_TAG_LEN, FLAG_ONE_RTT, HEADER_LEN, decode_packet

STEP = 0.05


def _pair() -> tuple[Connection, Connection]:
    """A client and a server with the default encryption on."""
    config = Config()  # encrypt=True
    client = Connection(is_client=True, config=config, rng=random.Random(1), now=0.0)
    server = Connection(is_client=False, config=config, rng=random.Random(2), now=0.0)
    return client, server


def _drain(conn: Connection, seen: list[Event]) -> None:
    while (event := conn.next_event()) is not None:
        seen.append(event)


def _run_rounds(
    client: Connection, server: Connection, rounds: int, now: float = 0.0
) -> tuple[list[Event], list[Event], float]:
    client_events: list[Event] = []
    server_events: list[Event] = []
    for _ in range(rounds):
        now += STEP
        for datagram in client.datagrams_to_send(now):
            server.receive_datagram(datagram, now)
        for datagram in server.datagrams_to_send(now):
            client.receive_datagram(datagram, now)
        _drain(client, client_events)
        _drain(server, server_events)
    return client_events, server_events, now


def _run_until_handshake(
    client: Connection, server: Connection, max_rounds: int = 10
) -> tuple[list[Event], list[Event], float]:
    client_events: list[Event] = []
    server_events: list[Event] = []
    now = 0.0
    for _ in range(max_rounds):
        new_client, new_server, now = _run_rounds(client, server, 1, now)
        client_events.extend(new_client)
        server_events.extend(new_server)
        done = [isinstance(event, HandshakeDone) for event in client_events + server_events]
        if done.count(True) >= 2:
            return client_events, server_events, now
    raise AssertionError(f"handshake not done after {max_rounds} rounds")


def _settled_handshake() -> tuple[Connection, Connection, float]:
    client, server = _pair()
    _, _, now = _run_until_handshake(client, server)
    _, _, now = _run_rounds(client, server, 3, now)
    return client, server, now


def _sealed_close_packet(client: Connection, now: float) -> bytes:
    client.close(7, "bye")
    packets = client.datagrams_to_send(now + STEP)
    assert len(packets) == 1
    return packets[0]


def test_close_sends_one_sealed_packet_and_server_gets_one_closed() -> None:
    client, server, now = _settled_handshake()

    packet = _sealed_close_packet(client, now)

    header, body = decode_packet(packet)
    assert header.flags == FLAG_ONE_RTT
    assert b"bye" not in packet  # the reason is sealed
    assert len(body) >= AEAD_TAG_LEN
    assert len(packet) >= HEADER_LEN + AEAD_TAG_LEN
    assert client.closed is True

    server.receive_datagram(packet, now + STEP)

    assert server.closed is True
    assert server.next_event() == Closed(7, "bye")
    assert server.next_event() is None


def test_repeated_close_packet_emits_closed_once() -> None:
    client, server, now = _settled_handshake()
    packet = _sealed_close_packet(client, now)

    server.receive_datagram(packet, now + STEP)
    server.receive_datagram(packet, now + 2 * STEP)

    assert server.closed is True
    events: list[Event] = []
    _drain(server, events)
    assert [event for event in events if isinstance(event, Closed)] == [Closed(7, "bye")]


def test_datagrams_after_close_change_nothing() -> None:
    client, server, now = _settled_handshake()

    # Build a real sealed packet from the server to deliver to the closed client.
    server.send(0, b"too late")
    late_packets = server.datagrams_to_send(now + STEP)
    assert len(late_packets) == 1

    packet = _sealed_close_packet(client, now)
    server.receive_datagram(packet, now + STEP)
    _drain(server, [])

    before = dict(client.stats)
    for late in late_packets:
        client.receive_datagram(late, now + 2 * STEP)

    assert client.closed is True
    assert client.next_event() is None
    assert client.datagrams_to_send(now + 2 * STEP) == []
    assert dict(client.stats) == before


def test_forged_close_is_ignored_until_the_real_one_arrives() -> None:
    client, server, now = _settled_handshake()
    packet = _sealed_close_packet(client, now)

    forged = bytearray(packet)
    forged[-1] ^= 0x01  # corrupt the AEAD tag
    server.receive_datagram(bytes(forged), now + STEP)

    assert server.closed is False
    assert server.stats["auth_failures"] == 1
    assert server.next_event() is None

    # The genuine CLOSE still works after the forged one was dropped.
    server.receive_datagram(packet, now + 2 * STEP)
    assert server.closed is True
    assert server.next_event() == Closed(7, "bye")
    assert server.next_event() is None
