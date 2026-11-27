# Python throughput ceiling (week 1)

We measured the ceiling of one Python process before running any benchmark, so
the emulated link is the bottleneck and not the interpreter (original plan, row
"Performance ceiling"). Run with `python bench/ceiling.py`: five 2-second loops
on exactly 1200-byte datagrams. Mbit/s is `packets * 1200 * 8 / 1e6`.

Machine: **AMD Ryzen 7 4800HS with Radeon Graphics** (from `grep -m1 'model name' /proc/cpuinfo`), Linux, CPython 3.14.10.

## Median of three runs

| Row | Work per packet | packets/s (median) | Mbit/s (median) |
| --- | --- | ---: | ---: |
| (a) | encode STREAM frame + build header | 368,383 | 3,536.48 |
| (b) | seal with AES-GCM | 242,687 | 2,329.79 |
| (c) | open with AES-GCM | 244,862 | 2,350.67 |
| (d) | decode frames | 421,498 | 4,046.38 |
| (e) | all of (a)-(d) in one loop | 61,631 | 591.66 |

Each median is the middle value of the three runs, taken separately for
packets/s and Mbit/s (the two agree here because the datagram size is fixed).

## Rule for all later benchmarks

**All benchmark links run at no more than 50 percent of row (e).**
That is at most **295.83 Mbit/s** (about **30,816 packets/s** of 1200 bytes) on
this machine. If a run needs a faster link, reduce the offered rate instead of
raising it: above this ceiling the interpreter, not the emulated network, would
limit the measurement.

## Raw runs (for the reviewer)

```
run 1: (a) 360,513 / 3,460.93   (b) 227,519 / 2,184.18   (c) 229,458 / 2,202.79   (d) 421,498 / 4,046.38   (e) 60,589 / 581.66
run 2: (a) 373,466 / 3,585.27   (b) 244,390 / 2,346.15   (c) 245,065 / 2,352.62   (d) 437,118 / 4,196.34   (e) 62,737 / 602.28
run 3: (a) 368,383 / 3,536.48   (b) 242,687 / 2,329.79   (c) 244,862 / 2,350.67   (d) 408,797 / 3,924.45   (e) 61,631 / 591.66
```

The numbers are packets/s and Mbit/s in that order. Run them again with
`python scripts/agentkit.py run -- python bench/ceiling.py` if the hardware
changes.
