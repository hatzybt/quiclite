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
        self._my_pub = self._private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self._peer_pub: bytes | None = None
        self._server_hello_frame: CryptoFrame | None = None
        self._keys: PacketKeys | None = None

    def start(self) -> list[CryptoFrame]:
        """Client: returns [ClientHello]. Server: returns []."""
        if self._is_client:
            return [CryptoFrame(0, bytes([CLIENT_HELLO]) + self._my_pub)]
        return []

    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]:
        """Returns frames to send back ([] when nothing to send). Idempotent for repeated hellos."""
        if self._is_client:
            return self._on_server_hello(frame)
        return self._on_client_hello(frame)

    @staticmethod
    def _parse_hello(data: bytes, expected_type: int) -> bytes:
        if len(data) != HELLO_LEN or data[0] != expected_type:
            raise ProtocolError("malformed handshake hello")
        return data[1:]

    def _shared_secret(self, peer_pub: bytes) -> bytes:
        return self._private.exchange(X25519PublicKey.from_public_bytes(peer_pub))

    def _on_server_hello(self, frame: CryptoFrame) -> list[CryptoFrame]:
        server_pub = self._parse_hello(frame.data, SERVER_HELLO)
        if self._peer_pub is not None:
            # A repeated (or later) ServerHello must not change state or keys.
            return []

        self._peer_pub = server_pub
        self._keys = derive_keys(self._shared_secret(server_pub), self._my_pub, server_pub, True)
        return []

    def _on_client_hello(self, frame: CryptoFrame) -> list[CryptoFrame]:
        client_pub = self._parse_hello(frame.data, CLIENT_HELLO)
        if self._peer_pub is not None:
            if client_pub == self._peer_pub:
                # Repair a lost ServerHello by sending the exact same frame again.
                assert self._server_hello_frame is not None
                return [self._server_hello_frame]
            return []

        self._peer_pub = client_pub
        self._keys = derive_keys(self._shared_secret(client_pub), client_pub, self._my_pub, False)
        self._server_hello_frame = CryptoFrame(0, bytes([SERVER_HELLO]) + self._my_pub)
        return [self._server_hello_frame]

    @property
    def keys(self) -> PacketKeys | None:
        """None until the handshake is complete on this side."""
        return self._keys
