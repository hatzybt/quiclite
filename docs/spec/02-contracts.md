# Contracts (pinned) - owner A

These are the Python signatures every module must have. Frozen at the end of week 1 (task A-W1-11).
Each code block starts with `# FILE: <path>`. To create a stub, copy the block into that file EXACTLY (without the `# FILE:` line).
The bodies are `raise NotImplementedError`; the owner of the file replaces them. Do not rename anything, do not add or remove parameters.

## wire/errors.py   (owner A)
```python
# FILE: src/quiclite/wire/errors.py
"""Error types and error codes shared by all modules (owner A)."""
from __future__ import annotations


class QuicLiteError(Exception):
    """Base class for every error raised on purpose by this project."""


class DecodeError(QuicLiteError):
    """Bytes on the wire are malformed or truncated."""


class AuthError(QuicLiteError):
    """AEAD tag check failed (packet modified or wrong key)."""


class ProtocolError(QuicLiteError):
    """The peer broke a protocol rule."""


class ReceiveWindowExceeded(QuicLiteError):
    """Stream data does not fit the receive window; drop the whole packet WITHOUT acking it."""


ERR_NO_ERROR = 0
ERR_INTERNAL = 1
ERR_PROTOCOL_VIOLATION = 2
ERR_FLOW_CONTROL = 3
ERR_HANDSHAKE_FAILED = 4
ERR_IDLE_TIMEOUT = 0x100  # local only, never sent on the wire
```

## wire/varint.py   (owner A)
```python
# FILE: src/quiclite/wire/varint.py
"""QUIC variable-length integers (owner A)."""
from __future__ import annotations


def encode_varint(n: int) -> bytes:
    raise NotImplementedError


def decode_varint(buf: bytes, pos: int = 0) -> tuple[int, int]:
    """Return (value, new_pos). Raises DecodeError if truncated."""
    raise NotImplementedError


def varint_size(n: int) -> int:
    raise NotImplementedError
```

## wire/header.py   (owner A)
```python
# FILE: src/quiclite/wire/header.py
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
```

## wire/frames.py   (owner A)
```python
# FILE: src/quiclite/wire/frames.py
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
```

## core/interfaces.py   (owner A)
```python
# FILE: src/quiclite/core/interfaces.py
"""Shared types for core modules (owner A). FROZEN at end of week 1."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from quiclite.wire.frames import AckFrame, CryptoFrame, Frame, StreamFrame

QlogSink = Callable[[dict[str, Any]], None]


class Rng(Protocol):
    """random.Random(seed) satisfies this in tests; random.SystemRandom() in production."""

    def randbytes(self, n: int) -> bytes: ...


@dataclass(frozen=True)
class Config:
    max_datagram_size: int = 1200
    initial_cwnd_packets: int = 10
    max_ack_delay: float = 0.025          # seconds
    idle_timeout: float = 30.0            # seconds
    stream_recv_window: int = 1 << 20     # bytes buffered per stream
    conn_recv_window: int = 4 << 20       # bytes reserved across all streams (ADR 0011)
    encrypt: bool = True                  # False = plaintext test mode (week 2 only)
    max_concurrent_streams: int = 256     # max tracked streams per connection (ADR 0011)


@dataclass
class SentPacket:
    pn: int
    time_sent: float
    size: int
    ack_eliciting: bool
    frames: list[Frame]
    in_flight: bool = True


@dataclass
class AckResult:
    acked: list[SentPacket]
    lost: list[SentPacket]


@dataclass(frozen=True)
class HandshakeDone:
    pass


@dataclass(frozen=True)
class StreamData:
    stream_id: int
    data: bytes
    fin: bool


@dataclass(frozen=True)
class Closed:
    error_code: int
    reason: str


Event = HandshakeDone | StreamData | Closed


class StreamsLike(Protocol):
    def open_stream(self) -> int: ...
    def write(self, stream_id: int, data: bytes, fin: bool = False) -> None: ...
    def has_pending(self) -> bool: ...
    def pop_frames(self, max_bytes: int) -> list[StreamFrame]: ...
    def on_stream_frame(self, frame: StreamFrame) -> None: ...
    def read_ready(self) -> list[tuple[int, bytes, bool]]: ...
    def on_frames_acked(self, frames: Sequence[Frame]) -> None: ...
    def on_frames_lost(self, frames: Sequence[Frame]) -> None: ...


class RecoveryLike(Protocol):
    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    probe_needed: bool

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None: ...
    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult: ...
    def on_timeout(self, now: float) -> list[SentPacket]: ...
    def next_timeout(self) -> float | None: ...
    def can_send(self, size: int) -> bool: ...


class HandshakeLike(Protocol):
    def start(self) -> list[CryptoFrame]: ...
    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]: ...
```

