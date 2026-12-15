"""Frame dataclasses and codec (owner A)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from quiclite.wire.errors import DecodeError
from quiclite.wire.varint import decode_varint, encode_varint, varint_size


@dataclass(frozen=True)
class StreamFrame:
    """Application bytes carried on one bidirectional stream."""

    stream_id: int
    offset: int
    data: bytes
    fin: bool = False


@dataclass(frozen=True)
class AckFrame:
    """Acknowledged packet number ranges, newest first."""

    largest: int
    delay_us: int
    ranges: tuple[tuple[int, int], ...]  # (start, end) inclusive, newest first


@dataclass(frozen=True)
class CryptoFrame:
    """Handshake payload bytes at a stream offset."""

    offset: int
    data: bytes


@dataclass(frozen=True)
class CloseFrame:
    """Connection close signal with error code and UTF-8 reason."""

    error_code: int
    reason: str = ""


@dataclass(frozen=True)
class PingFrame:
    """Ack-eliciting keepalive or probe frame."""

    pass


@dataclass(frozen=True)
class PaddingFrame:
    """Zero-byte padding used to reach a target datagram size."""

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
    frames: list[Frame] = []
    pos = 0
    end = len(buf)
    while pos < end:
        type_byte = buf[pos]
        pos += 1
        if type_byte == 0x00:
            # Collapse a whole run of padding bytes into one frame.
            start = pos - 1
            while pos < end and buf[pos] == 0x00:
                pos += 1
            frames.append(PaddingFrame(pos - start))
        elif type_byte == 0x01:
            frames.append(PingFrame())
        elif type_byte == 0x02:
            largest, pos = decode_varint(buf, pos)
            delay_us, pos = decode_varint(buf, pos)
            count, pos = decode_varint(buf, pos)
            if not 1 <= count <= _ACK_MAX_RANGES:
                raise DecodeError(f"ACK count must be 1..{_ACK_MAX_RANGES}, got {count}")
            ranges: list[tuple[int, int]] = []
            previous_start: int | None = None
            for _ in range(count):
                start, pos = decode_varint(buf, pos)
                range_end, pos = decode_varint(buf, pos)
                if start > range_end:
                    raise DecodeError(f"ACK range start {start} is after its end {range_end}")
                if previous_start is not None and range_end >= previous_start - 1:
                    raise DecodeError("ACK ranges must be newest first with a gap between them")
                ranges.append((start, range_end))
                previous_start = start
            if ranges[0][1] != largest:
                raise DecodeError("ACK largest must equal the newest range end")
            frames.append(AckFrame(largest, delay_us, tuple(ranges)))
        elif type_byte == 0x06:
            offset, pos = decode_varint(buf, pos)
            length, pos = decode_varint(buf, pos)
            if length > end - pos:
                raise DecodeError(f"CRYPTO length {length} is larger than the bytes left")
            frames.append(CryptoFrame(offset, buf[pos : pos + length]))
            pos += length
        elif type_byte in (0x08, 0x09):
            stream_id, pos = decode_varint(buf, pos)
            offset, pos = decode_varint(buf, pos)
            length, pos = decode_varint(buf, pos)
            if length > end - pos:
                raise DecodeError(f"STREAM length {length} is larger than the bytes left")
            frames.append(
                StreamFrame(stream_id, offset, buf[pos : pos + length], fin=type_byte == 0x09)
            )
            pos += length
        elif type_byte == 0x1C:
            error_code, pos = decode_varint(buf, pos)
            reason_len, pos = decode_varint(buf, pos)
            if reason_len > end - pos:
                raise DecodeError(f"CONNECTION_CLOSE reason_len {reason_len} is too large")
            # Bad UTF-8 is not fatal: the spec says decode with errors="replace".
            reason = buf[pos : pos + reason_len].decode("utf-8", errors="replace")
            frames.append(CloseFrame(error_code, reason))
            pos += reason_len
        else:
            raise DecodeError(f"unknown frame type 0x{type_byte:02x}")
    return frames


def encoded_size(frame: Frame) -> int:
    """Number of bytes encode_frame(frame) writes.

    Computed arithmetically instead of ``len(encode_frame(frame))``: the send path asks
    for the size of frames that are already in the packet, and encoding a STREAM frame
    just to measure it copies the whole payload again (profiled in task A-W6-02).
    """
    if isinstance(frame, StreamFrame):
        # type byte + stream id + offset + length + payload
        return (
            1
            + varint_size(frame.stream_id)
            + varint_size(frame.offset)
            + varint_size(len(frame.data))
            + len(frame.data)
        )
    if isinstance(frame, CryptoFrame):
        return 1 + varint_size(frame.offset) + varint_size(len(frame.data)) + len(frame.data)
    if isinstance(frame, CloseFrame):
        reason_len = len(frame.reason.encode("utf-8"))
        return 1 + varint_size(frame.error_code) + varint_size(reason_len) + reason_len
    if isinstance(frame, PingFrame):
        return 1
    if isinstance(frame, PaddingFrame):
        if frame.length < 0:
            raise ValueError(f"padding length is negative: {frame.length}")
        return frame.length
    if isinstance(frame, AckFrame):
        _validate_ack(frame)  # keeps the ValueError the encoder raises
        size = 1 + varint_size(frame.largest) + varint_size(frame.delay_us)
        size += varint_size(len(frame.ranges))
        for start, end in frame.ranges:
            size += varint_size(start) + varint_size(end)
        return size
    raise TypeError(f"not a frame: {type(frame).__name__}")


def is_ack_eliciting(frame: Frame) -> bool:
    """True only for the frames the spec says must be acknowledged."""
    return isinstance(frame, (StreamFrame, CryptoFrame, PingFrame))


def encode_frames(frames: Sequence[Frame]) -> bytes:
    """Encode a sequence of frames back-to-back into wire bytes."""
    return b"".join(encode_frame(f) for f in frames)
