"""Measure the pure-Python packet-processing ceiling (week 1).

Five loops of two seconds each: encode, seal, open, decode, and all together.
The reported Mbit/s assumes a 1200-byte datagram, as every benchmark link does.
"""
from __future__ import annotations

import time
from collections.abc import Callable

from quiclite.core.crypto.aead import PacketKeys
from quiclite.wire.frames import StreamFrame, decode_frames, encode_frame
from quiclite.wire.header import (
    FLAG_ONE_RTT,
    Header,
    decode_packet,
    encode_header,
    encode_packet,
)

DURATION = 2.0  # seconds per row
BATCH = 100  # check the clock every 100 packets, not every packet
POOL_SIZE = 256  # prepared packets so open/decode have real inputs
DATAGRAM_BYTES = 1200
HEADER_BYTES = 17
TAG_BYTES = 16
FRAME_OVERHEAD = 5  # type(1) + stream_id(1) + offset(1) + data length(2)
PAYLOAD = b"x" * (DATAGRAM_BYTES - HEADER_BYTES - TAG_BYTES - FRAME_OVERHEAD)
CID = b"\x05" * 8
KEYS = PacketKeys(
    send_key=b"\x01" * 16,
    send_iv=b"\x02" * 12,
    recv_key=b"\x01" * 16,
    recv_iv=b"\x02" * 12,
)


def _pool() -> list[tuple[Header, bytes, bytes, bytes]]:
    """Prepare (header, header bytes, encoded frame, ciphertext) samples."""
    samples: list[tuple[Header, bytes, bytes, bytes]] = []
    for pn in range(POOL_SIZE):
        header = Header(flags=FLAG_ONE_RTT, cid=CID, pn=pn)
        header_bytes = encode_header(header)
        frame_bytes = encode_frame(StreamFrame(stream_id=0, offset=0, data=PAYLOAD))
        ciphertext = KEYS.seal(header_bytes, pn, frame_bytes)
        samples.append((header, header_bytes, frame_bytes, ciphertext))
    return samples


def _check_dgram_size(samples: list[tuple[Header, bytes, bytes, bytes]]) -> None:
    """Prove the datagram we time really is 1200 bytes."""
    header, _header_bytes, _frame, ciphertext = samples[0]
    size = len(encode_packet(header, ciphertext))
    if size != DATAGRAM_BYTES:
        raise RuntimeError(f"benchmark datagram is {size} bytes, not {DATAGRAM_BYTES}")


def _measure(label: str, fn: Callable[[int], None]) -> None:
    """Run ``fn(index)`` for DURATION seconds and print its rate."""
    deadline = time.perf_counter() + DURATION
    count = 0
    while time.perf_counter() < deadline:
        for _ in range(BATCH):
            fn(count % POOL_SIZE)
            count += 1
    elapsed = time.perf_counter() - (deadline - DURATION)
    pps = count / elapsed
    mbps = pps * DATAGRAM_BYTES * 8 / 1e6
    print(f"{label:<20} {pps:>14,.0f} packets/s  {mbps:>10,.2f} Mbit/s")


def main() -> None:
    """Run all five measurements and print a small table."""
    samples = _pool()
    _check_dgram_size(samples)
    print(f"Datagram size: {DATAGRAM_BYTES} bytes; {DURATION:.0f} s per row")

    def encode(_i: int) -> None:
        header = Header(flags=FLAG_ONE_RTT, cid=CID, pn=_i)
        encode_packet(header, encode_frame(StreamFrame(stream_id=0, offset=0, data=PAYLOAD)))

    def seal(i: int) -> None:
        _header, header_bytes, frame_bytes, _ciphertext = samples[i]
        KEYS.seal(header_bytes, i, frame_bytes)

    def open_packet(i: int) -> None:
        _header, header_bytes, _frame, ciphertext = samples[i]
        KEYS.open(header_bytes, i, ciphertext)

    def decode(i: int) -> None:
        _header, _header_bytes, frame_bytes, _ciphertext = samples[i]
        decode_frames(frame_bytes)

    def all_steps(i: int) -> None:
        header = Header(flags=FLAG_ONE_RTT, cid=CID, pn=i)
        frame_bytes = encode_frame(StreamFrame(stream_id=0, offset=0, data=PAYLOAD))
        header_bytes = encode_header(header)
        ciphertext = KEYS.seal(header_bytes, i, frame_bytes)
        wire = encode_packet(header, ciphertext)
        decoded_header, body = decode_packet(wire)
        plain = KEYS.open(encode_header(decoded_header), decoded_header.pn, body)
        decode_frames(plain)

    _measure("(a) encode", encode)
    _measure("(b) seal", seal)
    _measure("(c) open", open_packet)
    _measure("(d) decode", decode)
    _measure("(e) all a-d", all_steps)


if __name__ == "__main__":
    main()
