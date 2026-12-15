"""E5: the man-in-the-middle attack against the unauthenticated handshake (owner E, E-W6-05).

The catalog row E5 asks for two things: show that an unpinned client and server both
complete a handshake with an attacker in the middle (and that the attacker reads the
plaintext), and, if server key pinning exists, that a pinned client refuses.

The attack runs in the simulator through ``tools/apps/mitm_demo.py``: the proxy terminates
the handshake on both sides with its own two ``Handshake`` objects, copies the application
data across in plaintext, and re-seals it with the other connection's keys.
"""
from __future__ import annotations

import pytest

from tools.apps.mitm_demo import MARKER, run_mitm

PUB_LEN = 32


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


@pytest.mark.skip("pinning not implemented")
def test_e5_pinned_client_rejects_the_mitm() -> None:
    """D-W6-01 (Ed25519 pinning) is still todo, so there is nothing to pin yet.

    When it lands, this test becomes: run the same proxy with a client that knows the real
    server's public key and expect ``ProtocolError`` instead of a completed handshake.
    """
