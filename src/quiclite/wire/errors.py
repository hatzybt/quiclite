"""Error types and error codes shared by all modules (owner A)."""
from __future__ import annotations


class QuicLiteError(Exception):
    """Base class for every error raised on purpose by this project."""


class DecodeError(QuicLiteError):
    """Bytes on the wire are malformed or truncated."""


class AuthError(QuicLiteError):
    """AEAD tag check failed (packet modified or wrong key)."""


class ProtocolError(QuicLiteError):
    """The peer broke a protocol rule."""


class ReceiveWindowExceeded(QuicLiteError):
    """Stream data does not fit the receive window; drop the whole packet WITHOUT acking it."""


ERR_NO_ERROR = 0
ERR_INTERNAL = 1
ERR_PROTOCOL_VIOLATION = 2
ERR_FLOW_CONTROL = 3
ERR_HANDSHAKE_FAILED = 4
ERR_IDLE_TIMEOUT = 0x100  # local only, never sent on the wire
