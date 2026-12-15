"""1-RTT handshake over CRYPTO frames (owner D).

Optional Ed25519 server authentication (ADR 0007, experiment E5): a server built with
``signing_server`` signs ``client_pub || server_pub`` and sends
``0x03 || server_pub (32) || signature (64)`` instead of the bare
``0x02 || server_pub (32)``; a client built with ``pinned_client`` accepts only a signed
ServerHello whose key is the pinned one and whose signature verifies. Without those two
factories nothing changes: the handshake is still unauthenticated and open to a man in the
middle, which is exactly what ``tools/apps/mitm_demo.py`` demonstrates.

``Handshake.__init__(is_client, rng)`` is a frozen contract (G1), which is why the two
factories exist instead of keyword arguments.
"""
from __future__ import annotations

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.crypto.keys import derive_keys
from quiclite.core.interfaces import Rng
from quiclite.wire.errors import ProtocolError
from quiclite.wire.frames import CryptoFrame

CLIENT_HELLO = 0x01
SERVER_HELLO = 0x02
SIGNED_SERVER_HELLO = 0x03
KEY_LEN = 32
SIGNATURE_LEN = 64
HELLO_LEN = 1 + KEY_LEN
SIGNED_HELLO_LEN = 1 + KEY_LEN + SIGNATURE_LEN


class Handshake:
    def __init__(self, is_client: bool, rng: Rng) -> None:
        self._is_client = is_client
        self._private = X25519PrivateKey.from_private_bytes(rng.randbytes(KEY_LEN))
        self._my_pub = self._private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self._peer_pub: bytes | None = None
        self._server_hello_frame: CryptoFrame | None = None
        self._keys: PacketKeys | None = None
        self._signing_key: Ed25519PrivateKey | None = None
        self._pinned_public_key: bytes | None = None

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

    def enable_signing(self, signing_key: Ed25519PrivateKey) -> None:
        """Make this (server) handshake sign its ServerHello. Used by ``signing_server``."""
        if self._is_client:
            raise ValueError("only a server handshake can sign its ServerHello")
        self._signing_key = signing_key

    def enable_pinning(self, pinned_public_key: bytes) -> None:
        """Make this (client) handshake require the server's pinned key. See ``pinned_client``."""
        if not self._is_client:
            raise ValueError("only a client handshake can pin a server key")
        if len(pinned_public_key) != KEY_LEN:
            raise ValueError(
                f"pinned public key must be {KEY_LEN} bytes, got {len(pinned_public_key)}"
            )
        self._pinned_public_key = bytes(pinned_public_key)

    @staticmethod
    def _parse_hello(data: bytes, expected_type: int) -> bytes:
        if len(data) != HELLO_LEN or data[0] != expected_type:
            raise ProtocolError("malformed handshake hello")
        return data[1:]

    @staticmethod
    def _parse_server_hello(data: bytes) -> tuple[bytes, bytes | None]:
        """Return (server public key, signature or None) for a bare or signed ServerHello."""
        if len(data) == HELLO_LEN and data[0] == SERVER_HELLO:
            return data[1:], None
        if len(data) == SIGNED_HELLO_LEN and data[0] == SIGNED_SERVER_HELLO:
            return data[1 : 1 + KEY_LEN], data[1 + KEY_LEN :]
        raise ProtocolError("malformed handshake hello")

    def _shared_secret(self, peer_pub: bytes) -> bytes:
        return self._private.exchange(X25519PublicKey.from_public_bytes(peer_pub))

    def _server_hello(self, client_pub: bytes) -> bytes:
        """The ServerHello for this client key: signed when a signing key is set."""
        if self._signing_key is None:
            return bytes([SERVER_HELLO]) + self._my_pub
        signature = self._signing_key.sign(client_pub + self._my_pub)
        return bytes([SIGNED_SERVER_HELLO]) + self._my_pub + signature

    def _check_pinned(self, server_pub: bytes, signature: bytes | None) -> None:
        """A pinned client only accepts a ServerHello signed by the pinned Ed25519 key (ADR 0007).

        The pinned key authenticates the *signature*; the key inside the hello is the X25519 key
        the session is built from, which is a different key type and must not be compared to it.
        """
        pinned = self._pinned_public_key
        if pinned is None:
            return
        if signature is None:
            raise ProtocolError("pinned client requires a signed ServerHello")
        try:
            Ed25519PublicKey.from_public_bytes(pinned).verify(
                signature, self._my_pub + server_pub
            )
        except InvalidSignature as exc:
            raise ProtocolError("bad ServerHello signature") from exc

    def _on_server_hello(self, frame: CryptoFrame) -> list[CryptoFrame]:
        server_pub, signature = self._parse_server_hello(frame.data)
        if self._peer_pub is not None:
            # A repeated (or later) ServerHello must not change state or keys.
            return []

        self._check_pinned(server_pub, signature)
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
        self._server_hello_frame = CryptoFrame(0, self._server_hello(client_pub))
        return [self._server_hello_frame]

    @property
    def keys(self) -> PacketKeys | None:
        """None until the handshake is complete on this side."""
        return self._keys


def signing_server(rng: Rng, signing_key: Ed25519PrivateKey) -> Handshake:
    """A server handshake that signs its ServerHello with ``signing_key`` (message type 0x03)."""
    handshake = Handshake(False, rng)
    handshake.enable_signing(signing_key)
    return handshake


def pinned_client(rng: Rng, pinned_public_key: bytes) -> Handshake:
    """A client handshake that only accepts a ServerHello signed by ``pinned_public_key``."""
    handshake = Handshake(True, rng)
    handshake.enable_pinning(pinned_public_key)
    return handshake
