"""Tab 5 engine: H1-H5 benchmark artifact explorer and subprocess job launcher."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bench.windivert import is_windows_admin, windivert_available

REPO_ROOT = Path(__file__).resolve().parents[3]
SCENARIO_DIR = REPO_ROOT / "bench" / "scenarios"
DEFAULT_RESULTS_DIR = REPO_ROOT / "bench" / "results"
DEFAULT_WIN_RESULTS_DIR = REPO_ROOT / "bench" / "results-win"
DEFAULT_SIM_RESULTS_DIR = Path(tempfile.gettempdir()) / "quiclite-bench-sim"
ALLOWED_SCENARIOS = ("h1", "h2", "h3", "h4", "h5")


def _is_windows() -> bool:
    """Return True when running on Windows."""
    return os.name == "nt"


def _default_real_results_dir() -> Path:
    """Return the platform-specific default output folder for real benchmark runs."""
    return DEFAULT_WIN_RESULTS_DIR if _is_windows() else DEFAULT_RESULTS_DIR


@dataclass
class BenchmarkJob:
    job_id: int
    kind: str
    cmd: list[str]
    status: str = "running"  # running, done, error, stopped
    exit_code: int | None = None
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=400))


class BenchmarkManager:
    """Discovers H1–H5 scenarios/artifacts and runs bench/run.py or bench/plot.py jobs."""

    def __init__(self) -> None:
        self._job_counter = 0
        self.current_job: BenchmarkJob | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task[Any] | None = None
        self.extra_roots: list[Path] = []

    def allowed_roots(self) -> list[Path]:
        roots = [
            DEFAULT_RESULTS_DIR,
            DEFAULT_WIN_RESULTS_DIR,
            DEFAULT_SIM_RESULTS_DIR,
            *self.extra_roots,
        ]
        seen: list[Path] = []
        for root in roots:
            resolved = root.resolve()
            if resolved not in seen:
                seen.append(resolved)
        return seen

    def resolve_artifact(self, raw_path: str) -> Path | None:
        candidate = Path(raw_path).resolve()
        for root in self.allowed_roots():
            try:
                candidate.relative_to(root)
                if candidate.is_file():
                    return candidate
            except ValueError:
                continue
        return None

    def overview(self) -> dict[str, Any]:
        scenarios: list[dict[str, Any]] = []
        for name in ALLOWED_SCENARIOS:
            path = SCENARIO_DIR / f"{name}.json"
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                scenarios.append(
                    {
                        "id": data.get("id", name.upper()),
                        "key": name,
                        "description": data.get("description", ""),
                        "transports": data.get("transports", []),
                        "loss_percent": data.get("loss_percent", []),
                        "rtt_ms": data.get("rtt_ms", []),
                        "streams": data.get("streams", []),
                        "runs_per_cell": data.get("runs_per_cell", 1),
                    }
                )

        plots: list[dict[str, Any]] = []
        summaries: list[dict[str, Any]] = []
        for root in self.allowed_roots():
            if not root.exists():
                continue
            for png in sorted(root.rglob("*.png")):
                try:
                    stat = png.stat()
                except OSError:
                    continue
                plots.append(
                    {
                        "name": png.name,
                        "group": (
                            str(png.parent.relative_to(root)) if png.parent != root else root.name
                        ),
                        "path": str(png),
                        "mtime": int(stat.st_mtime),
                        "size_kb": round(stat.st_size / 1024.0, 1),
                    }
                )
            for meta_name in ("meta.json", "summary.json"):
                for meta in sorted(root.rglob(meta_name)):
                    try:
                        parsed = json.loads(meta.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    raw_scenario = parsed.get("scenario")
                    scenario_label = (
                        raw_scenario if isinstance(raw_scenario, str) else meta.parent.name
                    )
                    summaries.append(
                        {
                            "name": meta.name,
                            "folder": str(meta.parent),
                            "scenario": scenario_label,
                            "data": parsed,
                        }
                    )

        job_view: dict[str, Any] | None = None
        if self.current_job is not None:
            job = self.current_job
            job_view = {
                "job_id": job.job_id,
                "kind": job.kind,
                "cmd": " ".join(job.cmd),
                "status": job.status,
                "exit_code": job.exit_code,
                "elapsed_s": round((job.ended_at or time.time()) - job.started_at, 1),
                "logs": list(job.logs)[-120:],
            }

        is_windows = _is_windows()
        has_root = (
            is_windows_admin()
            if is_windows
            else (hasattr(os, "geteuid") and os.geteuid() == 0)
        )
        real_backend = (
            "windivert" if is_windows else ("netem" if sys.platform == "linux" else "unsupported")
        )
        return {
            "scenarios": scenarios,
            "plots": plots,
            "summaries": summaries[:16],
            "job": job_view,
            "has_root": has_root,
            "real_backend": real_backend,
            "windivert_available": windivert_available(),
            "default_sim_out": str(DEFAULT_SIM_RESULTS_DIR),
            "default_real_out": str(_default_real_results_dir()),
        }

    async def start_run(
        self,
        *,
        scenario: str = "h1",
        sim: bool = True,
        runs: int | None = None,
        auto_plot: bool = True,
    ) -> dict[str, Any]:
        if self._proc is not None and self._proc.returncode is None:
            return {"ok": False, "message": "A benchmark job is already running"}
        if scenario != "all" and scenario not in ALLOWED_SCENARIOS:
            return {"ok": False, "message": f"Unknown scenario {scenario!r}"}

        is_windows = _is_windows()
        out_dir = DEFAULT_SIM_RESULTS_DIR if sim else _default_real_results_dir()
        cmd = [sys.executable, str(REPO_ROOT / "bench" / "run.py")]
        if scenario == "all":
            cmd.append("--all")
        else:
            cmd.extend(["--scenario", scenario])
        if sim:
            cmd.append("--sim")
        elif is_windows:
            cmd.append("--windivert")
        if runs is not None and runs >= 1:
            cmd.extend(["--runs", str(min(runs, 30))])
        cmd.extend(["--out", str(out_dir)])

        follow_cmd = (
            [
                sys.executable,
                str(REPO_ROOT / "bench" / "plot.py"),
                "--results",
                str(out_dir),
                "--out",
                str(out_dir / "plots" if sim else out_dir),
            ]
            if auto_plot
            else None
        )
        await self._launch("run", cmd, follow_cmd=follow_cmd)
        return {"ok": True, "cmd": " ".join(cmd)}

    async def start_plot(self, *, sim: bool = False) -> dict[str, Any]:
        if self._proc is not None and self._proc.returncode is None:
            return {"ok": False, "message": "A benchmark job is already running"}
        src_dir = DEFAULT_SIM_RESULTS_DIR if sim else _default_real_results_dir()
        out_dir = (src_dir / "plots") if sim else src_dir
        cmd = [
            sys.executable,
            str(REPO_ROOT / "bench" / "plot.py"),
            "--results",
            str(src_dir),
            "--out",
            str(out_dir),
        ]
        await self._launch("plot", cmd)
        return {"ok": True, "cmd": " ".join(cmd)}

    async def _launch(
        self, kind: str, cmd: list[str], follow_cmd: list[str] | None = None
    ) -> None:
        self._job_counter += 1
        job = BenchmarkJob(job_id=self._job_counter, kind=kind, cmd=cmd)
        self.current_job = job
        job.logs.append(f"$ {' '.join(cmd)}")
        self._reader_task = asyncio.create_task(self._run_sequence(job, cmd, follow_cmd))

    async def _run_sequence(
        self, job: BenchmarkJob, cmd: list[str], follow_cmd: list[str] | None
    ) -> None:
        try:
            code = await self._exec_one(job, cmd)
            if code == 0 and follow_cmd is not None and job.status == "running":
                job.logs.append(f"$ {' '.join(follow_cmd)}")
                code = await self._exec_one(job, follow_cmd)
            job.exit_code = code
            if job.status == "running":
                job.status = "done" if code == 0 else "error"
        except asyncio.CancelledError:
            job.status = "stopped"
        finally:
            job.ended_at = time.time()
            self._proc = None

    async def _exec_one(self, job: BenchmarkJob, cmd: list[str]) -> int:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(REPO_ROOT),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        self._proc = proc
        assert proc.stdout is not None
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                job.logs.append(text)
        return await proc.wait()

    async def stop(self) -> dict[str, Any]:
        if self._proc is not None and self._proc.returncode is None:
            if self.current_job is not None:
                self.current_job.status = "stopped"
                self.current_job.logs.append("— stopped by user —")
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                self._proc.kill()
            return {"ok": True, "message": "Stopped running benchmark job"}
        return {"ok": False, "message": "No benchmark job is running"}
