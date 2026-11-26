"""AES-128-GCM packet protection (owner D)."""
from __future__ import annotations

from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from quiclite.wire.errors import AuthError


def _nonce(iv: bytes, pn: int) -> bytes:
    """nonce = iv XOR (pn as a 12-byte big-endian number) (spec 01 section 4)."""
    pn_bytes = pn.to_bytes(12, "big")
    return bytes(a ^ b for a, b in zip(iv, pn_bytes, strict=True))


@dataclass(frozen=True)
class PacketKeys:
    send_key: bytes  # 16 bytes
    send_iv: bytes  # 12 bytes
    recv_key: bytes  # 16 bytes
    recv_iv: bytes  # 12 bytes

    def seal(self, header: bytes, pn: int, plaintext: bytes) -> bytes:
        """header = the 17 header bytes (used as AAD). Returns ciphertext || tag."""
        return AESGCM(self.send_key).encrypt(_nonce(self.send_iv, pn), plaintext, header)

    def open(self, header: bytes, pn: int, ciphertext: bytes) -> bytes:
        """Raises AuthError (from quiclite.wire.errors) if the tag does not verify."""
        try:
            return AESGCM(self.recv_key).decrypt(_nonce(self.recv_iv, pn), ciphertext, header)
        except InvalidTag as exc:
            raise AuthError("AEAD tag check failed") from exc
