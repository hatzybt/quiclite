"""E5: a man in the middle against the *unauthenticated* QUIC-lite handshake (owner E).

The catalog (``docs/spec/04-test-catalog.md``, row E5) asks us to demonstrate the attack
instead of hiding it: the handshake derives keys from raw X25519 public keys with no
signature anywhere (``docs/spec/03-algorithms.md`` section 2 step 8), so an attacker who
sits between client and server is simply *believed* by both ends.

How the attack works here
-------------------------
The attacker is a proxy that terminates both sides, exactly like a real transparent proxy:

- towards the **client** it runs a server-role ``Connection`` (and therefore its own
  ``Handshake``), so the client finishes a handshake believing it talks to the server;
- towards the **server** it runs a client-role ``Connection`` with a second ``Handshake``,
  so the server finishes a handshake believing it talks to the client.

Because nothing is signed or pinned, neither end can tell that the public key it received
belongs to the attacker. Application data then arrives at the proxy in **plaintext**, is
copied into the other connection (which re-seals it with a completely different key set)
and is passed on. The proxy can read everything, which is what this demo prints.

The encryption itself is not broken: the client's keys and the server's keys are different
sets (`client.send_key != server.recv_key`), which is the proof that there are two sessions
with an attacker in the middle. The fix is authentication (D-W6-01, Ed25519 pinning); until
that task is done, the pinned-client half of the E5 test is skipped.

A note on why the proxy is not a packet rewriter: the server's ServerHello travels sealed
under keys derived from the client public key, and the salt includes the server public key
that is only inside that sealed packet. An attacker that only rewrites packets therefore
cannot derive those keys; it has to terminate the handshake, which is what this proxy does.

Run it::

    python tools/apps/mitm_demo.py                 # transcript for one seeded run
    python tools/apps/mitm_demo.py --seed 7 --quiet
"""
from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from quiclite.core.connection import Connection  # noqa: E402
from quiclite.core.interfaces import Config, StreamData  # noqa: E402
from quiclite.wire.frames import CryptoFrame, decode_frames  # noqa: E402
from quiclite.wire.header import FLAG_HANDSHAKE, decode_packet  # noqa: E402
from tools.sim import runner as sim_runner  # noqa: E402
from tools.sim.clock import Scheduler  # noqa: E402
from tools.sim.link import SimLink  # noqa: E402
from tools.sim.scenario import _TimerNudge  # noqa: E402

MARKER = b"SECRET-MARKER-do-not-leak"
DELAY = 0.025  # one-way link delay, as in the other simulator tests
MAX_TIME = 60.0
PUB_LEN = 32


@dataclass(frozen=True)
class MitmResult:
    """Everything the test and the transcript need from one attack run."""

    transcript: tuple[str, ...]
    attacker_saw: bytes
    server_got: bytes
    client_got: bytes
    completed: bool
    elapsed_s: float
    client_send_key: bytes
    server_recv_key: bytes
    proxy_server_key: bytes  # the key the client's session uses towards the proxy
    proxy_client_key: bytes  # the key the proxy's session uses towards the server
    client_hello_pub: bytes  # public key in the real client's ClientHello
    proxy_hello_pub: bytes  # public key the proxy put in front of the server

    @property
    def two_sessions(self) -> bool:
        """True when client and server really ended up with different key sets."""
        return self.client_send_key != self.server_recv_key

    @property
    def server_saw_attacker_key(self) -> bool:
        """True when the server was given the proxy's key instead of the client's."""
        return bool(self.client_hello_pub) and self.client_hello_pub != self.proxy_hello_pub


def _capture_hello(sink: dict[str, bytes], name: str) -> Any:
    """A link filter that records the public key of the first ClientHello it sees."""

    def capture(data: bytes, _now: float) -> bytes:
        header, body = decode_packet(data)
        if header.flags == FLAG_HANDSHAKE and name not in sink:
            for frame in decode_frames(body):
                if isinstance(frame, CryptoFrame) and len(frame.data) == 1 + PUB_LEN:
                    sink[name] = bytes(frame.data[1:])
                    break
        return data

    return capture


def _fingerprint(key: bytes) -> str:
    """First six bytes of a key, enough to compare two keys in a transcript."""
    return key[:6].hex()


