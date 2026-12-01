"""A client and a server Connection wired together in one process (task A-W2-04).

There is no simulator here: ``_run_rounds`` moves the datagrams between the two
``Connection`` objects by hand, exactly like a perfect network would.
"""

from __future__ import annotations

import random

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, Event, HandshakeDone, StreamData
from quiclite.wire.frames import (
    AckFrame,
    CryptoFrame,
    Frame,
    PingFrame,
    StreamFrame,
    decode_frames,
    encode_frames,
    is_ack_eliciting,
)
from quiclite.wire.header import (
    FLAG_HANDSHAKE,
    FLAG_ONE_RTT,
    Header,
    decode_packet,
    encode_packet,
)

STEP = 0.05  # virtual seconds per round
CLIENT_HELLO_FIRST_BYTE = 0x01  # docs/spec/03-algorithms.md section 2 step 5
SERVER_HELLO_FIRST_BYTE = 0x02


def _pair() -> tuple[Connection, Connection]:
    """One plaintext client (stream ids 0, 4, ...) and one plaintext server."""
    config = Config(encrypt=False)
    client = Connection(is_client=True, config=config, rng=random.Random(1), now=0.0)
    server = Connection(is_client=False, config=config, rng=random.Random(2), now=0.0)
    return client, server


def _take_events(conn: Connection, seen: list[Event]) -> None:
    """Move every queued event of one connection into `seen`."""
    while (event := conn.next_event()) is not None:
        seen.append(event)


def _run_rounds(
    client: Connection, server: Connection, rounds: int, now: float = 0.0
) -> tuple[list[Event], list[Event], float]:
    """Move datagrams client -> server -> client for a fixed number of rounds."""
    client_events: list[Event] = []
    server_events: list[Event] = []
    for _ in range(rounds):
        now += STEP
        for datagram in client.datagrams_to_send(now):
            server.receive_datagram(datagram, now)
        for datagram in server.datagrams_to_send(now):
            client.receive_datagram(datagram, now)
        _take_events(client, client_events)
        _take_events(server, server_events)
    return client_events, server_events, now


def _run_until_handshake(
    client: Connection, server: Connection, max_rounds: int = 10
) -> tuple[list[Event], list[Event], float]:
    """Run rounds until BOTH sides queued HandshakeDone (or fail after max_rounds)."""
    client_events: list[Event] = []
    server_events: list[Event] = []
    now = 0.0
    for _ in range(max_rounds):
        new_client, new_server, now = _run_rounds(client, server, 1, now)
        client_events.extend(new_client)
        server_events.extend(new_server)
        if _has_handshake_done(client_events) and _has_handshake_done(server_events):
            return client_events, server_events, now
    raise AssertionError(f"handshake not done after {max_rounds} rounds")


def _has_handshake_done(events: list[Event]) -> bool:
    return any(isinstance(event, HandshakeDone) for event in events)


def _frames_of(datagrams: list[bytes]) -> list[Frame]:
    """All frames of all plaintext datagrams, in send order."""
    return [frame for datagram in datagrams for frame in decode_frames(decode_packet(datagram)[1])]


def _plain_packet(frames: list[Frame], pn: int, cid: bytes, flags: int = FLAG_ONE_RTT) -> bytes:
    """A plaintext packet built with the real wire encoders."""
    return encode_packet(Header(flags=flags, cid=cid, pn=pn), encode_frames(frames))


def _stream_frames(datagrams: list[bytes]) -> list[StreamFrame]:
    return [frame for frame in _frames_of(datagrams) if isinstance(frame, StreamFrame)]


# --------------------------------------------------------------- step 1: handshake


def test_client_queues_its_client_hello_on_construction() -> None:
    """03 section 2 step 5: a new client has one CRYPTO frame waiting to go out."""
    client, server = _pair()

    assert len(client.crypto_queue) == 1
    hello = client.crypto_queue[0]
    assert isinstance(hello, CryptoFrame)
    assert hello.offset == 0
    assert hello.data[0] == CLIENT_HELLO_FIRST_BYTE
    assert len(hello.data) == 33  # 1 type byte + 32-byte X25519 public key
    assert server.crypto_queue == []  # the server waits for the client


def test_server_answers_a_client_hello_with_a_server_hello() -> None:
    """03 section 2 step 5: answering a ClientHello installs keys and queues the reply."""
    client, server = _pair()
    first = client.datagrams_to_send(STEP)
    assert len(first) == 1

    server.receive_datagram(first[0], STEP)

    assert server.handshake.keys is not None
    assert len(server.crypto_queue) == 1
    assert server.crypto_queue[0].data[0] == SERVER_HELLO_FIRST_BYTE
    assert server.next_event() is None  # the server waits for ONE_RTT (step 10)


def test_both_sides_emit_handshake_done_exactly_once() -> None:
    """04 step 10: the client emits on keys, the server on its first ONE_RTT packet."""
    client, server = _pair()

    client_events, server_events, _ = _run_until_handshake(client, server)

    assert client.handshake.keys is not None
    assert server.handshake.keys is not None
    assert sum(isinstance(event, HandshakeDone) for event in client_events) == 1
    assert sum(isinstance(event, HandshakeDone) for event in server_events) == 1
    # Nothing else is queued: the handshake itself is not an app event.
    others = [
        event
        for event in client_events + server_events
        if not isinstance(event, HandshakeDone)
    ]
    assert others == []


