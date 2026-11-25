"""Key schedule (owner D)."""
from __future__ import annotations

from quiclite.core.crypto.aead import PacketKeys


def derive_keys(
    shared_secret: bytes, client_pub: bytes, server_pub: bytes, is_client: bool
) -> PacketKeys:
    raise NotImplementedError
