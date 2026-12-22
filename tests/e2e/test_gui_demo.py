"""End-to-end tests for the QUIC-lite presentation Web GUI (tools/gui)."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

from tools.gui.engines import DEFAULT_RESULTS_DIR, HolConfig, HolDemoEngine
from tools.gui.server import GuiApp

REPO_ROOT = Path(__file__).resolve().parents[2]


async def _http_request(
    port: int, method: str, path: str, body: dict[str, Any] | None = None
) -> tuple[int, dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        raw_body = b""
        headers = [f"{method} {path} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Connection: close"]
        if body is not None:
            raw_body = json.dumps(body).encode("utf-8")
            headers.append("Content-Type: application/json")
            headers.append(f"Content-Length: {len(raw_body)}")
        req = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + raw_body
        writer.write(req)
        await writer.drain()
        response = await asyncio.wait_for(reader.read(), timeout=10.0)
    finally:
        writer.close()
        await writer.wait_closed()

    head, _, payload = response.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    status = int(lines[0].split(" ")[1])
    hdrs: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            hdrs[k.strip().lower()] = v.strip()
    return status, hdrs, payload


def test_gui_static_sse_and_all_five_engines() -> None:
    """Exercise all static routes, SSE init event, and all 5 engine APIs over HTTP."""

    async def _run() -> None:
        app = GuiApp(HolConfig(streams=4, duration=15.0, interval_ms=50.0, rtt_ms=40.0))
        _, port = await app.start("127.0.0.1", 0)
        try:
            # 1. Static assets & traversal protection
            status, hdrs, body = await _http_request(port, "GET", "/")
            assert status == 200
            assert "text/html" in hdrs["content-type"]
            assert b"QUIC-lite" in body

            status, _, _ = await _http_request(port, "GET", "/static/app.css")
            assert status == 200
            status, _, _ = await _http_request(port, "GET", "/static/app.js")
            assert status == 200
            status, _, _ = await _http_request(port, "GET", "/static/../server.py")
            assert status == 404

            # 2. SSE stream emits initial state immediately
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                writer.write(
                    f"GET /api/events HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("ascii")
                )
                await writer.drain()
                chunk = await asyncio.wait_for(reader.read(4096), timeout=5.0)
                assert b"text/event-stream" in chunk
                assert b"event: init" in chunk
            finally:
                writer.close()
                await writer.wait_closed()

            # 3. Tab 1: HoL Blocking engine
            status, _, payload = await _http_request(port, "POST", "/api/hol/start", {})
            assert status == 200
            await asyncio.sleep(0.35)
            status, _, payload = await _http_request(port, "POST", "/api/hol/drop", {"stream": 0})
            assert status == 200
            drop_res = json.loads(payload)
            assert drop_res["ok"] is True
            await asyncio.sleep(0.25)
            status, _, payload = await _http_request(port, "GET", "/api/state")
            hol = json.loads(payload)["hol"]
            assert sum(hol["quic"]["delivered"]) > 0
            assert sum(hol["tcp"]["delivered"]) > 0
            assert hol["drop_count"] == 1
            await _http_request(port, "POST", "/api/hol/pause", {})
            await _http_request(port, "POST", "/api/hol/stop", {})

            # 4. Tab 2: Congestion Control telemetry
            status, _, _ = await _http_request(
                port, "POST", "/api/congestion/start", {"preset": "sawtooth", "speed": 2.0}
            )
            assert status == 200
            await asyncio.sleep(0.3)
            await _http_request(port, "POST", "/api/congestion/drop", {"count": 1})
            await asyncio.sleep(0.2)
            status, _, payload = await _http_request(port, "GET", "/api/state")
            cc = json.loads(payload)["congestion"]
            assert cc["cwnd"] > 0
            assert len(cc["samples"]) > 2

            # 5. Tab 3: MITM Security (unpinned vs Ed25519 pinned vs direct)
            status, _, payload = await _http_request(
                port,
                "POST",
                "/api/mitm/run",
                {"mode": "unpinned_attack", "seed": 42, "marker": "TOP-SECRET-123"},
            )
            assert status == 200
            unpinned = json.loads(payload)
            assert unpinned["verdict"] == "compromised"
            assert unpinned["two_sessions"] is True
            assert unpinned["attacker_saw"] == "TOP-SECRET-123"

            status, _, payload = await _http_request(
                port,
                "POST",
                "/api/mitm/run",
                {"mode": "pinned_attack", "seed": 42, "marker": "TOP-SECRET-123"},
            )
            assert status == 200
            pinned = json.loads(payload)
            assert pinned["verdict"] == "blocked"
            assert "TOP-SECRET-123" not in pinned["attacker_saw"]

            status, _, payload = await _http_request(
                port, "POST", "/api/mitm/run", {"mode": "pinned_direct", "seed": 42}
            )
            assert status == 200
            direct = json.loads(payload)
            assert direct["verdict"] == "verified"

            # 6. Tab 4: Interactive Playground (sim + real loopback UDP)
            for mode in ("sim", "udp"):
                status, _, _ = await _http_request(
                    port, "POST", "/api/playground/start", {"mode": mode, "rtt_ms": 20}
                )
                assert status == 200
                status, _, _ = await _http_request(
                    port, "POST", "/api/playground/send", {"stream": 0, "text": f"hello-{mode}"}
                )
                assert status == 200
                await asyncio.sleep(0.25)
                status, _, payload = await _http_request(port, "GET", "/api/state")
                assert b"Infinity" not in payload
                assert b"NaN" not in payload
                pg = json.loads(payload)["playground"]
                assert pg["mode"] == mode
                assert any(f"hello-{mode}" in m["text"] for m in pg["messages"])
                assert len(pg["packets"]) >= 1

            # 7. Tab 5: Benchmarks overview & safe artifact path check
            status, _, payload = await _http_request(port, "GET", "/api/benchmarks/overview")
            assert status == 200
            bm = json.loads(payload)
            assert [s["key"] for s in bm["scenarios"]] == ["h1", "h2", "h3", "h4", "h5"]
            assert all(isinstance(s["scenario"], str) for s in bm["summaries"])

            # Path outside allowed roots must be rejected
            status, _, _ = await _http_request(
                port, "GET", f"/api/benchmarks/artifact?path={quote('/etc/passwd')}"
            )
            assert status == 404

            sample_png = DEFAULT_RESULTS_DIR / "first_run" / "c3_cwnd.png"
            if sample_png.is_file():
                status, hdrs, png_bytes = await _http_request(
                    port, "GET", f"/api/benchmarks/artifact?path={quote(str(sample_png))}"
                )
                assert status == 200
                assert hdrs["content-type"].startswith("image/png")
                assert png_bytes.startswith(b"\x89PNG")
        finally:
            await app.close()

    asyncio.run(_run())


def test_hol_stop_does_not_hang_during_active_tcp_stall() -> None:
    """Stopping HolDemoEngine while the TCP stall proxy is holding bytes finishes promptly.

    Guards against the Python 3.10 SSLProtocol ``writer.wait_closed()`` deadlock when a
    proxied TLS peer is stalled during teardown.
    """

    async def _run() -> None:
        engine = HolDemoEngine(HolConfig(streams=4, duration=15.0, interval_ms=50.0, rtt_ms=40.0))
        await engine.start()
        try:
            await asyncio.sleep(0.15)
            assert engine._tcp_proxy is not None
            engine._tcp_proxy.trigger_stall(5.0)
            await asyncio.wait_for(engine.stop(), timeout=2.0)
        finally:
            await engine.stop()

    asyncio.run(_run())


def test_gui_rejects_malformed_content_length() -> None:
    """AUD-12: non-integer Content-Length returns HTTP 400 instead of HTTP 500."""

    async def _run() -> None:
        app = GuiApp()
        _, port = await app.start("127.0.0.1", 0)
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                raw = (
                    f"POST /api/mitm/run HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{port}\r\n"
                    f"Content-Length: not-a-number\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii")
                writer.write(raw)
                await writer.drain()
                resp = await asyncio.wait_for(reader.read(), timeout=5.0)
            finally:
                writer.close()
                await writer.wait_closed()
            assert resp.startswith(b"HTTP/1.1 400 Bad Request")
        finally:
            await app.close()

    asyncio.run(_run())


def test_demo_cli_help_documents_tui_and_web_gui() -> None:
    """tools/apps/demo.py --help exits 0 and documents both Web GUI and --tui."""
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "tools" / "apps" / "demo.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "--tui" in res.stdout
    assert "--port" in res.stdout
    assert "--sim" in res.stdout
