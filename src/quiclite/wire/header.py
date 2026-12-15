"""Packet header codec (owner A)."""
from __future__ import annotations

from dataclasses import dataclass

from quiclite.wire.errors import DecodeError

HEADER_LEN = 17
CID_LEN = 8
AEAD_TAG_LEN = 16
FLAG_HANDSHAKE = 0x01
FLAG_ONE_RTT = 0x02

_VALID_FLAGS = (FLAG_HANDSHAKE, FLAG_ONE_RTT)
_MAX_PN = (1 << 62) - 1  # ADR 0009: matches ACK varint domain and RFC 9000 §12.3


@dataclass(frozen=True)
class Header:
    """Fixed 17-byte packet header (flags, connection ID, packet number)."""

    flags: int
    cid: bytes
    pn: int


def encode_header(header: Header) -> bytes:
    """Write flags | cid | big-endian pn (exactly HEADER_LEN bytes)."""
    if header.flags not in _VALID_FLAGS:
        raise ValueError(f"invalid flags: {header.flags:#04x}")
    if len(header.cid) != CID_LEN:
        raise ValueError(f"cid must be {CID_LEN} bytes, got {len(header.cid)}")
    if not 0 <= header.pn <= _MAX_PN:
        raise ValueError(f"packet number out of range: {header.pn}")
    return bytes((header.flags,)) + header.cid + header.pn.to_bytes(8, "big")


def encode_packet(header: Header, payload: bytes) -> bytes:
    """header bytes + payload (payload is plain or already sealed)."""
    return encode_header(header) + payload


def decode_packet(data: bytes) -> tuple[Header, bytes]:
    """Return (header, body). Raises DecodeError."""
    if len(data) < HEADER_LEN:
        raise DecodeError(f"packet shorter than {HEADER_LEN} bytes")
    flags = data[0]
    if flags not in _VALID_FLAGS:
        raise DecodeError(f"invalid flags: {flags:#04x}")
    cid = data[1 : 1 + CID_LEN]
    pn = int.from_bytes(data[1 + CID_LEN : HEADER_LEN], "big")
    if pn > _MAX_PN:
        raise DecodeError(f"packet number out of range: {pn}")
    return Header(flags=flags, cid=cid, pn=pn), data[HEADER_LEN:]
