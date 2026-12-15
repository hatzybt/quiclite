"""E5: the man-in-the-middle attack against the unauthenticated handshake (owner E, E-W6-05).

The catalog row E5 asks for two things: show that an unpinned client and server both
complete a handshake with an attacker in the middle (and that the attacker reads the
plaintext), and, if server key pinning exists, that a pinned client refuses.

The attack runs in the simulator through ``tools/apps/mitm_demo.py``: the proxy terminates
the handshake on both sides with its own two ``Handshake`` objects, copies the application
data across in plaintext, and re-seals it with the other connection's keys.
"""
from __future__ import annotations

import random

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.handshake import SIGNED_SERVER_HELLO, pinned_client, signing_server
from quiclite.wire.errors import ProtocolError
from tools.apps.mitm_demo import MARKER, run_mitm

PUB_LEN = 32


def ed25519(seed: int) -> tuple[Ed25519PrivateKey, bytes]:
    """A deterministic Ed25519 key pair and its raw 32-byte public key."""
    key = Ed25519PrivateKey.from_private_bytes(random.Random(seed).randbytes(32))
    return key, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


@pytest.mark.parametrize("seed", [1, 42, 7])
def test_e5_unpinned_attacker_completes_handshakes_and_reads_marker(seed: int) -> None:
    """The attack succeeds: two sessions, the marker in plaintext in the middle."""
    result = run_mitm(seed=seed)

    # Both real ends finished their handshake - with the attacker, not with each other.
    assert result.completed is True, "the transfer did not finish before the virtual deadline"
    assert result.two_sessions, "client and server ended up with the same keys: no attack"
    assert result.server_saw_attacker_key, "the server was given the real client's key"

    # The attacker's two handshakes really sit one on each leg.
    assert result.proxy_server_key == result.client_send_key
    assert result.proxy_client_key == result.server_recv_key
    assert result.client_hello_pub != result.proxy_hello_pub
    assert len(result.client_hello_pub) == PUB_LEN
    assert len(result.proxy_hello_pub) == PUB_LEN

    # The plaintext is readable in the middle, and both real ends still get their bytes.
    assert result.attacker_saw == MARKER
    assert result.server_got == MARKER
    assert result.client_got.startswith(b"ROGER-")


def test_e5_mitm_is_deterministic_for_a_seed() -> None:
    """The same seed replays the same attack, so a failure can be reproduced."""
    first = run_mitm(seed=11)
    second = run_mitm(seed=11)
    assert first.attacker_saw == second.attacker_saw == MARKER
    assert first.client_hello_pub == second.client_hello_pub
    assert first.proxy_hello_pub == second.proxy_hello_pub
    assert first.client_send_key == second.client_send_key
    assert first.transcript == second.transcript


def test_e5_transcript_reports_the_attack() -> None:
    """The printed transcript (step 3 of the task) says what happened, for the journal."""
    result = run_mitm(seed=42)
    text = "\n".join(result.transcript)
    assert "the attacker reads them in plaintext: " + MARKER.decode() in text
    assert "two different sessions" in text
    assert "verdict: UNPINNED handshake -> the attack succeeds" in text
    assert "completed=True" in text


def test_e5_pinned_client_rejects_the_mitm() -> None:
    """With D-W6-01 pinning the same attack fails: the client knows the server's key.

    This half runs at the handshake level. ``run_mitm`` builds its client from ``Connection``,
    and ADR 0007 (option B) deliberately keeps ``Connection`` unpinned, so the shrinking is not
    in the demo path - but the two messages exchanged here are exactly the ones the demo swaps:
    the client's ClientHello and the attacker's own signed ServerHello.
    """
    server_key, pinned = ed25519(5)
    attacker_key, attacker_public = ed25519(6)
    assert attacker_public != pinned

    client = pinned_client(random.Random(1), pinned)
    hello = client.start()[0]

    # Positive control, so this test cannot pass by rejecting everything: the real server's
    # signed ServerHello is accepted and installs keys.
    real_server = signing_server(random.Random(5), server_key)
    accepting = pinned_client(random.Random(1), pinned)
    assert accepting.on_crypto(real_server.on_crypto(hello)[0]) == []
    assert accepting.keys is not None
    assert accepting.keys.send_key == real_server.keys.recv_key  # type: ignore[union-attr]

    # The attack: the proxy answers the same ClientHello with its OWN signed ServerHello.
    attacker = signing_server(random.Random(6), attacker_key)
    reply = attacker.on_crypto(hello)[0]
    assert reply.data[0] == SIGNED_SERVER_HELLO  # well formed, just not the pinned key

    with pytest.raises(ProtocolError):
        client.on_crypto(reply)
    assert client.keys is None
