"""Unit tests for the client side of the handshake (owner D, task D-W2-01)."""
from __future__ import annotations

import random

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.handshake import Handshake
from quiclite.core.crypto.keys import derive_keys
from quiclite.wire.errors import ProtocolError
from quiclite.wire.frames import CryptoFrame

SERVER_SEED = 2


def make_client(seed: int = 1) -> Handshake:
    return Handshake(True, random.Random(seed))


def make_server_pub() -> bytes:
    private = X25519PrivateKey.from_private_bytes(random.Random(SERVER_SEED).randbytes(32))
    return private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def server_hello() -> CryptoFrame:
    return CryptoFrame(0, b"\x02" + make_server_pub())


def test_client_hello_is_deterministic_and_33_bytes() -> None:
    frames = make_client().start()

    assert len(frames) == 1
    hello = frames[0]
    assert hello.offset == 0
    assert len(hello.data) == 33
    assert hello.data[0] == 0x01
    assert hello == make_client().start()[0]


def test_server_start_returns_no_frames() -> None:
    assert Handshake(False, random.Random(1)).start() == []


def test_keys_are_none_before_server_hello() -> None:
    client = make_client()
    client.start()

    assert client.keys is None


def test_server_hello_completes_handshake_with_crossed_keys() -> None:
    client = make_client()
    client_pub = client.start()[0].data[1:]
    server_pub = make_server_pub()

    assert client.on_crypto(CryptoFrame(0, b"\x02" + server_pub)) == []

    server_private = X25519PrivateKey.from_private_bytes(
        random.Random(SERVER_SEED).randbytes(32)
    )
    shared = server_private.exchange(X25519PublicKey.from_public_bytes(client_pub))
    expected = derive_keys(shared, client_pub, server_pub, True)
    server_keys = derive_keys(shared, client_pub, server_pub, False)

    assert client.keys == expected
    assert client.keys is not None
    assert client.keys.send_key == server_keys.recv_key
    assert client.keys.recv_key == server_keys.send_key


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x02" + b"\x00" * 31,
        b"\x02" + b"\x00" * 33,
        b"\x03" + b"\x00" * 32,
    ],
)
def test_bad_server_hello_raises_protocol_error(data: bytes) -> None:
    client = make_client()
    client.start()

    with pytest.raises(ProtocolError):
        client.on_crypto(CryptoFrame(0, data))
    assert client.keys is None


def test_repeated_server_hello_changes_nothing() -> None:
    client = make_client()
    client.start()
    hello = server_hello()

    assert client.on_crypto(hello) == []
    keys = client.keys
    assert keys is not None

    assert client.on_crypto(hello) == []
    assert client.keys is keys
