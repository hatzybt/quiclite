"""QUIC variable-length integers (owner A)."""
from __future__ import annotations


def encode_varint(n: int) -> bytes:
    raise NotImplementedError


def decode_varint(buf: bytes, pos: int = 0) -> tuple[int, int]:
    """Return (value, new_pos). Raises DecodeError if truncated."""
    raise NotImplementedError


def varint_size(n: int) -> int:
    raise NotImplementedError
