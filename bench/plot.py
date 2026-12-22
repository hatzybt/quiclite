"""Benchmark plots: the presentation exhibits of the test catalog (owner E, task E-W6-03).

Every point on every plot is read from files that a run wrote - ``meta.json``, the
``runs/*.jsonl`` message logs and the ``*.qlog`` packet logs under the results directory.
Nothing here contains a measured number typed in by hand, so re-running the benchmarks and
then this script regenerates the same figures from the new logs ("Rules for credible
numbers", gate G6).

Usage::

    python bench/plot.py                                  # bench/results -> bench/results/*.png
    python bench/plot.py --results /tmp/h1_sim --out /tmp/plots
    python bench/plot.py --only h1_timeline

Outputs (in ``--out``):

- ``h1_timeline.png``: per-stream delivery timeline around the single drop, QUIC-lite and
  TCP side by side (TCP pauses every stream, QUIC-lite only the one whose packet was lost);
- ``h2_p99.png``: p99 message latency against loss at 8 streams, three lines (QUIC-lite from
  H2, single-connection TCP from H2, parallel TCP from H3);
- ``h4_ttfb.png``: time to first byte bars at the H4 RTT;
- ``c3_cwnd.png``: cwnd, ssthresh and bytes in flight over time, the sawtooth.

A plot whose logs are missing is skipped with a message instead of failing the whole run:
a dry run (``bench/run.py --sim``) has no TCP cells at all, and that must not stop the rest.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = REPO_ROOT / "bench" / "results"
DEFAULT_SCENARIOS = REPO_ROOT / "bench" / "scenarios"
H2_STREAMS = 8  # the catalog asks for the 8-stream cut of the matrix
PLOT_NAMES = ("h1_timeline", "h2_p99", "h4_ttfb", "c3_cwnd")


# ---------------------------------------------------------------------------
# Reading the logs
# ---------------------------------------------------------------------------


def read_json(path: Path) -> Any:
    """Read one JSON file (``meta.json``, a scenario or a cell description)."""
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read one JSON-lines log; blank lines are ignored."""
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def scenario_dir(results_root: Path, name: str) -> Path | None:
    """The directory holding one scenario's results, found through its ``meta.json``.

    The runner writes ``<out>/<scenario>/meta.json``, so the results root given on the
    command line may sit above or below that level; searching beats guessing the depth.
    """
    for meta_path in sorted(results_root.rglob("meta.json")):
        try:
            meta = read_json(meta_path)
        except (OSError, json.JSONDecodeError):
            continue
        if str(meta.get("scenario", "")).upper() == name.upper():
            return meta_path.parent
    return None


def run_logs(results_root: Path, name: str) -> dict[str, list[dict[str, Any]]]:
    """Message logs of one scenario, grouped by transport: ``{transport: [run, ...]}``."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(results_root.rglob(f"{name.upper()}-*.jsonl")):
        rows = read_jsonl(path)
        if not rows:
            continue
        info = rows[0]
        transport = str(info.get("cell", {}).get("transport", path.stem.split("-")[1]))
        grouped.setdefault(transport, []).append(
            {"path": path, "info": info, "messages": [row for row in rows[1:] if "stream" in row]}
        )
    return grouped


def scenario_interval(scenarios_dir: Path, name: str) -> float | None:
    """Seconds between two message writes, as the scenario file itself defines it."""
    path = scenarios_dir / f"{name.lower()}.json"
    if not path.exists():
        return None
    try:
        value = read_json(path).get("interval_ms")
    except (OSError, json.JSONDecodeError):
        return None
    return None if value is None else float(value) / 1000.0


def cell_metric(meta: dict[str, Any], transport: str, key: str, **filters: Any) -> list[float]:
    """One metric of the cells that match (transport and any ``filters``), in file order."""
    values: list[float] = []
    for cell in meta.get("cells", []):
        if cell.get("transport") != transport or cell.get("skipped"):
            continue
        if any(cell.get(field) != wanted for field, wanted in filters.items()):
            continue
        if key in cell:
            values.append(float(cell[key]))
    return values


def cells_of(meta: dict[str, Any], transport: str, **filters: Any) -> list[dict[str, Any]]:
    """The cell summaries that match a transport and the given field values."""
    return [
        cell
        for cell in meta.get("cells", [])
        if cell.get("transport") == transport
        and not cell.get("skipped")
        and all(cell.get(field) == wanted for field, wanted in filters.items())
    ]


def _new_figure(width: float, height: float, nrows: int = 1) -> tuple[Any, Any]:
    """Import matplotlib lazily (Agg) and give back (figure, axes)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt.subplots(nrows=nrows, figsize=(width, height))


