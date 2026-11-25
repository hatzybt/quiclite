"""Frame dataclasses and codec (owner A)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from quiclite.wire.varint import encode_varint


@dataclass(frozen=True)
class StreamFrame:
    stream_id: int
    offset: int
    data: bytes
    fin: bool = False


@dataclass(frozen=True)
class AckFrame:
    largest: int
    delay_us: int
    ranges: tuple[tuple[int, int], ...]  # (start, end) inclusive, newest first


@dataclass(frozen=True)
class CryptoFrame:
    offset: int
    data: bytes


@dataclass(frozen=True)
class CloseFrame:
    error_code: int
    reason: str = ""


@dataclass(frozen=True)
class PingFrame:
    pass


@dataclass(frozen=True)
class PaddingFrame:
    length: int = 1


Frame = StreamFrame | AckFrame | CryptoFrame | CloseFrame | PingFrame | PaddingFrame


_ACK_MAX_RANGES = 64


def _validate_ack(frame: AckFrame) -> None:
    """Raise ValueError unless the ranges follow the ACK rules (section 5)."""
    ranges = frame.ranges
    if not 1 <= len(ranges) <= _ACK_MAX_RANGES:
        raise ValueError(f"ACK count must be 1..{_ACK_MAX_RANGES}, got {len(ranges)}")
    if ranges[0][1] != frame.largest:
        raise ValueError("ACK largest must equal the newest range end")
    previous_start: int | None = None
    for start, end in ranges:
        if start > end:
            raise ValueError(f"ACK range start {start} is after its end {end}")
        if previous_start is not None and end >= previous_start - 1:
            raise ValueError("ACK ranges must be newest first with a gap between them")
        previous_start = start


def encode_frame(frame: Frame) -> bytes:
    """Encode one frame exactly as spec section 5 lays it out."""
    if isinstance(frame, PingFrame):
        return b"\x01"
    if isinstance(frame, PaddingFrame):
        if frame.length < 0:
            raise ValueError(f"padding length is negative: {frame.length}")
        # One 0x00 byte per padding byte; no length field.
        return b"\x00" * frame.length
    if isinstance(frame, StreamFrame):
        data_len = encode_varint(len(frame.data))
        type_byte = b"\x09" if frame.fin else b"\x08"
        return (
            type_byte
            + encode_varint(frame.stream_id)
            + encode_varint(frame.offset)
            + data_len
            + frame.data
        )
    if isinstance(frame, CryptoFrame):
        return (
            b"\x06"
            + encode_varint(frame.offset)
            + encode_varint(len(frame.data))
            + frame.data
        )
    if isinstance(frame, CloseFrame):
        reason = frame.reason.encode("utf-8")
        return b"\x1c" + encode_varint(frame.error_code) + encode_varint(len(reason)) + reason
    if isinstance(frame, AckFrame):
        _validate_ack(frame)
        parts = [
            b"\x02",
            encode_varint(frame.largest),
            encode_varint(frame.delay_us),
            encode_varint(len(frame.ranges)),
        ]
        for start, end in frame.ranges:
            parts.append(encode_varint(start))
            parts.append(encode_varint(end))
        return b"".join(parts)
    raise TypeError(f"not a frame: {type(frame).__name__}")


def decode_frames(buf: bytes) -> list[Frame]:
    """Raises DecodeError on any malformed input."""
    raise NotImplementedError


def encoded_size(frame: Frame) -> int:
    """Number of bytes encode_frame(frame) writes."""
    return len(encode_frame(frame))


def is_ack_eliciting(frame: Frame) -> bool:
    """True only for the frames the spec says must be acknowledged."""
    return isinstance(frame, (StreamFrame, CryptoFrame, PingFrame))


def encode_frames(frames: Sequence[Frame]) -> bytes:
    return b"".join(encode_frame(f) for f in frames)
