# AUD-07 - Server emits 0-RTT ONE_RTT STREAM data and sealed probes before handshake completes

- **ID:** AUD-07
- **Severity:** S2 (spec deviation / wasted packets on handshake loss)
- **Owner role:** A
- **Location:** `src/quiclite/core/connection.py:409-431`, `src/quiclite/core/connection.py:479`
- **Spec reference:** `docs/spec/03-algorithms.md` §3 step 2d (*"Else, if the handshake is complete and (`recovery.can_send(1200)` or `recovery.probe_needed`): add `streams.pop_frames(budget_left)`."*), step 2e (*"unacked CRYPTO while the handshake is incomplete"*), and step 4 (*"Data written before the handshake is complete waits in `StreamManager` (no 0-RTT)."*); §4 step 10 (*"Server emits `HandshakeDone` when it first successfully accepts a ONE_RTT packet."*)

## Problem

When the server receives a `ClientHello`, `self.handshake.on_crypto()` sets `self.handshake.keys` immediately (`docs/spec/03-algorithms.md` §2 step 5), while `self._handshake_done_emitted` stays `False` until the client's first `ONE_RTT` packet arrives (§4 step 10).

However, `Connection._build_next_datagram()` (`src/quiclite/core/connection.py:409-425`) and `Connection._probe_frames()` (`src/quiclite/core/connection.py:479`) check `self.handshake.keys is not None` instead of `self._handshake_done_emitted`:
1. If the server application calls `send()` right after accepting a connection (before the client's first `ONE_RTT` arrives), the server immediately emits `FLAG_ONE_RTT` `STREAM` packets alongside `ServerHello` (0-RTT server data, violating spec §3 step 2d & step 4). If `ServerHello` is lost, the client has no keys and silently drops those `ONE_RTT` packets.
2. If `ServerHello` is lost and a server PTO fires before the client retries `ClientHello`, `_probe_frames()` sees `self.handshake.keys is not None` and sends two sealed `ONE_RTT` `PING` (or `STREAM`) probes (`flags=['0x2', '0x2']`) instead of `HANDSHAKE` packets, which a client without `ServerHello` must silently drop.

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 2):

```bash
PYTHONPATH=. .venv/bin/python -c '
import random
from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config
from quiclite.wire.header import decode_packet

cfg = Config(encrypt=True)
c = Connection(True, cfg, random.Random(10), 0.0)
s = Connection(False, cfg, random.Random(20), 0.0)
ch = c.datagrams_to_send(0.0)[0]
s.receive_datagram(ch, 0.025)
print("server after ClientHello: keys_set=", s.handshake.keys is not None, "handshake_done=", s._handshake_done_emitted)
s.send(s.open_stream(), b"server-0rtt-data", fin=True)
out = s.datagrams_to_send(0.025)
print("server datagrams before any client ONE_RTT:", len(out), [hex(decode_packet(d)[0].flags) for d in out])
c.receive_datagram(out[1], 0.05)
print("client after receiving server 0-RTT without ServerHello: packets_received=", c.stats["packets_received"])

s2 = Connection(False, cfg, random.Random(21), 0.0)
s2.receive_datagram(ch, 0.025)
s2.datagrams_to_send(0.025)
t_pto = s2.next_timeout()
s2.handle_timeout(t_pto + 1e-6)
probes = s2.datagrams_to_send(t_pto + 1e-6)
print("server PTO probes while handshake incomplete:", len(probes), [hex(decode_packet(d)[0].flags) for d in probes])
'
```

Real recorded output:

```text
server after ClientHello: keys_set=True, handshake_done_emitted=False
server datagrams_to_send before any client ONE_RTT: count=2, flags=['0x1', '0x2']
client after receiving server 0-RTT (while ServerHello was lost): packets_received=0, events=[]
server PTO probes while handshake incomplete: count=2, flags=['0x2', '0x2']
```

## Suggested fix (ready-to-paste task block)

```text
### A-W7-82 - Gate server STREAM sends and PTO probes on handshake completion (AUD-07)
Depends on: A-W7-80
Files: src/quiclite/core/connection.py, tests/unit/test_connection_crypto.py
Read: progress/audit/AUD-07.md, docs/spec/03-algorithms.md (section 3 steps 2d, 2e, 4)
Steps:
1. In `Connection._build_next_datagram()` (`src/quiclite/core/connection.py:409-425`), gate `streams.pop_frames(...)` and default `FLAG_ONE_RTT` on `self._handshake_done_emitted` (not `self.handshake.keys is not None`), so server data written before the client's first `ONE_RTT` waits in `StreamManager` (no 0-RTT) and handshake-phase ACKs use `FLAG_HANDSHAKE`.
2. In `Connection._probe_frames()` (`line 479`), check `not self._handshake_done_emitted`: for a server whose handshake is incomplete, resend the cached `ServerHello` (or a plaintext `HANDSHAKE` `PingFrame`) instead of sealed `ONE_RTT` probes.
3. Add unit tests in `tests/unit/test_connection_crypto.py` verifying that server-queued data waits until `HandshakeDone` and that server PTO before `HandshakeDone` emits `FLAG_HANDSHAKE` packets.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_crypto.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
