"""Benchmark one StreamManager send -> receive pipeline (owner B, task B-W4-01).

Not collected by pytest: the name does not start with ``test_``.
Run it by hand with ``python tests/unit/streams/bench_streams.py``.
"""
from __future__ import annotations

import random
import time

from quiclite.core.interfaces import Config
from quiclite.core.streams import StreamManager

NBYTES = 20 * 1024 * 1024
CHUNK = 1100


def main() -> None:
    payload = random.Random(0).randbytes(NBYTES)
    sender = StreamManager(True, Config())
    sid = sender.open_stream()
    sender.write(sid, payload, fin=True)
    receiver = StreamManager(False, Config(stream_recv_window=1 << 20, conn_recv_window=1 << 21))

    received = bytearray()
    fin_seen = False
    started = time.perf_counter()
    while True:
        frames = sender.pop_frames(CHUNK)
        if not frames:
            break
        for frame in frames:
            receiver.on_stream_frame(frame)
        for _sid, delivered, delivered_fin in receiver.read_ready():
            received.extend(delivered)
            fin_seen = fin_seen or delivered_fin
    elapsed = time.perf_counter() - started

    assert bytes(received) == payload, "benchmark payload mismatch"
    assert fin_seen, "benchmark FIN was not delivered"
    print(f"seconds: {elapsed:.6f}")


if __name__ == "__main__":
    main()
