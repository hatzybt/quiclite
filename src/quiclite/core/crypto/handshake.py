"""1-RTT handshake over CRYPTO frames (owner D)."""
from __future__ import annotations

from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.interfaces import Rng
from quiclite.wire.frames import CryptoFrame


class Handshake:
    def __init__(self, is_client: bool, rng: Rng) -> None:
        raise NotImplementedError

    def start(self) -> list[CryptoFrame]:
        """Client: returns [ClientHello]. Server: returns []."""
        raise NotImplementedError

    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]:
        """Returns frames to send back ([] when nothing to send). Idempotent for repeated hellos."""
        raise NotImplementedError

    @property
    def keys(self) -> PacketKeys | None:
        """None until the handshake is complete on this side."""
        raise NotImplementedError
