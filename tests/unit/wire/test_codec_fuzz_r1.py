"""Hypothesis fuzz tests for the wire codec (task A-W1-10, catalog row R1)."""
from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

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
    encode_frames,
)
from quiclite.wire.header import decode_packet

# RFC 9000 varints stop just below 2**62, so that is the largest valid field value.
VARINT_MAX = 2**62 - 1
varint_values = st.integers(min_value=0, max_value=VARINT_MAX)


@st.composite
def ack_frames(draw: st.DrawFn) -> AckFrame:
    """Build an AckFrame that follows every rule in spec section 5.

    Ranges are built oldest-first, then reversed. Each newer range starts at
    least 2 past the older range's end, which leaves the required one-number gap.
    """
    count = draw(st.integers(min_value=1, max_value=64))
    ranges_oldest: list[tuple[int, int]] = []
    cursor = 0
    for _ in range(count):
        start = cursor + draw(st.integers(min_value=0, max_value=2**40))
        end = start + draw(st.integers(min_value=0, max_value=2**40))
        ranges_oldest.append((start, end))
        cursor = end + 2  # skip at least one packet number between ranges
    ranges = tuple(reversed(ranges_oldest))
    return AckFrame(
        largest=ranges[0][1],  # newest range end, required by section 5
        delay_us=draw(varint_values),
        ranges=ranges,
    )


frame_strategy = st.one_of(
    st.builds(
        StreamFrame,
        stream_id=varint_values,
        offset=varint_values,
        data=st.binary(max_size=100),
        fin=st.booleans(),
    ),
    ack_frames(),
    st.builds(
        CryptoFrame,
        offset=varint_values,
        data=st.binary(max_size=100),
    ),
    st.builds(
        CloseFrame,
        error_code=varint_values,
        reason=st.text(max_size=50),
    ),
    st.just(PingFrame()),
    st.builds(PaddingFrame, length=st.integers(min_value=1, max_value=200)),
)

frame_lists = st.lists(frame_strategy, max_size=10)


def merge_padding(frames: list[Frame]) -> list[Frame]:
    """Join adjacent PaddingFrames so encoded runs compare equal to decoded ones."""
    merged: list[Frame] = []
    for frame in frames:
        if (
            isinstance(frame, PaddingFrame)
            and merged
            and isinstance(merged[-1], PaddingFrame)
        ):
            merged[-1] = PaddingFrame(merged[-1].length + frame.length)
        else:
            merged.append(frame)
    return merged


@settings(max_examples=10000, deadline=None)
@given(frame_lists)
def test_encode_decode_round_trip(frames: list[Frame]) -> None:
    """encode_frames then decode_frames gives the same list after padding merge."""
    decoded = decode_frames(encode_frames(frames))
    assert merge_padding(decoded) == merge_padding(frames)


@settings(max_examples=10000, deadline=None)
@given(st.binary(max_size=2000))
def test_random_bytes_only_return_or_raise_decode_error(data: bytes) -> None:
    """Random bytes must never crash the codecs with an unexpected exception."""
    try:
        decode_frames(data)
    except DecodeError:
        pass
    try:
        decode_packet(data)
    except DecodeError:
        pass


@st.composite
def truncated_encodings(draw: st.DrawFn) -> bytes:
    """A valid encoding cut at a random byte position."""
    data = encode_frames(draw(frame_lists))
    cut = draw(st.integers(min_value=0, max_value=len(data)))
    return data[:cut]


@given(truncated_encodings())
def test_truncated_encoding_returns_or_raises_decode_error(data: bytes) -> None:
    """Cutting a valid encoding anywhere leaves only a value or a DecodeError."""
    try:
        decode_frames(data)
    except DecodeError:
        pass
    try:
        decode_packet(data)
    except DecodeError:
        pass
