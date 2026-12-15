"""QUIC variable-length integers (owner A)."""
from __future__ import annotations

from quiclite.wire.errors import DecodeError

_MAX_VARINT = 1 << 62  # the first value that needs more than 62 payload bits


def encode_varint(n: int) -> bytes:
    """Encode n in the smallest RFC 9000 section 16 form (big-endian)."""
    if n < 0 or n >= _MAX_VARINT:
        raise ValueError(f"varint out of range: {n}")
    if n < 1 << 6:
        # 00 prefix: one byte, 6 payload bits.
        return bytes((n,))
    if n < 1 << 14:
        # 01 prefix: two bytes, 14 payload bits.
        return (n | 0x4000).to_bytes(2, "big")
    if n < 1 << 30:
        # 10 prefix: four bytes, 30 payload bits.
        return (n | 0x8000_0000).to_bytes(4, "big")
    # 11 prefix: eight bytes, 62 payload bits.
    return (n | 0xC000_0000_0000_0000).to_bytes(8, "big")


def decode_varint(buf: bytes, pos: int = 0) -> tuple[int, int]:
    """Return (value, new_pos). Raises DecodeError if truncated."""
    if pos < 0 or pos >= len(buf):
        raise DecodeError("varint starts outside the buffer")
    prefix = buf[pos] >> 6
    length = 1 << prefix  # top 2 bits select a 1, 2, 4 or 8 byte form
    end = pos + length
    if end > len(buf):
        raise DecodeError("truncated varint")
    if length == 1:
        # Common case (every small frame field): read the byte, drop the 2 prefix bits.
        return buf[pos] & 0x3F, end
    raw = int.from_bytes(buf[pos:end], "big")
    # Remove the prefix bits; longer-than-needed forms are accepted on purpose.
    return raw & ((1 << (8 * length - 2)) - 1), end


def varint_size(n: int) -> int:
    """Return how many bytes encode_varint(n) would write.

    A comparison per form instead of ``len(encode_varint(n))``: the send path asks this
    for every frame it measures, and building the bytes just to count them was 310k
    throw-away objects in a 20 MB transfer (task A-W6-02).
    """
    if n < 0 or n >= _MAX_VARINT:  # same range check as encode_varint
        raise ValueError(f"varint out of range: {n}")
    if n < 1 << 6:
        return 1
    if n < 1 << 14:
        return 2
    if n < 1 << 30:
        return 4
    return 8
