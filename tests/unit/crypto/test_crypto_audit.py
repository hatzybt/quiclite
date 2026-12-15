"""Regression tests for Stage 1 crypto & handshake audit findings (CRYPTO-01..CRYPTO-06)."""
from __future__ import annotations

import random

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.crypto.handshake import (
    CLIENT_HELLO,
    SERVER_HELLO,
    SIGNED_SERVER_HELLO,
    Handshake,
    pinned_client,
)
from quiclite.core.crypto.keys import derive_keys
from quiclite.wire.errors import ProtocolError
from quiclite.wire.frames import CryptoFrame

# RFC 7748 §6.1 low-order X25519 points.
LOW_ORDER_X25519 = [
    bytes(32),
    b"\x01" + bytes(31),
    bytes.fromhex("e0eb7a7c3b41b8ae1656e3faf19fc46ada098deb9c32b1fd866205165f49b800"),
    bytes.fromhex("5f9c95bca3508c24b1d0b1559c83ef5b04445cc4581c8e86d8224eddd09f1157"),
    bytes.fromhex("ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
    bytes.fromhex("edffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
    bytes.fromhex("eeffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
]

# All 8 small-order Edwards25519 points.
SMALL_ORDER_ED25519 = [
    bytes.fromhex("0000000000000000000000000000000000000000000000000000000000000000"),
    bytes.fromhex("0100000000000000000000000000000000000000000000000000000000000000"),
    bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"),
    bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"),
    bytes.fromhex("ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f"),
    bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85"),
    bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa"),
    bytes.fromhex("0000000000000000000000000000000000000000000000000000000000000080"),
]


def _ed25519_pair(seed: int) -> tuple[Ed25519PrivateKey, bytes]:
    key = Ed25519PrivateKey.from_private_bytes(random.Random(seed).randbytes(32))
    return key, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


@pytest.mark.parametrize("bad_pub", LOW_ORDER_X25519)
def test_crypto01_low_order_x25519_server_raises_protocol_error_without_wedging(
    bad_pub: bytes,
) -> None:
    """CRYPTO-01: low-order ClientHello raises ProtocolError, does not wedge or assert."""
    server = Handshake(False, random.Random(2))
    bad = CryptoFrame(0, bytes([CLIENT_HELLO]) + bad_pub)

    with pytest.raises(ProtocolError):
        server.on_crypto(bad)
    assert server.keys is None

    # Replay must still raise ProtocolError, never AssertionError.
    with pytest.raises(ProtocolError):
        server.on_crypto(bad)
    assert server.keys is None

    # A subsequent legitimate client must still succeed.
    client = Handshake(True, random.Random(1))
    reply = server.on_crypto(client.start()[0])
    assert len(reply) == 1
    assert client.on_crypto(reply[0]) == []
    assert server.keys is not None and client.keys is not None
    assert client.keys.send_key == server.keys.recv_key


@pytest.mark.parametrize("bad_pub", LOW_ORDER_X25519)
def test_crypto01_low_order_x25519_client_raises_protocol_error_without_wedging(
    bad_pub: bytes,
) -> None:
    """CRYPTO-01: low-order ServerHello (bare or signed) raises ProtocolError without wedging."""
    client = Handshake(True, random.Random(1))
    hello = client.start()[0]
    with pytest.raises(ProtocolError):
        client.on_crypto(CryptoFrame(0, bytes([SERVER_HELLO]) + bad_pub))
    assert client.keys is None

    # Signed low-order ServerHello on pinned client must also raise ProtocolError cleanly.
    signing_key, pub = _ed25519_pair(5)
    pinned = pinned_client(random.Random(1), pub)
    pinned_hello = pinned.start()[0]
    sig = signing_key.sign(pinned_hello.data[1:] + bad_pub)
    with pytest.raises(ProtocolError):
        pinned.on_crypto(CryptoFrame(0, bytes([SIGNED_SERVER_HELLO]) + bad_pub + sig))
    assert pinned.keys is None

    # Legitimate server still completes the handshake on the unpinned client.
    server = Handshake(False, random.Random(2))
    assert client.on_crypto(server.on_crypto(hello)[0]) == []
    assert client.keys is not None


@pytest.mark.parametrize("offset", [-5, -1, 1, 33, 999])
def test_crypto02_nonzero_crypto_offset_rejected(offset: int) -> None:
    """CRYPTO-02: CRYPTO frames with offset != 0 raise ProtocolError on both roles."""
    client = Handshake(True, random.Random(1))
    server = Handshake(False, random.Random(2))
    hello = client.start()[0]

    with pytest.raises(ProtocolError):
        server.on_crypto(CryptoFrame(offset, hello.data))
    assert server.keys is None

    reply = server.on_crypto(hello)[0]
    with pytest.raises(ProtocolError):
        client.on_crypto(CryptoFrame(offset, reply.data))
    assert client.keys is None


@pytest.mark.parametrize(
    "bad_pin",
    [
        *SMALL_ORDER_ED25519,
        b"\xff" * 32,  # non-canonical y >= p
        b"\x02" + bytes(31),  # non-curve y
        b"\x01" + bytes(30) + b"\x80",  # (0, 1) with invalid sign bit
    ],
)
def test_crypto03_enable_pinning_rejects_small_order_and_invalid_ed25519_keys(
    bad_pin: bytes,
) -> None:
    """CRYPTO-03: small-order and off-curve Ed25519 pins are rejected immediately."""
    with pytest.raises(ValueError):
        pinned_client(random.Random(1), bad_pin)


def test_crypto04_packet_keys_validates_lengths_pn_and_aad() -> None:
    """CRYPTO-04: PacketKeys enforces 16B keys, 12B IVs, uint64 pn, and 17B header AAD."""
    with pytest.raises(ValueError):
        PacketKeys(b"\x01" * 32, b"\x02" * 12, b"\x01" * 16, b"\x02" * 12)
    with pytest.raises(ValueError):
        PacketKeys(b"\x01" * 16, b"\x02" * 8, b"\x01" * 16, b"\x02" * 12)

    keys = PacketKeys(b"\x01" * 16, b"\x02" * 12, b"\x01" * 16, b"\x02" * 12)
    hdr = b"\x02" + bytes(16)
    ct = keys.seal(hdr, 0, b"hi")
    assert keys.open(hdr, 0, ct) == b"hi"
    ct_max = keys.seal(hdr, (1 << 64) - 1, b"hi")
    assert keys.open(hdr, (1 << 64) - 1, ct_max) == b"hi"

    for bad_pn in (-1, 1 << 64, 1 << 96, True):
        with pytest.raises(ValueError):
            keys.seal(hdr, bad_pn, b"hi")
        with pytest.raises(ValueError):
            keys.open(hdr, bad_pn, ct)

    for bad_hdr in (b"", b"\x02" * 16, b"\x02" * 18):
        with pytest.raises(ValueError):
            keys.seal(bad_hdr, 0, b"hi")
        with pytest.raises(ValueError):
            keys.open(bad_hdr, 0, ct)


def test_crypto05_derive_keys_validates_lengths_and_nonzero_secret() -> None:
    """CRYPTO-05: derive_keys rejects all-zero shared secrets and wrong-length inputs."""
    pub = b"\x03" * 32
    with pytest.raises(ValueError):
        derive_keys(bytes(32), pub, pub, True)
    with pytest.raises(ValueError):
        derive_keys(b"\x01" * 16, pub, pub, True)
    with pytest.raises(ValueError):
        derive_keys(b"\x01" * 32, b"\x02" * 10, pub, True)
    with pytest.raises(ValueError):
        derive_keys(b"\x01" * 32, pub, b"\x02" * 20, False)


def test_crypto06_enable_signing_or_pinning_after_completion_rejected() -> None:
    """CRYPTO-06: enabling signing or pinning after handshake completion raises ValueError."""
    client = Handshake(True, random.Random(1))
    server = Handshake(False, random.Random(2))
    reply = server.on_crypto(client.start()[0])
    client.on_crypto(reply[0])

    signing_key, pub = _ed25519_pair(9)
    with pytest.raises(ValueError):
        client.enable_pinning(pub)
    with pytest.raises(ValueError):
        server.enable_signing(signing_key)
