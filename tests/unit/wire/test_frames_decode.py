"""Tests for decode_frames in quiclite.wire.frames (task A-W1-09)."""
from __future__ import annotations

import pytest

from quiclite.wire.errors import DecodeError
from quiclite.wire.frames import (
    AckFrame,
    CloseFrame,
    CryptoFrame,
    Frame,
    PaddingFrame,
    PingFrame,
    StreamFrame,
    decode_frames,
    encode_frame,
    encode_frames,
)

# One of every frame type, including a padding run, a FIN stream and a multi-range ACK.
ROUND_TRIP_CASES: list[Frame] = [
    PingFrame(),
    PaddingFrame(5),
    StreamFrame(4, 0, b"hi"),
    StreamFrame(4, 0, b"hi", fin=True),
    CryptoFrame(0, b"x"),
    CloseFrame(2, "no"),
    CloseFrame(0, "é"),  # non-ASCII reason, still valid UTF-8
    AckFrame(5, 100, ((3, 5), (0, 1))),
]
ROUND_TRIP_IDS = [
    "ping",
    "padding",
    "stream",
    "stream-fin",
    "crypto",
    "close",
    "close-utf8",
    "ack",
]


@pytest.mark.parametrize("frame", ROUND_TRIP_CASES, ids=ROUND_TRIP_IDS)
def test_decode_frames_round_trips_every_frame_type(frame: Frame) -> None:
    """decode_frames(encode_frames([frame])) gives the original frame back."""
    assert decode_frames(encode_frames([frame])) == [frame]


def test_decode_frames_collapses_a_run_of_padding() -> None:
    """A run of five 0x00 bytes is ONE PaddingFrame(5), not five frames."""
    assert decode_frames(b"\x00\x00\x00\x00\x00") == [PaddingFrame(5)]


def test_decode_frames_reads_frames_back_to_back_in_order() -> None:
    """Two frames in one buffer come out in the order they were written."""
    data = encode_frame(PingFrame()) + encode_frame(StreamFrame(0, 0, b"x"))
    assert decode_frames(data) == [PingFrame(), StreamFrame(0, 0, b"x")]


def test_decode_frames_empty_buffer_is_no_frames() -> None:
    """An empty payload holds zero frames."""
    assert decode_frames(b"") == []


def test_decode_frames_rejects_an_unknown_type_byte() -> None:
    """0x7f is not a frame type from spec section 5."""
    with pytest.raises(DecodeError):
        decode_frames(b"\x7f")


def test_decode_frames_rejects_a_truncated_stream_frame() -> None:
    """The STREAM length says 10 but only 3 data bytes are left."""
    with pytest.raises(DecodeError):
        decode_frames(b"\x08\x00\x00\x0a" + b"abc")


@pytest.mark.parametrize(
    "data",
    [
        b"\x02\x05\x00\x00",  # count 0 (must be 1..64)
        b"\x02\x05\x00\x40\x41",  # count 65
        b"\x02\x05\x00\x01\x05\x03",  # start 5 > end 3
        b"\x02\x05\x00\x02\x03\x05\x02\x03",  # ranges not newest-first with a gap
        b"\x02\x09\x00\x01\x03\x05",  # ranges[0].end 5 != largest 9
    ],
    ids=["count-zero", "count-65", "start-after-end", "no-gap", "largest-mismatch"],
)
def test_decode_frames_rejects_broken_ack_ranges(data: bytes) -> None:
    """The ACK rules from section 5 are enforced while decoding."""
    with pytest.raises(DecodeError):
        decode_frames(data)


def test_decode_frames_replaces_invalid_utf8_in_close_reason() -> None:
    """CONNECTION_CLOSE with invalid UTF-8 decodes without error, with replacement."""
    frames = decode_frames(b"\x1c\x00\x02\xff\xfe")
    assert len(frames) == 1
    frame = frames[0]
    assert isinstance(frame, CloseFrame)
    assert frame.error_code == 0
    assert "\ufffd" in frame.reason
