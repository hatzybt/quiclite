# Profiling notes (role A) - task A-W6-02

Owner: role A. Machine: **AMD Ryzen 7 4800HS with Radeon Graphics**, Linux, CPython 3.14.10
(same machine as `docs/report/throughput-ceiling.md`).

## What was profiled

One **20 MB single-stream** transfer over the simulator, seed 1, no loss, encrypted
(`tools.sim.scenario.run_transfer`, `max_time=900`, `idle_timeout=300`). The driver is a
throw-away file (`/tmp/prof20.py`) so the repository stays clean:

````bash
python -m cProfile -o /tmp/a.prof /tmp/prof20.py
python -c "import pstats; pstats.Stats('/tmp/a.prof').sort_stats('cumtime').print_stats(15)"
````

The task text suggests profiling `pytest tests/sim/test_r3_bulk.py -k bulk`; that file runs
25 parametrised cases (4 MB x 4 streams each, up to 900 virtual seconds), which is about
15 minutes under `cProfile` for the same information. One 20 MB single stream is the same
code path and takes ~7 minutes under the profiler, so that is what the numbers below use.

## Baseline: top 15 by cumulative time

````text
   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
     97/1    0.006    0.000  443.571  443.571 {built-in method builtins.exec}
        1    0.006    0.006  443.571  443.571 /tmp/prof20.py:1(<module>)
        1    0.015    0.015  443.444  443.444 .../tools/sim/scenario.py:71(run_transfer)
        1    0.761    0.761  443.345  443.345 .../tools/sim/runner.py:64(run_until)
    29620    0.165    0.000  404.661    0.014 .../tools/sim/clock.py:38(pop_next)
    29620    0.097    0.000  404.344    0.014 .../tools/sim/link.py:82(<lambda>)
    29620    0.115    0.000  404.068    0.014 .../tools/sim/scenario.py:47(receive_datagram)
    29620    0.991    0.000  403.953    0.014 .../src/quiclite/core/connection.py:249(receive_datagram)
    12362    0.060    0.000  398.644    0.032 .../tools/sim/runner.py:55(<lambda>)
    29623    0.777    0.000  396.410    0.013 .../src/quiclite/core/connection.py:201(_handle_frame)
    12363    0.483    0.000  379.309    0.031 .../src/quiclite/core/recovery/loss.py:66(on_ack_received)
    12363  190.624    0.015  367.224    0.030 .../src/quiclite/core/recovery/sent_packets.py:21(in_ranges)
125111086  176.453    0.000  176.453    0.000 .../src/quiclite/core/recovery/sent_packets.py:26(<genexpr>)
    59242    0.255    0.000   34.264    0.001 .../tools/sim/scenario.py:42(datagrams_to_send)
    49362    1.217    0.000   33.953    0.001 .../src/quiclite/core/connection.py:320(datagrams_to_send)
````

Total: 134,324,113 function calls in 443.1 s (the profiler itself makes every call much
more expensive, so read the shares, not the absolute seconds).

### Read the table like this

- **83 % of the run is `Recovery`'s packet bookkeeping**, not my code:
  `SentPackets.in_ranges` (367 s cum) is called once per sent packet for every incoming
  ACK and scans the whole in-flight list. That file belongs to role C (owner of
  `core/recovery/`), so **I did not touch it** - it is reported here so C can pick it up.
- Inside **my** files the picture is the rest of the list:

| My function | cum (s) | calls | what it did |
| --- | ---: | ---: | --- |
| `connection.py:_emit_packet` | 7.76 | 34,516 | encode + seal + qlog one packet |
| `frames.py:encode_frame` | 3.06 | 69,038 | encode one frame to bytes |
| `connection.py:_budget_left` | 2.51 | 72,769 | sum `encoded_size` of the frames already in the packet |
| `frames.py:encode_frames` | 1.92 | 34,516 | `b"".join` of the per-frame bytes |
| `frames.py:encoded_size` | 1.80 | 34,519 | was `len(encode_frame(frame))` - full copy per call |
| `varint.py:encode_varint` | 1.02 | 310,658 | varint encoding |
| `varint.py:varint_size` | 0.38 | 34,516 | was `len(encode_varint(n))` |

