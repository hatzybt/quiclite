"""Reusable bulk-transfer scenario for the seeded simulator (owner E, task E-W2-03)."""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData
from tools.sim import runner as sim_runner
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation

DEFAULT_DELAY = 0.025
DEFAULT_MAX_TIME = 60.0

# Loss detection arms ``loss_time`` at ``time_sent + loss_delay``; when the runner
# wakes us up at exactly that float, ``now - time_sent >= loss_delay`` can fail by one
# ulp and the timer re-arms at the same instant forever. Firing one nanosecond late
# keeps the simulator progressing without changing any measured behaviour.
_TIMER_EPSILON = 1e-9

# Week-2 connections have no congestion control yet, so one ``datagrams_to_send``
# can release 20 packets and many of them legitimately arrive at the same virtual
# time. The runner's zero-progress watchdog is aimed at infinite loops, not at a
# finite burst, so give it room for a whole transfer.
_WATCHDOG_LIMIT = 1_000_000


class _TimerNudge:
    """Pace a Connection and fire its deadlines one nanosecond late.

    One datagram per simulator step keeps the number of packets in flight (and the
    cost of loss detection) small; the nanosecond nudge is explained above.
    """

    def __init__(self, conn: Connection) -> None:
        self.conn = conn
        self._buffer: list[bytes] = []

    def datagrams_to_send(self, now: float) -> list[bytes]:
        if not self._buffer:
            self._buffer = list(self.conn.datagrams_to_send(now))
        return [self._buffer.pop(0)] if self._buffer else []

    def receive_datagram(self, data: bytes, now: float) -> None:
        self.conn.receive_datagram(data, now)

    def next_timeout(self) -> float | None:
        deadline = self.conn.next_timeout()
        return None if deadline is None else deadline + _TIMER_EPSILON

    def handle_timeout(self, now: float) -> None:
        self.conn.handle_timeout(now)

    def next_event(self) -> object | None:
        return self.conn.next_event()


@dataclass(frozen=True)
class TransferResult:
    """Everything a test or a plot needs after one simulated transfer."""

    ok: bool
    elapsed_virtual: float
    received: dict[int, bytes]
    qlog: list[dict[str, Any]]


def run_transfer(
    seed: int,
    streams: int = 1,
    nbytes: int = 1_000_000,
    loss: float = 0.0,
    reorder: float = 0.0,
    dup: float = 0.0,
    delay: float = DEFAULT_DELAY,
    encrypt: bool = True,
    max_time: float = DEFAULT_MAX_TIME,
    idle_timeout: float = 30.0,
) -> TransferResult:
    """Run one deterministic bulk transfer and return what the server received.

    Every random source is derived from ``seed``: the payload itself and the two
    links, so the same arguments always produce the same run (and the same qlog).
    ``ok`` is True only when every expected stream arrived byte-exact with its FIN
    before ``max_time`` virtual seconds. ``idle_timeout`` is only raised by lossy
    tests where the PTO backoff cap (64 s) is larger than the default 30 s.
    """
    data_rng = random.Random(seed)
    payloads = [data_rng.randbytes(nbytes) for _ in range(streams)]

    qlog: list[dict[str, Any]] = []
    config = Config(encrypt=encrypt, idle_timeout=idle_timeout)
    client = _TimerNudge(
        Connection(
            is_client=True,
            config=config,
            rng=random.Random(seed * 8 + 1),
            now=0.0,
            qlog=qlog.append,
        )
    )
    server = _TimerNudge(
        Connection(
            is_client=False,
            config=config,
            rng=random.Random(seed * 8 + 2),
            now=0.0,
            qlog=qlog.append,
        )
    )

    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler,
        random.Random(seed * 8 + 3),
        lambda data: None,
        delay=delay,
        loss=loss,
        reorder=reorder,
        dup=dup,
    )
    link_sc = SimLink(
        scheduler,
        random.Random(seed * 8 + 4),
        lambda data: None,
        delay=delay,
        loss=loss,
        reorder=reorder,
        dup=dup,
    )
    sim = Simulation(client, server, link_cs, link_sc, scheduler)

    stream_ids = [client.conn.open_stream() for _ in range(streams)]
    for stream_id, payload in zip(stream_ids, payloads, strict=True):
        client.conn.send(stream_id, payload, fin=True)

    received: dict[int, bytearray] = {}
    finished: set[int] = set()
    processed = 0

    def apply_events() -> None:
        """Consume only new server events, so the completion check stays cheap."""
        nonlocal processed
        while processed < len(sim.server_events):
            event = sim.server_events[processed]
            processed += 1
            if isinstance(event, StreamData):
                received.setdefault(event.stream_id, bytearray()).extend(event.data)
                if event.fin:
                    finished.add(event.stream_id)

    def done(_sim: Simulation) -> bool:
        apply_events()
        return all(stream_id in finished for stream_id in stream_ids)

    old_watchdog = sim_runner.WATCHDOG_LIMIT
    sim_runner.WATCHDOG_LIMIT = _WATCHDOG_LIMIT
    try:
        completed = sim.run_until(done, max_time)
    finally:
        sim_runner.WATCHDOG_LIMIT = old_watchdog
    apply_events()

    received_bytes = {
        stream_id: bytes(received.get(stream_id, bytearray())) for stream_id in stream_ids
    }
    ok = completed and all(
        received_bytes[stream_id] == payloads[index]
        for index, stream_id in enumerate(stream_ids)
    )
    return TransferResult(
        ok=ok,
        elapsed_virtual=scheduler.now,
        received=received_bytes,
        qlog=qlog,
    )
