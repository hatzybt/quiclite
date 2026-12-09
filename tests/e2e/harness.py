"""Loopback end-to-end harness: real UDP, io/api.py and the lossy proxy (owner E)."""
from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field

from quiclite.core.interfaces import Config, StreamData
from quiclite.io.api import connect, serve
from tools.lossy_proxy import LossyProxy

HOST = "127.0.0.1"
TIMEOUT = 60.0


@dataclass
class TransferResult:
    loss: float
    seed: int
    streams: int
    nbytes: int
    ok: bool
    received: dict[int, bytes] = field(default_factory=dict)


async def _transfer(loss: float, seed: int, streams: int, nbytes: int) -> TransferResult:
    server = await serve((HOST, 0), Config())
    proxy = LossyProxy(server.addr, loss=loss, seed=seed)
    proxy_addr = await proxy.start()
    client = await connect(proxy_addr)
    accepted = await server.accept()
    try:
        stream_ids = [client.open_stream() for _ in range(streams)]
        rng = random.Random(seed)
        expected = {stream_id: rng.randbytes(nbytes) for stream_id in stream_ids}
        for stream_id in stream_ids:
            client.send(stream_id, expected[stream_id], fin=True)

        received: dict[int, bytearray] = {stream_id: bytearray() for stream_id in stream_ids}
        finished: set[int] = set()
        while len(finished) < streams:
            event = await accepted.recv_event()
            if isinstance(event, StreamData):
                received[event.stream_id].extend(event.data)
                if event.fin:
                    finished.add(event.stream_id)

        got = {stream_id: bytes(received[stream_id]) for stream_id in stream_ids}
        ok = all(got[stream_id] == expected[stream_id] for stream_id in stream_ids)
        return TransferResult(loss, seed, streams, nbytes, ok, got)
    finally:
        await client.close()
        await server.close()
        await proxy.close()


async def transfer_via_proxy(
    loss: float, seed: int, streams: int = 4, nbytes: int = 250_000
) -> TransferResult:
    """Run one encrypted client/server transfer through the seeded lossy proxy."""
    return await asyncio.wait_for(_transfer(loss, seed, streams, nbytes), timeout=TIMEOUT)
