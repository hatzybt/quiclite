"""CLI entrypoint: ``python -m tools.gui``."""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from tools.gui.engines import HolConfig  # noqa: E402
from tools.gui.server import serve_gui  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="QUIC-lite interactive web presentation GUI (stdlib only, zero extra deps)."
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="bind port (default 8765)")
    parser.add_argument(
        "--no-open", action="store_true", help="do not automatically open the browser"
    )
    parser.add_argument(
        "--no-autostart",
        action="store_true",
        help="start with HoL blocking demo paused/idle instead of auto-running",
    )
    parser.add_argument(
        "--drop-cmd",
        default="",
        help="optional command to execute for TCP drops (e.g. iptables under sudo)",
    )
    parser.add_argument("--streams", type=int, default=8, help="HoL streams (default 8)")
    parser.add_argument("--rtt-ms", type=float, default=100.0, help="HoL RTT in ms (default 100)")
    parser.add_argument(
        "--duration", type=float, default=60.0, help="HoL run duration in s (default 60)"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    hol_cfg = HolConfig(
        streams=max(1, min(16, args.streams)),
        rtt_ms=max(10.0, args.rtt_ms),
        duration=max(5.0, args.duration),
        drop_cmd=args.drop_cmd,
    )
    try:
        return asyncio.run(
            serve_gui(
                host=args.host,
                port=args.port,
                open_browser=not args.no_open,
                autostart_hol=not args.no_autostart,
                hol_config=hol_cfg,
            )
        )
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
