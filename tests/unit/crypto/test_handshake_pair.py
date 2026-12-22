"""Unit tests for the full client/server handshake pair (owner D, task D-W2-02)."""
from __future__ import annotations

import random

import pytest

from quiclite.core.crypto.handshake import Handshake
from quiclite.wire.errors import AuthError, ProtocolError
from quiclite.wire.frames import CryptoFrame

HEADER = b"\x02" + bytes(range(8)) + (0).to_bytes(8, "big")


def make_pair() -> tuple[Handshake, Handshake]:
    return Handshake(True, random.Random(1)), Handshake(False, random.Random(2))


def exchange(to_server: list[CryptoFrame], client: Handshake, server: Handshake) -> None:
    """Deliver frames back and forth until neither side has anything left to say."""
    to_client: list[CryptoFrame] = []
    for _ in range(4):
        for frame in to_server:
            to_client.extend(server.on_crypto(frame))
        to_server = []
        for frame in to_client:
            to_server.extend(client.on_crypto(frame))
        to_client = []
        if not to_server:
            return
    raise AssertionError("handshake did not settle after 4 rounds")


def test_client_and_server_exchange_yields_crossed_keys() -> None:
    client, server = make_pair()

    exchange(client.start(), client, server)

    assert client.keys is not None
    assert server.keys is not None
    assert client.keys.send_key == server.keys.recv_key
    assert client.keys.recv_key == server.keys.send_key
    assert client.keys.send_iv == server.keys.recv_iv
    assert client.keys.recv_iv == server.keys.send_iv


def test_seal_on_one_side_opens_on_the_other() -> None:
    client, server = make_pair()
    exchange(client.start(), client, server)
    assert client.keys is not None
    assert server.keys is not None

    payload = b"payload for both directions"
    pn = 7
    assert server.keys.open(HEADER, pn, client.keys.seal(HEADER, pn, payload)) == payload
    assert client.keys.open(HEADER, pn, server.keys.seal(HEADER, pn, payload)) == payload

    with pytest.raises(AuthError):
        server.keys.open(HEADER, pn + 1, client.keys.seal(HEADER, pn, payload))


def test_duplicate_client_hello_returns_identical_server_hello() -> None:
    _client, server = make_pair()
    hello = Handshake(True, random.Random(1)).start()[0]

    first = server.on_crypto(hello)
    keys = server.keys
    second = server.on_crypto(hello)

    assert len(first) == 1
    assert len(second) == 1
    assert second[0] is first[0]
    assert second[0].offset == 0
    assert len(second[0].data) == 33
    assert second[0].data[0] == 0x02
    assert server.keys is keys


def test_different_client_hello_after_completion_is_ignored() -> None:
    _client, server = make_pair()
    hello = Handshake(True, random.Random(1)).start()[0]
    other = Handshake(True, random.Random(3)).start()[0]
    assert other.data != hello.data

    server.on_crypto(hello)
    keys = server.keys

    assert server.on_crypto(other) == []
    assert server.keys is keys


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x01" + b"\x00" * 31,
        b"\x01" + b"\x00" * 33,
        b"\x02" + b"\x00" * 32,
        b"\x03" + b"\x00" * 32,
    ],
)
def test_garbage_client_hello_raises_protocol_error(data: bytes) -> None:
    server = Handshake(False, random.Random(2))

    with pytest.raises(ProtocolError):
        server.on_crypto(CryptoFrame(0, data))
    assert server.keys is None


def test_handshake_lifecycle_queue_probes_loss_and_adr0006() -> None:
    """Deepened Handshake owns CRYPTO queue, server/client probes, and post-done suppression."""
    client, server = make_pair()

    # Client starts with ClientHello queued; server starts empty.
    assert client.has_pending() is True
    assert server.has_pending() is False
    ch = client.pop_crypto(1200)
    assert len(ch) == 1
    assert client.has_pending() is False
    assert client.probe_frames() == ch

    # Server processes ClientHello -> keys installed, ServerHello queued + available for probe.
    server.on_crypto(ch[0])
    assert server.take_key_installed() is True
    assert server.take_key_installed() is False
    assert server.done is False
    assert server.has_pending() is True
    sh = server.pop_crypto(1200)
    assert len(sh) == 1
    assert server.probe_frames() == sh

    # Client processes ServerHello -> keys + done transitions fire once; ADR 0006 suppresses later.
    client.on_crypto(sh[0])
    assert client.done is True
    assert client.take_key_installed() is True
    assert client.take_done() is True
    assert client.take_done() is False
    client.on_frames_lost(ch)
    assert client.has_pending() is False
    assert client.probe_frames() == []

    # Server completes on ONE_RTT -> clears queue and ignores late lost CRYPTO (ADR 0006).
    server.on_frames_lost(sh)
    assert server.has_pending() is True
    server.on_one_rtt_received()
    assert server.done is True
    assert server.take_done() is True
    assert server.has_pending() is False
    server.on_frames_lost(sh)
    assert server.has_pending() is False
    assert server.probe_frames() == []