def run_mitm(seed: int = 42, marker: bytes = MARKER, max_time: float = MAX_TIME) -> MitmResult:
    """Run one attack: real client -> proxy -> real server, and the reply back."""
    scheduler = Scheduler()
    config = Config()
    real_client = _TimerNudge(Connection(True, config, random.Random(seed * 10 + 1), 0.0))
    proxy_server = _TimerNudge(Connection(False, config, random.Random(seed * 10 + 2), 0.0))
    proxy_client = _TimerNudge(Connection(True, config, random.Random(seed * 10 + 3), 0.0))
    real_server = _TimerNudge(Connection(False, config, random.Random(seed * 10 + 4), 0.0))

    def link(rng_seed: int) -> SimLink:
        return SimLink(scheduler, random.Random(rng_seed), lambda data: None, delay=DELAY)

    to_proxy = link(seed * 10 + 5)  # client  -> proxy (server side)
    from_proxy = link(seed * 10 + 6)  # proxy   -> client
    to_server = link(seed * 10 + 7)  # proxy   -> server (client side)
    from_server = link(seed * 10 + 8)  # server  -> proxy
    to_proxy.deliver = lambda data: proxy_server.receive_datagram(data, scheduler.now)
    from_proxy.deliver = lambda data: real_client.receive_datagram(data, scheduler.now)
    to_server.deliver = lambda data: real_server.receive_datagram(data, scheduler.now)
    from_server.deliver = lambda data: proxy_client.receive_datagram(data, scheduler.now)

    hellos: dict[str, bytes] = {}
    to_proxy.filters.append(_capture_hello(hellos, "client"))
    to_server.filters.append(_capture_hello(hellos, "proxy"))

    # The application: the real client sends the marker, the real server answers it.
    client_stream = real_client.conn.open_stream()
    real_client.conn.send(client_stream, marker, fin=True)

    attacker_saw = bytearray()
    server_got = bytearray()
    client_got = bytearray()
    state: dict[str, bool] = {"server_fin": False, "client_fin": False}
    upstream: dict[str, int] = {}  # proxy stream id towards the server, per client stream

    def drain_proxy_server() -> None:
        """Events of the proxy's server-side connection: the plaintext the attacker reads."""
        while (event := proxy_server.next_event()) is not None:
            if not isinstance(event, StreamData):
                continue
            attacker_saw.extend(event.data)
            upstream.setdefault(str(event.stream_id), proxy_client.conn.open_stream())
            proxy_client.conn.send(upstream[str(event.stream_id)], event.data, fin=event.fin)

    def drain_proxy_client() -> None:
        """Events of the proxy's client-side connection: the reply, copied back to the client."""
        while (event := proxy_client.next_event()) is not None:
            if not isinstance(event, StreamData):
                continue
            back = int(next(key for key, value in upstream.items() if value == event.stream_id))
            proxy_server.conn.send(back, event.data, fin=event.fin)

    def drain_server() -> None:
        """The real server: it receives the marker and answers on the same stream."""
        while (event := real_server.next_event()) is not None:
            if not isinstance(event, StreamData):
                continue
            server_got.extend(event.data)
            if event.fin:
                state["server_fin"] = True
                real_server.conn.send(
                    event.stream_id, b"ROGER-" + str(len(event.data)).encode(), fin=True
                )

    def drain_client() -> None:
        """The real client: it receives the server's answer through the attacker."""
        while (event := real_client.next_event()) is not None:
            if isinstance(event, StreamData):
                client_got.extend(event.data)
                if event.fin:
                    state["client_fin"] = True

    hops = [
        (real_client, to_proxy),
        (proxy_server, from_proxy),
        (proxy_client, to_server),
        (real_server, from_server),
    ]

    def step(now: float) -> None:
        for endpoint, link_out in hops:
            for datagram in endpoint.datagrams_to_send(now):
                link_out.send(datagram, now)
        drain_proxy_server()
        drain_proxy_client()
        drain_server()
        drain_client()

    def done() -> bool:
        return state["server_fin"] and state["client_fin"]

    old_watchdog = sim_runner.WATCHDOG_LIMIT
    sim_runner.WATCHDOG_LIMIT = 1_000_000
    completed = False
    same_time_steps = 0
    try:
        while True:
            now = scheduler.now
            step(now)
            if done():
                completed = True
                break
            if now > max_time:
                break
            scheduled = scheduler.peek()
            deadlines = [endpoint.next_timeout() for endpoint, _ in hops]
            candidates = [item for item in (scheduled, *deadlines) if item is not None]
            if not candidates:
                break
            next_time = max(now, min(candidates))
            if scheduled is not None and scheduled <= next_time:
                scheduler.pop_next()  # a datagram arrival is due
            else:
                def fire(time: float = next_time, due: list[float | None] = deadlines) -> None:
                    for (endpoint, _), deadline in zip(hops, due, strict=True):
                        if deadline is not None and deadline <= time:
                            endpoint.handle_timeout(time)

                scheduler.at(next_time, fire)
                scheduler.pop_next()
            if scheduler.now > now:
                same_time_steps = 0
            else:
                same_time_steps += 1
                if same_time_steps >= sim_runner.WATCHDOG_LIMIT:
                    raise RuntimeError("busy loop in the MITM demo")
    finally:
        sim_runner.WATCHDOG_LIMIT = old_watchdog

    client_keys = real_client.conn.handshake.keys
    server_keys = real_server.conn.handshake.keys
    proxy_server_keys = proxy_server.conn.handshake.keys
    proxy_client_keys = proxy_client.conn.handshake.keys
    for name, keys in (
        ("client", client_keys),
        ("server", server_keys),
        ("proxy_server", proxy_server_keys),
        ("proxy_client", proxy_client_keys),
    ):
        if keys is None:
            raise RuntimeError(f"the {name} side never finished its handshake")

    transcript = _build_transcript(
        seed=seed,
        marker=marker,
        attacker_saw=bytes(attacker_saw),
        server_got=bytes(server_got),
        client_got=bytes(client_got),
        client_send_key=client_keys.send_key,
        server_recv_key=server_keys.recv_key,
        proxy_server_key=proxy_server_keys.recv_key,
        proxy_client_key=proxy_client_keys.send_key,
        client_hello_pub=hellos.get("client", b""),
        proxy_hello_pub=hellos.get("proxy", b""),
        completed=completed,
        elapsed_s=scheduler.now,
    )
    return MitmResult(
        transcript=tuple(transcript),
        attacker_saw=bytes(attacker_saw),
        server_got=bytes(server_got),
        client_got=bytes(client_got),
        completed=completed,
        elapsed_s=scheduler.now,
        client_send_key=client_keys.send_key,
        server_recv_key=server_keys.recv_key,
        proxy_server_key=proxy_server_keys.recv_key,
        proxy_client_key=proxy_client_keys.send_key,
        client_hello_pub=hellos.get("client", b""),
        proxy_hello_pub=hellos.get("proxy", b""),
    )


