"""1-RTT handshake over CRYPTO frames (owner D)."""
from __future__ import annotations

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.crypto.keys import derive_keys
from quiclite.core.interfaces import Rng
from quiclite.wire.errors import ProtocolError
from quiclite.wire.frames import CryptoFrame

CLIENT_HELLO = 0x01
SERVER_HELLO = 0x02
KEY_LEN = 32
HELLO_LEN = 1 + KEY_LEN


class Handshake:
    def __init__(self, is_client: bool, rng: Rng) -> None:
        self._is_client = is_client
        self._private = X25519PrivateKey.from_private_bytes(rng.randbytes(KEY_LEN))
        self._client_pub = self._private.public_key().public_bytes(
            Encoding.Raw, PublicFormat.Raw
        )
        self._server_pub: bytes | None = None
        self._keys: PacketKeys | None = None

    def start(self) -> list[CryptoFrame]:
        """Client: returns [ClientHello]. Server: returns []."""
        if self._is_client:
            return [CryptoFrame(0, bytes([CLIENT_HELLO]) + self._client_pub)]
        return []

    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]:
        """Returns frames to send back ([] when nothing to send). Idempotent for repeated hellos."""
        if not self._is_client:
            raise NotImplementedError("server side of the handshake is task D-W2-02")
        return self._on_server_hello(frame)

    def _on_server_hello(self, frame: CryptoFrame) -> list[CryptoFrame]:
        data = frame.data
        if len(data) != HELLO_LEN or data[0] != SERVER_HELLO:
            raise ProtocolError("malformed ServerHello")
        server_pub = data[1:]

        if self._server_pub is not None:
            # A repeated hello must not change state or keys.
            return []

        self._server_pub = server_pub
        shared = self._private.exchange(X25519PublicKey.from_public_bytes(server_pub))
        self._keys = derive_keys(shared, self._client_pub, server_pub, True)
        return []

    @property
    def keys(self) -> PacketKeys | None:
        """None until the handshake is complete on this side."""
        return self._keys