## core/streams/manager.py   (owner B)
`send_stream.py` and `recv_stream.py` are owner B's private helpers: classes `SendStream` and `RecvStream` (their methods are designed by B in tasks B-W1-01 and B-W1-02). Other roles only use `StreamManager`.
```python
# FILE: src/quiclite/core/streams/manager.py
"""StreamManager: owns all streams of one connection (owner B)."""
from __future__ import annotations

from collections.abc import Sequence

from quiclite.core.interfaces import Config
from quiclite.wire.frames import Frame, StreamFrame


class StreamManager:
    def __init__(self, is_client: bool, config: Config) -> None:
        raise NotImplementedError

    def open_stream(self) -> int:
        """Client ids 0,4,8,...  Server ids 1,5,9,..."""
        raise NotImplementedError

    def write(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        raise NotImplementedError

    def has_pending(self) -> bool:
        """True if pop_frames() could return at least one frame."""
        raise NotImplementedError

    def pop_frames(self, max_bytes: int) -> list[StreamFrame]:
        """Frames whose ENCODED size sums to <= max_bytes. Lost data first, then round-robin."""
        raise NotImplementedError

    def on_stream_frame(self, frame: StreamFrame) -> None:
        """Buffer received data. Raises ReceiveWindowExceeded / ProtocolError."""
        raise NotImplementedError

    def read_ready(self) -> list[tuple[int, bytes, bool]]:
        """In-order bytes only: (stream_id, data, fin). fin is True exactly once per stream."""
        raise NotImplementedError

    def on_frames_acked(self, frames: Sequence[Frame]) -> None:
        """Ignore frames that are not StreamFrame."""
        raise NotImplementedError

    def on_frames_lost(self, frames: Sequence[Frame]) -> None:
        """Re-queue the lost STREAM ranges. Ignore other frame types."""
        raise NotImplementedError
```
```python
# FILE: src/quiclite/core/streams/__init__.py
from quiclite.core.streams.manager import StreamManager

__all__ = ["StreamManager"]
```

## core/recovery/loss.py   (owner C)
```python
# FILE: src/quiclite/core/recovery/loss.py
"""Recovery: sent-packet tracking, RTT, loss detection, PTO, congestion window (owner C)."""
from __future__ import annotations

from collections.abc import Sequence

from quiclite.core.interfaces import AckResult, Config, SentPacket
from quiclite.wire.frames import AckFrame, Frame


class Recovery:
    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    probe_needed: bool  # set True by on_timeout() on a PTO; the CALLER (Connection) clears it

    def __init__(self, config: Config) -> None:
        raise NotImplementedError

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None:
        raise NotImplementedError

    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult:
        """acked = newly acked packets; lost = packets newly declared lost by this ACK."""
        raise NotImplementedError

    def on_timeout(self, now: float) -> list[SentPacket]:
        """Time-threshold losses if loss_time is due; else a PTO (returns [], sets probe_needed)."""
        raise NotImplementedError

    def next_timeout(self) -> float | None:
        raise NotImplementedError

    def can_send(self, size: int) -> bool:
        raise NotImplementedError
```
```python
# FILE: src/quiclite/core/recovery/__init__.py
from quiclite.core.recovery.loss import Recovery

__all__ = ["Recovery"]
```

## core/crypto   (owner D)
```python
# FILE: src/quiclite/core/crypto/aead.py
"""AES-128-GCM packet protection (owner D)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PacketKeys:
    send_key: bytes  # 16 bytes
    send_iv: bytes   # 12 bytes
    recv_key: bytes  # 16 bytes
    recv_iv: bytes   # 12 bytes

    def seal(self, header: bytes, pn: int, plaintext: bytes) -> bytes:
        """header = the 17 header bytes (used as AAD). Returns ciphertext || tag."""
        raise NotImplementedError

    def open(self, header: bytes, pn: int, ciphertext: bytes) -> bytes:
        """Raises AuthError (from quiclite.wire.errors) if the tag does not verify."""
        raise NotImplementedError
```
```python
# FILE: src/quiclite/core/crypto/keys.py
"""Key schedule (owner D)."""
from __future__ import annotations

from quiclite.core.crypto.aead import PacketKeys


def derive_keys(
    shared_secret: bytes, client_pub: bytes, server_pub: bytes, is_client: bool
) -> PacketKeys:
    raise NotImplementedError
```
```python
# FILE: src/quiclite/core/crypto/handshake.py
"""1-RTT handshake over CRYPTO frames (owner D)."""
from __future__ import annotations

from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.interfaces import Rng
from quiclite.wire.frames import CryptoFrame


class Handshake:
    def __init__(self, is_client: bool, rng: Rng) -> None:
        raise NotImplementedError

    def start(self) -> list[CryptoFrame]:
        """Client: returns [ClientHello]. Server: returns []."""
        raise NotImplementedError

    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]:
        """Returns frames to send back ([] when nothing to send). Idempotent for repeated hellos."""
        raise NotImplementedError

    @property
    def keys(self) -> PacketKeys | None:
        """None until the handshake is complete on this side."""
        raise NotImplementedError
```
```python
# FILE: src/quiclite/core/crypto/__init__.py
from quiclite.core.crypto.aead import PacketKeys
from quiclite.core.crypto.handshake import Handshake
from quiclite.core.crypto.keys import derive_keys

__all__ = ["Handshake", "PacketKeys", "derive_keys"]
```

