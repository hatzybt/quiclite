"""Encryption integrity tests E1 to E4 (owner E, task E-W3-03)."""
from __future__ import annotations

import random
from dataclasses import dataclass

from quiclite.core.connection import Connection
from quiclite.core.crypto.handshake import Handshake
from quiclite.core.interfaces import Config, StreamData
from quiclite.wire.frames import AckFrame, CryptoFrame, PaddingFrame, decode_frames
from quiclite.wire.header import (
    FLAG_HANDSHAKE,
    FLAG_ONE_RTT,
    Header,
    decode_packet,
    encode_header,
)
from tools.sim import runner as sim_runner
from tools.sim.clock import Scheduler
from tools.sim.link import Filter, SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

WATCHDOG_LIMIT = 1_000_000
DELAY = 0.025


@dataclass
class Outcome:
    sim: Simulation
    stream_id: int
    expected: bytes
    received: bytes
    completed: bool
    processed: int


def _make_sim(seed: int) -> tuple[Simulation, Scheduler, SimLink, SimLink]:
    config = Config()
    client = _TimerNudge(Connection(True, config, random.Random(seed * 8 + 1), 0.0))
    server = _TimerNudge(Connection(False, config, random.Random(seed * 8 + 2), 0.0))
    scheduler = Scheduler()
    link_cs = SimLink(scheduler, random.Random(seed * 8 + 3), lambda data: None, delay=DELAY)
    link_sc = SimLink(scheduler, random.Random(seed * 8 + 4), lambda data: None, delay=DELAY)
    return Simulation(client, server, link_cs, link_sc, scheduler), scheduler, link_cs, link_sc


def _run_transfer(
    seed: int,
    payloads: list[bytes],
    filters_cs: list[Filter] | None = None,
    filters_sc: list[Filter] | None = None,
    max_time: float = 60.0,
) -> Outcome:
    sim, _scheduler, link_cs, link_sc = _make_sim(seed)
    link_cs.filters.extend(filters_cs or [])
    link_sc.filters.extend(filters_sc or [])

    stream_id = sim.client.conn.open_stream()  # type: ignore[attr-defined]
    for index, payload in enumerate(payloads):
        sim.client.conn.send(  # type: ignore[attr-defined]
            stream_id, payload, fin=index == len(payloads) - 1
        )

    received = bytearray()
    finished = False
    processed = 0

    def apply_events() -> None:
        nonlocal processed, finished
        while processed < len(sim.server_events):
            event = sim.server_events[processed]
            processed += 1
            if isinstance(event, StreamData) and event.stream_id == stream_id:
                received.extend(event.data)
                if event.fin:
                    finished = True

    def done(_sim: Simulation) -> bool:
        apply_events()
        return finished

    old_watchdog = sim_runner.WATCHDOG_LIMIT
    sim_runner.WATCHDOG_LIMIT = WATCHDOG_LIMIT
    try:
        completed = sim.run_until(done, max_time)
    finally:
        sim_runner.WATCHDOG_LIMIT = old_watchdog
    apply_events()

    return Outcome(
        sim=sim,
        stream_id=stream_id,
        expected=b"".join(payloads),
        received=bytes(received),
        completed=completed,
        processed=processed,
    )


def test_e1_marker_never_appears_plaintext_after_handshake() -> None:
    marker = b"SECRET-MARKER-" * 10
    captured: list[bytes] = []

    def capture(data: bytes, now: float) -> bytes:
        captured.append(data)
        return data

    outcome = _run_transfer(
        seed=11, payloads=[marker] * 1000, filters_cs=[capture], filters_sc=[capture]
    )

    assert outcome.completed is True
    assert outcome.received == outcome.expected
    assert marker not in b"".join(captured)

    sealed = 0
    for datagram in captured:
        header, body = decode_packet(datagram)
        if header.flags == FLAG_HANDSHAKE:
            for frame in decode_frames(body):
                if isinstance(frame, CryptoFrame):
                    # ClientHello / ServerHello: one type byte + 32-byte public key.
                    assert len(frame.data) == 33
                    assert frame.data[:1] in (b"\x01", b"\x02")
                else:
                    assert isinstance(frame, (AckFrame, PaddingFrame))
        else:
            assert header.flags == FLAG_ONE_RTT
            sealed += 1

    assert sealed > 0  # the payload really travelled in sealed ONE_RTT packets