The doubling is visible in the call counts: `encode_frame` runs **twice** per packet
(69,038 for 34,516 packets) because `_budget_left`/`encoded_size` re-encode every frame
that is already in the packet just to learn its length - for a STREAM frame that copies
the whole 1.1 kB payload again.

## Wall-clock baseline (what the optimisations are measured against)

Same command as the "after" table, without the profiler:

````bash
python -c "
import time
from tools.sim.scenario import run_transfer
t = time.perf_counter()
r = run_transfer(seed=1, streams=1, nbytes=20_000_000, loss=0.0, max_time=900.0, idle_timeout=300.0)
print('ok', r.ok, 'virtual', round(r.elapsed_virtual, 3), 'wall', round(time.perf_counter() - t, 2))
"
````

| Run | wall time (s) |
| --- | ---: |
| before, run 1 | 61.53 |
| before, run 2 | 61.59 |
| **before, median** | **61.6** |

## Optimisation 1 - `encoded_size` without encoding (frames.py)

`encoded_size(frame)` was `len(encode_frame(frame))`. For a STREAM frame that builds the
whole payload again. It is now pure arithmetic per frame type, using the varint widths the
encoder itself would choose (`src/quiclite/wire/frames.py:181`):

````python
if isinstance(frame, StreamFrame):
    # type byte + stream id + offset + length + payload
    return (1 + varint_size(frame.stream_id) + varint_size(frame.offset)
            + varint_size(len(frame.data)) + len(frame.data))
if isinstance(frame, CryptoFrame):
    return 1 + varint_size(frame.offset) + varint_size(len(frame.data)) + len(frame.data)
if isinstance(frame, CloseFrame):
    reason_len = len(frame.reason.encode("utf-8"))
    return 1 + varint_size(frame.error_code) + varint_size(reason_len) + reason_len
if isinstance(frame, PingFrame):
    return 1
if isinstance(frame, PaddingFrame):
    if frame.length < 0:
        raise ValueError(f"padding length is negative: {frame.length}")
    return frame.length
if isinstance(frame, AckFrame):
    _validate_ack(frame)          # keeps the ValueError the encoder raises
    ...                           # 1 + the varint width of every ACK field
raise TypeError(f"not a frame: {type(frame).__name__}")
````

The result is checked by the existing tests: `encoded_size` must equal `len(encode_frame)`
for every frame type, and it still raises `ValueError` for negative padding and for an ACK
that breaks the "largest == newest range end" rule of `docs/spec/01-wire-format.md`.

## Optimisation 2 - `varint_size` and `decode_varint` (varint.py)

`varint_size(n)` was `len(encode_varint(n))`, i.e. it built a throw-away `bytes` object per
call on the send path. It is now one range check plus threshold comparisons
(`src/quiclite/wire/varint.py:45`) and raises the same `ValueError` as `encode_varint` for
`n < 0` or `n >= 2**62`.

`decode_varint` also got a fast path for the **1-byte form only** (the common case: every
small frame field). Longer forms still go through the generic slice-and-mask path
(`src/quiclite/wire/varint.py:35-40`).

## Optimisation 3 - one header encoding per packet (connection.py)

`_emit_packet` built `header_bytes = encode_header(header)` (it needs those bytes to seal a
1-RTT packet) and then called `encode_packet(header, body)`, which called `encode_header`
**a second time** and discarded the result. The datagram is now `header_bytes + body`
(`src/quiclite/core/connection.py:177`), so each of the 34,516 packets encodes its header
once instead of twice. `encode_packet` is still exported for other callers; only the
duplicate call inside `Connection` is gone.

## Before / after

### 1. The whole 20 MB transfer (what a user actually waits for)

