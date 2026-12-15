# AUD-06 - Established connection never idles out under permanent blackhole (PTO probes reset idle timer)

- **ID:** AUD-06
- **Severity:** S1 (hang / permanent connection & server memory leak on dead peers; fails R7 after handshake)
- **Owner role:** A
- **Location:** `src/quiclite/core/connection.py:199-202`
- **Spec reference:** `docs/spec/04-test-catalog.md` (R7: *"permanent loss ends in close or idle timeout with no busy loop"*); `docs/spec/03-algorithms.md` §8 (*"Idle: `idle_deadline = last_activity + config.idle_timeout`; activity = a valid packet received or an ack-eliciting packet sent"* — note: this requires an ADR to align with RFC 9000 §10.1)

## Problem

In `Connection._emit_packet()` (`src/quiclite/core/connection.py:199-202`):

```python
ack_eliciting = any(is_ack_eliciting(frame) for frame in frames)
if ack_eliciting:
    self.recovery.on_packet_sent(pn, now, len(datagram), True, frames)
    self._last_activity = now
```

Once a connection has completed its handshake on a normal link (e.g. 50 ms RTT), `smoothed_rtt ≈ 0.05 s`, `rttvar ≈ 0.01 s`, `max_ack_delay = 0.025 s`, giving `pto_interval ≈ 0.075–0.115 s`. With `MAX_PTO_BACKOFF_EXP = 6`, the maximum PTO backoff interval is `64 * pto_interval ≈ 4.8–7.4 s`, which is **far shorter than the default `Config.idle_timeout = 30.0 s`**.

Under a permanent 100% blackhole with any unacknowledged packet in flight, PTO fires every ~4.8–7.4 s, emits two ack-eliciting probe packets, and **resets `self._last_activity = now` every time**. The connection **never reaches `idle_deadline`** and probes forever. On a real UDP server (`src/quiclite/io/endpoint.py`), any established client that disappears mid-transfer permanently leaks its `ConnectionDriver` entry in `ServerEndpoint.drivers` and keeps a live asyncio timer running indefinitely.

Note that `tests/sim/test_r7_blackhole.py` missed this bug because it set `BLACKHOLE_IDLE_TIMEOUT = 5.0` and started the permanent blackhole at `t = 0.0` before the handshake (when `smoothed_rtt = 0.333 s` -> `pto_interval = 1.024 s`, so `8 * 1.024 = 8.192 s > 5.0 s`).

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 1):

```bash
PYTHONPATH=. .venv/bin/python -c '
import random
from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, StreamData
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge

cfg = Config(encrypt=True, idle_timeout=30.0)
c = _TimerNudge(Connection(True, cfg, random.Random(1), 0.0))
s = _TimerNudge(Connection(False, cfg, random.Random(2), 0.0))
sched = Scheduler()
bh = {"on": False}
f = lambda d, now: None if bh["on"] else d
l1 = SimLink(sched, random.Random(3), lambda _: None, delay=0.025); l1.filters.append(f)
l2 = SimLink(sched, random.Random(4), lambda _: None, delay=0.025); l2.filters.append(f)
sim = Simulation(c, s, l1, l2, sched)

sid = c.conn.open_stream()
c.conn.send(sid, b"hello", fin=False)
sim.run_until(lambda x: any(isinstance(e, StreamData) for e in x.server_events) and c.conn.recovery.smoothed_rtt < 0.1, 5.0)
print(f"setup t={sched.now:.3f}s srtt={c.conn.recovery.smoothed_rtt*1000:.1f}ms")

bh["on"] = True
c.conn.send(sid, b"lost-forever", fin=True)
closed = sim.run_until(lambda x: any(isinstance(e, Closed) for e in x.client_events), 3600.0)
print(f"after 1 virtual hour (t={sched.now:.1f}s): client_closed={closed}, pto_count={c.conn.recovery.pto_count}, packets_sent={c.conn.stats[\"packets_sent\"]}")
'
```

Real recorded output:

```text
setup ok=True, t=0.075s, client srtt=50.0ms
after 1 virtual hour (t=3603.2s): client_closed=False, client.closed=False, pto_count=753, packets_sent=757, last_activity=3593.6s, server_closed=True
```

## Suggested fix (ready-to-paste task block)

```text
### A-W7-81 - Stop PTO probes from resetting idle timer (AUD-06)
Depends on: A-W7-80
Files: docs/adr/0012-*.md, docs/spec/03-algorithms.md, src/quiclite/core/connection.py, tests/sim/test_r7_blackhole.py, tests/unit/test_connection_timers.py
Read: progress/audit/AUD-06.md, docs/spec/03-algorithms.md (section 8), docs/spec/04-test-catalog.md (R7)
Steps:
1. Write `docs/adr/0012-idle-timeout-rfc9000-reset-rule.md` adopting RFC 9000 §10.1: `self._last_activity` is reset on receiving a valid packet, and on sending an ack-eliciting packet ONLY if a valid packet was received since the previous send-reset (i.e., track `_idle_reset_on_send: bool`, set True in `receive_datagram`, cleared after resetting `_last_activity` on send; PTO probes without a peer reply never extend the idle deadline). Update `docs/spec/03-algorithms.md` section 8.
2. Implement `_idle_reset_on_send` in `src/quiclite/core/connection.py`.
3. Add a post-handshake permanent-blackhole test (50 ms RTT, `encrypt=True`, default `idle_timeout=30.0`) to `tests/sim/test_r7_blackhole.py` and a unit test to `tests/unit/test_connection_timers.py` proving both sides close with `ERR_IDLE_TIMEOUT` near 30 s.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_r7_blackhole.py tests/unit/test_connection_timers.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
