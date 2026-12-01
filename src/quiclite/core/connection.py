"""The ONE sans-I/O surface used by io/ and by the simulator (owner A)."""
from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Sequence
from typing import Any

from quiclite.core.ack_tracker import AckTracker
from quiclite.core.crypto.handshake import Handshake
from quiclite.core.interfaces import (
    Closed,
    Config,
    Event,
    HandshakeDone,
    QlogSink,
    Rng,
    StreamData,
)
from quiclite.core.recovery import Recovery
from quiclite.core.streams import StreamManager
from quiclite.wire.errors import (
    ERR_PROTOCOL_VIOLATION,
    AuthError,
    DecodeError,
    ReceiveWindowExceeded,
)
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
    encoded_size,
    is_ack_eliciting,
)
from quiclite.wire.header import (
    AEAD_TAG_LEN,
    FLAG_HANDSHAKE,
    FLAG_ONE_RTT,
    HEADER_LEN,
    Header,
    decode_packet,
    encode_header,
    encode_packet,
)

_MAX_PACKETS_PER_CALL = 20


class Connection:
    cid: bytes                 # 8-byte connection id (server learns it from the first packet)
    stats: dict[str, int]      # counters, see docs/spec/03-algorithms.md section 9

    def __init__(
        self, is_client: bool, config: Config, rng: Rng, now: float, qlog: QlogSink | None = None
    ) -> None:
        self.is_client = is_client
        self.config = config
        self.rng = rng
        self.qlog = qlog
        self.now = now
        # The client picks its id; the server uses zeros until the first packet arrives.
        self.cid = rng.randbytes(8) if is_client else b"\x00" * 8
        self.stats: defaultdict[str, int] = defaultdict(int)

        # Helpers from the spec (03 sections 3 and 4). All are sans-I/O: time and
        # randomness come in as arguments, never from the modules themselves.
        self.streams = StreamManager(is_client, config)
        self.recovery = Recovery(config)
        self.handshake = Handshake(is_client, rng)
        self.ack_tracker = AckTracker()

        self.events: deque[Event] = deque()
        self.crypto_queue: list[CryptoFrame] = []
        self.pn = 0
        self.closed = False
        self._handshake_done_emitted = False
        self._key_installed_logged = False
        self._first_datagram_sent = False
        self._pending_close: CloseFrame | None = None
        self._received_packet = False

    def _qlog(self, now: float, name: str, data: dict[str, Any]) -> None:
        if self.qlog is not None:
            self.qlog({"t": now, "name": name, "data": data})

    def _emit_close(self, error_code: int, reason: str, now: float) -> None:
        """Mark the connection closed and queue exactly one Closed event."""
        if self.closed:
            return
        self.closed = True
        self.events.append(Closed(error_code, reason))
        self._qlog(now, "connection_closed", {"error_code": error_code, "reason": reason})

    def _maybe_handshake_done(self, flags: int, now: float) -> None:
        """03 section 4 step 10: client on keys, server on its first ONE_RTT packet."""
        if self._handshake_done_emitted:
            return
        client_ready = self.is_client and self.handshake.keys is not None
        server_ready = not self.is_client and flags == FLAG_ONE_RTT
        if not (client_ready or server_ready):
            return
        self._handshake_done_emitted = True
        self.events.append(HandshakeDone())
        if self.handshake.keys is not None and not self._key_installed_logged:
            self._key_installed_logged = True
            self._qlog(now, "key_installed", {})

    def _is_sealed(self, flags: int) -> bool:
        return (
            flags == FLAG_ONE_RTT
            and self.config.encrypt
            and self.handshake.keys is not None
        )

    @staticmethod
    def _frame_names(frames: Sequence[Frame]) -> list[str]:
        """qlog uses short upper-case names, e.g. STREAM, ACK, CRYPTO, CLOSE."""
        return [type(frame).__name__.removesuffix("Frame").upper() for frame in frames]

    def _emit_packet(
        self, frames: list[Frame], flags: int, now: float, pad_to: int | None = None
    ) -> bytes:
        """Encode, protect, track and qlog one outgoing packet (03 section 3 steps g-h)."""
        if pad_to is not None:
            used = HEADER_LEN + (AEAD_TAG_LEN if self._is_sealed(flags) else 0)
            used += sum(encoded_size(frame) for frame in frames)
            if used < pad_to:
                frames = [*frames, PaddingFrame(pad_to - used)]

        header = Header(flags=flags, cid=self.cid, pn=self.pn)
        header_bytes = encode_header(header)
        plaintext = encode_frames(frames)
        if self._is_sealed(flags):
            assert self.handshake.keys is not None  # guaranteed by _is_sealed
            body = self.handshake.keys.seal(header_bytes, self.pn, plaintext)
        else:
            body = plaintext
        datagram = encode_packet(header, body)

        pn = self.pn
        self.pn += 1
        ack_eliciting = any(is_ack_eliciting(frame) for frame in frames)
        if ack_eliciting:
            self.recovery.on_packet_sent(pn, now, len(datagram), True, frames)
        self.stats["packets_sent"] += 1
        self._qlog(
            now,
            "packet_sent",
            {
                "pn": pn,
                "size": len(datagram),
                "ack_eliciting": ack_eliciting,
                "frames": self._frame_names(frames),
                "stream_ids": [f.stream_id for f in frames if isinstance(f, StreamFrame)],
            },
        )
        return datagram

    def _handle_frame(self, frame: Frame, now: float) -> None:
        """03 section 4 step 6: dispatch one frame in the order it appeared."""
        if isinstance(frame, StreamFrame):
            self.streams.on_stream_frame(frame)
        elif isinstance(frame, AckFrame):
            result = self.recovery.on_ack_received(frame, now)
            for packet in result.acked:
                self.streams.on_frames_acked(packet.frames)
            for packet in result.lost:
                self.streams.on_frames_lost(packet.frames)
                for lost_frame in packet.frames:
                    if isinstance(lost_frame, CryptoFrame):
                        self.crypto_queue.append(lost_frame)
        elif isinstance(frame, CryptoFrame):
            self.crypto_queue.extend(self.handshake.on_crypto(frame))
        elif isinstance(frame, PingFrame):
            # PING is ack-eliciting; the counter is handy for the week-1 exchange.
            self.stats["pings_received"] += 1
        elif isinstance(frame, CloseFrame):
            self._emit_close(frame.error_code, frame.reason, now)
        # PaddingFrame needs no work.

    def receive_datagram(self, data: bytes, now: float) -> None:
        """Receive one datagram following docs/spec/03-algorithms.md section 4."""
        # 1. A bad header is counted and dropped.
        try:
            header, body = decode_packet(data)
        except DecodeError:
            self.stats["decode_errors"] += 1
            return

        # 2. A closed connection ignores everything.
        if self.closed:
            return

        if not self.is_client and not self._received_packet:
            self.cid = header.cid  # the server learns the id from the first packet
        self._received_packet = True

        # 3. Plaintext mode: HANDSHAKE is always plain and ONE_RTT is plain when
        # config.encrypt is False.
        sealed = header.flags == FLAG_ONE_RTT and self.config.encrypt
        if sealed:
            keys = self.handshake.keys
            if keys is None:
                return
            try:
                body = keys.open(data[:HEADER_LEN], header.pn, body)
            except AuthError:
                self.stats["auth_failures"] += 1
                self._qlog(now, "auth_failure", {"pn": header.pn})
                return

        # 4. Bad frames close a sealed packet; a bad plaintext HANDSHAKE is dropped.
        try:
            frames = decode_frames(body)
        except DecodeError:
            if sealed:
                self._emit_close(ERR_PROTOCOL_VIOLATION, "malformed frames", now)
            return

        # 5. Replay protection: a duplicated pn changes nothing else.
        if self.ack_tracker.is_duplicate(header.pn):
            self.stats["duplicates"] += 1
            return

        # 6. Dispatch frames in order. ReceiveWindowExceeded is handled in step 7.
        ack_eliciting = any(is_ack_eliciting(frame) for frame in frames)
        try:
            for frame in frames:
                self._handle_frame(frame, now)
        except ReceiveWindowExceeded:
            # 7. Drop the whole packet and do NOT ack it.
            return

        # 8. A packet we kept is recorded (and will be acked by the send path).
        self.ack_tracker.on_packet_received(header.pn, now, ack_eliciting)
        self.stats["packets_received"] += 1
        self._qlog(now, "packet_received", {"pn": header.pn, "size": len(data)})

        # 9. In-order stream bytes become app events.
        for stream_id, stream_data, fin in self.streams.read_ready():
            self.events.append(StreamData(stream_id, stream_data, fin))
            self._qlog(
                now,
                "stream_data",
                {"stream_id": stream_id, "nbytes": len(stream_data), "fin": fin},
            )

        # 10. Tell the app when the handshake finished.
        self._maybe_handshake_done(header.flags, now)

    def datagrams_to_send(self, now: float) -> list[bytes]:
        """Build plaintext datagrams following docs/spec/03-algorithms.md section 3."""
        if self.closed:
            return []

        # Step 1: a pending close goes out alone, once, then the connection closes.
        if self._pending_close is not None:
            close_frame = self._pending_close
            self._pending_close = None
            flags = FLAG_ONE_RTT if self.handshake.keys is not None else FLAG_HANDSHAKE
            datagram = self._emit_packet([close_frame], flags, now)
            self.closed = True
            self._qlog(
                now,
                "connection_closed",
                {"error_code": close_frame.error_code, "reason": close_frame.reason},
            )
            return [datagram]

        out: list[bytes] = []
        for _ in range(_MAX_PACKETS_PER_CALL):
            frames: list[Frame] = []
            # 3. The client's first datagram (the ClientHello) is padded to full size.
            pad_to = (
                self.config.max_datagram_size
                if self.is_client and not self._first_datagram_sent
                else None
            )

            # 3b. An ACK when one is due; ACK-only packets are not tracked by recovery.
            if self.ack_tracker.should_send_ack():
                ack = self.ack_tracker.build_ack(now)
                if ack is not None:
                    frames.append(ack)
                    self.ack_tracker.on_ack_sent()

            # The client's padded first datagram is its ClientHello (a HANDSHAKE packet).
            flags = FLAG_HANDSHAKE if pad_to is not None else FLAG_ONE_RTT
            if self.crypto_queue:
                # 3c. Queued CRYPTO goes out in a plaintext HANDSHAKE packet.
                frames.extend(self.crypto_queue)
                self.crypto_queue.clear()
                flags = FLAG_HANDSHAKE
            elif self.handshake.keys is not None and (
                self.recovery.can_send(self.config.max_datagram_size)
                or self.recovery.probe_needed
            ):
                # 3d. Stream data waits until the handshake completed (no 0-RTT).
                budget = self.config.max_datagram_size - HEADER_LEN
                if self._is_sealed(FLAG_ONE_RTT):
                    budget -= AEAD_TAG_LEN
                used = sum(encoded_size(frame) for frame in frames)
                frames.extend(self.streams.pop_frames(max(0, budget - used)))

            if not frames and pad_to is None:
                break

            out.append(self._emit_packet(frames, flags, now, pad_to=pad_to))
            if pad_to is not None:
                self._first_datagram_sent = True

        return out

    def next_timeout(self) -> float | None:
        return None

    def handle_timeout(self, now: float) -> None:
        return

    def next_event(self) -> Event | None:
        """Return the oldest queued event, or None when the queue is empty."""
        if not self.events:
            return None
        return self.events.popleft()

    def open_stream(self) -> int:
        return self.streams.open_stream()

    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        self.streams.write(stream_id, data, fin)

    def close(self, error_code: int = 0, reason: str = "") -> None:
        if self.closed or self._pending_close is not None:
            return
        self._pending_close = CloseFrame(error_code, reason)
