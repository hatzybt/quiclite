# Reference

Hand-written entries for the public API of `quiclite`. Every entry links back to the concept behind it in [Learn](learn.md).

## `quiclite.io`

### `serve`

```python
async def serve(addr: tuple[str, int], config: Config | None = None) -> QuicServer
```

Bind a UDP socket to `addr` (`(host, port)`) and return a [`QuicServer`](#quicserver) ready to accept incoming connections. Passing `port=0` lets the OS pick an ephemeral port (read it back from `server.addr`).

Concept: [Connection](learn.md#connection).

### `connect`

```python
async def connect(addr: tuple[str, int], config: Config | None = None) -> QuicConnection
```

Open a UDP client socket to `addr`, run the 1-RTT handshake, and return a connected [`QuicConnection`](#quicconnection) once [`HandshakeDone`](#handshakedone) is received. Raises `ConnectionError` if the connection closes during the handshake.

Concept: [Handshake](learn.md#handshake).

### `QuicServer`

```python
class QuicServer:
    addr: tuple[str, int]
    connections: dict[bytes, QuicConnection]
    async def accept(self) -> QuicConnection
    async def close(self) -> None
```

Demultiplexes incoming UDP datagrams by 8-byte connection ID into [`QuicConnection`](#quicconnection) instances.

- `accept()` waits for and returns the next incoming connection. Raises `ConnectionError` once the server is closed and no queued connections remain.
- `close()` closes all live connections, unblocks pending `accept()` calls, and closes the underlying UDP socket.

Concept: [Connection](learn.md#connection).

### `QuicConnection`

```python
class QuicConnection:
    conn: Connection
    peer_addr: tuple[str, int] | None
    @property
    def closed(self) -> bool
    def open_stream(self) -> int
    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None
    async def recv_event(self) -> Event
    async def close(self, error_code: int = 0, reason: str = "") -> None
```

Async UDP wrapper around one sans-I/O [`Connection`](#connection) and its `asyncio` timer.

- `open_stream()` returns a new bidirectional stream ID.
- `send(stream_id, data, fin=False)` queues bytes on `stream_id` and immediately flushes outgoing datagrams.
- `recv_event()` returns the next [`Event`](#event). Once drained after close, it returns the final [`Closed`](#closed) event.
- `close(error_code=0, reason="")` sends `CONNECTION_CLOSE`, emits a local [`Closed`](#closed) event, cancels timers, and closes the transport if owned by this client.

Concepts: [Streams](learn.md#streams), [Events](learn.md#events).

## `quiclite.core.interfaces`

### `Config`

```python
@dataclass(frozen=True)
class Config:
    max_datagram_size: int = 1200
    initial_cwnd_packets: int = 10
    max_ack_delay: float = 0.025
    idle_timeout: float = 30.0
    stream_recv_window: int = 1 << 20
    conn_recv_window: int = 4 << 20
    encrypt: bool = True
    max_concurrent_streams: int = 256
```

Immutable connection configuration shared by client and server.

- `max_datagram_size`: UDP payload budget per packet (bytes).
- `initial_cwnd_packets`: initial congestion window in packets.
- `max_ack_delay`: maximum delay before sending an ACK (seconds).
- `idle_timeout`: idle lifetime before auto-close (seconds).
- `stream_recv_window` / `conn_recv_window`: per-stream and total connection receive buffer caps (bytes).
- `encrypt`: `True` for AEAD encryption; `False` only for plaintext tests.
- `max_concurrent_streams`: maximum tracked streams per connection.

Concepts: [Connection](learn.md#connection), [Flow control and idle timeout](learn.md#flow-control-and-idle-timeout).

### `HandshakeDone`

```python
@dataclass(frozen=True)
class HandshakeDone:
    pass
```

Emitted once when the handshake completes on an endpoint.

Concept: [Handshake](learn.md#handshake).

### `StreamData`

```python
@dataclass(frozen=True)
class StreamData:
    stream_id: int
    data: bytes
    fin: bool
```

Carries ordered bytes delivered on `stream_id`. `fin=True` marks the end of the peer's send side on that stream.

Concept: [Streams](learn.md#streams).

### `Closed`

```python
@dataclass(frozen=True)
class Closed:
    error_code: int
    reason: str
```

Emitted when the connection closes locally, by the peer, or due to idle timeout.

Concept: [Events](learn.md#events).

### `Event`

```python
Event = HandshakeDone | StreamData | Closed
```

Union of all application-facing events returned by `QuicConnection.recv_event()` and `Connection.next_event()`.

Concept: [Events](learn.md#events).

## `quiclite.core.connection`

### `Connection`

```python
class Connection:
    cid: bytes
    stats: dict[str, int]
    closed: bool
    def __init__(
        self,
        is_client: bool,
        config: Config,
        rng: Rng,
        now: float,
        qlog: QlogSink | None = None,
    ) -> None
    def receive_datagram(self, data: bytes, now: float) -> None
    def datagrams_to_send(self, now: float) -> list[bytes]
    def next_timeout(self) -> float | None
    def handle_timeout(self, now: float) -> None
    def next_event(self) -> Event | None
    def open_stream(self) -> int
    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None
    def close(self, error_code: int = 0, reason: str = "") -> None
```

Sans-I/O protocol state machine. Caller owns sockets, event loop, clock (`now`), and RNG (`rng`).

Concept: [Sans-I/O](learn.md#sans-io).
