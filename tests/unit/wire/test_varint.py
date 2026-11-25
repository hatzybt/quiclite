"""Tests for quiclite.wire.varint (task A-W1-06)."""
from __future__ import annotations

import pytest

from quiclite.wire.errors import DecodeError
from quiclite.wire.varint import decode_varint, encode_varint, varint_size

# docs/spec/01-wire-format.md section 2, "Known answers" (RFC 9000 section 16).
KNOWN_ANSWERS: tuple[tuple[int, bytes], ...] = (
    (0, b"\x00"),
    (63, b"\x3f"),
    (64, b"\x40\x40"),
    (16383, b"\x7f\xff"),
    (16384, b"\x80\x00\x40\x00"),
    (494878333, b"\x9d\x7f\x3e\x7d"),
    (151288809941952652, b"\xc2\x19\x7c\x5e\xff\x14\xe8\x8c"),
)

ROUND_TRIP_VALUES: tuple[int, ...] = (
    0,
    63,
    64,
    16383,
    16384,
    2**30 - 1,
    2**30,
    2**62 - 1,
)


@pytest.mark.parametrize(("n", "wire"), KNOWN_ANSWERS)
def test_encode_varint_known_answers(n: int, wire: bytes) -> None:
    """encode_varint writes the exact bytes listed in the spec."""
    assert encode_varint(n) == wire


@pytest.mark.parametrize(("n", "wire"), KNOWN_ANSWERS)
def test_decode_varint_known_answers(n: int, wire: bytes) -> None:
    """decode_varint reads those bytes and stops right after them."""
    assert decode_varint(wire) == (n, len(wire))


@pytest.mark.parametrize("n", ROUND_TRIP_VALUES)
def test_varint_round_trip(n: int) -> None:
    """Every length boundary survives encode -> decode in the smallest form."""
    wire = encode_varint(n)
    assert decode_varint(wire) == (n, len(wire))


@pytest.mark.parametrize("n", [-1, 2**62])
def test_encode_varint_rejects_out_of_range(n: int) -> None:
    """Negative numbers and values that need more than 62 bits are invalid."""
    with pytest.raises(ValueError):
        encode_varint(n)


@pytest.mark.parametrize("buf", [b"", b"\x40", b"\x80\x00", b"\xc0\x00\x00\x00"])
def test_decode_varint_rejects_truncated_input(buf: bytes) -> None:
    """A declared length longer than the bytes left is a DecodeError."""
    with pytest.raises(DecodeError):
        decode_varint(buf)


def test_decode_varint_starts_at_pos() -> None:
    """The caller can decode a varint in the middle of a buffer."""
    assert decode_varint(b"\x00\x05", 1) == (5, 2)


def test_decode_varint_accepts_non_minimal_encoding() -> None:
    """The spec accepts a value written in a longer form than necessary."""
    assert decode_varint(b"\x40\x05") == (5, 2)


@pytest.mark.parametrize("n", ROUND_TRIP_VALUES)
def test_varint_size_matches_encoded_length(n: int) -> None:
    """varint_size reports exactly how many bytes encode_varint writes."""
    assert varint_size(n) == len(encode_varint(n))
