"""Pair test of two StreamManagers with 20 % frame loss (task B-W2-99)."""

from __future__ import annotations

import random

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager

_STREAM_IDS = (0, 4, 8, 12)
_PAYLOAD_SIZE = 100_000
_MAX_ROUNDS = 5000


def test_pair_delivers_every_stream_byte_exact_with_one_fin_each() -> None:
    client = StreamManager(is_client=True, config=Config())
    server = StreamManager(is_client=False, config=Config())
    rng = random.Random(20261127)

    payloads: dict[int, bytes] = {}
    for stream_id in _STREAM_IDS:
        payload = random.Random(stream_id).randbytes(_PAYLOAD_SIZE)
        payloads[stream_id] = payload
        client.write(stream_id, payload, fin=True)

    received: dict[int, bytearray] = {sid: bytearray() for sid in _STREAM_IDS}
    fins: set[int] = set()
    lost_frames = 0

    for _ in range(_MAX_ROUNDS):
        frames = client.pop_frames(1100)
        lost = []
        for frame in frames:
            if rng.random() < 0.2:
                lost.append(frame)
            else:
                server.on_stream_frame(frame)
        if lost:
            lost_frames += len(lost)
            client.on_frames_lost(lost)

        for stream_id, data, fin in server.read_ready():
            received[stream_id].extend(data)
            if fin:
                assert stream_id not in fins, f"FIN delivered twice on stream {stream_id}"
                fins.add(stream_id)

        if fins == set(_STREAM_IDS) and all(
            received[sid] == payloads[sid] for sid in _STREAM_IDS
        ):
            break
    else:
        pytest.fail("pair test did not converge")

    assert lost_frames > 0, "the lossy path was never exercised"
    for stream_id in _STREAM_IDS:
        assert bytes(received[stream_id]) == payloads[stream_id]
    assert fins == set(_STREAM_IDS)
