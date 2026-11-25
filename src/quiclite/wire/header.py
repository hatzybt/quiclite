"""Packet header codec (owner A)."""
from __future__ import annotations

from dataclasses import dataclass

HEADER_LEN = 17
CID_LEN = 8
AEAD_TAG_LEN = 16
FLAG_HANDSHAKE = 0x01
FLAG_ONE_RTT = 0x02


@dataclass(frozen=True)
class Header:
    flags: int
    cid: bytes
    pn: int


def encode_header(header: Header) -> bytes:
    raise NotImplementedError


def encode_packet(header: Header, payload: bytes) -> bytes:
    """header bytes + payload (payload is plain or already sealed)."""
    raise NotImplementedError


def decode_packet(data: bytes) -> tuple[Header, bytes]:
    """Return (header, body). Raises DecodeError."""
    raise NotImplementedError
