"""Ed25519 server key pinning (owner D, task D-W6-01, experiment E5, ADR 0007).

Two halves, both required by the catalog row E5:

- unpinned (the default): a proxy that swaps the server's public key is accepted, and the
  attacker owns the session - the documented limitation, demonstrated end to end in
  ``tools/apps/mitm_demo.py``;
- pinned via ``pinned_client``: the same swap raises ``ProtocolError`` and no keys are installed.

``Handshake.__init__(is_client, rng)`` is a frozen contract, so pinning is switched on by the
factories ``pinned_client`` and ``signing_server`` (see ADR 0007, option B).
"""
from __future__ import annotations

import inspect
import random

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.handshake import (
    HELLO_LEN,
    KEY_LEN,
    SIGNATURE_LEN,
    SIGNED_HELLO_LEN,
    SIGNED_SERVER_HELLO,
    Handshake,
    pinned_client,
    signing_server,
)
from quiclite.wire.errors import ProtocolError
from quiclite.wire.frames import CryptoFrame

CLIENT_SEED = 1
SERVER_SEED = 2
ATTACKER_SEED = 99
OTHER_SEED = 7


def ed25519(seed: int) -> tuple[Ed25519PrivateKey, bytes]:
    """A deterministic Ed25519 key pair and its raw 32-byte public key."""
    key = Ed25519PrivateKey.from_private_bytes(random.Random(seed).randbytes(32))
    return key, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def client_hello(handshake: Handshake) -> CryptoFrame:
    """The ClientHello frame and its public key."""
    frames = handshake.start()
    assert len(frames) == 1
    return frames[0]


def test_the_frozen_init_signature_is_untouched() -> None:
    """ADR 0007 option B: pinning must not change the frozen constructor (G1 contract)."""
    signature = inspect.signature(Handshake.__init__)
    parameters = [name for name in signature.parameters if name != "self"]
    assert parameters == ["is_client", "rng"]


def test_unpinned_pair_still_uses_the_33_byte_server_hello() -> None:
    """Nothing changes for the default handshake: 0x02 plus a bare public key."""
    client = Handshake(True, random.Random(CLIENT_SEED))
    server = Handshake(False, random.Random(SERVER_SEED))

    reply = server.on_crypto(client_hello(client))
    assert len(reply) == 1
    assert len(reply[0].data) == HELLO_LEN
    assert reply[0].data[0] == 0x02

    assert client.on_crypto(reply[0]) == []
    assert client.keys is not None and server.keys is not None
    assert client.keys.send_key == server.keys.recv_key
    assert server.keys.send_key == client.keys.recv_key


def test_signing_server_sends_a_signed_hello_that_verifies() -> None:
    """ServerHello is 0x03 || server_pub (32) || signature (64) over client_pub || server_pub."""
    key, public_key = ed25519(SERVER_SEED)
    client = Handshake(True, random.Random(CLIENT_SEED))
    server = signing_server(random.Random(SERVER_SEED), key)

    hello = client_hello(client)
    reply = server.on_crypto(hello)
    assert len(reply) == 1
    data = reply[0].data
    assert len(data) == SIGNED_HELLO_LEN == 1 + KEY_LEN + SIGNATURE_LEN
    assert data[0] == SIGNED_SERVER_HELLO == 0x03

    server_pub, signature = data[1 : 1 + KEY_LEN], data[1 + KEY_LEN :]
    assert len(server_pub) == KEY_LEN
    assert len(signature) == SIGNATURE_LEN
    # The signature is over both public keys, so neither side can be swapped.
    Ed25519PublicKey.from_public_bytes(public_key).verify(signature, hello.data[1:] + server_pub)


def test_pinned_client_accepts_the_real_server() -> None:
    """The happy path: the client knows the server's key, the handshake completes."""
    key, public_key = ed25519(SERVER_SEED)
    client = pinned_client(random.Random(CLIENT_SEED), public_key)
    server = signing_server(random.Random(SERVER_SEED), key)

    assert client.on_crypto(server.on_crypto(client_hello(client))[0]) == []

    assert client.keys is not None and server.keys is not None
    assert client.keys.send_key == server.keys.recv_key
    assert server.keys.send_key == client.keys.recv_key


def test_pinned_client_rejects_an_unsigned_server_hello() -> None:
    """A pinned client must not accept the old, unauthenticated 0x02 form."""
    _, public_key = ed25519(SERVER_SEED)
    client = pinned_client(random.Random(CLIENT_SEED), public_key)
    bare_server = Handshake(False, random.Random(SERVER_SEED))

    reply = bare_server.on_crypto(client_hello(client))
    assert len(reply) == 1 and reply[0].data[0] == 0x02

    with pytest.raises(ProtocolError):
        client.on_crypto(reply[0])
    assert client.keys is None


def test_pinned_client_rejects_a_mitm_that_replays_an_unsigned_hello() -> None:
    """E5: the attacker in the middle answers with its own plain handshake."""
    _, pinned = ed25519(SERVER_SEED)
    client = pinned_client(random.Random(CLIENT_SEED), pinned)
    attacker = Handshake(False, random.Random(ATTACKER_SEED))

    with pytest.raises(ProtocolError):
        client.on_crypto(attacker.on_crypto(client_hello(client))[0])
    assert client.keys is None