def test_hello_written_after_the_handshake_arrives_as_stream_data() -> None:
    """Step 4 of the task: b"hello" on stream 0 reaches the server, byte-exact, no FIN."""
    client, server = _pair()
    _, _, now = _run_until_handshake(client, server)

    client.send(0, b"hello")
    _, server_events, _ = _run_rounds(client, server, 2, now)

    assert StreamData(0, b"hello", False) in server_events


# ------------------------------------------------- step 2: acked and lost routing


def test_acked_stream_frame_leaves_nothing_pending_on_the_client() -> None:
    """An ACK from the server goes to streams.on_frames_acked, so nothing is re-sent."""
    client, server = _pair()
    _, _, now = _run_until_handshake(client, server)

    client.send(0, b"hello")
    sent = client.datagrams_to_send(now + STEP)
    assert _stream_frames(sent) == [StreamFrame(0, 0, b"hello")]
    for datagram in sent:
        server.receive_datagram(datagram, now + STEP)
    assert client.streams.has_pending() is False

    _run_rounds(client, server, 1, now + STEP)  # the server's ACK travels back

    assert client.streams.has_pending() is False
    assert _stream_frames(client.datagrams_to_send(now + 3 * STEP)) == []


def test_lost_stream_frame_is_retransmitted_after_a_later_ack() -> None:
    """Lost packets reach streams.on_frames_lost, so pop_frames hands the bytes out again."""
    client, server = _pair()
    _, _, now = _run_until_handshake(client, server)

    client.send(0, b"hello")
    dropped = client.datagrams_to_send(now + STEP)  # never delivered: this packet is lost
    assert _stream_frames(dropped) == [StreamFrame(0, 0, b"hello")]
    lost_pn = decode_packet(dropped[0])[0].pn

    # Three newer packets, then ack the newest one: the packet threshold (3 newer
    # packets acked, spec 03 section 6 step 5) declares the dropped packet lost.
    newest = lost_pn
    for index, chunk in enumerate((b"b", b"c", b"d")):
        client.send(0, chunk)
        packets = client.datagrams_to_send(now + (2 + index) * STEP)
        assert len(packets) == 1
        newest = decode_packet(packets[0])[0].pn

    ack = AckFrame(largest=newest, delay_us=0, ranges=((newest, newest),))
    client.receive_datagram(_plain_packet([ack], pn=1, cid=client.cid), now + 5 * STEP)
    assert client.streams.has_pending() is True

    retransmit = client.datagrams_to_send(now + 5 * STEP)

    # The lost bytes are handed out again from offset 0 (contiguous lost ranges merge).
    resent = _stream_frames(retransmit)
    assert resent
    assert resent[0].offset == 0
    assert resent[0].data.startswith(b"hello")


# ------------------------------------------------------------- step 3: PTO probes


def test_probe_sends_two_packets_then_clears_the_flag() -> None:
    """03 section 3 step e and ADR-0001 item 11: two ack-eliciting probes, then done."""
    client, server = _pair()
    _, _, now = _run_until_handshake(client, server)

    client.recovery.probe_needed = True
    datagrams = client.datagrams_to_send(now + STEP)

    assert len(datagrams) == 2
    for datagram in datagrams:
        header, body = decode_packet(datagram)
        frames = decode_frames(body)
        assert header.flags == FLAG_ONE_RTT
        assert PingFrame() in frames  # nothing to repeat, so a PING
        assert any(is_ack_eliciting(frame) for frame in frames)
    assert client.recovery.probe_needed is False
    assert client.datagrams_to_send(now + 2 * STEP) == []  # no third probe


def test_probe_before_the_handshake_resends_the_client_hello() -> None:
    """ADR-0001 item 11: with no keys the probe repeats the ClientHello in HANDSHAKE packets."""
    client, _ = _pair()
    client.datagrams_to_send(STEP)  # send (and drop) the first ClientHello
    assert client.crypto_queue == []

    client.recovery.probe_needed = True
    datagrams = client.datagrams_to_send(2 * STEP)

    assert len(datagrams) == 2
    for datagram in datagrams:
        header, body = decode_packet(datagram)
        crypto = [frame for frame in decode_frames(body) if isinstance(frame, CryptoFrame)]
        assert header.flags == FLAG_HANDSHAKE  # CRYPTO only travels in HANDSHAKE packets
        assert len(crypto) == 1
        assert crypto[0].data[0] == CLIENT_HELLO_FIRST_BYTE
    assert client.recovery.probe_needed is False


def test_probe_repeats_waiting_stream_data_before_a_ping() -> None:
    """ADR-0001 item 11 order: new stream data first, PING only when there is none."""
    client, server = _pair()
    _, _, now = _run_until_handshake(client, server)

    client.send(0, b"again")
    client.recovery.probe_needed = True
    datagrams = client.datagrams_to_send(now + STEP)

    assert len(datagrams) == 2
    first, second = (_frames_of([datagram]) for datagram in datagrams)
    assert [frame for frame in first if isinstance(frame, StreamFrame)] == [
        StreamFrame(0, 0, b"again")
    ]
    assert PingFrame() not in first
    assert PingFrame() in second  # the data is already in flight, so the second probe pings
    assert client.recovery.probe_needed is False
