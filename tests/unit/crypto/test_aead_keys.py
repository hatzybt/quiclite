"""Unit tests for AES-128-GCM packet protection and the key schedule (owner D, task D-W1-01)."""
from __future__ import annotations

import hashlib
import hmac

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.crypto.keys import derive_keys
from quiclite.wire.errors import AuthError

KEY = bytes(range(16))
IV = bytes(range(12))


def make_keys() -> PacketKeys:
    """A PacketKeys whose send and recv sides match, so seal/open round-trip on one object."""
    return PacketKeys(send_key=KEY, send_iv=IV, recv_key=KEY, recv_iv=IV)


def make_header(pn: int) -> bytes:
    """A realistic 17-byte ONE_RTT header: flags, 8-byte CID, 8-byte big-endian pn."""
    return b"\x02" + bytes(range(8)) + pn.to_bytes(8, "big")


def flip_bit(data: bytes, index: int) -> bytes:
    """Return data with bit 0 of byte `index` flipped."""
    return data[:index] + bytes([data[index] ^ 0x01]) + data[index + 1 :]


def nonce_by_hand(iv: bytes, pn: int) -> bytes:
    """Build nonce = iv XOR (pn as a 12-byte big-endian number), without using PacketKeys."""
    pn_bytes = pn.to_bytes(12, "big")
    return bytes(a ^ b for a, b in zip(iv, pn_bytes, strict=True))


def independent_hkdf(ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    """HKDF-SHA256 using only stdlib hmac/hashlib; one expand block is enough (length <= 32)."""
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    t1 = hmac.new(prk, info + b"\x01", hashlib.sha256).digest()
    return t1[:length]


# (a) Round trip: seal then open returns the plaintext.
def test_round_trip() -> None:
    keys = make_keys()
    pn = 7
    header = make_header(pn)
    plaintext = b"hello quiclite"

    sealed = keys.seal(header, pn, plaintext)

    assert keys.open(header, pn, sealed) == plaintext


# (b) Flip one bit of header, ciphertext or tag: open raises AuthError.
@pytest.mark.parametrize("target", ["header", "ciphertext", "tag"])
def test_flip_one_bit_raises_auth_error(target: str) -> None:
    keys = make_keys()
    pn = 7
    header = make_header(pn)
    sealed = keys.seal(header, pn, b"some payload bytes")

    if target == "header":
        header = flip_bit(header, 0)
    elif target == "ciphertext":
        sealed = flip_bit(sealed, 0)
    else:
        sealed = flip_bit(sealed, len(sealed) - 1)

    with pytest.raises(AuthError):
        keys.open(header, pn, sealed)


# (c) Wrong pn raises AuthError (the nonce would be different).
def test_wrong_pn_raises_auth_error() -> None:
    keys = make_keys()
    pn = 7
    header = make_header(pn)
    sealed = keys.seal(header, pn, b"payload")

    with pytest.raises(AuthError):
        keys.open(header, pn + 1, sealed)


# (d) Nonce test: hand-built iv XOR pn must match AESGCM encrypt with the same nonce.
def test_nonce_matches_aesgcm_directly() -> None:
    keys = make_keys()
    pn = 7
    header = make_header(pn)
    plaintext = b"nonce check"

    nonce = nonce_by_hand(IV, pn)
    expected = AESGCM(KEY).encrypt(nonce, plaintext, header)

    assert keys.seal(header, pn, plaintext) == expected


# (e) Key schedule known answer against an independent stdlib HKDF.
def test_key_schedule_known_answer() -> None:
    client_priv = X25519PrivateKey.from_private_bytes(b"\x01" * 32)
    server_priv = X25519PrivateKey.from_private_bytes(b"\x02" * 32)
    client_pub = client_priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    server_pub = server_priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    server_pub_key = X25519PublicKey.from_public_bytes(server_pub)
    client_pub_key = X25519PublicKey.from_public_bytes(client_pub)
    shared = client_priv.exchange(server_pub_key)
    assert shared == server_priv.exchange(client_pub_key)

    salt = client_pub + server_pub
    c_key = independent_hkdf(shared, salt, b"quiclite c key", 16)
    c_iv = independent_hkdf(shared, salt, b"quiclite c iv", 12)
    s_key = independent_hkdf(shared, salt, b"quiclite s key", 16)
    s_iv = independent_hkdf(shared, salt, b"quiclite s iv", 12)

    client = derive_keys(shared, client_pub, server_pub, True)
    server = derive_keys(shared, client_pub, server_pub, False)

    assert client.send_key == c_key
    assert client.send_iv == c_iv
    assert client.recv_key == s_key
    assert client.recv_iv == s_iv
    assert server.send_key == s_key
    assert server.send_iv == s_iv
    assert server.recv_key == c_key
    assert server.recv_iv == c_iv

    # Client and server derive crossed-equal keys.
    assert client.send_key == server.recv_key
    assert client.send_iv == server.recv_iv
    assert server.send_key == client.recv_key
    assert server.send_iv == client.recv_iv
