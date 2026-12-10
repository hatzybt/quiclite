"""Loopback throughput ceiling through the real asyncio UDP API (owner D, task D-W4-03).

Run from the repository root with:

    python tests/unit/crypto/bench_loopback.py

It starts a server and client on 127.0.0.1, sends one 20 MB stream, and prints
wall seconds, Mbit/s and process CPU percent (process_time / wall_time * 100).
No proxy or emulated link is involved.
"""
from __future__ import annotations

import asyncio
import time

from quiclite.core.interfaces import Closed, StreamData
from quiclite.io.api import connect, serve

HOST = "127.0.0.1"
NBYTES = 20_000_000


async def _benchmark() -> tuple[float, float]:
    """Return (wall seconds, process CPU seconds) for one 20 MB transfer."""
    server = await serve((HOST, 0))
    client = await connect(server.addr)
    accepted = await server.accept()

    try:
        payload = b"x" * NBYTES
        stream_id = client.open_stream()

        wall_start = time.perf_counter()
        cpu_start = time.process_time()
        client.send(stream_id, payload, fin=True)

        received = 0
        while True:
            event = await accepted.recv_event()
            if isinstance(event, StreamData):
                received += len(event.data)
                if event.fin:
                    break
            elif isinstance(event, Closed):
                raise RuntimeError(f"connection closed during benchmark: {event.reason}")

        wall_seconds = time.perf_counter() - wall_start
        cpu_seconds = time.process_time() - cpu_start
        if received != NBYTES:
            raise RuntimeError(f"received {received} bytes, expected {NBYTES}")
        return wall_seconds, cpu_seconds
    finally:
        await client.close()
        await server.close()


def main() -> None:
    wall_seconds, cpu_seconds = asyncio.run(_benchmark())
    mbit_s = NBYTES * 8 / wall_seconds / 1_000_000
    cpu_percent = cpu_seconds / wall_seconds * 100
    print(
        f"bytes={NBYTES} seconds={wall_seconds:.4f} "
        f"mbit_s={mbit_s:.2f} cpu_percent={cpu_percent:.2f}"
    )


if __name__ == "__main__":
    main()
