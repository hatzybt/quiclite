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
    SentPacket,
    StreamData,
)
from quiclite.core.recovery import Recovery
from quiclite.core.recovery.loss import K_PACKET_THRESHOLD
from quiclite.core.streams import StreamManager
from quiclite.wire.errors import (
    ERR_IDLE_TIMEOUT,
    ERR_PROTOCOL_VIOLATION,
    AuthError,
    DecodeError,
    ProtocolError,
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
)
from quiclite.wire.varint import varint_size

_MAX_PACKETS_PER_CALL = 20
_MAX_WIRE_PN = (1 << 62) - 1


class Connection:
    """Sans-I/O QUIC-lite connection state machine used by io/ and the simulator."""

    cid: bytes                 # 8-byte connection id (server learns it from the first packet)
    stats: dict[str, int]      # counters, see docs/spec/03-algorithms.md section 9

    def __init__(
        self, is_client: bool, config: Config, rng: Rng, now: float, qlog: QlogSink | None = None
    ) -> None:
        self.is_client = is_client
        self.config = config
        self.rng = rng
        self.qlog = qlog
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
        # 03 section 4 step 10 / section 2 step 5: the client queues its ClientHello
        # on construction; the server queues nothing until a ClientHello arrives.
        self.crypto_queue: list[CryptoFrame] = list(self.handshake.start())
        self.pn = 0
        self.closed = False
        self._handshake_done_emitted = False
        self._key_installed_logged = False
        self._first_datagram_sent = False
        self._pending_close: CloseFrame | None = None
        self._received_packet = False
        # spec 03 section 8: activity is a valid packet received or an ack-eliciting
        # packet sent; construction itself counts as the first activity.
        self._last_activity = now
        self._last_metrics: tuple[int, float, float, int] | None = None

    def _qlog(self, now: float, name: str, data: dict[str, Any]) -> None:
        if self.qlog is not None:
            self.qlog({"t": now, "name": name, "data": data})

    def _emit_metrics(self, now: float) -> None:
        """qlog ``metrics`` only when one of the four values actually changed."""
        recovery = self.recovery
        current = (
            recovery.cwnd,
            recovery.ssthresh,
            recovery.smoothed_rtt,
            recovery.bytes_in_flight,
        )
        if current == self._last_metrics:
            return
        self._last_metrics = current
        cwnd, ssthresh, smoothed_rtt, bytes_in_flight = current
        self._qlog(
            now,
            "metrics",
            {
                "cwnd": cwnd,
                "ssthresh": ssthresh,
                "smoothed_rtt": smoothed_rtt,
                "bytes_in_flight": bytes_in_flight,
            },
        )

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
        self.crypto_queue.clear()  # nothing can require handshake bytes after this point (ADR 0006)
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
        # ``encode_packet`` would call ``encode_header`` a second time; the bytes above are
        # already exactly that (profiled in task A-W6-02: 34.5k packets, header twice).
        datagram = header_bytes + body

        pn = self.pn
        self.pn += 1
        ack_eliciting = any(is_ack_eliciting(frame) for frame in frames)
        if ack_eliciting:
            self.recovery.on_packet_sent(pn, now, len(datagram), True, frames)
            self._last_activity = now
        self.stats["packets_sent"] += 1
        self._emit_metrics(now)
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

    def _handle_frame(self, frame: Frame, now: float) -> CloseFrame | None:
        """03 section 4 step 6: dispatch one frame in the order it appeared."""
        if isinstance(frame, StreamFrame):
            self.streams.on_stream_frame(frame)
        elif isinstance(frame, AckFrame):
            max_sent_pn = max(self.pn - 1, self.recovery._largest_sent_pn)
            if frame.largest > max_sent_pn:
                raise ProtocolError(
                    f"ACK largest {frame.largest} exceeds largest sent pn {max_sent_pn}"
                )
            result = self.recovery.on_ack_received(frame, now)
            for packet in result.acked:
                self.streams.on_frames_acked(packet.frames)
            self._route_lost(result.lost, now)
            self._sync_recovery_stats()
            self._emit_metrics(now)
        elif isinstance(frame, CryptoFrame):
            # After the handshake completes, CRYPTO carries nothing useful: ignoring it keeps a
            # repeated (or injected) ClientHello from queueing new CRYPTO packets (ADR 0006).
            if not self._handshake_done_emitted:
                had_keys = self.handshake.keys is not None
                self.crypto_queue.extend(self.handshake.on_crypto(frame))
                if (
                    not had_keys
                    and self.handshake.keys is not None
                    and not self._key_installed_logged
                ):
                    self._key_installed_logged = True
                    self._qlog(now, "key_installed", {})
        elif isinstance(frame, PingFrame):
            # PING is ack-eliciting; the counter is handy for the week-1 exchange.
            self.stats["pings_received"] += 1
        elif isinstance(frame, CloseFrame):
            return frame
        # PaddingFrame needs no work.
        return None

    def _loss_reason(self, pn: int) -> str:
        """qlog reason for one lost packet (03 section 6 step 5, spec 02 qlog table).

        Same condition the loss detector uses: three newer packets acked means the
        packet threshold fired, otherwise the packet sat in flight for ``loss_delay``.
        """
        if self.recovery.largest_acked - pn >= K_PACKET_THRESHOLD:
            return "packet_threshold"
        return "time_threshold"

    def _route_lost(self, lost: Sequence[SentPacket], now: float | None = None) -> None:
        """Tell streams about lost frames and re-queue lost CRYPTO (03 section 4 step 6).

        Every loss also produces the ``packet_lost`` qlog event (spec 02 qlog table),
        whether it came from ``AckResult.lost`` or from a timeout in ``handle_timeout``.
        """
        when = self._last_activity if now is None else now
        for packet in lost:
            reason = self._loss_reason(packet.pn)
            self._qlog(when, "packet_lost", {"pn": packet.pn, "reason": reason})
            self.streams.on_frames_lost(packet.frames)
            for lost_frame in packet.frames:
                if isinstance(lost_frame, CryptoFrame) and not self._handshake_done_emitted:
                    self.crypto_queue.append(lost_frame)

    def receive_datagram(self, data: bytes, now: float) -> None:
        """Receive one datagram following docs/spec/03-algorithms.md section 4."""
        # 1. A bad header (or un-ACKable pn >= 2^62) is counted and dropped.
        try:
            header, body = decode_packet(data)
        except DecodeError:
            self.stats["decode_errors"] += 1
            return
        if header.pn > _MAX_WIRE_PN:
            self.stats["decode_errors"] += 1
            return

        # 2. A closed connection ignores everything.
        if self.closed:
            return

        # Post-handshake plaintext HANDSHAKE packets cannot carry valid encrypted traffic
        # and must not poison the shared PN space or spoof ACKs (ADR 0006).
        if (
            self.config.encrypt
            and self._handshake_done_emitted
            and header.flags == FLAG_HANDSHAKE
        ):
            return

        # 3. Plaintext mode: HANDSHAKE is always plain and ONE_RTT is plain when
        # config.encrypt is False. Run AEAD before CID matching on sealed packets so
        # wire bit-flips in the 17-byte AAD header are counted as auth_failures.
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

        # Enforce CID match on the client and on the server once learned.
        if (self.is_client or self._received_packet) and header.cid != self.cid:
            return

        # 4. Bad frames close a sealed packet; a bad plaintext HANDSHAKE is dropped.
        try:
            frames = decode_frames(body)
        except DecodeError:
            if sealed:
                self._emit_close(ERR_PROTOCOL_VIOLATION, "malformed frames", now)
            return

        # Spec 01 §6: enforce which frames may travel in each packet type.
        if header.flags == FLAG_HANDSHAKE:
            allowed: tuple[type[Frame], ...] = (
                (CryptoFrame, AckFrame, PaddingFrame, PingFrame, CloseFrame)
                if self.handshake.keys is None
                else (CryptoFrame, AckFrame, PaddingFrame, PingFrame)
            )
            if any(not isinstance(frame, allowed) for frame in frames):
                return
        elif any(isinstance(frame, CryptoFrame) for frame in frames):
            self._emit_close(ERR_PROTOCOL_VIOLATION, "CRYPTO in ONE_RTT", now)
            return

        # 5. Replay protection: a duplicated pn changes nothing else.
        if self.ack_tracker.is_duplicate(header.pn):
            self.stats["duplicates"] += 1
            return

        # Pre-check all STREAM frames atomically before mutating any connection state.
        stream_frames = [frame for frame in frames if isinstance(frame, StreamFrame)]
        if stream_frames:
            try:
                self.streams.check_frames(stream_frames)
            except ReceiveWindowExceeded:
                return
            except ProtocolError as exc:
                if sealed:
                    self._emit_close(ERR_PROTOCOL_VIOLATION, str(exc), now)
                return

        # 6. Dispatch frames in order.
        ack_eliciting = any(is_ack_eliciting(frame) for frame in frames)
        close_frame: CloseFrame | None = None
        try:
            for frame in frames:
                close_frame = self._handle_frame(frame, now)
                if close_frame is not None:
                    break
        except ReceiveWindowExceeded:
            # 7. Drop the whole packet and do NOT ack it.
            return
        except ProtocolError as exc:
            if sealed:
                self._emit_close(ERR_PROTOCOL_VIOLATION, str(exc), now)
            return

        # Latch the server's CID only after the first packet passes validation.
        if not self.is_client and not self._received_packet:
            self.cid = header.cid
        self._received_packet = True

        # 8. A packet we kept is recorded (and will be acked by the send path).
        self.ack_tracker.on_packet_received(header.pn, now, ack_eliciting)
        self._last_activity = now
        self.stats["packets_received"] += 1
        self._qlog(now, "packet_received", {"pn": header.pn, "size": len(data)})

        if close_frame is not None:
            self._emit_close(close_frame.error_code, close_frame.reason, now)
            return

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

    def _fit_close_frame(self, frame: CloseFrame, flags: int) -> CloseFrame:
        """Truncate a close reason on a UTF-8 boundary so the datagram fits max_datagram_size."""
        budget = self._budget_left([], flags)
        if encoded_size(frame) <= budget:
            return frame
        prefix = 1 + varint_size(frame.error_code)
        max_len = max(0, budget - prefix - 2)
        raw = frame.reason.encode("utf-8")[:max_len]
        reason = raw.decode("utf-8", errors="ignore")
        return CloseFrame(frame.error_code, reason)

    def datagrams_to_send(self, now: float) -> list[bytes]:
        """Build outgoing datagrams following docs/spec/03-algorithms.md section 3."""
        if self.closed:
            return []

        # Step 1: a pending close goes out alone, once, then the connection closes.
        if self._pending_close is not None:
            flags = FLAG_ONE_RTT if self.handshake.keys is not None else FLAG_HANDSHAKE
            close_frame = self._fit_close_frame(self._pending_close, flags)
            self._pending_close = None
            datagram = self._emit_packet([close_frame], flags, now)
            self.closed = True
            self._qlog(
                now,
                "connection_closed",
                {"error_code": close_frame.error_code, "reason": close_frame.reason},
            )
            return [datagram]

        out: list[bytes] = []
        # 3e / ADR-0001 item 11: one PTO sends TWO probe packets, so count them here
        # and clear recovery.probe_needed only after both have been built.
        probes_left = 2 if self.recovery.probe_needed else 0

        for _ in range(_MAX_PACKETS_PER_CALL):
            frames: list[Frame] = []
            # 3a. The client's first datagram (the ClientHello) is padded to full size.
            pad_to = (
                self.config.max_datagram_size
                if self.is_client
                and not self._first_datagram_sent
                and not self._handshake_done_emitted
                else None
            )
            flags = (
                FLAG_HANDSHAKE
                if (pad_to is not None or self.handshake.keys is None)
                else FLAG_ONE_RTT
            )

            # 3b. An ACK when one is due; ACK-only packets are not tracked by recovery.
            if self.ack_tracker.should_send_ack():
                ack = self.ack_tracker.build_ack(now)
                if ack is not None:
                    frames.append(ack)
                    self.ack_tracker.on_ack_sent()

            if self.crypto_queue and not self._handshake_done_emitted:
                # 3c. Queued CRYPTO goes out in a plaintext HANDSHAKE packet, inside the budget.
                room = self._budget_left(frames, FLAG_HANDSHAKE)
                pending, self.crypto_queue = self.crypto_queue, []
                for crypto_frame in pending:
                    size = encoded_size(crypto_frame)
                    if size > room:
                        self.crypto_queue.append(crypto_frame)  # stays queued for the next packet
                        continue
                    frames.append(crypto_frame)
                    room -= size
                if any(isinstance(frame, CryptoFrame) for frame in frames):
                    flags = FLAG_HANDSHAKE
            elif self.handshake.keys is not None and (
                self.recovery.can_send(self.config.max_datagram_size) or probes_left > 0
            ):
                # 3d. Stream data waits until the handshake completed (no 0-RTT).
                flags = FLAG_ONE_RTT
                frames.extend(self.streams.pop_frames(self._budget_left(frames, flags)))

            # 3e. A probe packet must be ack-eliciting: CRYPTO, else data, else PING.
            if probes_left > 0 and not any(is_ack_eliciting(frame) for frame in frames):
                probe_frames = self._probe_frames(self._budget_left(frames, flags))
                if any(isinstance(frame, CryptoFrame) for frame in probe_frames):
                    flags = FLAG_HANDSHAKE  # CRYPTO may only travel in a HANDSHAKE packet
                frames.extend(probe_frames)

            # 3f. Nothing to send: stop the loop (the padded first datagram is the exception).
            if not frames and pad_to is None:
                break

            out.append(self._emit_packet(frames, flags, now, pad_to=pad_to))
            if pad_to is not None:
                self._first_datagram_sent = True
            if probes_left > 0:
                probes_left -= 1

        if probes_left == 0:
            self.recovery.probe_needed = False
        return out

    def _budget_left(self, frames: Sequence[Frame], flags: int) -> int:
        """Bytes a new frame may still use in this packet (03 section 3 step a)."""
        budget = self.config.max_datagram_size - HEADER_LEN
        if self._is_sealed(flags):
            budget -= AEAD_TAG_LEN
        return max(0, budget - sum(encoded_size(frame) for frame in frames))

    def _probe_frames(self, max_bytes: int) -> list[Frame]:
        """Build one PTO probe: CRYPTO, new data, oldest unacked data/FIN, then PING."""
        if self.handshake.keys is None:
            # Handshake not done: resend the ClientHello (a server has nothing to resend;
            # it repairs a lost ServerHello when the repeated ClientHello arrives).
            hellos: list[Frame] = list(self.handshake.start())
            return hellos if hellos else [PingFrame()]
        frames: list[Frame] = list(self.streams.pop_frames(max_bytes))
        if frames:
            return frames
        # ADR-0003: no new data left, so repeat the oldest unacked range to repair
        # a tail loss. This is a probe, not a loss: the original packet stays in flight.
        oldest = self.streams.oldest_unacked(max_bytes)
        if oldest is not None:
            trimmed = self._fit_stream_frame(oldest, max_bytes)
            if trimmed is not None:
                return [trimmed]
        return [PingFrame()]

    @staticmethod
    def _fit_stream_frame(frame: StreamFrame, max_bytes: int) -> StreamFrame | None:
        """Trim a re-sent range so its ENCODED size fits the packet budget (ADR 0006).

        ``StreamManager.oldest_unacked`` limits the payload, not the STREAM frame header
        (type + stream id + offset + length varints), so a full-size range used to make the
        datagram 8 bytes longer than ``max_datagram_size`` (soak seed 4: 1208-byte packets).
        A trimmed range never carries FIN: the FIN belongs with the last byte only.
        """
        overhead = (
            1
            + varint_size(frame.stream_id)
            + varint_size(frame.offset)
            + varint_size(len(frame.data))
        )
        room = max_bytes - overhead
        if room < 0 or (room == 0 and not frame.fin):
            return None
        if len(frame.data) <= room:
            return frame
        data = frame.data[:room]
        if not data:
            return None
        return StreamFrame(frame.stream_id, frame.offset, data, False)

    def next_timeout(self) -> float | None:
        """Earliest of the recovery and idle deadlines, or None when closed (spec 03 s8)."""
        if self.closed:
            return None
        idle_deadline = self._last_activity + self.config.idle_timeout
        recovery_deadline = self.recovery.next_timeout()
        if recovery_deadline is None:
            return idle_deadline
        return min(recovery_deadline, idle_deadline)

    def handle_timeout(self, now: float) -> None:
        """Idle timeout first, else run the recovery timer (spec 03 section 8)."""
        if self.closed:
            return
        if now >= self._last_activity + self.config.idle_timeout:
            # An idle close is silent: no CONNECTION_CLOSE packet is queued.
            self._emit_close(ERR_IDLE_TIMEOUT, "idle timeout", now)
            return
        recovery_deadline = self.recovery.next_timeout()
        if recovery_deadline is None or now < recovery_deadline:
            return
        self._route_lost(self.recovery.on_timeout(now), now)
        self._sync_recovery_stats()
        self._emit_metrics(now)

    def _sync_recovery_stats(self) -> None:
        """Copy the recovery counters specs ask for into ``stats`` (spec 03 section 9).

        Losses are declared in two places only - an incoming ACK and the recovery timer -
        so those two callers refresh ``spurious_losses`` after talking to Recovery.
        """
        self.stats["spurious_losses"] = self.recovery.spurious_losses

    def next_event(self) -> Event | None:
        """Return the oldest queued event, or None when the queue is empty."""
        if not self.events:
            return None
        return self.events.popleft()

    def open_stream(self) -> int:
        """Allocate and return the next local bidirectional stream id."""
        return self.streams.open_stream()

    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        """Queue outgoing stream bytes (and optional FIN) on ``stream_id``."""
        self.streams.write(stream_id, data, fin)

    def close(self, error_code: int = 0, reason: str = "") -> None:
        """Queue one CONNECTION_CLOSE frame to send on the next ``datagrams_to_send``."""
        if error_code == ERR_IDLE_TIMEOUT:
            raise ValueError("ERR_IDLE_TIMEOUT is local-only and cannot be sent")
        if self.closed or self._pending_close is not None:
            return
        self._pending_close = CloseFrame(error_code, reason)
