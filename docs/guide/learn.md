# Learn

## The problem: head-of-line blocking

When an application sends multiple independent messages over one TCP connection (for example, chat messages alongside a large file transfer), TCP sees a single ordered byte stream. If one packet carrying file bytes is lost, the kernel holds back **all** later bytes — including unrelated chat messages — until the missing packet arrives.

`quiclite` solves this over UDP: a single connection carries many independent byte streams. When a packet is lost, only the stream(s) carried in that packet pause; every other stream keeps delivering data.

## Connection

A connection is the shared state between one client and one server over UDP. It is identified by an 8-byte connection ID (`cid`) chosen by the client. The server demultiplexes incoming datagrams by `cid` inside [`QuicServer`](reference.md#quicserver) and creates one [`QuicConnection`](reference.md#quicconnection) per client.

Configure connection limits and timeouts with [`Config`](reference.md#config).

## Handshake

Before application data flows, the client and server perform a 1-RTT encrypted handshake (X25519 key exchange, HKDF-SHA256 key derivation, AES-128-GCM packet protection).

- In the async API, [`connect`](reference.md#connect) sends the initial handshake packet and waits until [`HandshakeDone`](reference.md#handshakedone) arrives before returning.
- In plaintext test mode (`Config(encrypt=False)`), packet encryption is disabled; leave `encrypt=True` for real applications.

## Streams

A stream is a reliable, ordered, bidirectional byte channel inside a connection. Streams are independent: losing a packet containing bytes for stream 4 never delays delivery of stream 0.

- Call `open_stream()` on a [`QuicConnection`](reference.md#quicconnection) (or [`Connection`](reference.md#connection)) to allocate a new stream ID.
- Call `send(stream_id, data, fin=...)` to queue bytes. Setting `fin=True` marks the end of your half of that stream.
- Open as many streams as your app needs up to `Config.max_concurrent_streams`.

## Events

Applications do not read raw packets. Instead, the protocol emits three event types (union [`Event`](reference.md#event)):

- [`HandshakeDone`](reference.md#handshakedone) — the encrypted session is ready.
- [`StreamData`](reference.md#streamdata) — ordered bytes (`data`) arrived on `stream_id`, with `fin=True` on the final chunk.
- [`Closed`](reference.md#closed) — the connection ended (locally, by the peer, or via idle timeout).

In the async API, loop on `await conn.recv_event()`. In the sans-I/O API, drain `conn.next_event()` until it returns `None`.

## Flow control and idle timeout

Two safeguards keep connections bounded:

- **Receive windows:** `Config.stream_recv_window` caps buffered bytes per stream, and `Config.conn_recv_window` caps total buffered bytes across all streams.
- **Idle timeout:** if no valid packet arrives for `Config.idle_timeout` seconds, the connection closes itself and emits [`Closed`](reference.md#closed).

## Sans-I/O

`src/quiclite/wire/` and `src/quiclite/core/` never import `socket`, `asyncio`, `time`, or `random`. Time enters through `now: float` arguments and randomness enters through `rng`.

Because the state machine is pure, the exact same [`Connection`](reference.md#connection) runs:

- over real UDP sockets inside [`QuicConnection`](reference.md#quicconnection) and [`QuicServer`](reference.md#quicserver),
- inside the deterministic virtual-clock simulator (`tools/sim/`), and
- directly inside unit tests with a fake clock and seeded `random.Random`.
