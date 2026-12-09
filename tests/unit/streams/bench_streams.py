"""Benchmark one SendStream -> RecvStream pipeline (owner B, task B-W4-01).

Not collected by pytest: the name does not start with ``test_``.
Run it by hand with ``python tests/unit/streams/bench_streams.py``.
"""
from __future__ import annotations

import random
import time

from quiclite.core.streams.recv_stream import RecvStream
from quiclite.core.streams.send_stream import SendStream

NBYTES = 20 * 1024 * 1024
CHUNK = 1100


def main() -> None:
    payload = random.Random(0).randbytes(NBYTES)
    sender = SendStream(0)
    sender.write(payload, fin=True)
    receiver = RecvStream(0, window=1 << 20)

    received = bytearray()
    fin_seen = False
    started = time.perf_counter()
    while True:
        popped = sender.pop(CHUNK)
        if popped is None:
            break
        offset, data, fin = popped
        receiver.on_frame(offset, data, fin)
        delivered, delivered_fin = receiver.read()
        received.extend(delivered)
        fin_seen = fin_seen or delivered_fin
    elapsed = time.perf_counter() - started

    assert bytes(received) == payload, "benchmark payload mismatch"
    assert fin_seen, "benchmark FIN was not delivered"
    print(f"seconds: {elapsed:.6f}")


if __name__ == "__main__":
    main()
