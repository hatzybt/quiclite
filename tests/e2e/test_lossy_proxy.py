"""Tests for the seeded lossy UDP proxy (owner E, task E-W3-01)."""
from __future__ import annotations

import asyncio
from collections.abc import Callable

from tools.lossy_proxy import LossyProxy

HOST = "127.0.0.1"


class _Sink(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.received: list[bytes] = []

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.received.append(data)


class _Echo(asyncio.DatagramProtocol):
    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.transport.sendto(data, addr)  # type: ignore[attr-defined]


async def _wait_until(predicate: Callable[[], bool], timeout: float = 2.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            raise AssertionError("condition was not reached before the timeout")
        await asyncio.sleep(0.005)


async def _bind(
    protocol: asyncio.DatagramProtocol,
) -> tuple[asyncio.DatagramTransport, tuple[str, int]]:
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: protocol, local_addr=(HOST, 0)
    )
    sockname = transport.get_extra_info("sockname")
    return transport, (sockname[0], sockname[1])


async def _one_way(seed: int, count: int) -> tuple[set[int], list[bytes]]:
    """Send numbered datagrams through a 50 % loss proxy; return what arrived."""
    loop = asyncio.get_running_loop()
    sink = _Sink()
    sink_transport, sink_addr = await _bind(sink)
    proxy = LossyProxy(sink_addr, loss=0.5, seed=seed)
    proxy_addr = await proxy.start()
    sender, _ = await loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, remote_addr=proxy_addr
    )
    try:
        for index in range(count):
            sender.sendto(f"{index:04d}".encode())
            await asyncio.sleep(0)
        await asyncio.sleep(0.3)
        arrived = {int(data) for data in sink.received}
        captured = [item[2] for item in proxy.capture]
        return arrived, captured
    finally:
        sender.close()
        await proxy.close()
        sink_transport.close()


async def _echo_round_trip(loss: float) -> tuple[list[bytes], list[tuple[str, float, bytes]]]:
    loop = asyncio.get_running_loop()
    echo = _Echo()
    echo_transport, echo_addr = await _bind(echo)
    proxy = LossyProxy(echo_addr, loss=loss, seed=7)
    proxy_addr = await proxy.start()
    client = _Sink()
    client_transport, _ = await loop.create_datagram_endpoint(
        lambda: client, remote_addr=proxy_addr
    )
    try:
        client_transport.sendto(b"hello")
        if loss == 0.0:
            await _wait_until(lambda: len(client.received) == 1)
        else:
            await asyncio.sleep(0.15)
        return client.received, list(proxy.capture)
    finally:
        client_transport.close()
        await proxy.close()
        echo_transport.close()


async def _capture_all() -> tuple[list[bytes], list[tuple[str, float, bytes]]]:
    loop = asyncio.get_running_loop()
    sink = _Sink()
    sink_transport, sink_addr = await _bind(sink)
    proxy = LossyProxy(sink_addr, loss=0.0, seed=1)
    proxy_addr = await proxy.start()
    sender, _ = await loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, remote_addr=proxy_addr
    )
    payloads = [f"message-{index}".encode() for index in range(10)]
    try:
        for payload in payloads:
            sender.sendto(payload)
            await asyncio.sleep(0)
        await _wait_until(lambda: len(proxy.capture) == len(payloads))
        await _wait_until(lambda: len(sink.received) == len(payloads))
        return payloads, list(proxy.capture)
    finally:
        sender.close()
        await proxy.close()
        sink_transport.close()


def test_zero_loss_forwards_echo_traffic_in_both_directions() -> None:
    received, capture = asyncio.run(_echo_round_trip(loss=0.0))

    assert received == [b"hello"]
    assert [item[2] for item in capture] == [b"hello", b"hello"]
    assert [item[0] for item in capture] == ["c2s", "s2c"]


def test_full_loss_forwards_nothing() -> None:
    received, capture = asyncio.run(_echo_round_trip(loss=1.0))

    assert received == []
    assert capture == []


def test_same_seed_drops_the_same_datagram_numbers() -> None:
    first_arrived, first_captured = asyncio.run(_one_way(seed=42, count=40))
    second_arrived, second_captured = asyncio.run(_one_way(seed=42, count=40))

    assert first_arrived == second_arrived
    assert first_captured == second_captured
    assert 0 < len(first_arrived) < 40  # some datagrams pass, some are dropped


def test_capture_holds_every_forwarded_datagram() -> None:
    payloads, capture = asyncio.run(_capture_all())

    assert [item[2] for item in capture] == payloads
    assert all(item[0] == "c2s" for item in capture)
    assert all(item[1] > 0.0 for item in capture)
