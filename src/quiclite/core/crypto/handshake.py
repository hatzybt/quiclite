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

import hmac
from collections.abc import Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.crypto.keys import derive_keys
from quiclite.core.interfaces import Rng
from quiclite.wire.errors import ProtocolError
from quiclite.wire.frames import CryptoFrame, Frame, encoded_size

CLIENT_HELLO = 0x01
SERVER_HELLO = 0x02
SIGNED_SERVER_HELLO = 0x03
KEY_LEN = 32
SIGNATURE_LEN = 64
HELLO_LEN = 1 + KEY_LEN
SIGNED_HELLO_LEN = 1 + KEY_LEN + SIGNATURE_LEN

_ED25519_P = (1 << 255) - 19
_ED25519_D = (-121665 * pow(121666, -1, _ED25519_P)) % _ED25519_P
_ED25519_SQRT_M1 = pow(2, (_ED25519_P - 1) // 4, _ED25519_P)
_ED25519_SMALL_ORDER = frozenset(
    bytes.fromhex(h)
    for h in (
        "0000000000000000000000000000000000000000000000000000000000000000",
        "0100000000000000000000000000000000000000000000000000000000000000",
        "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
        "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a",
        "ecffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff7f",
        "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85",
        "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa",
        "0000000000000000000000000000000000000000000000000000000000000080",
    )
)


def _validate_ed25519_public_key(raw: bytes) -> Ed25519PublicKey:
    """Validate canonical Edwards25519 point encoding and reject small-order keys."""
    if len(raw) != KEY_LEN:
        raise ValueError(f"pinned public key must be {KEY_LEN} bytes, got {len(raw)}")
    if raw in _ED25519_SMALL_ORDER:
        raise ValueError("pinned Ed25519 public key has small order")
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    sign = raw[31] >> 7
    if y >= _ED25519_P:
        raise ValueError("pinned Ed25519 public key is not canonically encoded")
    u = (y * y - 1) % _ED25519_P
    v = (_ED25519_D * y * y + 1) % _ED25519_P
    x2 = (u * pow(v, _ED25519_P - 2, _ED25519_P)) % _ED25519_P
    if x2 == 0:
        if sign != 0:
            raise ValueError("pinned Ed25519 public key has invalid sign bit")
        raise ValueError("pinned Ed25519 public key has small order")
    x = pow(x2, (_ED25519_P + 3) // 8, _ED25519_P)
    if (x * x - x2) % _ED25519_P != 0:
        x = (x * _ED25519_SQRT_M1) % _ED25519_P
    if (x * x - x2) % _ED25519_P != 0:
        raise ValueError("pinned Ed25519 public key is not on curve")
    return Ed25519PublicKey.from_public_bytes(raw)


class Handshake:
    """Sans-I/O 1-RTT X25519 handshake state machine with optional Ed25519 pinning."""

    def __init__(self, is_client: bool, rng: Rng) -> None:
        self._is_client = is_client
        self._private = X25519PrivateKey.from_private_bytes(rng.randbytes(KEY_LEN))
        self._my_pub = self._private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self._peer_pub: bytes | None = None
        self._server_hello_frame: CryptoFrame | None = None
        self._keys: PacketKeys | None = None
        self._signing_key: Ed25519PrivateKey | None = None
        self._pinned_key: Ed25519PublicKey | None = None
        self._done = False
        self._keys_installed_pending = False
        self._done_pending = False
        self._queue: list[CryptoFrame] = list(self.start())

    def start(self) -> list[CryptoFrame]:
        """Client: returns [ClientHello]. Server: returns []."""
        if self._is_client:
            return [CryptoFrame(0, bytes([CLIENT_HELLO]) + self._my_pub)]
        return []

    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]:
        """Process one CRYPTO frame, queueing any reply. Ignores CRYPTO once done (ADR 0006)."""
        if self._done:
            return []
        if frame.offset != 0:
            raise ProtocolError(f"CRYPTO frame offset must be 0, got {frame.offset}")
        had_keys = self._keys is not None
        replies = self._on_server_hello(frame) if self._is_client else self._on_client_hello(frame)
        if not had_keys and self._keys is not None:
            self._keys_installed_pending = True
        if self._is_client and self._keys is not None and not self._done:
            self._done = True
            self._done_pending = True
            self._queue.clear()
        elif replies and not self._done:
            self._queue.extend(replies)
        return replies

    def on_one_rtt_received(self) -> None:
        """Notify the handshake that a valid ONE_RTT packet arrived (completes server side)."""
        if not self._is_client and not self._done:
            self._done = True
            self._done_pending = True
            self._queue.clear()

    @property
    def done(self) -> bool:
        """True once the handshake has completed on this side."""
        return self._done

    def has_pending(self) -> bool:
        """True if outgoing CRYPTO frames are queued while the handshake is incomplete."""
        return bool(self._queue) and not self._done

    def pop_crypto(self, max_bytes: int) -> list[CryptoFrame]:
        """Pop queued CRYPTO frames whose encoded sizes fit ``max_bytes``."""
        if self._done or not self._queue:
            self._queue.clear()
            return []
        out: list[CryptoFrame] = []
        remaining = max_bytes
        pending, self._queue = self._queue, []
        for frame in pending:
            size = encoded_size(frame)
            if size > remaining:
                self._queue.append(frame)
                continue
            out.append(frame)
            remaining -= size
        return out

    def on_frames_lost(self, frames: Sequence[Frame]) -> None:
        """Re-queue lost CRYPTO frames only while the handshake is incomplete (ADR 0006)."""
        if self._done:
            return
        for frame in frames:
            if isinstance(frame, CryptoFrame):
                self._queue.append(frame)

    def probe_frames(self) -> list[CryptoFrame]:
        """CRYPTO frame(s) to repeat on a pre-completion PTO probe (client or server)."""
        if self._done:
            return []
        if self._is_client:
            return self.start()
        return [self._server_hello_frame] if self._server_hello_frame is not None else []

    def take_key_installed(self) -> bool:
        """Return True once after session keys are installed."""
        if self._keys_installed_pending:
            self._keys_installed_pending = False
            return True
        return False

    def take_done(self) -> bool:
        """Return True once after the handshake completes on this endpoint."""
        if self._done_pending:
            self._done_pending = False
            return True
        return False

    def enable_signing(self, signing_key: Ed25519PrivateKey) -> None:
        """Make this (server) handshake sign its ServerHello. Used by ``signing_server``."""
        if self._is_client:
            raise ValueError("only a server handshake can sign its ServerHello")
        if self._peer_pub is not None or self._keys is not None:
            raise ValueError("cannot enable signing after handshake completion")
        self._signing_key = signing_key

    def enable_pinning(self, pinned_public_key: bytes) -> None:
        """Make this (client) handshake require the server's pinned key. See ``pinned_client``."""
        if not self._is_client:
            raise ValueError("only a client handshake can pin a server key")
        if self._peer_pub is not None or self._keys is not None:
            raise ValueError("cannot enable pinning after handshake completion")
        self._pinned_key = _validate_ed25519_public_key(bytes(pinned_public_key))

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
        try:
            shared = self._private.exchange(X25519PublicKey.from_public_bytes(peer_pub))
        except ValueError as exc:
            raise ProtocolError("invalid peer X25519 public key") from exc
        if hmac.compare_digest(shared, bytes(KEY_LEN)):
            raise ProtocolError("weak X25519 shared secret")
        return shared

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
        pinned = self._pinned_key
        if pinned is None:
            return
        if signature is None:
            raise ProtocolError("pinned client requires a signed ServerHello")
        try:
            pinned.verify(signature, self._my_pub + server_pub)
        except InvalidSignature as exc:
            raise ProtocolError("bad ServerHello signature") from exc

    def _on_server_hello(self, frame: CryptoFrame) -> list[CryptoFrame]:
        server_pub, signature = self._parse_server_hello(frame.data)
        if self._peer_pub is not None:
            # A repeated (or later) ServerHello must not change state or keys.
            return []

        self._check_pinned(server_pub, signature)
        keys = derive_keys(self._shared_secret(server_pub), self._my_pub, server_pub, True)
        self._peer_pub = server_pub
        self._keys = keys
        return []

    def _on_client_hello(self, frame: CryptoFrame) -> list[CryptoFrame]:
        client_pub = self._parse_hello(frame.data, CLIENT_HELLO)
        if self._peer_pub is not None:
            if client_pub == self._peer_pub and self._server_hello_frame is not None:
                # Repair a lost ServerHello by sending the exact same frame again.
                return [self._server_hello_frame]
            return []

        keys = derive_keys(self._shared_secret(client_pub), client_pub, self._my_pub, False)
        reply = CryptoFrame(0, self._server_hello(client_pub))
        self._peer_pub = client_pub
        self._keys = keys
        self._server_hello_frame = reply
        return [reply]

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
