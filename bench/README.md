# bench - how to measure, and how to get the pictures back

Everything in this folder exists to produce numbers a stranger could re-check: the logs are
files, and every plot is drawn from those files, never from a number typed into a script.

```
bench/scenarios/h*.json   what to measure (transports, loss, RTT, streams, runs)
bench/env.py              RunConfig, Linux netem/namespace setup, subprocess & JSON helpers
bench/transports.py       TransportAdapter seam (QuicLiteAdapter, TcpBaselineAdapter)
bench/run.py              runs the cells, writes the logs and meta.json
bench/plot.py             draws h1_timeline.png, h2_p99.png, h4_ttfb.png, c3_cwnd.png
bench/results/            where the logs of a real run are kept (committed)
```

## Quick check, no root (about one minute)

```sh
make bench-sim
```

This runs the simulator instead of the kernel, for H1, H2, H3 and H4, and then draws the plots.
It is the "does the pipeline still work?" button: no namespaces, no `sudo`, no netem, no real
network at all.

- Results: `/tmp/quiclite-bench-sim/` (`/tmp` on purpose, so a dry run can never be mistaken
  for a real measurement).
- Plots: `/tmp/quiclite-bench-sim/plots/` - `h1_timeline.png`, `h2_p99.png`, `h4_ttfb.png`.
- Expected output ends with the plot lines, for example
  `wrote /tmp/quiclite-bench-sim/plots/h1_timeline.png`, and it exits with code 0.
- `c3_cwnd` is skipped (`skipped c3_cwnd: no matching logs ...`) and that is correct: the
  simulator keeps its qlog in memory, so there is no `.qlog` file on disk to read.
- H5 is not part of this target. One 50 MB message through the Python simulator takes many
  minutes per cell, which is not a quick check, and H5 compares against kernel TCP anyway.

## Real run, needs root (hours, run it overnight)

```sh
sudo make bench
```

which is exactly

```sh
sudo python bench/run.py --all --out bench/results
python bench/plot.py --results bench/results
```

- The runner creates the `qa`/`qb` network namespaces with `tools/netem/setup_ns.sh` and tears
  them down after every cell, pins the client to core 2 and the server to core 3, discards one
  warm-up run per cell and then runs 30 seeded runs.
- Results go to `bench/results/<scenario>/` (`h1` ... `h5`): `runs/*.jsonl` (one line per
  delivered message), `cells/*.json` (what was run), `*.qlog` (packet log of one run) and
  `meta.json` (kernel, Python, git commit, the exact `tc` commands, seeds, and per-cell median,
  p25, p75, p50, p95, p99, max, plus the H1 drop).
- Plots land next to the results as `bench/results/h1_timeline.png`, `h2_p99.png`,
  `h4_ttfb.png`, `c3_cwnd.png` - the files gate G6 looks for.
- How long: the scenario files ask for 30 runs per cell, so read the durations off them. H1 is
  2 cells of 5 s (about 5 min), H2 and H3 are 120 cells of 2 s each (about 2 h each), H4 is 2
  cells of one message (a minute), H5 is 6 cells of about 20 s for 50 MB (about 1 h). That is
  roughly **5 hours** before namespace setup and teardown, so plan it as an overnight job and
  check `meta.json` in the morning.
- No root? `make bench` fails on purpose with a clear message (`real runs need root ...`); use
  `make bench-sim`, or ask a human with root to run it.

## Windows 11 native run (WinDivert, Administrator)

On native Windows 11 you can emulate the same link (`RTT/2` symmetric delay,
symmetric seeded random loss, `c2s` bottleneck rate + 100-packet tail-drop
queue, and H1 timed non-SYN TCP drop) over loopback with WinDivert:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -e ".[bench,bench-win]"

# Run from an Administrator PowerShell:
python bench/run.py --scenario h4 --windivert --runs 3 --out bench/results-win
python bench/run.py --scenario h1 --windivert --runs 2 --out bench/results-win
python bench/plot.py --results bench/results-win --out bench/results-win

# Or run all scenarios + plots into bench/results-win/:
python scripts/dev.py bench
```

- Output goes to `bench/results-win/` (distinct from Linux `bench/results/`),
  with `"mode": "real"` and `"backend": "windivert"` in `meta.json` so
  `bench/plot.py` works unchanged.
- H5 note: Windows does not support Linux's per-socket `TCP_CONGESTION` option,
  so `--windivert` collapses H5's `["reno", "cubic"]` to `["win-default"]` and
  records `tcp_congestion_note` in `meta.json`.
- Linux `netem` under WSL2 (`sudo python bench/run.py --scenario h1 --out bench/results/h1`)
  is still supported if your WSL2 kernel provides `sch_netem`.

## Only the plots, from logs that already exist (seconds)

This is the normal case after a run, and the honest way to change a figure: do not edit the
picture, change the plot code and redraw from the same logs.

```sh
python bench/plot.py                                # bench/results -> bench/results/*.png
python bench/plot.py --only h2_p99                   # one plot only
python bench/plot.py --results /tmp/quiclite-bench-sim --out /tmp/quiclite-bench-sim/plots
python bench/plot.py --rtt 100 --only h2_p99         # pick the RTT the line is drawn at
```

Options that matter:

| Option | Meaning |
| --- | --- |
| `--results DIR` | where to look for logs (searched recursively for `meta.json` and `runs/*.jsonl`) |
| `--out DIR` | where to write the PNGs (default: the `--results` directory) |
| `--only NAME` | `h1_timeline`, `h2_p99`, `h4_ttfb` or `c3_cwnd` |
| `--rtt MS` | for `h2_p99`: which RTT to draw; by default the RTT with the most cells |
| `--scenarios DIR` | scenario files, used only to read H1's send interval |

A plot whose logs do not exist yet is skipped with a message (`skipped h2_p99: no matching logs
under ...`); the other plots are still written and the command still exits 0. A dry run has no
TCP cells, the real H1 run may have none either - missing data is reported, never invented.

## One scenario, one cell, debugging

```sh
sudo python bench/run.py --scenario h1 --out bench/results/h1        # one scenario, real
python bench/run.py --scenario h2 --sim --out /tmp/h2 --runs 1       # one scenario, simulated
sudo python bench/run.py --scenario h1 --loopback --out /tmp/h1      # same code on 127.0.0.1
```

- `--runs N` overrides runs per cell (use it while debugging, never for numbers you report:
  the rules in `docs/spec/04-test-catalog.md` ask for 30 runs per cell and one warm-up).
- `--loopback` runs the real client and server on `127.0.0.1` with no namespaces and no `sudo`:
  it proves the code path works, but it measures nothing (no emulated RTT or rate).
- `Bench ceiling`: `bench/ceiling.py` and `bench/first_run.py` are separate, older experiments;
  they do not feed the plots.

## What each plot should show

- `h1_timeline.png` - one panel per transport, one point per delivered message
  (x = send time + latency, y = stream id), dashed line where the packet was dropped. QUIC-lite
  keeps seven streams running; TCP pauses all eight.
- `h2_p99.png` - p99 message latency against loss at 8 streams, one line per transport
  (`quiclite` from H2, `tcp_single` from H2, `tcp_parallel` from H3).
- `h4_ttfb.png` - time to first byte per transport, bars with the p25-p75 spread.
- `c3_cwnd.png` - `cwnd`, `ssthresh` and `bytes_in_flight` of the sender, i.e. the sawtooth.

If a plot looks wrong, check the logs before the code: `meta.json` for the summary, a
`runs/*.jsonl` for single messages, a `*.qlog` for packets.
