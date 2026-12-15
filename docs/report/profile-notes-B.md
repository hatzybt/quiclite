# Profiling notes (role B) - task B-W6-01

Owner: role B. Machine: **AMD Ryzen 7 4800HS with Radeon Graphics**, Linux, CPython 3.14.10
(the same machine as `docs/report/throughput-ceiling.md`).

## What was profiled

`tests/unit/streams/bench_streams.py` - one `SendStream` -> `RecvStream` pipeline, 20 MB of
payload in 1100-byte chunks (19,066 frames), no simulator and no encryption, so it measures
only the stream bookkeeping that role B owns:

````bash
python -m cProfile -o /tmp/b.prof tests/unit/streams/bench_streams.py
python -c "import pstats; pstats.Stats('/tmp/b.prof').sort_stats('cumtime').print_stats(15)"
````

## Baseline: top 15 by cumulative time

````text
   ncalls  tottime  percall  cumtime  percall filename:lineno(function)
     29/1    0.007    0.000    1.105    1.105 {built-in method builtins.exec}
        1    0.005    0.005    1.105    1.105 tests/unit/streams/bench_streams.py:1(<module>)
        1    0.140    0.140    1.031    1.031 tests/unit/streams/bench_streams.py:18(main)
    19066    0.126    0.000    0.332    0.000 .../core/streams/recv_stream.py:18(on_frame)
    19066    0.150    0.000    0.260    0.000 .../core/streams/recv_stream.py:36(read)
    19067    0.098    0.000    0.156    0.000 .../core/streams/send_stream.py:71(pop)
    19066    0.093    0.000    0.147    0.000 .../core/streams/recv_stream.py:61(_store)
    57379    0.086    0.000    0.086    0.000 {built-in method builtins.len}
        1    0.002    0.002    0.083    0.083 /usr/lib/python3.14/random.py:287(randbytes)
     20/3    0.000    0.000    0.069    0.023 <frozen importlib._bootstrap>:1360(_find_and_load)
     20/3    0.000    0.000    0.068    0.023 <frozen importlib._bootstrap>:1308(_find_and_load_unlocked)
     48/5    0.000    0.000    0.066    0.013 <frozen importlib._bootstrap>:483(_call_with_frames_removed)
     19/5    0.000    0.000    0.065    0.023 <frozen importlib._bootstrap>:914(_load_unlocked)
     15/5    0.000    0.000    0.064    0.013 <frozen importlib._bootstrap_external>:757(exec_module)
      7/1    0.000    0.000    0.063    0.063 {built-in method builtins.__import__}
````

`0.924390` s on the wall clock inside `main()`; the profiler prints
`19066` calls of each stream function, i.e. one per frame.

### Read the table like this

- The bench is **per-frame overhead**, not payload: 19,066 frames in about 35 ms unprofiled
  (1.8 us per frame round trip). Anything that runs once per frame shows up here.
- `randbytes` (0.083 s) and the `importlib` rows are setup, not stream code.
- The four functions role B owns, by cumulative time:

| Function | cum (s) | calls | what it does per frame |
| --- | ---: | ---: | --- |
| `recv_stream.on_frame` | 0.332 | 19,066 | validate, then store the frame |
| `recv_stream.read` | 0.260 | 19,066 | hand the in-order bytes to the app |
| `send_stream.pop` | 0.156 | 19,067 | copy the next 1100 bytes out |
| `recv_stream._store` | 0.147 | 19,066 | append or merge into the segment list |

`read()` is the interesting one: it is called once per frame even when nothing is readable
(the manager calls it for every stream on every packet), and it always built a `chunks` list
and ran `b"".join(chunks)` over it.

## Optimisation 1 - `read()` with nothing buffered (recv_stream.py)

````python
if not self._segments:
    if (self.final_size is not None and self.read_offset == self.final_size
            and not self._fin_delivered):
        self._fin_delivered = True
        return (b"", True)
    return (b"", False)
````

Before, an empty `read()` still created a list and joined it. Measured on its own
(`/tmp/micro_recv.py`, 200,000 empty calls, three runs each):

