"""Reusable simulator rig and bulk-transfer scenario (owner E)."""
from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, QlogSink, StreamData
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import (
    BURST_WATCHDOG_LIMIT,
    DEFAULT_TIMER_EPSILON,
    ConnectionLike,
    Simulation,
)

DEFAULT_DELAY = 0.025
DEFAULT_MAX_TIME = 60.0


def make_pair(
    seed: int = 0,
    *,
    config: Config | None = None,
    delay: float = DEFAULT_DELAY,
    loss: float = 0.0,
    jitter: float = 0.0,
    reorder: float = 0.0,
    dup: float = 0.0,
    rate_bps: float | None = None,
    queue_limit: int | None = None,
    symmetric_loss: bool = True,
    symmetric_rate: bool = True,
    qlog: QlogSink | None = None,
    client_qlog: QlogSink | None = None,
    server_qlog: QlogSink | None = None,
    link_cs: SimLink | None = None,
    link_sc: SimLink | None = None,
    scheduler: Scheduler | None = None,
    wrap_client: Callable[[Connection], ConnectionLike] | None = None,
    wrap_server: Callable[[Connection], ConnectionLike] | None = None,
    watchdog_limit: int = BURST_WATCHDOG_LIMIT,
) -> Simulation:
    """Build a seeded, paced client/server ``Simulation`` with 1 ns timer epsilon.

    RNG streams are derived deterministically as ``seed * 8 + {1, 2, 3, 4}``
    (client, server, client->server link, server->client link).
    """
    cfg = config if config is not None else Config()
    sched = scheduler if scheduler is not None else Scheduler()
    c_qlog = client_qlog if client_qlog is not None else qlog
    s_qlog = server_qlog if server_qlog is not None else qlog

    raw_client = Connection(True, cfg, random.Random(seed * 8 + 1), 0.0, c_qlog)
    raw_server = Connection(False, cfg, random.Random(seed * 8 + 2), 0.0, s_qlog)
    client: ConnectionLike = wrap_client(raw_client) if wrap_client is not None else raw_client
    server: ConnectionLike = wrap_server(raw_server) if wrap_server is not None else raw_server

    cs = link_cs if link_cs is not None else SimLink(
        sched,
        random.Random(seed * 8 + 3),
        delay=delay,
        loss=loss,
        jitter=jitter,
        reorder=reorder,
        dup=dup,
        rate_bps=rate_bps,
        queue_limit=queue_limit,
    )
    sc = link_sc if link_sc is not None else SimLink(
        sched,
        random.Random(seed * 8 + 4),
        delay=delay,
        loss=loss if symmetric_loss else 0.0,
        jitter=jitter if symmetric_loss else 0.0,
        reorder=reorder if symmetric_loss else 0.0,
        dup=dup if symmetric_loss else 0.0,
        rate_bps=rate_bps if symmetric_rate else None,
        queue_limit=queue_limit if symmetric_rate else None,
    )
    return Simulation(
        client,
        server,
        cs,
        sc,
        sched,
        watchdog_limit=watchdog_limit,
        pace=True,
        timer_epsilon=DEFAULT_TIMER_EPSILON,
    )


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
    before ``max_time`` virtual seconds.
    """
    data_rng = random.Random(seed)
    payloads = [data_rng.randbytes(nbytes) for _ in range(streams)]

    qlog: list[dict[str, Any]] = []
    config = Config(encrypt=encrypt, idle_timeout=idle_timeout)
    sim = make_pair(
        seed,
        config=config,
        delay=delay,
        loss=loss,
        reorder=reorder,
        dup=dup,
        qlog=qlog.append,
    )

    stream_ids = [sim.client.open_stream() for _ in range(streams)]
    for stream_id, payload in zip(stream_ids, payloads, strict=True):
        sim.client.send(stream_id, payload, fin=True)

    received: dict[int, bytearray] = {}
    finished: set[int] = set()

    def apply_events() -> None:
        for event in sim.drain_server_events():
            if isinstance(event, StreamData):
                received.setdefault(event.stream_id, bytearray()).extend(event.data)
                if event.fin:
                    finished.add(event.stream_id)
        sim.drain_client_events()

    def done(_sim: Simulation) -> bool:
        apply_events()
        return all(stream_id in finished for stream_id in stream_ids)

    completed = sim.run_until(done, max_time)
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
        elapsed_virtual=sim.scheduler.now,
        received=received_bytes,
        qlog=qlog,
    )