def test_pinned_client_rejects_a_mitm_that_signs_with_its_own_key() -> None:
    """E5: a signed hello from the attacker does not verify under the pinned key."""
    _, pinned = ed25519(SERVER_SEED)
    attacker_key, attacker_public = ed25519(ATTACKER_SEED)
    assert attacker_public != pinned
    client = pinned_client(random.Random(CLIENT_SEED), pinned)
    attacker = signing_server(random.Random(ATTACKER_SEED), attacker_key)

    reply = attacker.on_crypto(client_hello(client))
    assert reply[0].data[0] == SIGNED_SERVER_HELLO  # well formed, just not the right key

    with pytest.raises(ProtocolError):
        client.on_crypto(reply[0])
    assert client.keys is None


def test_pinned_client_rejects_a_different_real_server_key() -> None:
    """A pin protects one specific key: another real server is rejected too."""
    real_key, _ = ed25519(SERVER_SEED)
    _, other_public = ed25519(OTHER_SEED)
    client = pinned_client(random.Random(CLIENT_SEED), other_public)
    other_server = signing_server(random.Random(SERVER_SEED), real_key)

    with pytest.raises(ProtocolError):
        client.on_crypto(other_server.on_crypto(client_hello(client))[0])
    assert client.keys is None


def test_pinned_client_rejects_a_tampered_signature() -> None:
    """One flipped bit in the signature is enough: the tag-verified signature fails."""
    key, public_key = ed25519(SERVER_SEED)
    client = pinned_client(random.Random(CLIENT_SEED), public_key)
    server = signing_server(random.Random(SERVER_SEED), key)

    data = bytearray(server.on_crypto(client_hello(client))[0].data)
    data[-1] ^= 0x01

    with pytest.raises(ProtocolError):
        client.on_crypto(CryptoFrame(0, bytes(data)))
    assert client.keys is None


@pytest.mark.parametrize("length", [SIGNED_HELLO_LEN - 1, SIGNED_HELLO_LEN + 1, HELLO_LEN])
def test_pinned_client_rejects_malformed_hellos(length: int) -> None:
    """Wrong lengths are malformed, not a valid unsigned hello (spec 03 section 2 step 7)."""
    _, public_key = ed25519(SERVER_SEED)
    client = pinned_client(random.Random(CLIENT_SEED), public_key)

    data = bytes([SIGNED_SERVER_HELLO]) + bytes(length - 1)
    with pytest.raises(ProtocolError):
        client.on_crypto(CryptoFrame(0, data[:length]))
    assert client.keys is None


def test_unknown_message_type_is_still_rejected() -> None:
    """An unknown hello type is malformed for everyone, pinned or not."""
    client = Handshake(True, random.Random(CLIENT_SEED))
    with pytest.raises(ProtocolError):
        client.on_crypto(CryptoFrame(0, b"\x04" + bytes(KEY_LEN)))


def test_repeated_client_hello_resends_the_same_signed_hello() -> None:
    """A lost signed ServerHello is repaired with the identical frame (spec 03 section 2 step 6)."""
    key, public_key = ed25519(SERVER_SEED)
    client = pinned_client(random.Random(CLIENT_SEED), public_key)
    server = signing_server(random.Random(SERVER_SEED), key)

    hello = client_hello(client)
    first = server.on_crypto(hello)
    again = server.on_crypto(hello)
    assert first == again
    assert client.on_crypto(first[0]) == []
    assert client.on_crypto(again[0]) == []  # a duplicate must not change state


def test_unpinned_client_accepts_the_mitm_and_documents_the_limit() -> None:
    """The documented limitation: without a pin the attacker signs and owns the session."""
    real_key, _ = ed25519(SERVER_SEED)
    attacker_key, attacker_public = ed25519(ATTACKER_SEED)
    client = Handshake(True, random.Random(CLIENT_SEED))  # no pin on purpose
    attacker = signing_server(random.Random(ATTACKER_SEED), attacker_key)
    real_server = signing_server(random.Random(SERVER_SEED), real_key)

    hello = client_hello(client)
    reply = attacker.on_crypto(hello)
    server_pub = reply[0].data[1 : 1 + KEY_LEN]
    # Well formed and correctly signed - by the attacker, not by the pinned server.
    Ed25519PublicKey.from_public_bytes(attacker_public).verify(
        reply[0].data[1 + KEY_LEN :], hello.data[1:] + server_pub
    )
    assert client.on_crypto(reply[0]) == []

    assert client.keys is not None and attacker.keys is not None
    assert client.keys.send_key == attacker.keys.recv_key

    # Two sessions, exactly as in the E5 demo: the same ClientHello at the real server
    # produces a completely different key set, and the client cannot tell.
    real_server.on_crypto(hello)
    assert real_server.keys is not None
    assert client.keys.send_key != real_server.keys.recv_key


def test_factories_reject_wrong_arguments() -> None:
    """A wrong pin length or a factory on the wrong side is a bug in the caller, not on the wire."""
    key, public_key = ed25519(SERVER_SEED)
    with pytest.raises(ValueError):
        pinned_client(random.Random(1), b"too short")
    with pytest.raises(ValueError):
        pinned_client(random.Random(1), bytes(KEY_LEN + 1))
    with pytest.raises(ValueError):
        signing_server(random.Random(1), key).enable_pinning(public_key)
    with pytest.raises(ValueError):
        pinned_client(random.Random(1), public_key).enable_signing(key)