## core/ack_tracker.py   (owner A)
```python
# FILE: src/quiclite/core/ack_tracker.py
"""Tracks which packet numbers we received and builds ACK frames (owner A)."""
from __future__ import annotations

from quiclite.wire.frames import AckFrame


class AckTracker:
    def is_duplicate(self, pn: int) -> bool:
        raise NotImplementedError

    def on_packet_received(self, pn: int, now: float, ack_eliciting: bool) -> None:
        raise NotImplementedError

    def should_send_ack(self) -> bool:
        """True if an ack-eliciting packet arrived since the last ACK we sent."""
        raise NotImplementedError

    def build_ack(self, now: float) -> AckFrame | None:
        """At most 16 ranges, newest first. delay_us = microseconds since the largest arrived."""
        raise NotImplementedError

    def on_ack_sent(self) -> None:
        raise NotImplementedError
```

## core/connection.py   (owner A)
```python
# FILE: src/quiclite/core/connection.py
"""The ONE sans-I/O surface used by io/ and by the simulator (owner A)."""
from __future__ import annotations

from quiclite.core.interfaces import Config, Event, QlogSink, Rng


class Connection:
    cid: bytes                 # 8-byte connection id (server learns it from the first packet)
    stats: dict[str, int]      # counters, see docs/spec/03-algorithms.md section 9

    def __init__(
        self, is_client: bool, config: Config, rng: Rng, now: float, qlog: QlogSink | None = None
    ) -> None:
        raise NotImplementedError

    def receive_datagram(self, data: bytes, now: float) -> None:
        raise NotImplementedError

    def datagrams_to_send(self, now: float) -> list[bytes]:
        raise NotImplementedError

    def next_timeout(self) -> float | None:
        raise NotImplementedError

    def handle_timeout(self, now: float) -> None:
        raise NotImplementedError

    def next_event(self) -> Event | None:
        raise NotImplementedError

    def open_stream(self) -> int:
        raise NotImplementedError

    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        raise NotImplementedError

    def close(self, error_code: int = 0, reason: str = "") -> None:
        raise NotImplementedError
```

## io/ public API   (owner D)
Designed in task D-W3-03. Target shape (names are fixed, bodies are D's work):
```python
# in src/quiclite/io/api.py
async def connect(addr: tuple[str, int], config: Config | None = None) -> "QuicConnection": ...
async def serve(addr: tuple[str, int], config: Config | None = None) -> "QuicServer": ...

class QuicServer:
    async def accept(self) -> "QuicConnection": ...
    async def close(self) -> None: ...

class QuicConnection:
    def open_stream(self) -> int: ...
    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None: ...
    async def recv_event(self) -> Event: ...        # HandshakeDone | StreamData | Closed
    async def close(self, error_code: int = 0, reason: str = "") -> None: ...
```

## qlog (JSON lines)
One JSON object per line: `{"t": <float seconds>, "name": <str>, "data": {...}}`. `t` is `now` as passed to Connection (virtual time in the simulator, `time.monotonic()` in the real shell).
| name | data |
| --- | --- |
| `packet_sent` | `pn, size, ack_eliciting, frames, stream_ids` (frames = list of type names like `"STREAM"`; stream_ids = ids of the STREAM frames in it) |
| `packet_received` | `pn, size` |
| `packet_lost` | `pn, reason` (`"packet_threshold"`, `"time_threshold"`) |
| `metrics` | `cwnd, ssthresh, smoothed_rtt, bytes_in_flight` (emit whenever one changes) |
| `stream_data` | `stream_id, nbytes, fin` (emitted when bytes are delivered in order to the app) |
| `key_installed` | `{}` |
| `auth_failure` | `pn` |
| `connection_closed` | `error_code, reason` |

## Contract-lock table (used by task A-W1-11)
The frozen test asserts these `inspect.signature` parameter names (excluding `self`):
- `Connection.__init__`: is_client, config, rng, now, qlog
- `Connection.receive_datagram`: data, now
- `Connection.datagrams_to_send`: now
- `Connection.handle_timeout`: now
- `Connection.send`: stream_id, data, fin
- `Connection.close`: error_code, reason
- `StreamManager.__init__`: is_client, config
- `StreamManager.write`: stream_id, data, fin
- `StreamManager.pop_frames`: max_bytes
- `Recovery.on_packet_sent`: pn, now, size, ack_eliciting, frames
- `Recovery.on_ack_received`: ack, now
- `Recovery.on_timeout`: now
- `Recovery.can_send`: size
- `Handshake.__init__`: is_client, rng
- `Handshake.on_crypto`: frame
- `PacketKeys.seal` / `PacketKeys.open`: header, pn, plaintext / header, pn, ciphertext
