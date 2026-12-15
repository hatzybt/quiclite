# AUD-09 - io.api.connect(("localhost", port)) crashes with ValueError on hostname resolution

- **ID:** AUD-09
- **Severity:** S2 (crash when caller passes a hostname instead of a numeric IP literal)
- **Owner role:** D
- **Location:** `src/quiclite/io/api.py:122-123`, `src/quiclite/io/endpoint.py:135`
- **Spec reference:** `docs/spec/02-contracts.md` (`io/ public API`: `connect(addr: tuple[str, int], config: Config | None = None) -> QuicConnection`)

## Problem

In `src/quiclite/io/api.py:122-123`:

```python
transport, _ = await loop.create_datagram_endpoint(lambda: protocol, remote_addr=addr)
driver = ConnectionDriver(conn, transport, loop, peer_addr=addr, record_events=False)
```

When `addr` contains a hostname such as `("localhost", port)`, `loop.create_datagram_endpoint(..., remote_addr=addr)` resolves `"localhost"` to a numeric socket address (e.g. `('::1', port, 0, 0)` or `('127.0.0.1', port)`) and connects the UDP socket to that resolved tuple. `driver.peer_addr`, however, keeps the unresolved tuple `("localhost", port)`.

On the very next line (`driver.flush()`), `ConnectionDriver.flush()` (`src/quiclite/io/endpoint.py:135`) calls `self.transport.sendto(datagram, self.peer_addr)`. Python's asyncio connected `DatagramTransport.sendto(data, addr)` checks `addr in (None, self._address)` and immediately raises:

```text
ValueError: Invalid address: must be None or ('::1', <port>, 0, 0)
```

Any user or demo script calling `connect(("localhost", 4433))` crashes before sending a single packet.

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 4):

```bash
PYTHONPATH=. .venv/bin/python -c '
import asyncio
from quiclite.io.api import connect, serve

async def run():
    srv = await serve(("127.0.0.1", 0))
    try:
        try:
            c = await asyncio.wait_for(connect(("localhost", srv.addr[1])), timeout=2.0)
            await c.close()
            print("SUCCEEDED")
        except Exception as exc:
            print(f"RAISED {type(exc).__name__}: {exc}")
    finally:
        await srv.close()

asyncio.run(run())
'
```

Real recorded output:

```text
connect(('localhost', port)) RAISED ValueError: Invalid address: must be None or ('::1', 40958, 0, 0)
```

## Suggested fix (ready-to-paste task block)

```text
### D-W7-81 - Use transport peername (or None on connected UDP) in io/api.py connect() (AUD-09)
Depends on: A-W7-80
Files: src/quiclite/io/api.py, src/quiclite/io/endpoint.py, tests/unit/crypto/test_api.py
Read: progress/audit/AUD-09.md, docs/spec/02-contracts.md (io/ public API)
Steps:
1. In `src/quiclite/io/api.py:connect()`, pass `family=socket.AF_INET` (or resolve cleanly) and set `peer_addr = transport.get_extra_info("peername") or addr` (and/or let `ConnectionDriver` call `sendto(datagram, None)` when the underlying transport is connected via `remote_addr`).
2. Add a unit test in `tests/unit/crypto/test_api.py` connecting via `("localhost", server.addr[1])` and completing a round-trip message.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_api.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
