"""Tests for basic Connection CID learning, decode errors, and stats (retired PING stub)."""

from __future__ import annotations

import random

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config


def _client() -> Connection:
    return Connection(is_client=True, config=Config(), rng=random.Random(1), now=0.0)


def _server() -> Connection:
    return Connection(is_client=False, config=Config(), rng=random.Random(1), now=0.0)


def test_server_sends_nothing_before_receiving() -> None:
    """The server has no reason to talk until a packet arrives."""
    server = _server()
    assert server.datagrams_to_send(0.0) == []


def test_server_copies_cid_from_first_packet() -> None:
    """The server's id is zeros until the first packet, then the client's id."""
    client = _client()
    server = _server()
    assert server.cid == b"\x00" * 8
    assert len(client.cid) == 8
    server.receive_datagram(client.datagrams_to_send(0.0)[0], 0.0)
    assert server.cid == client.cid


def test_garbage_bytes_are_counted_as_decode_error() -> None:
    """Bad flags mean a DecodeError: count it, do not crash."""
    server = _server()
    server.receive_datagram(b"not a quiclite packet", 0.0)
    assert server.stats["decode_errors"] == 1
    assert server.datagrams_to_send(0.0) == []


def test_short_datagram_is_a_decode_error() -> None:
    """A datagram shorter than a header is a DecodeError too."""
    client = _client()
    client.receive_datagram(b"\x01\x02\x03", 0.0)
    assert client.stats["decode_errors"] == 1


def test_unknown_stats_key_reads_zero() -> None:
    """stats returns 0 for a counter nobody touched yet (spec section 9)."""
    assert _client().stats["auth_failures"] == 0