def _save(figure: Any, path: Path) -> Path:
    """Write a figure to disk, creating the directory, and close it."""
    import matplotlib.pyplot as plt

    path.parent.mkdir(parents=True, exist_ok=True)
    figure.tight_layout()
    figure.savefig(path, dpi=120)
    plt.close(figure)
    return path


# ---------------------------------------------------------------------------
# H1: the per-stream timeline around the single drop
# ---------------------------------------------------------------------------


def delivery_points(run: dict[str, Any], interval_s: float | None) -> dict[int, list[float]]:
    """Per stream: relative delivery time of every delivered message, in seconds."""
    points: dict[int, list[float]] = {}
    for row in run["messages"]:
        stream = int(row["stream"])
        if "delivered_at_s" in row:
            x = float(row["delivered_at_s"])
        elif "sent_at_s" in row:
            x = float(row["sent_at_s"]) + float(row["latency_ms"]) / 1000.0
        else:
            index = int(row["index"])
            x = (index * interval_s if interval_s else index) + float(row["latency_ms"]) / 1000.0
        points.setdefault(stream, []).append(x)
    return points


def plot_h1_timeline(results_root: Path, out: Path, scenarios_dir: Path) -> Path | None:
    """QUIC-lite beside TCP: each stream's deliveries, so a pause is a visible gap."""
    grouped = run_logs(results_root, "H1")
    if not grouped:
        return None
    transports = [name for name in ("quiclite", "tcp_single") if name in grouped]
    transports += [name for name in grouped if name not in transports]
    if not transports:
        return None
    interval_s = scenario_interval(scenarios_dir, "H1")
    figure, axes = _new_figure(12, 4.4 * len(transports), nrows=len(transports))
    if len(transports) == 1:
        axes = [axes]
    for axis, transport in zip(axes, transports, strict=True):
        # The run with the most delivered messages is the most complete one.
        run = max(grouped[transport], key=lambda item: len(item["messages"]))
        points = delivery_points(run, interval_s)
        for stream in sorted(points):
            times = points[stream]
            axis.scatter(times, [stream] * len(times), s=6, label=f"stream {stream}")
        drop = run["info"].get("drop") or {}
        if drop.get("dropped_at_s") is not None:
            axis.axvline(
                float(drop["dropped_at_s"]),
                color="black",
                linestyle="--",
                linewidth=1.0,
                alpha=0.7,
                label=f"drop of stream {drop.get('drop_stream')}",
            )
        axis.set_title(f"{transport}: delivery time per stream ({run['path'].stem})")
        axis.set_xlabel("send time + latency (s)" if interval_s else "message index")
        axis.set_ylabel("stream id")
        axis.grid(True, alpha=0.3)
        if len(points) <= 9:
            axis.legend(loc="upper left", fontsize=7, ncol=3)
    return _save(figure, out / "h1_timeline.png")


# ---------------------------------------------------------------------------
# H2: p99 against loss at 8 streams, one line per transport
# ---------------------------------------------------------------------------


