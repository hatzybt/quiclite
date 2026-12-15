"""Drop exactly one outgoing datagram, for the H1 demo (owner E, task E-W6-02).

Stream payloads are sealed, so a proxy on the wire cannot see which stream a datagram
belongs to. What the sender *does* know is visible in its own qlog: every ``packet_sent``
event carries the packet number and the ``stream_ids`` of the STREAM frames in it. So the
hook listens to that qlog, remembers ``pn -> stream_ids``, and later drops the first
outgoing datagram (at or after ``drop_at_s``) whose packet number carried data of
``drop_stream``. The datagram header is not encrypted, so the hook can read the pn with
``decode_packet`` without any keys.

Both halves are tiny and independent of the network, which is why they can be tested
without root.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from quiclite.wire.errors import DecodeError
from quiclite.wire.header import decode_packet


class DropHook:
    """A qlog sink plus a link filter that drops one chosen packet, once."""

    def __init__(self, drop_at_s: float, drop_stream: int) -> None:
        self.drop_at_s = drop_at_s
        self.drop_stream = drop_stream
        self.dropped_pn: int | None = None
        self.dropped_at: float | None = None
        self._streams_by_pn: dict[int, tuple[int, ...]] = {}
        self._seen_since_drop_at = 0

    def on_qlog(self, event: dict[str, Any]) -> None:
        """Remember which streams travelled in each outgoing packet."""
        if event.get("name") != "packet_sent":
            return
        data = event.get("data", {})
        pn = data.get("pn")
        if isinstance(pn, int):
            self._streams_by_pn[pn] = tuple(data.get("stream_ids") or ())

    def sink(self, *also: Callable[[dict[str, Any]], None]) -> Callable[[dict[str, Any]], None]:
        """Return a qlog sink that feeds this hook and every ``also`` sink."""

        def write(event: dict[str, Any]) -> None:
            self.on_qlog(event)
            for other in also:
                other(event)

        return write

    def filter(self, datagram: bytes, now: float) -> bytes | None:
        """``tools.sim`` link filter: return ``None`` to drop, the datagram to forward."""
        if self.dropped_pn is not None or now < self.drop_at_s:
            return datagram
        try:
            header, _ = decode_packet(datagram)
        except DecodeError:
            return datagram
        if self.drop_stream not in self._streams_by_pn.get(header.pn, ()):
            return datagram
        self.dropped_pn = header.pn
        self.dropped_at = now
        return None

    def summary(self) -> dict[str, Any]:
        """What the run log records about the drop (None when it never happened)."""
        return {
            "drop_at_s": self.drop_at_s,
            "drop_stream": self.drop_stream,
            "dropped_pn": self.dropped_pn,
            "dropped_at_s": self.dropped_at,
        }