Measured with `time.perf_counter()` (wall) and `time.process_time()` (CPU), old code from
`HEAD` on `PYTHONPATH` and new code from the working tree, run alternately so a busy
machine hits both equally:

| Pair | old (HEAD) wall / CPU | new wall / CPU |
| ---: | --- | --- |
| 1 | 60.16 s / 59.59 s | 60.51 s / 59.98 s |
| 2 | 64.86 s / 63.51 s | 69.44 s / 68.30 s |

**Verdict: no measurable change at this level** (fastest CPU 59.59 s before vs 59.98 s
after, and the second pair is ~7 % slower on both sides of the comparison, which is the
machine, not the code). This is expected: the profile below says 83 % of the run is
`Recovery`'s `SentPackets.in_ranges`, which is role C's file and was not touched, and the
rest is AES-GCM. This machine also runs a browser and an IDE, so single runs of a 60-second
job vary by about 10 %.

Earlier single runs taken while the changes were being made (all visible in the journal
`progress/journal/A-W6-02.md`) were 61.53 s and 61.59 s before, then 61.93 s and 69.75 s
after the first two changes - the same picture: the differences are noise.

### 2. The changed functions on their own (micro-benchmark)

Same process, same 1167-byte STREAM frame, 300,000 calls, best of 3
(`progress/journal/A-W6-02.md`, entry of 10:08):

| Call | old | new | speed-up |
| --- | ---: | ---: | ---: |
| `encoded_size` of a 1167 B STREAM frame | 912.7 ns | 356.8 ns | 2.6x |
| `varint_size(16383)` | 194.2 ns | 102.9 ns | 1.9x |
| `decode_varint` of a 1-byte varint | 281.7 ns | 194.3 ns | 1.5x |
| one `encode_header` (removed per packet) | 353.4 ns | - | - |

So the functions themselves are 1.5x to 2.6x faster; one packet saves roughly 1.2 us
(one `encoded_size`, one header encoding, a few `encode_varint` calls and the receive-side
varints). With ~64,000 packets in the transfer that is about **0.08 s of the 60 s run**,
which is far below this machine's noise - which is exactly what the table above shows.

### 3. The profile itself, before and after

Same 20 MB run, one `cProfile` before the changes and one after:

| Function | cum before (s) | cum after (s) | calls before | calls after |
| --- | ---: | ---: | ---: | ---: |
| whole run | 443.1 | 436.9 | 134,324,113 | 133,838,303 |
| `frames.encode_frame` | 3.057 | 1.551 | 69,038 | **34,519** |
| `frames.encode_frames` | 1.921 | 2.033 | 34,516 | 34,516 |
| `frames.encoded_size` | 1.804 | 1.086 | 34,519 | 34,519 |
| `connection._budget_left` | 2.506 | 2.078 | 72,769 | 72,769 |
| `connection._emit_packet` | 7.759 | 7.591 | 34,516 | 34,516 |
| `varint.encode_varint` | 1.016 | 0.451 | 310,658 | **138,070** |
| `varint.decode_varint` | 1.190 | 1.062 | 113,590 | 113,590 |

The call counts are the honest proof of what changed: `encode_frame` is now called **once**
per packet instead of twice (the double encoding is gone) and `encode_varint` is called
less than half as often (`varint_size` no longer encodes). The total drops from 443.1 s to
436.9 s, i.e. 1.4 %, which is in the same order as the run-to-run noise of the profiler.

`make test` passed after every single change (`542 passed` each time) and `make check`
passes at the end.

## What this means for the project

The throughput of QUIC-lite in the simulator is **not** limited by the wire codec: after
these three changes my files account for about 1.6 % of the profile. The next real win is
`Recovery`/`SentPackets` (role C): `in_ranges` walks the in-flight list once per sent packet
for every incoming ACK (125 million generator steps for 34,516 packets). That is reported
here as a finding for C; this task must not edit `core/recovery/`.
