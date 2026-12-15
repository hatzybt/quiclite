"""Tests for quiclite.wire.header (task A-W1-07)."""
from __future__ import annotations

import pytest

from quiclite.wire.errors import DecodeError
from quiclite.wire.header import (
    HEADER_LEN,
    Header,
    decode_packet,
    encode_header,
    encode_packet,
)

# docs/spec/01-wire-format.md section 3: flags, 8-byte CID, 8-byte big-endian pn.
VALID_CID = bytes.fromhex("0102030405060708")


def test_encode_header_is_exactly_17_bytes() -> None:
    """The header always takes HEADER_LEN bytes, no matter the values."""
    header = Header(flags=0x02, cid=VALID_CID, pn=0)
    assert len(encode_header(header)) == HEADER_LEN == 17


def test_encode_header_layout() -> None:
    """Byte 0 is flags, bytes 1..8 the CID, bytes 9..16 the big-endian pn."""
    header = Header(flags=0x02, cid=VALID_CID, pn=0x0102030405060708)
    expected = b"\x02" + VALID_CID + b"\x01\x02\x03\x04\x05\x06\x07\x08"
    assert encode_header(header) == expected


def test_packet_round_trip() -> None:
    """decode_packet(encode_packet(h, payload)) gives back (h, payload)."""
    header = Header(flags=0x01, cid=VALID_CID, pn=7)
    assert decode_packet(encode_packet(header, b"abc")) == (header, b"abc")


def test_max_packet_number_round_trip() -> None:
    """pn 2**62 - 1 is the largest valid value (ADR 0009) and must survive a round trip."""
    header = Header(flags=0x02, cid=VALID_CID, pn=2**62 - 1)
    assert decode_packet(encode_packet(header, b"x")) == (header, b"x")


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x02" + VALID_CID,  # 9 bytes: CID but no pn
        b"\x02" + VALID_CID + b"\x00" * 7,  # 16 bytes: one byte short
    ],
)
def test_decode_packet_rejects_short_packet(data: bytes) -> None:
    """Anything shorter than HEADER_LEN bytes is a DecodeError."""
    with pytest.raises(DecodeError):
        decode_packet(data)


@pytest.mark.parametrize("flags", [0x00, 0x03, 0xFF])
def test_decode_packet_rejects_bad_flags(flags: int) -> None:
    """Only 0x01 and 0x02 are valid flags; anything else is a DecodeError."""
    data = bytes((flags,)) + VALID_CID + b"\x00" * 8
    with pytest.raises(DecodeError):
        decode_packet(data)


@pytest.mark.parametrize("cid", [b"", b"\x00" * 7, b"\x00" * 9])
def test_encode_header_rejects_wrong_cid_length(cid: bytes) -> None:
    """The CID is exactly 8 bytes; our own code passing another size is a bug."""
    with pytest.raises(ValueError):
        encode_header(Header(flags=0x02, cid=cid, pn=0))


@pytest.mark.parametrize("pn", [-1, 2**62, 2**64 - 1, 2**64])
def test_encode_header_rejects_packet_number_out_of_range(pn: int) -> None:
    """Valid pn is 0 <= pn < 2**62 (ADR 0009); values outside raise ValueError."""
    with pytest.raises(ValueError):
        encode_header(Header(flags=0x02, cid=VALID_CID, pn=pn))


@pytest.mark.parametrize("pn", [2**62, 2**64 - 1])
def test_decode_packet_rejects_packet_number_above_62_bits(pn: int) -> None:
    """Wire packets with pn >= 2**62 raise DecodeError (ADR 0009)."""
    raw = b"\x02" + VALID_CID + pn.to_bytes(8, "big") + b"\x01"
    with pytest.raises(DecodeError):
        decode_packet(raw)
