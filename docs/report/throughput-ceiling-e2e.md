# End-to-end loopback throughput ceiling (week 4)

This measurement runs the real asyncio UDP API from `src/quiclite/io/api.py` on
one machine: one server on `127.0.0.1`, one client, one stream, 20 MB, and no
proxy or emulated link. It answers a simple question: how fast can Python move
application bytes through the whole handshake, packet protection, recovery and
stream layers?

Run it with:

```bash
python tests/unit/crypto/bench_loopback.py
```

The script prints wall seconds, Mbit/s, and process CPU percent. CPU percent is
`time.process_time()` divided by the measured wall time, so it covers the whole
Python process (both UDP endpoints run in one event loop).

Machine: **AMD Ryzen 7 4800HS with Radeon Graphics**, Linux, CPython 3.14.10.

## Results

| Run | Seconds | Mbit/s | CPU percent |
| --- | ---: | ---: | ---: |
| 1 | 20.8820 | 7.66 | 99.93 |
| 2 | 20.3219 | 7.87 | 99.92 |
| 3 | 21.5146 | 7.44 | 99.93 |
| **Median** | **20.8820** | **7.66** | **99.93** |

## Recommendation

**benchmark link rate = at most half of the measured Mbit/s, and never above 20 Mbit/s**

Half of the median end-to-end rate is about **3.83 Mbit/s**. The process is
already at roughly 100 % CPU while moving only 7.66 Mbit/s, so a benchmark link
faster than this would measure Python and the event loop, not the simulated
network. Set benchmark links to 3.83 Mbit/s or less, and never above 20 Mbit/s.
