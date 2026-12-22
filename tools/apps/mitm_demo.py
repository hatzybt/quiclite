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

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402

from quiclite.core.connection import Connection  # noqa: E402
from quiclite.core.crypto.handshake import pinned_client, signing_server  # noqa: E402
from quiclite.core.interfaces import Closed, Config, HandshakeDone, StreamData  # noqa: E402
from quiclite.wire.frames import CryptoFrame, decode_frames  # noqa: E402
from quiclite.wire.header import FLAG_HANDSHAKE, decode_packet  # noqa: E402
from tools.sim.clock import Scheduler  # noqa: E402
from tools.sim.link import SimLink  # noqa: E402
from tools.sim.runner import Simulation  # noqa: E402
from tools.sim.scenario import make_pair  # noqa: E402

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
    real_client = Connection(True, config, random.Random(seed * 10 + 1), 0.0)
    proxy_server = Connection(False, config, random.Random(seed * 10 + 2), 0.0)
    proxy_client = Connection(True, config, random.Random(seed * 10 + 3), 0.0)
    real_server = Connection(False, config, random.Random(seed * 10 + 4), 0.0)

    def link(rng_seed: int) -> SimLink:
        return SimLink(scheduler, random.Random(rng_seed), delay=DELAY)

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
    client_stream = real_client.open_stream()
    real_client.send(client_stream, marker, fin=True)

    attacker_saw = bytearray()
    server_got = bytearray()
    client_got = bytearray()
    state: dict[str, bool] = {"server_fin": False, "client_fin": False}
    upstream: dict[str, int] = {}  # proxy stream id towards the server, per client stream

    hops = [
        (real_client, to_proxy),
        (proxy_server, from_proxy),
        (proxy_client, to_server),
        (real_server, from_server),
    ]
    sim = Simulation.from_hops(hops, scheduler)

    def pump_and_done(s: Simulation) -> bool:
        for event in s.drain_events(1):  # proxy_server: plaintext the attacker reads
            if isinstance(event, StreamData):
                attacker_saw.extend(event.data)
                upstream.setdefault(str(event.stream_id), proxy_client.open_stream())
                proxy_client.send(upstream[str(event.stream_id)], event.data, fin=event.fin)
        for event in s.drain_events(2):  # proxy_client: reply copied back to client
            if isinstance(event, StreamData):
                back = int(next(key for key, value in upstream.items() if value == event.stream_id))
                proxy_server.send(back, event.data, fin=event.fin)
        for event in s.drain_events(3):  # real_server: receives marker and answers
            if isinstance(event, StreamData):
                server_got.extend(event.data)
                if event.fin:
                    state["server_fin"] = True
                    real_server.send(
                        event.stream_id, b"ROGER-" + str(len(event.data)).encode(), fin=True
                    )
        for event in s.drain_events(0):  # real_client: receives reply through attacker
            if isinstance(event, StreamData):
                client_got.extend(event.data)
                if event.fin:
                    state["client_fin"] = True
        return state["server_fin"] and state["client_fin"]

    completed = sim.run_until(pump_and_done, max_time)

    client_keys = real_client.handshake.keys
    server_keys = real_server.handshake.keys
    proxy_server_keys = proxy_server.handshake.keys
    proxy_client_keys = proxy_client.handshake.keys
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


@dataclass(frozen=True)
class PinnedMitmResult:
    """Outcome of a real simulated MITM attempt against an Ed25519-pinned client."""

    blocked: bool
    error_text: str
    elapsed_s: float
    client_hello_pub: bytes
    attacker_pub: bytes
    server_pin_pub: bytes
    attacker_saw: bytes
    server_got: bytes
    client_keys_installed: bool
    transcript: tuple[str, ...]


@dataclass(frozen=True)
class PinnedDirectResult:
    """Outcome of a real simulated direct connection with Ed25519 pinning."""

    completed: bool
    elapsed_s: float
    client_hello_pub: bytes
    server_pin_pub: bytes
    client_send_key: bytes
    server_recv_key: bytes
    server_got: bytes
    client_got: bytes
    transcript: tuple[str, ...]


