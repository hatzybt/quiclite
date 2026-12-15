# AUD-04 - Benchmark child loops spin at 100% CPU forever after remote close (defeating TRANSFER_TIMEOUT)

- **ID:** AUD-04
- **Severity:** S1 (hang / 100% CPU busy-loop in real benchmarks)
- **Owner role:** E
- **Location:** `bench/run.py:343-346`, `bench/run.py:440-448`, `bench/run.py:575`, `tools/tcp_baseline/single_mux.py:160-161` (interacting with `src/quiclite/io/api.py:45-46`)
- **Spec reference:** `docs/spec/02-contracts.md` (`QuicConnection.recv_event`)

## Problem

Once a `QuicConnection` closes, `QuicConnection.recv_event()` (`src/quiclite/io/api.py:45-46`) immediately returns `self._final_closed` without awaiting anything:

```python
if self._final_closed is not None and self.driver.event_queue.empty():
    return self._final_closed
```

In `bench/run.py`, neither `_child_client_quiclite` (lines 343-346) nor `_child_server_quiclite` (lines 440-448) checks for `isinstance(event, Closed)`:

```python
while done < expected:
    event = await asyncio.wait_for(connection.recv_event(), TRANSFER_TIMEOUT)
    if isinstance(event, StreamData):
        ...
```

If the peer crashes, closes early, or hits idle timeout before all messages arrive, `asyncio.wait_for(connection.recv_event(), TRANSFER_TIMEOUT)` returns `Closed` instantaneously on every iteration and **never times out**, spinning at 100% CPU until the parent kills it (and in `_real_run` lines 572-577, if `client` fails, `finally:` calls `server.communicate(timeout=TRANSFER_TIMEOUT + 60)` without terminating `server`, hanging for 6 minutes). Note: `bench/first_run.py:113,140` already handles `Closed` properly; `bench/run.py` missed it.

Similarly, in `tools/tcp_baseline/single_mux.py:160-161`:

```python
while len(arrivals) < len(sent):
    await asyncio.sleep(0.001)
```

If `reader_task` finishes early because the server closed the TCP connection, this loop never checks `reader_task.done()` and hangs forever.

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 5):

```bash
PYTHONPATH=. .venv/bin/python -c '
import asyncio, time
from quiclite.core.interfaces import Closed
from quiclite.io.api import connect, serve

async def run():
    srv = await serve(("127.0.0.1", 0))
    acc = asyncio.create_task(srv.accept())
    cli = await connect(srv.addr)
    srv_c = await acc
    await cli.close()
    await asyncio.sleep(0.05)
    t0 = time.perf_counter()
    for _ in range(5000):
        ev = await asyncio.wait_for(srv_c.recv_event(), timeout=1.0)
    dt = (time.perf_counter() - t0) * 1000
    print(f"5000 wait_for(recv_event(), 1.0) calls finished in {dt:.2f} ms (last={ev!r})")
    await srv_c.close(); await srv.close()

asyncio.run(run())
'
```

Real recorded output:

```text
5000 calls to wait_for(recv_event(), 1.0) after close completed in 15.46 ms (iters=5000, last=Closed(error_code=0, reason=''))
```

## Suggested fix (ready-to-paste task block)

```text
### E-W7-84 - Handle Closed events and clean child shutdown in bench/run.py and single_mux.py (AUD-04)
Depends on: A-W7-80
Files: bench/run.py, tools/tcp_baseline/single_mux.py, tests/e2e/test_bench_runner_loopback.py, tests/e2e/test_tcp_baseline.py
Read: progress/audit/AUD-04.md, bench/first_run.py
Steps:
1. In `bench/run.py` `_child_client_quiclite()` and `_child_server_quiclite()`, raise `RuntimeError(f"connection closed early: {event.reason}")` on `isinstance(event, Closed)`, and accumulate `b"done"` bytes across chunks instead of checking `event.data == b"done"`.
2. In `bench/run.py` `_real_run()`, if the client fails or raises, terminate the server process in `finally:` before `server.communicate(timeout=10)` instead of waiting 360 s.
3. In `tools/tcp_baseline/single_mux.py:160`, break/raise `ConnectionError` when `reader_task.done()` while `len(arrivals) < len(sent)`.
4. Add regression tests for early peer close in both `test_bench_runner_loopback.py` and `test_tcp_baseline.py`.
Done when: `python scripts/agentkit.py run -- pytest tests/e2e/test_bench_runner_loopback.py tests/e2e/test_tcp_baseline.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
