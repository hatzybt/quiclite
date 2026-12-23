# Quick start

Two ways to use `quiclite`:

1. **[Async UDP API](#async-udp-api)** — run real UDP clients and servers with `asyncio`.
2. **[Sans-I/O state machine](#sans-io-state-machine)** — drive [`Connection`](reference.md#connection) yourself over a simulator, proxy, or custom transport.

Install the package from the repository root:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
pip install -e .
```

## Async UDP API

**End result:** a UDP server and client completing an encrypted [handshake](learn.md#handshake), multiplexing two independent [streams](learn.md#streams), and closing cleanly.

**Assumes:** nothing. Follow the links for the concepts behind each step.

1. Start a server with [`serve`](reference.md#serve) and handle [events](learn.md#events) for each accepted [`QuicConnection`](reference.md#quicconnection).
2. Connect a client with [`connect`](reference.md#connect). It completes the [handshake](learn.md#handshake) before returning.
3. Open independent [streams](learn.md#streams) with [`open_stream`](reference.md#quicconnection) and send bytes with [`send`](reference.md#quicconnection).
4. Drain incoming [`StreamData`](reference.md#streamdata) and [`Closed`](reference.md#closed) events with [`recv_event`](reference.md#quicconnection), then call [`close`](reference.md#quicconnection).

```python
import asyncio

from quiclite.core.interfaces import Closed, Config, StreamData
from quiclite.io import QuicConnection, connect, serve


async def echo_server(conn: QuicConnection) -> None:
    while True:
        event = await conn.recv_event()
        if isinstance(event, StreamData):
            conn.send(event.stream_id, event.data, fin=event.fin)
        elif isinstance(event, Closed):
            return


async def main() -> None:
    server = await serve(("127.0.0.1", 0), Config())
    task = asyncio.create_task(_accept_one(server))

    client = await connect(server.addr, Config())
    s_chat = client.open_stream()
    s_file = client.open_stream()

    client.send(s_chat, b"ping", fin=True)
    client.send(s_file, b"chunk-1", fin=False)
    client.send(s_file, b"chunk-2", fin=True)

    finished = 0
    while finished < 2:
        event = await client.recv_event()
        if isinstance(event, StreamData):
            print(event.stream_id, event.data, event.fin)
            if event.fin:
                finished += 1
        elif isinstance(event, Closed):
            break

    await client.close()
    await task
    await server.close()


async def _accept_one(server: object) -> None:
    conn = await server.accept()  # type: ignore[attr-defined]
    await echo_server(conn)


asyncio.run(main())
```

## Sans-I/O state machine

**End result:** two [`Connection`](reference.md#connection) objects exchanging datagrams in memory with an injected clock and RNG ([why sans-I/O](learn.md#sans-io)).

**Assumes:** nothing.

1. Construct a client (`is_client=True`) and server (`is_client=False`) with [`Config`](reference.md#config), an `rng` implementing `randbytes(n)`, and the current time `now`.
2. Call `datagrams_to_send(now)` to pull outbound UDP payloads and feed them into the peer's `receive_datagram(data, now)`.
3. Schedule `handle_timeout(now)` at `next_timeout()`, and drain events with `next_event()`.

```python
import random

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData

rng = random.Random(0)
now = 0.0
client = Connection(True, Config(), rng, now)
server = Connection(False, Config(), rng, now)


def pump(src: Connection, dst: Connection, t: float) -> None:
    for dgram in src.datagrams_to_send(t):
        dst.receive_datagram(dgram, t)


# Complete handshake
pump(client, server, now)
pump(server, client, now)
pump(client, server, now)

# Send on stream 0
sid = client.open_stream()
client.send(sid, b"hello", fin=True)
pump(client, server, now)

while (event := server.next_event()) is not None:
    if isinstance(event, StreamData):
        print(event.stream_id, event.data, event.fin)
```

## Where to go next

- [Learn](learn.md) — understand the problems `quiclite` solves and each concept in order.
- [Reference](reference.md) — exact signatures and behavior for every public export.
- `docs/spec/` — protocol wire format, contracts, and algorithms.