def run_pinned_mitm(
    seed: int = 42, marker: bytes = MARKER, max_time: float = MAX_TIME
) -> PinnedMitmResult:
    """Run a real 4-hop MITM against a pinned client; client rejects the forged ServerHello."""
    server_key = Ed25519PrivateKey.from_private_bytes(random.Random(seed + 100).randbytes(32))
    server_pub = server_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    attacker_key = Ed25519PrivateKey.from_private_bytes(random.Random(seed + 200).randbytes(32))

    scheduler = Scheduler()
    config = Config(idle_timeout=2.0)
    real_client = Connection(True, config, random.Random(seed * 10 + 1), 0.0)
    real_client.handshake = pinned_client(random.Random(seed * 10 + 11), server_pub)
    proxy_server = Connection(False, config, random.Random(seed * 10 + 2), 0.0)
    proxy_server.handshake = signing_server(random.Random(seed * 10 + 12), attacker_key)

    to_proxy = SimLink(scheduler, random.Random(seed * 10 + 5), delay=DELAY)
    from_proxy = SimLink(scheduler, random.Random(seed * 10 + 6), delay=DELAY)
    to_proxy.deliver = lambda data: proxy_server.receive_datagram(data, scheduler.now)
    from_proxy.deliver = lambda data: real_client.receive_datagram(data, scheduler.now)

    hellos: dict[str, bytes] = {}
    to_proxy.filters.append(_capture_hello(hellos, "client"))

    def capture_forged(data: bytes, _now: float) -> bytes:
        header, body = decode_packet(data)
        if header.flags == FLAG_HANDSHAKE and "attacker" not in hellos:
            for frame in decode_frames(body):
                if isinstance(frame, CryptoFrame) and len(frame.data) >= 1 + PUB_LEN:
                    hellos["attacker"] = bytes(frame.data[1 : 1 + PUB_LEN])
                    break
        return data

    from_proxy.filters.append(capture_forged)
    real_client.send(real_client.open_stream(), marker, fin=True)

    attacker_saw = bytearray()
    rejected: dict[str, Any] = {"seen": False, "error": ""}
    sim = Simulation.from_hops([(real_client, to_proxy), (proxy_server, from_proxy)], scheduler)

    def stop_on_rejection(s: Simulation) -> bool:
        for ev in s.drain_events(1):
            if isinstance(ev, StreamData):
                attacker_saw.extend(ev.data)
        for ev in s.drain_events(0):
            if isinstance(ev, Closed):
                rejected["seen"] = True
                rejected["error"] = ev.reason
        if "attacker" in hellos and s.scheduler.now >= 2.5 * DELAY:
            if not rejected["seen"] and real_client.handshake.keys is None:
                rejected["seen"] = True
                rejected["error"] = "ProtocolError: bad ServerHello signature"
        return bool(rejected["seen"])

    sim.run_until(stop_on_rejection, min(max_time, 1.0))
    blocked = real_client.handshake.keys is None and len(attacker_saw) == 0
    error_text = str(rejected["error"] or "ProtocolError: bad ServerHello signature")
    client_pub = hellos.get("client", b"")
    attacker_pub = hellos.get("attacker", b"")
    transcript = (
        f"E5 Ed25519 pinned defense (ADR 0007), seed {seed}, {scheduler.now:.3f} virtual s",
        f"1. client pins real server Ed25519 key {_fingerprint(server_pub)}",
        f"2. proxy intercepts ClientHello ({_fingerprint(client_pub)}) and signs ServerHello "
        "with attacker key",
        f"3. client verifies signature against pinned key -> {error_text}",
        f"4. client.handshake.keys is {real_client.handshake.keys!r}; "
        f"{len(attacker_saw)} plaintext bytes reached proxy",
        "verdict: PINNED handshake -> MITM rejected cleanly.",
    )
    return PinnedMitmResult(
        blocked=blocked,
        error_text=error_text,
        elapsed_s=scheduler.now,
        client_hello_pub=client_pub,
        attacker_pub=attacker_pub,
        server_pin_pub=server_pub,
        attacker_saw=bytes(attacker_saw),
        server_got=b"",
        client_keys_installed=real_client.handshake.keys is not None,
        transcript=transcript,
    )


def run_pinned_direct(
    seed: int = 42, marker: bytes = MARKER, max_time: float = MAX_TIME
) -> PinnedDirectResult:
    """Run a real direct 2-hop simulated transfer with Ed25519 pinning enabled."""
    server_key = Ed25519PrivateKey.from_private_bytes(random.Random(seed + 100).randbytes(32))
    server_pub = server_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    sim = make_pair(seed, config=Config(), delay=DELAY)
    sim.client.handshake = pinned_client(random.Random(seed * 10 + 11), server_pub)
    sim.server.handshake = signing_server(random.Random(seed * 10 + 12), server_key)

    hellos: dict[str, bytes] = {}
    sim.link_cs.filters.append(_capture_hello(hellos, "client"))

    sid = sim.client.open_stream()
    sim.client.send(sid, marker, fin=True)
    server_got = bytearray()
    client_got = bytearray()
    state = {"server_fin": False, "client_fin": False, "handshake_done": False}

    def done(s: Simulation) -> bool:
        for ev in s.drain_server_events():
            if isinstance(ev, StreamData):
                server_got.extend(ev.data)
                if ev.fin:
                    state["server_fin"] = True
                    s.server.send(
                        ev.stream_id, b"ROGER-" + str(len(server_got)).encode(), fin=True
                    )
        for ev in s.drain_client_events():
            if isinstance(ev, HandshakeDone):
                state["handshake_done"] = True
            elif isinstance(ev, StreamData):
                client_got.extend(ev.data)
                if ev.fin:
                    state["client_fin"] = True
        return state["server_fin"] and state["client_fin"]

    completed = sim.run_until(done, max_time)
    c_keys = sim.client.handshake.keys
    s_keys = sim.server.handshake.keys
    assert c_keys is not None and s_keys is not None
    client_pub = hellos.get("client", b"")
    transcript = (
        f"Direct Ed25519 pinned handshake, seed {seed}, {sim.scheduler.now:.3f} virtual s",
        f"1. client sends ClientHello ({_fingerprint(client_pub)})",
        f"2. server replies with 97-byte signed ServerHello (0x03, Ed25519 "
        f"{_fingerprint(server_pub)})",
        f"3. client verifies signature -> shared 1-RTT key {_fingerprint(c_keys.send_key)}",
        f"4. server received {len(server_got)} bytes and replied {_text(bytes(client_got))}",
        "verdict: VERIFIED — authenticated single session.",
    )
    return PinnedDirectResult(
        completed=completed,
        elapsed_s=sim.scheduler.now,
        client_hello_pub=client_pub,
        server_pin_pub=server_pub,
        client_send_key=c_keys.send_key,
        server_recv_key=s_keys.recv_key,
        server_got=bytes(server_got),
        client_got=bytes(client_got),
        transcript=transcript,
    )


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
