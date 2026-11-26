"""The ONE sans-I/O surface used by io/ and by the simulator (owner A)."""
from __future__ import annotations

from collections import defaultdict

from quiclite.core.interfaces import Config, Event, QlogSink, Rng
from quiclite.wire.errors import DecodeError
from quiclite.wire.frames import PingFrame, decode_frames, encode_frame
from quiclite.wire.header import FLAG_HANDSHAKE, Header, decode_packet, encode_packet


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
        # The client picks its id; the server uses zeros until the first packet arrives.
        self.cid = rng.randbytes(8) if is_client else b"\x00" * 8
        self.stats: defaultdict[str, int] = defaultdict(int)
        self._next_pn = 0
        self._received_packet = False
        self._ping_sent = False

    def receive_datagram(self, data: bytes, now: float) -> None:
        try:
            header, body = decode_packet(data)
        except DecodeError:
            self.stats["decode_errors"] += 1
            return
        if not self.is_client and not self._received_packet:
            self.cid = header.cid  # the server learns the id from the first packet
        self._received_packet = True
        if header.flags != FLAG_HANDSHAKE:
            return
        try:
            frames = decode_frames(body)
        except DecodeError:
            # A plaintext HANDSHAKE packet with bad frames is dropped silently (spec 4.4).
            return
        for frame in frames:
            if isinstance(frame, PingFrame):
                self.stats["pings_received"] += 1

    def datagrams_to_send(self, now: float) -> list[bytes]:
        if self.is_client:
            if self._ping_sent:
                return []
        elif not self._received_packet or self._ping_sent:
            return []
        self._ping_sent = True
        header = Header(flags=FLAG_HANDSHAKE, cid=self.cid, pn=self._next_pn)
        self._next_pn += 1
        return [encode_packet(header, encode_frame(PingFrame()))]

    def next_timeout(self) -> float | None:
        return None

    def handle_timeout(self, now: float) -> None:
        return

    def next_event(self) -> Event | None:
        return None

    def open_stream(self) -> int:
        raise NotImplementedError

    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        raise NotImplementedError

    def close(self, error_code: int = 0, reason: str = "") -> None:
        raise NotImplementedError
