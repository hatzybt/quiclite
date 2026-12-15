"""Key schedule (owner D)."""
from __future__ import annotations

import hmac

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from quiclite.core.crypto.aead import PacketKeys

_SECRET_LEN = 32
_ZERO_SECRET = bytes(_SECRET_LEN)


def derive_keys(
    shared_secret: bytes, client_pub: bytes, server_pub: bytes, is_client: bool
) -> PacketKeys:
    """Run HKDF-SHA256 for four labels with salt = client_pub || server_pub (spec 03 section 2)."""
    if len(shared_secret) != _SECRET_LEN:
        raise ValueError(f"shared_secret must be {_SECRET_LEN} bytes, got {len(shared_secret)}")
    if hmac.compare_digest(shared_secret, _ZERO_SECRET):
        raise ValueError("shared_secret must not be all-zero")
    if len(client_pub) != _SECRET_LEN or len(server_pub) != _SECRET_LEN:
        raise ValueError(f"public keys must be {_SECRET_LEN} bytes")

    salt = client_pub + server_pub

    def _derive(info: bytes, length: int) -> bytes:
        return HKDF(
            algorithm=hashes.SHA256(), length=length, salt=salt, info=info
        ).derive(shared_secret)

    c_key = _derive(b"quiclite c key", 16)
    c_iv = _derive(b"quiclite c iv", 12)
    s_key = _derive(b"quiclite s key", 16)
    s_iv = _derive(b"quiclite s iv", 12)

    if is_client:
        return PacketKeys(send_key=c_key, send_iv=c_iv, recv_key=s_key, recv_iv=s_iv)
    return PacketKeys(send_key=s_key, send_iv=s_iv, recv_key=c_key, recv_iv=c_iv)
