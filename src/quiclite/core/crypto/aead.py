"""AES-128-GCM packet protection (owner D)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PacketKeys:
    send_key: bytes  # 16 bytes
    send_iv: bytes   # 12 bytes
    recv_key: bytes  # 16 bytes
    recv_iv: bytes   # 12 bytes

    def seal(self, header: bytes, pn: int, plaintext: bytes) -> bytes:
        """header = the 17 header bytes (used as AAD). Returns ciphertext || tag."""
        raise NotImplementedError

    def open(self, header: bytes, pn: int, ciphertext: bytes) -> bytes:
        """Raises AuthError (from quiclite.wire.errors) if the tag does not verify."""
        raise NotImplementedError