def _text(data: bytes) -> str:
    """Show bytes as text when they are printable, as hex otherwise."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data.hex()
    return text if text.isprintable() else data.hex()


def _build_transcript(
    *,
    seed: int,
    marker: bytes,
    attacker_saw: bytes,
    server_got: bytes,
    client_got: bytes,
    client_send_key: bytes,
    server_recv_key: bytes,
    proxy_server_key: bytes,
    proxy_client_key: bytes,
    client_hello_pub: bytes,
    proxy_hello_pub: bytes,
    completed: bool,
    elapsed_s: float,
) -> list[str]:
    """Write the short transcript a human can read out during the presentation."""
    lines = [
        f"E5 man in the middle, simulator, seed {seed}, {elapsed_s:.3f} virtual seconds",
        f"1. the client sends a ClientHello with public key {_fingerprint(client_hello_pub)}",
        "2. the proxy keeps that handshake for itself and starts its own with the server,",
        f"   so the server is given public key {_fingerprint(proxy_hello_pub)} instead",
        f"3. the client finishes a handshake: its send key is {_fingerprint(client_send_key)}",
        f"   the server finishes another one: its receive key is {_fingerprint(server_recv_key)}",
        (
            "   -> two different sessions, an attacker in the middle"
            if client_send_key != server_recv_key
            else "   -> SAME key set: the attack did not work"
        ),
        f"   the proxy holds both: {_fingerprint(proxy_server_key)} towards the client, "
        f"{_fingerprint(proxy_client_key)} towards the server",
        f"4. the client writes {len(marker)} bytes: {_text(marker)}",
        f"5. the attacker reads them in plaintext: {_text(attacker_saw)}",
        f"6. the proxy re-seals them towards the real server, which received "
        f"{len(server_got)} bytes: {_text(server_got)}",
        f"7. the server answers {_text(client_got)}, the client accepts it through the attacker",
        (
            "verdict: UNPINNED handshake -> the attack succeeds; nothing is signed, so neither "
            "end can tell who it is talking to. Fixed by authentication (D-W6-01)."
            if client_send_key != server_recv_key and attacker_saw == marker
            else "verdict: the attack did NOT work - investigate before believing it"
        ),
        f"   completed={completed}",
    ]
    return lines


def main(argv: list[str] | None = None) -> int:
    """Run one attack and print the transcript."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    parser.add_argument("--marker", default=MARKER.decode(), help="marker text to send")
    parser.add_argument("--max-time", type=float, default=MAX_TIME,
                        help=f"virtual seconds before giving up (default {MAX_TIME:g})")
    parser.add_argument("--quiet", action="store_true", help="print only the verdict")
    args = parser.parse_args(argv)

    result = run_mitm(seed=args.seed, marker=args.marker.encode(), max_time=args.max_time)
    if args.quiet:
        print("attack succeeded" if result.attacker_saw == args.marker.encode() else "no attack")
    else:
        for line in result.transcript:
            print(line)
    ok = result.completed and result.attacker_saw == args.marker.encode() and result.two_sessions
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
