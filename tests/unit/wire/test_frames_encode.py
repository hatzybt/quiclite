"""Tests for the frame encoders in quiclite.wire.frames (task A-W1-08)."""
from __future__ import annotations

import pytest

from quiclite.wire.frames import (
    AckFrame,
    CloseFrame,
    CryptoFrame,
    Frame,
    PaddingFrame,
    PingFrame,
    StreamFrame,
    encode_frame,
    encode_frames,
    encoded_size,
    is_ack_eliciting,
)

# docs/spec/01-wire-format.md section 5 fixes the type bytes and field order.
ENCODE_CASES: list[tuple[Frame, bytes]] = [
    (PingFrame(), b"\x01"),
    (PaddingFrame(3), b"\x00\x00\x00"),
    (StreamFrame(4, 0, b"hi"), b"\x08\x04\x00\x02hi"),
    (StreamFrame(4, 0, b"hi", fin=True), b"\x09\x04\x00\x02hi"),
    (CryptoFrame(0, b"x"), b"\x06\x00\x01x"),
    (CloseFrame(2, "no"), b"\x1c\x02\x02no"),
    # 100 needs the 2-byte varint form: 0x40 prefix, then 0x64.
    (AckFrame(5, 100, ((3, 5), (0, 1))), b"\x02\x05\x40\x64\x02\x03\x05\x00\x01"),
    # A delay of 5 fits in one varint byte, no prefix byte needed.
    (AckFrame(5, 5, ((3, 5), (0, 1))), b"\x02\x05\x05\x02\x03\x05\x00\x01"),
]
CASE_IDS = [
    "ping",
    "padding",
    "stream",
    "stream-fin",
    "crypto",
    "close",
    "ack",
    "ack-short-delay",
]


@pytest.mark.parametrize(("frame", "expected"), ENCODE_CASES, ids=CASE_IDS)
def test_encode_frame_matches_the_spec_bytes(frame: Frame, expected: bytes) -> None:
    """Every frame type encodes to exactly the bytes from spec section 5."""
    assert encode_frame(frame) == expected


@pytest.mark.parametrize(("frame", "expected"), ENCODE_CASES, ids=CASE_IDS)
def test_encoded_size_is_the_encoded_length(frame: Frame, expected: bytes) -> None:
    """encoded_size is the length of the real encoding (and of the spec bytes)."""
    assert encoded_size(frame) == len(encode_frame(frame)) == len(expected)


def test_encode_close_uses_utf8_byte_length() -> None:
    """reason_len counts UTF-8 bytes, not characters ('é' is two bytes)."""
    assert encode_frame(CloseFrame(0, "é")) == b"\x1c\x00\x02\xc3\xa9"


def test_encode_frames_concatenates_back_to_back() -> None:
    """encode_frames just joins the frames without separators."""
    assert encode_frames([PingFrame(), PaddingFrame(2)]) == b"\x01\x00\x00"


@pytest.mark.parametrize(
    "frame",
    [
        AckFrame(5, 0, ()),  # count must be at least 1
        AckFrame(200, 0, tuple((200 - 2 * i, 200 - 2 * i) for i in range(65))),  # count > 64
        AckFrame(3, 0, ((5, 3),)),  # start > end
        AckFrame(5, 0, ((3, 5), (2, 3))),  # no gap between the two ranges
        AckFrame(9, 0, ((3, 5),)),  # ranges[0].end must equal largest
    ],
    ids=["empty", "too-many", "start-after-end", "no-gap", "largest-mismatch"],
)
def test_encode_ack_rejects_broken_ranges(frame: AckFrame) -> None:
    """The encoder refuses ACKs that the decoder would reject (section 5)."""
    with pytest.raises(ValueError):
        encode_frame(frame)


def test_encode_ack_accepts_the_maximum_of_64_ranges() -> None:
    """64 ranges is allowed; each gap is one missing packet number."""
    ranges = tuple((200 - 2 * i, 200 - 2 * i) for i in range(64))
    encoded = encode_frame(AckFrame(200, 0, ranges))
    # type 0x02, largest 200 = 40 c8, delay 0 = 00, count 64 = 40 40.
    assert encoded[:6] == b"\x02\x40\xc8\x00\x40\x40"
    # Every start/end is 74..200, so each one takes 2 varint bytes (4 per range).
    assert encoded_size(AckFrame(200, 0, ranges)) == 6 + 64 * 4 == 262


@pytest.mark.parametrize(
    ("frame", "expected"),
    [
        (StreamFrame(0, 0, b"x"), True),
        (StreamFrame(0, 0, b"x", fin=True), True),
        (CryptoFrame(0, b"x"), True),
        (PingFrame(), True),
        (AckFrame(0, 0, ((0, 0),)), False),
        (PaddingFrame(1), False),
        (CloseFrame(0, ""), False),
    ],
    ids=["stream", "stream-fin", "crypto", "ping", "ack", "padding", "close"],
)
def test_is_ack_eliciting_is_true_only_for_stream_crypto_ping(
    frame: Frame, expected: bool
) -> None:
    """Section 5: STREAM, CRYPTO and PING are ack-eliciting; the rest are not."""
    assert is_ack_eliciting(frame) is expected
