"""Tab 3 engine: E5 MITM attack vs. Ed25519 key pinning (delegated to mitm_demo)."""
from __future__ import annotations

from typing import Any

from tools.apps.mitm_demo import MARKER, run_mitm, run_pinned_direct, run_pinned_mitm


def _fp(data: bytes) -> str:
    return data[:6].hex() if data else "—"


class MitmEngine:
    """Runs real simulated E5 unpinned MITM, pinned MITM defense, or direct pinned handshake."""

    def __init__(self) -> None:
        self.last_result: dict[str, Any] = self.run(mode="unpinned_attack", seed=42)

    def run(
        self,
        *,
        mode: str = "unpinned_attack",
        seed: int = 42,
        marker: str = MARKER.decode("utf-8"),
    ) -> dict[str, Any]:
        marker_bytes = marker.encode("utf-8") or MARKER
        if mode == "unpinned_attack":
            result = self._format_unpinned(seed, marker, marker_bytes)
        elif mode == "pinned_attack":
            result = self._format_pinned_attack(seed, marker, marker_bytes)
        else:
            result = self._format_pinned_direct(seed, marker, marker_bytes)
        self.last_result = result
        return result

    def _format_unpinned(self, seed: int, marker: str, marker_bytes: bytes) -> dict[str, Any]:
        res = run_mitm(seed=seed, marker=marker_bytes)
        return {
            "mode": "unpinned_attack",
            "seed": seed,
            "marker": marker,
            "verdict": "compromised",
            "headline": "MITM succeeded — attacker decrypted plaintext",
            "summary": (
                "Default QUIC-lite uses bare X25519 keys with no signature. The proxy "
                "terminated two separate handshakes and relayed every byte in plaintext."
            ),
            "two_sessions": res.two_sessions,
            "attacker_saw": res.attacker_saw.decode("utf-8", errors="replace"),
            "server_got": res.server_got.decode("utf-8", errors="replace"),
            "client_got": res.client_got.decode("utf-8", errors="replace"),
            "elapsed_ms": round(res.elapsed_s * 1000.0, 1),
            "keys": {
                "client_hello_pub": _fp(res.client_hello_pub),
                "proxy_hello_pub": _fp(res.proxy_hello_pub),
                "client_send_key": _fp(res.client_send_key),
                "proxy_server_key": _fp(res.proxy_server_key),
                "proxy_client_key": _fp(res.proxy_client_key),
                "server_recv_key": _fp(res.server_recv_key),
            },
            "steps": [
                {
                    "n": 1,
                    "from": "client",
                    "to": "proxy",
                    "label": "ClientHello (0x01)",
                    "detail": f"X25519 pub {_fp(res.client_hello_pub)}",
                    "status": "intercepted",
                },
                {
                    "n": 2,
                    "from": "proxy",
                    "to": "server",
                    "label": "Forged ClientHello (0x01)",
                    "detail": f"Proxy swaps in pub {_fp(res.proxy_hello_pub)}",
                    "status": "danger",
                },
                {
                    "n": 3,
                    "from": "proxy",
                    "to": "client",
                    "label": "Proxy ServerHello (0x02)",
                    "detail": (
                        f"Session A key {_fp(res.client_send_key)} != "
                        f"Session B key {_fp(res.server_recv_key)}"
                    ),
                    "status": "danger",
                },
                {
                    "n": 4,
                    "from": "client",
                    "to": "proxy",
                    "label": f"1-RTT STREAM ({len(marker_bytes)} B)",
                    "detail": (
                        "Attacker decrypts: "
                        f"{res.attacker_saw.decode('utf-8', 'replace')}"
                    ),
                    "status": "danger",
                },
                {
                    "n": 5,
                    "from": "proxy",
                    "to": "server",
                    "label": "Re-sealed STREAM",
                    "detail": f"Server receives {len(res.server_got)} B unaware of proxy",
                    "status": "intercepted",
                },
                {
                    "n": 6,
                    "from": "server",
                    "to": "client",
                    "label": f"Reply: {res.client_got.decode('utf-8', 'replace')}",
                    "detail": "Relayed through proxy; neither endpoint detects MITM",
                    "status": "danger",
                },
            ],
            "transcript": list(res.transcript),
        }

    def _format_pinned_attack(self, seed: int, marker: str, marker_bytes: bytes) -> dict[str, Any]:
        res = run_pinned_mitm(seed=seed, marker=marker_bytes)
        return {
            "mode": "pinned_attack",
            "seed": seed,
            "marker": marker,
            "verdict": "blocked" if res.blocked else "compromised",
            "headline": "MITM blocked — Ed25519 signature rejected",
            "summary": (
                "The client pinned the real server's Ed25519 public key (ADR 0007). When the "
                "proxy returned a ServerHello signed with its own key, verification failed "
                "immediately before any 1-RTT keys were installed or application bytes sent."
            ),
            "two_sessions": False,
            "attacker_saw": "(none — handshake aborted before STREAM send)",
            "server_got": "(none)",
            "client_got": res.error_text,
            "elapsed_ms": round(res.elapsed_s * 1000.0, 1),
            "keys": {
                "client_hello_pub": _fp(res.client_hello_pub),
                "proxy_hello_pub": _fp(res.attacker_pub),
                "client_send_key": "none (aborted)",
                "proxy_server_key": _fp(res.server_pin_pub) + " (pinned)",
                "proxy_client_key": "rejected",
                "server_recv_key": "untouched",
            },
            "steps": [
                {
                    "n": 1,
                    "from": "client",
                    "to": "proxy",
                    "label": "ClientHello (0x01)",
                    "detail": f"Client pins server Ed25519 {_fp(res.server_pin_pub)}",
                    "status": "ok",
                },
                {
                    "n": 2,
                    "from": "proxy",
                    "to": "client",
                    "label": "Forged Signed ServerHello (0x03)",
                    "detail": "Proxy signs with attacker Ed25519 key (lacks server private key)",
                    "status": "danger",
                },
                {
                    "n": 3,
                    "from": "client",
                    "to": "client",
                    "label": "Ed25519 verify(client_pub || server_pub)",
                    "detail": res.error_text,
                    "status": "blocked",
                },
                {
                    "n": 4,
                    "from": "client",
                    "to": "proxy",
                    "label": "0 bytes transmitted",
                    "detail": f"Secret '{marker[:32]}' never left the client",
                    "status": "ok",
                },
            ],
            "transcript": list(res.transcript),
        }

    def _format_pinned_direct(self, seed: int, marker: str, marker_bytes: bytes) -> dict[str, Any]:
        res = run_pinned_direct(seed=seed, marker=marker_bytes)
        return {
            "mode": "pinned_direct",
            "seed": seed,
            "marker": marker,
            "verdict": "verified" if res.completed else "failed",
            "headline": "Direct pinned handshake verified — single shared key",
            "summary": (
                "With no attacker present, the server signs client_pub || server_pub in a 97-byte "
                "0x03 ServerHello. The client verifies the Ed25519 signature and both sides derive "
                "the exact same 1-RTT AEAD key set."
            ),
            "two_sessions": False,
            "attacker_saw": "(no proxy present)",
            "server_got": res.server_got.decode("utf-8", errors="replace"),
            "client_got": res.client_got.decode("utf-8", errors="replace"),
            "elapsed_ms": round(res.elapsed_s * 1000.0, 1),
            "keys": {
                "client_hello_pub": _fp(res.client_hello_pub),
                "proxy_hello_pub": "—",
                "client_send_key": _fp(res.client_send_key),
                "proxy_server_key": _fp(res.server_pin_pub) + " (pinned)",
                "proxy_client_key": "—",
                "server_recv_key": _fp(res.server_recv_key),
            },
            "steps": [
                {
                    "n": 1,
                    "from": "client",
                    "to": "server",
                    "label": "ClientHello (0x01)",
                    "detail": f"X25519 pub {_fp(res.client_hello_pub)}",
                    "status": "ok",
                },
                {
                    "n": 2,
                    "from": "server",
                    "to": "client",
                    "label": "Signed ServerHello (0x03, 97 B)",
                    "detail": f"Signed with Ed25519 {_fp(res.server_pin_pub)}",
                    "status": "ok",
                },
                {
                    "n": 3,
                    "from": "client",
                    "to": "server",
                    "label": "Keys match & 1-RTT encrypted",
                    "detail": (
                        f"client.send_key == server.recv_key == {_fp(res.client_send_key)}"
                    ),
                    "status": "ok",
                },
            ],
            "transcript": list(res.transcript),
        }
