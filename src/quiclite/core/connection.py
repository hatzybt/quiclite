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
