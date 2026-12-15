"""AES-128-GCM packet protection (owner D)."""
from __future__ import annotations

from dataclasses import dataclass, field

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from quiclite.wire.errors import AuthError
from quiclite.wire.header import HEADER_LEN

KEY_LEN = 16
IV_LEN = 12
_MAX_PN = (1 << 64) - 1


def _nonce(iv: bytes, pn: int) -> bytes:
    """nonce = iv XOR (pn as a 12-byte big-endian number) (spec 01 section 4)."""
    if isinstance(pn, bool) or not 0 <= pn <= _MAX_PN:
        raise ValueError(f"packet number out of range: {pn}")
    pn_bytes = pn.to_bytes(IV_LEN, "big")
    return bytes(a ^ b for a, b in zip(iv, pn_bytes, strict=True))


@dataclass(frozen=True)
class PacketKeys:
    """Directional AES-128-GCM keys and IVs for 1-RTT packet protection."""

    send_key: bytes  # 16 bytes
    send_iv: bytes  # 12 bytes
    recv_key: bytes  # 16 bytes
    recv_iv: bytes  # 12 bytes
    _send_aead: AESGCM = field(init=False, repr=False, compare=False, hash=False)
    _recv_aead: AESGCM = field(init=False, repr=False, compare=False, hash=False)

    def __post_init__(self) -> None:
        if len(self.send_key) != KEY_LEN or len(self.recv_key) != KEY_LEN:
            raise ValueError(f"AES-128-GCM keys must be {KEY_LEN} bytes")
        if len(self.send_iv) != IV_LEN or len(self.recv_iv) != IV_LEN:
            raise ValueError(f"AES-128-GCM IVs must be {IV_LEN} bytes")
        object.__setattr__(self, "_send_aead", AESGCM(self.send_key))
        object.__setattr__(self, "_recv_aead", AESGCM(self.recv_key))

    def seal(self, header: bytes, pn: int, plaintext: bytes) -> bytes:
        """header = the 17 header bytes (used as AAD). Returns ciphertext || tag."""
        if len(header) != HEADER_LEN:
            raise ValueError(f"header AAD must be {HEADER_LEN} bytes, got {len(header)}")
        return self._send_aead.encrypt(_nonce(self.send_iv, pn), plaintext, header)

    def open(self, header: bytes, pn: int, ciphertext: bytes) -> bytes:
        """Raises AuthError (from quiclite.wire.errors) if the tag does not verify."""
        if len(header) != HEADER_LEN:
            raise ValueError(f"header AAD must be {HEADER_LEN} bytes, got {len(header)}")
        try:
            return self._recv_aead.decrypt(_nonce(self.recv_iv, pn), ciphertext, header)
        except InvalidTag as exc:
            raise AuthError("AEAD tag check failed") from exc