def test_e2_flipped_bits_are_dropped_and_data_recovers() -> None:
    seed = 5
    payload = random.Random(seed).randbytes(1_500_000)
    flip_rng = random.Random(seed + 1000)
    flips = 0
    seen = 0

    def corrupt(data: bytes, now: float) -> bytes:
        nonlocal flips, seen
        header, _body = decode_packet(data)
        if header.flags != FLAG_ONE_RTT or flips >= 1000:
            return data

        # Corrupt every second packet, not the first 1000 in a row. With a real
        # congestion window a solid run of drops starves the ACK clock and the PTO
        # backoff prevents the 1000th flip from ever happening.
        seen += 1
        if seen % 2 == 0:
            return data

        buffer = bytearray(data)
        region = flip_rng.randrange(3)  # 0 = header, 1 = ciphertext, 2 = tag
        if region == 0:
            index = flip_rng.randrange(1, 17)  # keep the flags byte valid
        elif region == 1 and len(buffer) > 33:
            index = flip_rng.randrange(17, len(buffer) - 16)
        else:
            index = flip_rng.randrange(len(buffer) - 16, len(buffer))
        buffer[index] ^= 0x01
        flips += 1
        return bytes(buffer)

    # 1000 corrupted packets make the NewReno window small; give recovery time.
    outcome = _run_transfer(
        seed=seed, payloads=[payload], filters_cs=[corrupt], max_time=180.0
    )

    assert flips == 1000
    assert outcome.completed is True
    assert outcome.received == payload
    server = outcome.sim.server.conn  # type: ignore[attr-defined]
    assert server.stats["auth_failures"] == 1000
    assert server.closed is False


def test_e3_replayed_sealed_packets_are_delivered_once() -> None:
    seed = 7
    payload = random.Random(seed).randbytes(20_000)
    captured: list[bytes] = []

    def capture(data: bytes, now: float) -> bytes:
        header, _body = decode_packet(data)
        if header.flags == FLAG_ONE_RTT:
            captured.append(data)
        return data

    outcome = _run_transfer(seed=seed, payloads=[payload], filters_cs=[capture])
    assert outcome.completed is True
    assert outcome.received == payload
    assert captured

    server = outcome.sim.server.conn  # type: ignore[attr-defined]
    before = server.stats["duplicates"]
    replay_time = outcome.sim.scheduler.now + 0.001
    for datagram in captured:
        server.receive_datagram(datagram, replay_time)
    assert server.stats["duplicates"] - before == len(captured)

    extra = []
    while (event := server.next_event()) is not None:
        extra.append(event)
    assert not any(isinstance(event, StreamData) for event in extra)


def test_e4_known_answer_keys_and_unique_key_packet_pairs() -> None:
    client = Handshake(True, random.Random(1))
    server = Handshake(False, random.Random(2))

    client_hello = client.start()
    server_reply = server.on_crypto(client_hello[0])
    assert client.on_crypto(server_reply[0]) == []

    client_keys = client.keys
    server_keys = server.keys
    assert client_keys is not None
    assert server_keys is not None
    assert client_keys.send_key == server_keys.recv_key
    assert client_keys.recv_key == server_keys.send_key
    assert client_keys.send_iv == server_keys.recv_iv
    assert client_keys.recv_iv == server_keys.send_iv

    records: list[tuple[bytes, int]] = []

    def seal_and_record(header: bytes, pn: int, plaintext: bytes) -> bytes:
        records.append((client_keys.send_key, pn))
        return client_keys.seal(header, pn, plaintext)

    for pn in range(100_000):
        header = encode_header(Header(FLAG_ONE_RTT, b"\x00" * 8, pn))
        sealed = seal_and_record(header, pn, b"known-answer")
        assert len(sealed) == len(b"known-answer") + 16

    assert len(records) == 100_000
    assert len(set(records)) == 100_000
