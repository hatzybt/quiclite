"""R4: dropping 30 % of ACK-only packets must not stall the transfer."""
from __future__ import annotations

import random

import pytest

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, HandshakeDone, StreamData
from quiclite.wire.frames import AckFrame, PaddingFrame, decode_frames
from quiclite.wire.header import decode_packet
from tools.sim.clock import Scheduler
from tools.sim.link import Filter, SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

DELAY = 0.025
STREAMS = 4
NBYTES = 100_000
MAX_TIME = 60.0
SEEDS = range(20)


def _payloads(seed: int) -> dict[int, bytes]:
    rng = random.Random(seed)
    return {stream_id: rng.randbytes(NBYTES) for stream_id in range(0, STREAMS * 4, 4)}


def _ack_only_dropper(seed: int) -> Filter:
    """Drop 30 % of datagrams that carry only ACK (plus optional padding) frames."""
    rng = random.Random(seed * 31 + 7)

    def drop(data: bytes, now: float) -> bytes | None:
        try:
            _header, body = decode_packet(data)
            frames = decode_frames(body)
        except Exception:  # noqa: BLE001 - a truncated datagram is not a clean ACK
            return data
        if not frames:
            return data
        ack_only = all(isinstance(frame, (AckFrame, PaddingFrame)) for frame in frames)
        has_ack = any(isinstance(frame, AckFrame) for frame in frames)
        return None if ack_only and has_ack and rng.random() < 0.3 else data

    return drop


def _done(events: list[object]) -> bool:
    return any(isinstance(event, HandshakeDone) for event in events)


def _transfer(seed: int) -> tuple[bool, float, dict[int, bytes]]:
    config = Config(encrypt=False, idle_timeout=30.0)
    client = _TimerNudge(Connection(True, config, random.Random(seed * 8 + 1), 0.0))
    server = _TimerNudge(Connection(False, config, random.Random(seed * 8 + 2), 0.0))

    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler, random.Random(seed * 8 + 3), lambda data: None, delay=DELAY
    )
    link_sc = SimLink(
        scheduler, random.Random(seed * 8 + 4), lambda data: None, delay=DELAY
    )
    # ACKs travel in both directions, so lose them on both links.
    link_cs.filters.append(_ack_only_dropper(seed))
    link_sc.filters.append(_ack_only_dropper(seed + 1000))

    sim = Simulation(client, server, link_cs, link_sc, scheduler)
    if not sim.run_until(
        lambda s: _done(s.client_events) and _done(s.server_events), 5.0
    ):
        return False, scheduler.now, {}

    payloads = _payloads(seed)
    stream_ids = [client.conn.open_stream() for _ in range(STREAMS)]
    for stream_id, payload in zip(stream_ids, payloads.values(), strict=True):
        client.conn.send(stream_id, payload, fin=True)

    received: dict[int, bytearray] = {stream_id: bytearray() for stream_id in stream_ids}
    finished: set[int] = set()
    processed = 0

    def done(s: Simulation) -> bool:
        nonlocal processed
        for event in s.server_events[processed:]:
            if isinstance(event, StreamData):
                received.setdefault(event.stream_id, bytearray()).extend(event.data)
                if event.fin:
                    finished.add(event.stream_id)
        processed = len(s.server_events)
        return finished == set(stream_ids)

    completed = sim.run_until(done, MAX_TIME)
    done(sim)
    result = {stream_id: bytes(received[stream_id]) for stream_id in stream_ids}
    return completed, scheduler.now, result


@pytest.mark.parametrize("seed", SEEDS)
def test_r4_ack_loss_completes_byte_exact(seed: int) -> None:
    completed, elapsed, received = _transfer(seed)

    assert completed is True
    assert elapsed <= MAX_TIME
    for stream_id, expected in _payloads(seed).items():
        assert received[stream_id] == expected
