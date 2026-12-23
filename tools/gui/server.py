"""Stdlib-only asyncio HTTP + Server-Sent Events server for the QUIC-lite GUI."""
from __future__ import annotations

import asyncio
import json
import math
import mimetypes
import signal
import webbrowser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from tools.gui.engines import (
    BenchmarkManager,
    CongestionEngine,
    HolConfig,
    HolDemoEngine,
    MitmEngine,
    PlaygroundEngine,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"

def _sanitize_json(value: Any) -> Any:
    """Replace non-finite floats (inf/nan) with None so JSON is strictly RFC 8259 valid."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _sanitize_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_json(v) for v in value]
    if isinstance(value, tuple):
        return [_sanitize_json(v) for v in value]
    return value


def _dumps_json(payload: Any) -> str:
    return json.dumps(_sanitize_json(payload), separators=(",", ":"), allow_nan=False)


STATUS_TEXT: dict[int, str] = {
    200: "OK",
    400: "Bad Request",
    404: "Not Found",
    405: "Method Not Allowed",
    500: "Internal Server Error",
}


class GuiApp:
    """Owns all five QUIC-lite engines and exposes them over HTTP + SSE."""

    def __init__(self, hol_config: HolConfig | None = None) -> None:
        self.hol = HolDemoEngine(hol_config)
        self.congestion = CongestionEngine()
        self.mitm = MitmEngine()
        self.playground = PlaygroundEngine()
        self.benchmarks = BenchmarkManager()
        self._server: asyncio.AbstractServer | None = None
        self._sse_clients: set[asyncio.StreamWriter] = set()
        self._sse_tasks: set[asyncio.Task[Any]] = set()
        self._broadcast_task: asyncio.Task[Any] | None = None
        self.host = "127.0.0.1"
        self.port = 0

    def full_state(self) -> dict[str, Any]:
        return {
            "hol": self.hol.snapshot(),
            "congestion": self.congestion.snapshot(),
            "mitm": self.mitm.last_result,
            "playground": self.playground.snapshot(),
            "benchmarks": self.benchmarks.overview(),
        }

    async def start(self, host: str = "127.0.0.1", port: int = 8765) -> tuple[str, int]:
        self._server = await asyncio.start_server(self._handle_client, host, port)
        sock = self._server.sockets[0]
        sockname = sock.getsockname()
        self.host = str(sockname[0])
        self.port = int(sockname[1])
        self._broadcast_task = asyncio.create_task(self._sse_broadcast_loop())
        return (self.host, self.port)

    async def close(self) -> None:
        if self._broadcast_task is not None:
            self._broadcast_task.cancel()
            try:
                await self._broadcast_task
            except asyncio.CancelledError:
                pass
            self._broadcast_task = None
        for writer in list(self._sse_clients):
            try:
                writer.close()
            except OSError:
                pass
        self._sse_clients.clear()
        for task in list(self._sse_tasks):
            task.cancel()
        if self._sse_tasks:
            await asyncio.gather(*self._sse_tasks, return_exceptions=True)
        self._sse_tasks.clear()
        await self.hol.stop()
        await self.congestion.stop()
        await self.playground.stop()
        await self.benchmarks.stop()
        server, self._server = self._server, None
        if server is not None:
            server.close()
            try:
                await asyncio.wait_for(server.wait_closed(), timeout=1.0)
            except asyncio.TimeoutError:
                pass

    async def _sse_broadcast_loop(self) -> None:
        tick = 0
        try:
            while True:
                active = (
                    self.hol.running
                    or self.congestion.running
                    or self.playground.running
                    or (
                        self.benchmarks.current_job is not None
                        and self.benchmarks.current_job.status == "running"
                    )
                )
                await asyncio.sleep(0.08 if active else 0.45)
                if not self._sse_clients:
                    continue
                tick += 1
                payload: dict[str, Any] = {
                    "hol": self.hol.snapshot(),
                    "congestion": self.congestion.snapshot(),
                    "playground": self.playground.snapshot(),
                }
                if tick % 4 == 0 or (
                    self.benchmarks.current_job is not None
                    and self.benchmarks.current_job.status == "running"
                ):
                    payload["benchmarks"] = self.benchmarks.overview()
                frame = f"event: state\ndata: {_dumps_json(payload)}\n\n"
                raw = frame.encode("utf-8")
                dead: list[asyncio.StreamWriter] = []
                for writer in list(self._sse_clients):
                    if writer.is_closing():
                        dead.append(writer)
                        continue
                    try:
                        writer.write(raw)
                        await asyncio.wait_for(writer.drain(), timeout=1.5)
                    except (ConnectionError, OSError, asyncio.TimeoutError):
                        dead.append(writer)
                for writer in dead:
                    self._sse_clients.discard(writer)
                    try:
                        writer.close()
                    except OSError:
                        pass
        except asyncio.CancelledError:
            return

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        keep_open = False
        try:
            request_line = await asyncio.wait_for(reader.readline(), timeout=10.0)
            if not request_line:
                return
            parts = request_line.decode("latin-1").strip().split(" ")
            if len(parts) < 2:
                await self._send_json(writer, 400, {"error": "malformed request"})
                return
            method, target = parts[0].upper(), parts[1]

            headers: dict[str, str] = {}
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=5.0)
                if line in (b"\r\n", b"\n", b""):
                    break
                decoded = line.decode("latin-1").strip()
                if ":" in decoded:
                    key, val = decoded.split(":", 1)
                    headers[key.strip().lower()] = val.strip()

            body_bytes = b""
            raw_len = headers.get("content-length", "0") or "0"
            try:
                content_len = int(raw_len)
            except ValueError:
                await self._send_json(writer, 400, {"error": "invalid Content-Length"})
                return
            if content_len < 0:
                await self._send_json(writer, 400, {"error": "invalid Content-Length"})
                return
            if content_len > 0:
                if content_len > 2 * 1024 * 1024:
                    await self._send_json(writer, 400, {"error": "request body too large"})
                    return
                body_bytes = await asyncio.wait_for(reader.readexactly(content_len), timeout=10.0)

            parsed = urlsplit(target)
            path = parsed.path
            query = parse_qs(parsed.query)

            if method == "GET" and path == "/api/events":
                keep_open = True
                await self._serve_sse(writer)
                return

            await self._route(writer, method, path, query, body_bytes)
        except (asyncio.IncompleteReadError, ConnectionError, OSError, asyncio.TimeoutError):
            pass
        except Exception as exc:
            try:
                await self._send_json(writer, 500, {"error": str(exc)})
            except OSError:
                pass
        finally:
            if not keep_open:
                try:
                    writer.close()
                    await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
                except (asyncio.TimeoutError, ConnectionError, OSError):
                    writer.transport.abort()

    async def _serve_sse(self, writer: asyncio.StreamWriter) -> None:
        header = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: text/event-stream; charset=utf-8\r\n"
            "Cache-Control: no-cache\r\n"
            "Connection: keep-alive\r\n"
            "\r\n"
        ).encode("ascii")
        writer.write(header)
        initial = f"event: init\ndata: {_dumps_json(self.full_state())}\n\n"
        writer.write(initial.encode("utf-8"))
        await writer.drain()
        self._sse_clients.add(writer)
        current = asyncio.current_task()
        if current is not None:
            self._sse_tasks.add(current)
        try:
            while not writer.is_closing() and writer in self._sse_clients:
                await asyncio.sleep(5.0)
                if writer not in self._sse_clients or writer.is_closing():
                    break
                writer.write(b": keepalive\n\n")
                await asyncio.wait_for(writer.drain(), timeout=2.0)
        except (ConnectionError, OSError, asyncio.CancelledError, asyncio.TimeoutError):
            pass
        finally:
            if current is not None:
                self._sse_tasks.discard(current)
            self._sse_clients.discard(writer)
            try:
                writer.close()
            except OSError:
                pass

    async def _route(
        self,
        writer: asyncio.StreamWriter,
        method: str,
        path: str,
        query: dict[str, list[str]],
        body_bytes: bytes,
    ) -> None:
        # Static assets
        if method == "GET" and path in ("/", "/index.html"):
            await self._send_file(writer, STATIC_DIR / "index.html")
            return
        if method == "GET" and path.startswith("/static/"):
            rel = path[len("/static/") :]
            if ".." in rel or "/" in rel or "\\" in rel:
                await self._send_json(writer, 404, {"error": "not found"})
                return
            await self._send_file(writer, STATIC_DIR / rel)
            return

        # State & artifact reads
        if method == "GET" and path == "/api/state":
            await self._send_json(writer, 200, self.full_state())
            return
        if method == "GET" and path == "/api/benchmarks/overview":
            await self._send_json(writer, 200, self.benchmarks.overview())
            return
        if method == "GET" and path == "/api/benchmarks/artifact":
            raw_path = (query.get("path") or [""])[0]
            resolved = self.benchmarks.resolve_artifact(raw_path)
            if resolved is None:
                await self._send_json(writer, 404, {"error": "artifact not found"})
                return
            await self._send_file(writer, resolved)
            return

        if method != "POST":
            await self._send_json(writer, 405, {"error": "method not allowed"})
            return

        body: dict[str, Any] = {}
        if body_bytes:
            try:
                parsed_json = json.loads(body_bytes.decode("utf-8"))
                if isinstance(parsed_json, dict):
                    body = parsed_json
            except json.JSONDecodeError:
                await self._send_json(writer, 400, {"error": "invalid JSON body"})
                return

        # Tab 1: HoL Blocking
        if path == "/api/hol/start":
            if body:
                await self.hol.update_config({**body, "restart": False})
            await self.hol.start()
            await self._send_json(writer, 200, self.hol.snapshot())
            return
        if path == "/api/hol/pause":
            self.hol.pause()
            await self._send_json(writer, 200, self.hol.snapshot())
            return
        if path == "/api/hol/resume":
            self.hol.resume()
            await self._send_json(writer, 200, self.hol.snapshot())
            return
        if path == "/api/hol/reset":
            await self.hol.start()
            await self._send_json(writer, 200, self.hol.snapshot())
            return
        if path == "/api/hol/stop":
            await self.hol.stop()
            await self._send_json(writer, 200, self.hol.snapshot())
            return
        if path == "/api/hol/drop":
            stream_idx = body.get("stream")
            res = await self.hol.inject_drop(int(stream_idx) if stream_idx is not None else None)
            await self._send_json(writer, 200, {**res, "hol": self.hol.snapshot()})
            return
        if path == "/api/hol/config":
            await self.hol.update_config(body)
            await self._send_json(writer, 200, self.hol.snapshot())
            return

        # Tab 2: Congestion Control
        if path == "/api/congestion/start":
            preset = body.get("preset")
            if "speed" in body:
                self.congestion.speed = max(0.25, min(4.0, float(body["speed"])))
            await self.congestion.start(str(preset) if preset else None)
            await self._send_json(writer, 200, self.congestion.snapshot())
            return
        if path == "/api/congestion/pause":
            self.congestion.pause()
            await self._send_json(writer, 200, self.congestion.snapshot())
            return
        if path == "/api/congestion/resume":
            self.congestion.resume()
            await self._send_json(writer, 200, self.congestion.snapshot())
            return
        if path == "/api/congestion/speed":
            self.congestion.speed = max(0.25, min(4.0, float(body.get("speed", 1.0))))
            await self._send_json(writer, 200, self.congestion.snapshot())
            return
        if path == "/api/congestion/drop":
            count = int(body.get("count", 1))
            res = self.congestion.inject_loss(count)
            await self._send_json(writer, 200, {**res, "congestion": self.congestion.snapshot()})
            return
        if path == "/api/congestion/blackhole":
            seconds = float(body.get("seconds", 1.2))
            res = self.congestion.trigger_blackhole(seconds)
            await self._send_json(writer, 200, {**res, "congestion": self.congestion.snapshot()})
            return

        # Tab 3: Security / MITM
        if path == "/api/mitm/run":
            mode = str(body.get("mode", "unpinned_attack"))
            seed = int(body.get("seed", 42))
            marker = str(body.get("marker", "SECRET-MARKER-do-not-leak"))
            res = self.mitm.run(mode=mode, seed=seed, marker=marker)
            await self._send_json(writer, 200, res)
            return

        # Tab 4: Interactive Playground
        if path == "/api/playground/start":
            mode = body.get("mode")
            if body:
                self.playground.update_link(body)
            await self.playground.start(str(mode) if mode else None)
            await self._send_json(writer, 200, self.playground.snapshot())
            return
        if path == "/api/playground/stop":
            await self.playground.stop()
            await self._send_json(writer, 200, self.playground.snapshot())
            return
        if path == "/api/playground/config":
            self.playground.update_link(body)
            await self._send_json(writer, 200, self.playground.snapshot())
            return
        if path == "/api/playground/send":
            stream_id = int(body.get("stream", 0))
            text = str(body.get("text", ""))
            repeat_kb = int(body.get("repeat_kb", 0))
            fin = bool(body.get("fin", False))
            res = self.playground.send_message(stream_id, text=text, repeat_kb=repeat_kb, fin=fin)
            await self._send_json(writer, 200, {**res, "playground": self.playground.snapshot()})
            return
        if path == "/api/playground/drop":
            res = self.playground.drop_next()
            await self._send_json(writer, 200, {**res, "playground": self.playground.snapshot()})
            return

        # Tab 5: Benchmarks
        if path == "/api/benchmarks/run":
            scenario = str(body.get("scenario", "h1"))
            sim = bool(body.get("sim", True))
            runs_raw = body.get("runs")
            runs = int(runs_raw) if runs_raw not in (None, "") else None
            auto_plot = bool(body.get("auto_plot", True))
            res = await self.benchmarks.start_run(
                scenario=scenario, sim=sim, runs=runs, auto_plot=auto_plot
            )
            await self._send_json(writer, 200, {**res, "benchmarks": self.benchmarks.overview()})
            return
        if path == "/api/benchmarks/plot":
            sim = bool(body.get("sim", False))
            res = await self.benchmarks.start_plot(sim=sim)
            await self._send_json(writer, 200, {**res, "benchmarks": self.benchmarks.overview()})
            return
        if path == "/api/benchmarks/stop":
            res = await self.benchmarks.stop()
            await self._send_json(writer, 200, {**res, "benchmarks": self.benchmarks.overview()})
            return

        await self._send_json(writer, 404, {"error": f"unknown endpoint {path}"})

    async def _send_json(
        self, writer: asyncio.StreamWriter, status: int, payload: Any
    ) -> None:
        raw = _dumps_json(payload).encode("utf-8")
        await self._send_bytes(writer, status, "application/json; charset=utf-8", raw)

    async def _send_file(self, writer: asyncio.StreamWriter, file_path: Path) -> None:
        if not file_path.is_file():
            await self._send_json(writer, 404, {"error": "file not found"})
            return
        content_type, _ = mimetypes.guess_type(str(file_path))
        if content_type is None:
            content_type = "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type += "; charset=utf-8"
        raw = file_path.read_bytes()
        await self._send_bytes(writer, 200, content_type, raw)

    async def _send_bytes(
        self, writer: asyncio.StreamWriter, status: int, content_type: str, data: bytes
    ) -> None:
        reason = STATUS_TEXT.get(status, "OK")
        header = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(data)}\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n"
            "\r\n"
        ).encode("ascii")
        writer.write(header + data)
        await writer.drain()


async def serve_gui(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
    autostart_hol: bool = True,
    hol_config: HolConfig | None = None,
) -> int:
    """Start the HTTP/SSE server and block until SIGINT/SIGTERM."""
    app = GuiApp(hol_config=hol_config)
    bound_host, bound_port = await app.start(host, port)
    url = f"http://{bound_host}:{bound_port}/"
    print(f"QUIC-lite Demo GUI running at {url}  (Ctrl-C to stop)", flush=True)

    if autostart_hol:
        await app.hol.start()

    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass

    try:
        await stop_event.wait()
    finally:
        await app.close()
    return 0