| | run 1 | run 2 | run 3 |
| --- | ---: | ---: | ---: |
| before | 0.0300 s | 0.0367 s | 0.0421 s |
| after | 0.0168 s | 0.0199 s | 0.0177 s |

About **2x faster** on that path (150 ns -> 85 ns per call).

## Optimisation 2 - `read()` with one contiguous segment (recv_stream.py)

````python
if len(self._segments) == 1 and self._segments[0][0] == self.read_offset:
    data = self._segments.pop(0)[1]
    self.read_offset += len(data)
else:
    ... # the old chunk list + b"".join path, kept for multi-segment reads
````

In-order traffic (every frame of this bench) has exactly one segment, so the list and the
join were pure overhead: 496 ns -> 350 ns per call in a one-segment loop
(200,000 calls: 0.0992 s -> 0.0701 s).

## Tried and reverted - "avoid the double payload copy" (recv_stream.py)

The profile suggested `on_frame` -> `_store` copied each frame twice (`data[start:]` and
`bytes(data)` in the in-order fast path). I changed both to reuse the payload object and
measured: in-order `on_frame`+`read()` for 20,000 frames was
**0.0170 / 0.0174 / 0.0210 s before vs 0.0176 / 0.0188 / 0.0163 s after** - no difference.
The reason: in CPython `bytes(b)` returns the very same object when `b` is exactly `bytes`,
and a full-length slice `b[0:]` does too, so there was never a second copy to remove.
The change was **reverted** (a no-op diff is worse than no diff); the journal records it so
nobody repeats the experiment.

## Before / after: `bench_streams.py` seconds

Ten runs of the unchanged `bench_streams.py`, in one process, old code from `HEAD` on
`PYTHONPATH` and new code from the working tree
(`python /tmp/bench10.py` with `PYTHONPATH=/tmp/baseB/src:.` and `PYTHONPATH=:.`):

| Run | before (s) | after (s) |
| ---: | ---: | ---: |
| 1 | 0.037637 | 0.032158 |
| 2 | 0.029911 | 0.028586 |
| 3 | 0.029325 | 0.027464 |
| 4 | 0.028215 | 0.028843 |
| 5 | 0.029069 | 0.028966 |
| 6 | 0.030021 | 0.028702 |
| 7 | 0.034264 | 0.027878 |
| 8 | 0.042536 | 0.030349 |
| 9 | 0.030479 | 0.029160 |
| 10 | 0.029995 | 0.029936 |
| **median** | **0.030008** | **0.028905** |
| **best** | **0.028215** | **0.027464** |

**Result: median 30.0 ms -> 28.9 ms (-3.7 %), best 28.2 ms -> 27.5 ms (-2.7 %)** for the
20 MB pipeline. Small, and it is the honest size of the win: the two fast paths only remove
work that happened once per frame (a list, a join, a function call), while the rest of the
frame cost - `SendStream.pop` copying 1100 bytes, `on_frame` validating - is untouched.

This machine also runs a browser and an IDE, so single runs of a 30 ms job vary by 10-40 %
(see runs 1 and 8 above); that is why the table reports ten runs and their median instead of
one number.

## What is left (for the next week)

- `SendStream.pop` is now the slowest single call in the bench: **686 ns** per 1100-byte
  chunk (`memoryview(self._data)[start:end].tobytes()` plus `self._pending.pop(0)`). Trimming
  it means changing how the send buffer is exposed, which changes an API other modules use,
  so it needs its own task.
- `RecvStream._store` only costs anything when segments are out of order or overlap; the
  overlap check is a byte compare and is already the cheap path here.
- The bench does not touch `manager.py`, so `StreamManager.pop_frames`/`_is_retransmit`
  (which dominated the whole-connection profile in `profile-notes-A.md`) are **not**
  measured by this bench. They are the real streams hotspot under simulated load and deserve
  a benchmark of their own.

`pytest tests/unit/streams` passes after every change (`60 passed`) and `make check` passes at
the end.
