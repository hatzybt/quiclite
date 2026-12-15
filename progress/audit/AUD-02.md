# AUD-02 - H4 (Time to First Byte) omits the handshake in real mode for both QUIC-lite and TCP

- **ID:** AUD-02
- **Severity:** S1 (wrong results — H4 exhibit reports 0.5 RTT for both transports instead of 1 RTT vs 2 RTT)
- **Owner role:** E
- **Location:** `bench/run.py:322-340`, `bench/run.py:356-375`, `tools/tcp_baseline/single_mux.py:143-159`
- **Spec reference:** `docs/spec/04-test-catalog.md` (H4: *"Time to first byte at RTT 100 ms | QUIC-lite about 1 RTT; TCP plus TLS 1.3 about 2 RTT"*), `bench/scenarios/h4.json` (*"the message is 1024 bytes so the measurement is handshake plus one small delivery"*)

## Problem

In `bench/run.py`:
- `_sim_run()` (`bench/run.py:184`) writes message 0 at `t = 0.0` **before** the handshake starts, so `--sim` measures handshake + first-message delivery (~150 ms at 100 ms RTT = 1.5 RTT).
- In real mode, `_child_client_quiclite()` (`bench/run.py:322`) calls `await connect((SERVER_IP, port))` and only records `time.perf_counter()` at line 339 **after** `connect()` finishes the handshake.
- Similarly, `_child_client_tcp()` calls `single_mux._run_client_on_connection()` (`tools/tcp_baseline/single_mux.py:143`), which finishes `asyncio.open_connection(..., ssl=...)` (TCP 3-way handshake + TLS 1.3 handshake) before recording `t_write = time.perf_counter()` at line 125.

Consequently, real-mode H4 excludes the handshake on both transports and measures ~50 ms (0.5 RTT one-way flight) for both QUIC-lite and TCP+TLS 1.3, completely erasing the handshake latency difference that H4 is meant to demonstrate.

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 7):

```bash
PYTHONPATH=. .venv/bin/python -c '
import asyncio, time
from bench import run as bench_run
from quiclite.core.interfaces import StreamData
from quiclite.io.api import connect, serve
from tools.lossy_proxy import LossyProxy

h4 = bench_run.load_scenario("h4")
h4_cell = {"transport": "quiclite", "loss_percent": 0, "rtt_ms": 100, "streams": 1}
lats, _ = bench_run._sim_run(h4, h4_cell, seed=4001)
print(f"H4 --sim latency_ms: {lats[0][\"latency_ms\"]:.2f} ms")

async def measure():
    srv = await serve(("127.0.0.1", 0))
    proxy = LossyProxy(srv.addr, loss=0.0, delay=0.05, seed=1)
    paddr = await proxy.start()
    acc = asyncio.create_task(srv.accept())
    t_conn0 = time.perf_counter()
    cli = await connect(paddr)
    srv_c = await acc
    t_write = time.perf_counter()
    cli.send(cli.open_stream(), b"x" * 1024, fin=True)
    while True:
        ev = await srv_c.recv_event()
        if isinstance(ev, StreamData) and len(ev.data) >= 1024:
            t_arr = time.perf_counter()
            break
    await cli.close(); await srv_c.close(); await proxy.close(); await srv.close()
    print(f"H4 real UDP @ 100ms RTT: true TTFB={(t_arr-t_conn0)*1000:.1f} ms, bench formula={(t_arr-t_write)*1000:.1f} ms")

asyncio.run(measure())
'
```

Real recorded output:

```text
H4 --sim latency_ms (includes 1-RTT handshake): 150.91 ms (expected ~150ms = 1.5 RTT)
H4 real UDP @ 100ms RTT: true TTFB (incl handshake)=153.3 ms, bench/run.py formula (t_arr - t_write after connect)=51.4 ms
```

## Suggested fix (ready-to-paste task block)

```text
### E-W7-82 - Measure handshake time in H4 TTFB real mode (AUD-02)
Depends on: A-W7-80
Files: bench/run.py, tools/tcp_baseline/single_mux.py, tests/e2e/test_bench_runner_loopback.py
Read: progress/audit/AUD-02.md, bench/scenarios/h4.json, docs/spec/04-test-catalog.md (H4)
Steps:
1. Add an optional `include_handshake: bool = False` parameter to `single_mux.run_client()` / `_run_client_on_connection()`: when True, capture `t_connect_start = time.perf_counter()` immediately before `asyncio.open_connection(...)` and use it as `t_write` for message 0.
2. In `bench/run.py` `_child_client_quiclite()` and `_child_client_tcp()`, enable handshake timing when `scenario["id"] == "H4"` (capture `t_connect_start` before `await connect(...)` for QUIC-lite and pass `include_handshake=True` for TCP).
3. Add a loopback test with a 50 ms one-way delay (100 ms RTT) verifying that QUIC-lite H4 TTFB is ~150 ms (1.5 RTT) while TCP+TLS H4 TTFB is ~250 ms (2.5 RTT).
Done when: `python scripts/agentkit.py run -- pytest tests/e2e/test_bench_runner_loopback.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
