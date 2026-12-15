# AUD-10 - tools/soak.py retains obsolete ADR-0006 workarounds and Watched misses oversized packets after packet 0

- **ID:** AUD-10
- **Severity:** S3 (debt weakening soak & C4 invariant verification)
- **Owner role:** E
- **Location:** `tools/soak.py:63, 68, 117, 171-195` (also imported by `tests/sim/test_c4_invariant.py`)
- **Spec reference:** `docs/adr/0006-datagram-size-and-crypto-after-handshake.md` (Consequences, role E note), `docs/adr/0005-check-c4-at-the-send-gate-and-a-real-idle-timeout.md`

## Problem

1. **Obsolete ADR-0006 tolerances still active (`tools/soak.py:63, 68, 117, 189`):** ADR 0006 fixed the 1208-byte probe bug and the post-handshake CRYPTO bug and explicitly noted that `PACKET_SLACK = 8` and `HANDSHAKE_EXEMPT = True` in `tools/soak.py` were temporary tolerances to remove. Because `tests/sim/test_c4_invariant.py` imports `Watched` and `C4Checker` from `tools/soak.py`, both the soak and C4 test currently allow `8 * packets` extra bytes past `cwnd` and skip the entire C4 send-gate check whenever a batch contains a `HANDSHAKE` packet.
2. **Oversized check blind spot (`tools/soak.py:177-187`):** `Watched` inherits from `_TimerNudge` (`tools/sim/scenario.py:31-45`), which calls `conn.datagrams_to_send(now)` once, caches all produced packets in `self._buffer`, and returns only `[self._buffer.pop(0)]` (1 packet) per call. In `Watched.datagrams_to_send()`, `built = self.conn.pn - pn_before` is non-zero ONLY on the first packet of the batch; on packets 2..N, `built == 0`, so `if built:` is False and `oversized = [len(d) for d in batch if len(d) > max_size]` **never inspects packets 2..N**!

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 9):

```bash
PYTHONPATH=. .venv/bin/python -c '
from types import SimpleNamespace
from quiclite.core.interfaces import Config
from tools.soak import Watched

class _FakeConn:
    def __init__(self):
        self.pn = 0
        self.config = Config(max_datagram_size=1200)
        self.recovery = SimpleNamespace(probe_needed=False, bytes_in_flight=0, cwnd=12000)
    def datagrams_to_send(self, now):
        self.pn += 2
        self.recovery.bytes_in_flight += 2500
        return [b"\x02" + b"\x00" * 16 + b"a" * 100, b"\x02" + b"\x00" * 16 + b"b" * 1300]

w = Watched(_FakeConn(), "client")
d1 = w.datagrams_to_send(0.0)
d2 = w.datagrams_to_send(0.0)
print(f"packet 1 len={len(d1[0])}, packet 2 len={len(d2[0])} (>1200!), Watched.violation={w.violation!r}")
'
```

Real recorded output:

```text
packet 1 len=117, packet 2 len=1317 (>1200!), Watched.violation=None
```

## Suggested fix (ready-to-paste task block)

```text
### E-W7-86 - Remove ADR-0006 soak tolerances and check every emitted datagram in Watched (AUD-10)
Depends on: A-W7-80
Files: tools/soak.py, tests/sim/test_soak_tool.py
Read: progress/audit/AUD-10.md, docs/adr/0006-datagram-size-and-crypto-after-handshake.md
Steps:
1. In `tools/soak.py`, set `PACKET_SLACK = 0` (remove the +8 byte slack from `gate_violation`) and restrict handshake exemption to before handshake completion (`not self.conn._handshake_done_emitted`).
2. In `Watched.datagrams_to_send()`, check `len(d) > max_size` on EVERY datagram returned by `super().datagrams_to_send(now)` (even when popped from `_buffer` with `built == 0`), or inspect the full newly built batch (`[*batch, *self._buffer]`).
3. Update `tests/sim/test_soak_tool.py` (replace `test_gate_allows_the_encoder_slack_per_packet` with strict 0-slack check, and add a test proving an oversized 2nd packet in a batch sets `Watched.violation`).
4. Run `python tools/soak.py --seeds 200` to confirm 0 failures under the stricter invariants.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_soak_tool.py tests/sim/test_c4_invariant.py -q` and `python scripts/agentkit.py run -- python tools/soak.py --seeds 200` both exit 0.
```
