# AUD-05 - Terminal demo (--tui) overcounts QUIC-lite messages up to 14x, ignores single keypresses on POSIX, and hangs ~23 s on SIGTERM

- **ID:** AUD-05
- **Severity:** S1 (wrong numbers & broken controls in the live terminal demo)
- **Owner role:** E
- **Location:** `tools/apps/demo.py:150-169`, `tools/apps/demo.py:204-206`, `tools/apps/demo.py:466-498`
- **Spec reference:** `docs/spec/04-test-catalog.md` (Live demo: *"split terminal, 8 progress bars per transport, one keystroke injects the drop"*)

## Problem

Three separate bugs affect `python tools/apps/demo.py --tui`:

1. **Up to 14x message overcount (`tools/apps/demo.py:204-206`):** `QuicPanel._drain()` increments `counters.mark_delivered(event.stream_id)` once per `StreamData` event (one ~1,150-byte QUIC packet) instead of accumulating `args.message_bytes` (16,384 bytes), while `TcpPanel` counts one 16 KB message per increment and `expected_per_stream` counts 16 KB messages. Note: `HolDemoEngine._advance_quic()` in `tools/gui/engines.py:577-580` already accumulates bytes properly; `demo.py` did not.
2. **`Keys.__enter__()` is never called (`tools/apps/demo.py:466-498`):** `run()` creates `keys = Keys()` and calls `keys.read()` / `keys.close()`, but never enters the context manager (`with Keys() as keys:`). On Linux/macOS, `tty.setcbreak(fd)` only runs inside `__enter__()`, so stdin remains line-buffered and pressing `d` or `q` has no effect until Enter is pressed.
3. **~23 s SIGTERM shutdown hang (`tools/apps/demo.py:150-169, 485`):** With defaults (`8 streams x 16384 B / 10 ms = 104.9 Mbit/s` offered into a `20 Mbit/s` link), `QuicPanel.advance(elapsed)` runs synchronously on the asyncio event loop thread. As virtual backlog builds, a single `advance()` call blocks the event loop for >20 s of CPU time, preventing the `SIGTERM` handler (`stop.set`) from running until all queued ticks catch up.

## Evidence

1. Reproducer for bugs (1) and (2) (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 6):

```bash
PYTHONPATH=. .venv/bin/python -c '
import inspect
from types import SimpleNamespace
from tools.apps import demo
from tools.sim.clock import Scheduler

args = SimpleNamespace(streams=8, duration=2.0, interval_ms=10.0, message_bytes=16384, rtt_ms=50.0, link_mbit=20.0, seed=7)
panel = demo.QuicPanel(args, Scheduler())
panel.advance(0.5)
s0 = panel.streams[0]
print(f"stream 0 sent={panel.counters.sent.get(s0,0)}, reported delivered={panel.counters.delivered_of(s0)}")
src = inspect.getsource(demo.run)
print("with Keys in run:", "with Keys" in src, "__enter__ in run:", "__enter__" in src)
'
```

Real recorded output:

```text
after 0.5s (16 KB msgs): stream 0 sent=24, reported delivered=79 (ratio=3.29x)
'with Keys' in demo.run: False, '__enter__' in demo.run: False
```

2. Recorded during E-W7-01 verification (`progress/journal/E-W7-01.md`): `timeout 10 python tools/apps/demo.py --tui --sim` took **33 s** wall time to exit after `SIGTERM` at 10 s, and printed `s7 | TCP: 394 | QUIC-lite: 1752` (more "delivered" QUIC-lite messages than the 1,000 ticks in 10 s).

## Suggested fix (ready-to-paste task block)

```text
### E-W7-85 - Fix TUI demo byte reassembly, Keys context manager, and advance() responsiveness (AUD-05)
Depends on: A-W7-80
Files: tools/apps/demo.py, tests/sim/test_demo_quic_panel.py
Read: progress/audit/AUD-05.md, tools/gui/engines.py (HolDemoEngine._advance_quic)
Steps:
1. In `QuicPanel._drain()`, accumulate `len(event.data)` per stream and call `counters.mark_delivered(sid)` once per `self.args.message_bytes` received (matching `HolDemoEngine._advance_quic`).
2. Wrap the loop in `demo.run()` with `with Keys() as keys:` so POSIX cbreak mode is enabled and cleanly restored.
3. Cap `QuicPanel.advance()` per-frame virtual step delta (e.g., `dt <= 0.1 s` like `HolDemoEngine._driver_loop`) so `SIGTERM` / `q` exits within < 1 s.
4. Add unit tests in `tests/sim/test_demo_quic_panel.py` asserting `delivered_of(s) <= sent[s]` for 16 KB messages and verifying `Keys.__enter__` is invoked by `run()`.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_demo_quic_panel.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