def plot_h2_p99(results_root: Path, out: Path, rtt_ms: int | None) -> Path | None:
    """Three lines: QUIC-lite (H2), single-connection TCP (H2), parallel TCP (H3).

    One line per transport at one RTT, because a line that mixes RTTs zig-zags and says
    nothing. ``--rtt`` picks the RTT; without it the RTT with the most cells wins (the
    middle one when the matrix is balanced), and the title says which RTT was drawn.
    """
    sources = (("h2", "quiclite", "quiclite"), ("h2", "tcp_single", "tcp_single"),
               ("h3", "tcp_parallel", "tcp_parallel"))
    by_source: list[tuple[str, list[dict[str, Any]]]] = []
    for scenario, transport, label in sources:
        directory = scenario_dir(results_root, scenario)
        if directory is None:
            continue
        meta = read_json(directory / "meta.json")
        cells = [cell for cell in cells_of(meta, transport, streams=H2_STREAMS)
                 if "p99_ms" in cell]
        if cells:
            by_source.append((label, cells))
    if not by_source:
        return None
    if rtt_ms is None:
        counts: dict[float, int] = {}
        for _, cells in by_source:
            for cell in cells:
                if "rtt_ms" in cell:
                    rtt = float(cell["rtt_ms"])
                    counts[rtt] = counts.get(rtt, 0) + 1
        if counts:
            best = max(counts.values())
            tied = sorted(rtt for rtt, count in counts.items() if count == best)
            rtt_ms = int(tied[len(tied) // 2])  # a tie gives the middle RTT
    series: list[tuple[str, list[float], list[float]]] = []
    for label, cells in by_source:
        if rtt_ms is not None:
            cells = [cell for cell in cells if cell.get("rtt_ms") == rtt_ms]
        cells = sorted(cells, key=lambda cell: float(cell["loss_percent"]))
        if cells:
            series.append(
                (label,
                 [float(cell["loss_percent"]) for cell in cells],
                 [float(cell["p99_ms"]) for cell in cells])
            )
    if not series:
        return None
    figure, axis = _new_figure(8, 4.8)
    markers = ("o", "s", "^", "D")
    for index, (label, losses, values) in enumerate(series):
        axis.plot(losses, values, marker=markers[index % len(markers)], label=label, linewidth=1.6)
    title = f"p99 message latency against loss, {H2_STREAMS} streams"
    axis.set_title(title + (f", RTT {rtt_ms} ms" if rtt_ms is not None else ""))
    axis.set_xlabel("loss (%)")
    axis.set_ylabel("p99 message latency (ms)")
    axis.grid(True, alpha=0.3)
    axis.legend()
    missing = {label for _, label, _ in sources} - {label for label, _, _ in series}
    if missing:
        axis.text(0.02, 0.98, "no logs for: " + ", ".join(sorted(missing)),
                  transform=axis.transAxes, va="top", fontsize=8, style="italic")
    return _save(figure, out / "h2_p99.png")


# ---------------------------------------------------------------------------
# H4: time to first byte
# ---------------------------------------------------------------------------


def plot_h4_ttfb(results_root: Path, out: Path) -> Path | None:
    """One bar per transport; the first message's latency is the time to first byte."""
    directory = scenario_dir(results_root, "h4")
    if directory is None:
        return None
    meta = read_json(directory / "meta.json")
    labels: list[str] = []
    medians: list[float] = []
    lower: list[float] = []
    upper: list[float] = []
    rtts: set[float] = set()
    for transport in ("quiclite", "tcp_single"):
        cells = [cell for cell in cells_of(meta, transport) if "p50_ms" in cell]
        if not cells:
            continue
        # One message per stream in H4, so the median latency *is* the first byte.
        median = sum(float(cell["p50_ms"]) for cell in cells) / len(cells)
        low = sum(float(cell.get("p25_ms", median)) for cell in cells) / len(cells)
        high = sum(float(cell.get("p75_ms", median)) for cell in cells) / len(cells)
        labels.append(transport)
        medians.append(median)
        lower.append(max(0.0, median - low))
        upper.append(max(0.0, high - median))
        rtts.update(float(cell["rtt_ms"]) for cell in cells if "rtt_ms" in cell)
    if not medians:
        return None
    figure, axis = _new_figure(6.4, 4.4)
    colors = ("#1f77b4", "#ff7f0e")
    axis.bar(labels, medians, yerr=[lower, upper], capsize=6, color=colors[:len(labels)])
    for index, value in enumerate(medians):
        axis.annotate(f"{value:.1f} ms", (index, value), textcoords="offset points",
                      xytext=(0, 6), ha="center", fontsize=9)
    rtt_text = ", ".join(f"{rtt:g}" for rtt in sorted(rtts)) or "unknown"
    axis.set_title(f"Time to first byte, RTT {rtt_text} ms (median, error bars = p25-p75)")
    axis.set_ylabel("milliseconds")
    axis.grid(True, axis="y", alpha=0.3)
    return _save(figure, out / "h4_ttfb.png")


# ---------------------------------------------------------------------------
# C3: cwnd, ssthresh and bytes in flight
# ---------------------------------------------------------------------------


def best_qlog(results_root: Path) -> Path | None:
    """The sending-side qlog with the most ``metrics`` samples, i.e. the longest run."""
    best: tuple[int, Path] | None = None
    for path in sorted(results_root.rglob("*.qlog")):
        if "-server" in path.stem:
            continue  # the receiver has cwnd as well, but the story is the sender's
        try:
            count = sum(
                1 for row in read_jsonl(path)
                if row.get("name") == "metrics" and "cwnd" in row.get("data", {})
            )
        except (OSError, json.JSONDecodeError):
            continue
        if count and (best is None or count > best[0]):
            best = (count, path)
    return None if best is None else best[1]


def plot_cwnd_qlog(qlog_path: Path, png_path: Path, *, title: str | None = None) -> Path:
    """Plot ``metrics`` cwnd, ssthresh, and bytes_in_flight from one qlog file."""
    events = [
        row for row in read_jsonl(qlog_path)
        if row.get("name") == "metrics" and "cwnd" in row.get("data", {})
    ]
    if not events:
        raise RuntimeError(f"no metrics events in {qlog_path}")
    start = float(events[0]["t"])
    times = [float(row["t"]) - start for row in events]

    def series(key: str) -> list[float]:
        # ssthresh starts at Infinity, which cannot be drawn: those samples become NaN.
        values = [float(row["data"].get(key, math.nan)) for row in events]
        return [value if math.isfinite(value) else math.nan for value in values]

    figure, axis = _new_figure(9, 4.6)
    axis.plot(times, series("cwnd"), label="cwnd", linewidth=1.8)
    axis.plot(times, series("ssthresh"), label="ssthresh", linewidth=1.2, linestyle="--")
    axis.plot(times, series("bytes_in_flight"), label="bytes_in_flight", linewidth=1.0, alpha=0.8)
    axis.set_title(title or f"Congestion window over time ({qlog_path.name})")
    axis.set_xlabel("time since the first metrics sample (s)")
    axis.set_ylabel("bytes")
    axis.grid(True, alpha=0.3)
    axis.legend()
    return _save(figure, png_path)


def plot_c3_cwnd(results_root: Path, out: Path) -> Path | None:
    """The sawtooth: cwnd, ssthresh and bytes in flight over the whole run."""
    path = best_qlog(results_root)
    if path is None:
        return None
    return plot_cwnd_qlog(path, out / "c3_cwnd.png")


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------


def make_plots(
    results_root: Path, out: Path, scenarios_dir: Path, only: str | None, rtt_ms: int | None
) -> list[Path]:
    """Draw the requested plots and print what was written or skipped."""
    made: list[Path] = []
    builders = {
        "h1_timeline": lambda: plot_h1_timeline(results_root, out, scenarios_dir),
        "h2_p99": lambda: plot_h2_p99(results_root, out, rtt_ms),
        "h4_ttfb": lambda: plot_h4_ttfb(results_root, out),
        "c3_cwnd": lambda: plot_c3_cwnd(results_root, out),
    }
    for name in PLOT_NAMES:
        if only is not None and name != only:
            continue
        path = builders[name]()
        if path is None:
            print(f"skipped {name}: no matching logs under {results_root}")
        else:
            made.append(path)
            print(f"wrote {path}")
    return made


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments and draw the plots."""
    parser = argparse.ArgumentParser(
        description="Draw the benchmark plots from the logs bench/run.py wrote.",
        epilog="Every plot is built from the logged runs, never from typed-in numbers.",
    )
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS,
                        help=f"results directory to read (default: {DEFAULT_RESULTS})")
    parser.add_argument("--out", type=Path,
                        help="where to write the PNGs (default: the --results directory)")
    parser.add_argument("--scenarios", type=Path, default=DEFAULT_SCENARIOS,
                        help="scenario files, for the send interval "
                             f"(default: {DEFAULT_SCENARIOS})")
    parser.add_argument("--only", choices=PLOT_NAMES, help="draw just one plot")
    parser.add_argument("--rtt", type=int,
                        help="RTT in ms for h2_p99 (default: the RTT with the most cells)")
    args = parser.parse_args(argv)

    results_root = args.results
    if not results_root.is_dir():
        parser.error(f"{results_root} is not a directory (run bench/run.py first)")
    out = args.out or results_root
    made = make_plots(results_root, out, args.scenarios, args.only, args.rtt)
    if not made:
        print("nothing to plot yet: run bench/run.py (add --sim for a dry run) first")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
