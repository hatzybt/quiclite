"""Verify the quick-start examples and Reference export coverage in docs/guide/."""
from __future__ import annotations

import asyncio
import random
import re
from pathlib import Path

from quiclite import io as quiclite_io
from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, StreamData
from quiclite.io import QuicConnection, connect, serve

GUIDE_DIR = Path(__file__).resolve().parents[2] / "docs" / "guide"


def test_reference_covers_quiclite_io_exports() -> None:
    """Every export in quiclite.io.__all__ must have an entry heading in reference.md."""
    text = (GUIDE_DIR / "reference.md").read_text(encoding="utf-8")
    headings = set(re.findall(r"^### `(\w+)`$", text, flags=re.MULTILINE))
    missing = set(quiclite_io.__all__) - headings
    assert not missing, f"Missing Reference entries for: {sorted(missing)}"


def test_quickstart_async_multiplex_echo() -> None:
    """The documented async UDP quick-start flow delivers both streams intact."""

    async def _run() -> dict[int, tuple[bytes, bool]]:
        received: dict[int, list[bytes]] = {}
        finished: dict[int, bool] = {}

        async def echo_server(conn: QuicConnection) -> None:
            while True:
                event = await conn.recv_event()
                if isinstance(event, StreamData):
                    conn.send(event.stream_id, event.data, fin=event.fin)
                elif isinstance(event, Closed):
                    return

        server = await serve(("127.0.0.1", 0), Config())
        server_task = asyncio.create_task(_accept_one(server, echo_server))
        try:
            client = await connect(server.addr, Config())
            s_chat = client.open_stream()
            s_file = client.open_stream()

            client.send(s_chat, b"ping", fin=True)
            client.send(s_file, b"chunk-1", fin=False)
            client.send(s_file, b"chunk-2", fin=True)

            done = 0
            while done < 2:
                event = await client.recv_event()
                if isinstance(event, StreamData):
                    received.setdefault(event.stream_id, []).append(event.data)
                    if event.fin:
                        finished[event.stream_id] = True
                        done += 1
                elif isinstance(event, Closed):
                    break

            await client.close()
            await server_task
        finally:
            await server.close()

        return {
            sid: (b"".join(chunks), finished.get(sid, False))
            for sid, chunks in received.items()
        }

    async def _accept_one(server: quiclite_io.QuicServer, handler: object) -> None:
        conn = await server.accept()
        await handler(conn)  # type: ignore[operator]

    result = asyncio.run(_run())
    assert result == {0: (b"ping", True), 4: (b"chunk-1chunk-2", True)}


def test_quickstart_sans_io_loop() -> None:
    """The documented sans-I/O quick-start flow delivers stream 0 in memory."""
    rng = random.Random(0)
    now = 0.0
    client = Connection(True, Config(), rng, now)
    server = Connection(False, Config(), rng, now)

    def pump(src: Connection, dst: Connection, t: float) -> None:
        for dgram in src.datagrams_to_send(t):
            dst.receive_datagram(dgram, t)

    pump(client, server, now)
    pump(server, client, now)
    pump(client, server, now)

    sid = client.open_stream()
    client.send(sid, b"hello", fin=True)
    pump(client, server, now)

    got = [
        (ev.stream_id, ev.data, ev.fin)
        for ev in iter(server.next_event, None)
        if isinstance(ev, StreamData)
    ]
    assert got == [(sid, b"hello", True)]
