"""Frame dataclasses and codec (owner A)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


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


def encode_frame(frame: Frame) -> bytes:
    raise NotImplementedError


def decode_frames(buf: bytes) -> list[Frame]:
    """Raises DecodeError on any malformed input."""
    raise NotImplementedError


def encoded_size(frame: Frame) -> int:
    raise NotImplementedError


def is_ack_eliciting(frame: Frame) -> bool:
    raise NotImplementedError


def encode_frames(frames: Sequence[Frame]) -> bytes:
    return b"".join(encode_frame(f) for f in frames)
