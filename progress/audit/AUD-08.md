# AUD-08 - StreamManager never evicts finished streams, deadlocking after max_concurrent_streams sequential streams

- **ID:** AUD-08
- **Severity:** S2 (latent bug — long-lived connections permanently deadlock after 256 sequential streams)
- **Owner role:** B
- **Location:** `src/quiclite/core/streams/manager.py:48-64`, `src/quiclite/core/streams/manager.py:194-198`, `src/quiclite/core/streams/manager.py:224-225`
- **Spec reference:** `docs/adr/0011-stream-cap-and-highest-offset-recv-window.md` (`Config.max_concurrent_streams: int = 256`)

## Problem

ADR 0011 added `Config.max_concurrent_streams = 256` to bound concurrent open streams and prevent zero-byte stream floods. In `StreamManager` (`src/quiclite/core/streams/manager.py`), streams are inserted into `self._streams: dict[int, _StreamState]` when created, and `check_frames()` / `on_stream_frame()` reject any new stream when `len(self._streams) >= self.config.max_concurrent_streams`.

However, finished streams (where `recv._fin_delivered` is True and `send.is_finished()` is True — or receive-only streams with FIN delivered and no outgoing data) are **never removed** from `self._streams`. Therefore `max_concurrent_streams` actually acts as a **lifetime total stream cap** on the connection:
- Once 256 short-lived sequential streams (even 1 active at a time) have completed, stream #257 (`stream_id = 1024`) is permanently rejected with `ReceiveWindowExceeded("max concurrent streams exceeded")` and hangs forever.
- In addition, `open_stream()` does not check the cap locally, so a client can open >256 streams that the server silently drops forever.

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 3):

```bash
PYTHONPATH=. .venv/bin/python -c '
import random
from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

cfg = Config(encrypt=True, max_concurrent_streams=8)
c = _TimerNudge(Connection(True, cfg, random.Random(1), 0.0))
s = _TimerNudge(Connection(False, cfg, random.Random(2), 0.0))
sched = Scheduler()
sim = Simulation(
    c, s,
    SimLink(sched, random.Random(3), lambda _: None, delay=0.01),
    SimLink(sched, random.Random(4), lambda _: None, delay=0.01),
    sched,
)
for i in range(8):
    sid = c.conn.open_stream()
    c.conn.send(sid, b"ok", fin=True)
    assert sim.run_until(
        lambda x, sid=sid: any(isinstance(e, StreamData) and e.stream_id == sid and e.fin for e in x.server_events)
        and c.conn.streams._streams[sid].send.is_finished(),
        sched.now + 2.0,
    )
print("completed 8 sequential streams; server tracked=", len(s.conn.streams._streams))
sid9 = c.conn.open_stream()
c.conn.send(sid9, b"stream-9", fin=True)
ok9 = sim.run_until(
    lambda x: any(isinstance(e, StreamData) and e.stream_id == sid9 and e.fin for e in x.server_events),
    sched.now + 5.0,
)
print(f"stream #9 (sid={sid9}) delivered within 5s: ok={ok9}, server tracked={len(s.conn.streams._streams)}")
'
```

Real recorded output:

```text
completed 8 sequential streams (max_concurrent_streams=8); tracked=8
stream #9 (sid=32) delivered within 5s: ok=False, server tracked=8
```

## Suggested fix (ready-to-paste task block)

```text
### B-W7-81 - Track active vs closed streams so sequential streams past max_concurrent_streams succeed (AUD-08)
Depends on: A-W7-80
Files: src/quiclite/core/streams/manager.py, tests/unit/streams/test_streams_audit.py
Read: progress/audit/AUD-08.md, docs/adr/0011-stream-cap-and-highest-offset-recv-window.md
Steps:
1. In `StreamManager`, distinguish active streams from completely finished streams: once a stream has `recv._fin_delivered` and no pending/unacked send data (or both halves finished), stop counting it against `max_concurrent_streams` and compact its state to a lightweight `closed_final_sizes` record (keeping `final_size` for duplicate/late-frame validation, bounded or keyed by stream id) while freeing the `_StreamState` buffers.
2. Keep the zero-byte open-stream flood bound from ADR 0011 intact (`test_stream04_max_concurrent_streams_blocks_zero_byte_flood` must keep passing because un-FINed streams stay active).
3. Add a test in `tests/unit/streams/test_streams_audit.py` completing 16 sequential streams with `max_concurrent_streams=8` and asserting all 16 deliver cleanly.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
