"""Shared benchmark environment: RunConfig, netem namespaces, subprocesses, and iptables."""
from __future__ import annotations

import json
import platform
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
NETEM_LOG = "netem_setup.txt"


@dataclass(frozen=True)
class RunConfig:
    """Immutable execution parameters for netem, loopback, or WinDivert benchmark runs."""

    loopback: bool = False
    windivert: bool = False
    transfer_timeout: float = 300.0
    port: int = 4433
    client_core: str = "0"
    server_core: str = "1"

    def __post_init__(self) -> None:
        if self.loopback and self.windivert:
            raise ValueError("loopback and windivert are mutually exclusive")

    @property
    def uses_loopback(self) -> bool:
        """True when client and server communicate over 127.0.0.1 (loopback or WinDivert)."""
        return self.loopback or self.windivert

    @property
    def backend(self) -> str:
        """Link backend label for metadata: ``windivert``, ``loopback``, or ``netem``."""
        if self.windivert:
            return "windivert"
        return "loopback" if self.loopback else "netem"

    @property
    def client_ip(self) -> str:
        """Client IP address (loopback/WinDivert or netns ``qa``)."""
        return "127.0.0.1" if self.uses_loopback else "10.99.0.1"

    @property
    def server_ip(self) -> str:
        """Server IP address (loopback/WinDivert or netns ``qb``)."""
        return "127.0.0.1" if self.uses_loopback else "10.99.0.2"

    @property
    def bind_port(self) -> int:
        """Server bind port (ephemeral 0 in loopback/WinDivert mode, else configured port)."""
        return 0 if self.uses_loopback else self.port


def run_cmd(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run ``cmd`` from the repository root and return the completed process."""
    return subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=check)


def write_json(path: Path, value: Any) -> None:
    """Write ``value`` as formatted UTF-8 JSON, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    """Read and parse one UTF-8 JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def wait_for_file(path: Path, timeout: float = 15.0) -> None:
    """Poll until ``path`` exists, or raise ``TimeoutError``."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        time.sleep(0.05)
    raise TimeoutError(f"timed out waiting for {path}")


def terminate_process(proc: subprocess.Popen[str] | None, *, timeout: float = 5.0) -> None:
    """Politely terminate a child process, falling back to kill if it ignores SIGTERM."""
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate(timeout=5)


def setup_namespaces(rtt_ms: int, loss_percent: float, rate_mbit: int, log_path: Path) -> list[str]:
    """Build ``qa`` and ``qb`` with the given netem settings and save the tc log."""
    existing = run_cmd(["ip", "netns", "list"], check=False).stdout
    if any(line.split() and line.split()[0] in {"qa", "qb"} for line in existing.splitlines()):
        run_cmd(["bash", "tools/netem/teardown.sh"], check=False)
    setup = run_cmd(
        ["bash", "tools/netem/setup_ns.sh", str(rtt_ms), str(loss_percent), str(rate_mbit)]
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(setup.stdout + setup.stderr, encoding="utf-8")
    return [
        line.removeprefix("+ ").strip()
        for line in setup.stdout.splitlines()
        if line.startswith("+ ") and " tc " in line
    ]


def teardown_namespaces() -> None:
    """Remove ``qa`` and ``qb`` namespaces (safe when already absent)."""
    run_cmd(["bash", "tools/netem/teardown.sh"], check=False)


def build_child_command(
    script: Path,
    args: list[str],
    *,
    namespace: str,
    core: str | None,
    cfg: RunConfig,
) -> list[str]:
    """Command line to spawn a benchmark child inside netns (or directly in loopback/WinDivert)."""
    base = [sys.executable, str(script), *args]
    if cfg.uses_loopback:
        return base
    prefix = ["ip", "netns", "exec", namespace]
    if core is not None:
        prefix.extend(["taskset", "-c", core])
    return [*prefix, *base]


DEFAULT_RUN_CONFIG = RunConfig()


def meta_header(cfg: RunConfig = DEFAULT_RUN_CONFIG) -> dict[str, Any]:
    """Machine and revision metadata saved alongside every benchmark run."""
    commit = run_cmd(["git", "rev-parse", "HEAD"], check=False).stdout.strip() or "unknown"
    return {
        "platform": platform.system(),
        "backend": cfg.backend,
        "kernel": platform.release(),
        "python": platform.python_version(),
        "machine": platform.node(),
        "commit": commit,
        "cpu_affinity": {"client": cfg.client_core, "server": cfg.server_core},
    }


def iptables_drop_rule(port: int) -> list[str]:
    """iptables rule matching one established TCP segment (never SYN) inside netns ``qa``."""
    return [
        "-p", "tcp", "--dport", str(port),
        "!", "--syn",
        "-m", "statistic", "--mode", "nth", "--every", "100000", "--packet", "0",
        "-j", "DROP",
    ]


def _iptables_rule_hit_count(port: int) -> int:
    """Return the packet counter for the active DROP rule on ``port`` inside netns ``qa``."""
    res = run_cmd(
        ["ip", "netns", "exec", "qa", "iptables", "-L", "OUTPUT", "-v", "-n", "-x"],
        check=False,
    )
    marker = f"dpt:{port}"
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == "DROP" and marker in line:
            try:
                return int(parts[0])
            except ValueError:
                return 0
    return 0


def timed_iptables_drop(
    port: int,
    drop_at_s: float,
    drop_stream: int,
    t_client_start: float,
    stop_event: Any,
    result_out: dict[str, Any],
) -> None:
    """Wait ``drop_at_s``, drop one established TCP packet, and delete the rule immediately."""
    ipt_rule = iptables_drop_rule(port)
    result_out.update(
        {
            "method": "iptables",
            "applied": False,
            "rule": " ".join(ipt_rule),
            "dropped_at_s": None,
            "drop_stream": drop_stream,
        }
    )
    if stop_event.wait(max(0.0, drop_at_s)):
        return
    res = run_cmd(
        ["ip", "netns", "exec", "qa", "iptables", "-I", "OUTPUT", "1", *ipt_rule],
        check=False,
    )
    if res.returncode != 0:
        return
    result_out["applied"] = True
    try:
        while not stop_event.is_set():
            if _iptables_rule_hit_count(port) >= 1:
                result_out["dropped_at_s"] = round(time.perf_counter() - t_client_start, 4)
                break
            stop_event.wait(0.02)
    finally:
        run_cmd(["ip", "netns", "exec", "qa", "iptables", "-D", "OUTPUT", *ipt_rule], check=False)
