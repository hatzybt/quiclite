# Role A - Tech lead: wire/, core/connection.py, interfaces, repo, gates

Owns: `src/quiclite/wire/`, `core/connection.py`, `core/interfaces.py`, `core/ack_tracker.py`, `docs/spec/`, `docs/adr/`, `tests/unit/wire/`, repo root files (pyproject, Makefile, CODEOWNERS), the weekly gates.
Reviewer of A's work: C. Task text style: read `Files:` (only those), `Read:` (only those), do `Steps:`, prove `Done when:`.

## Week 1 - Foundations

### A-W1-01 - Project config files
Depends on: none
Files: pyproject.toml, Makefile, .gitignore, docs/manual/00-environment.md
Read: docs/agent/03-coding-rules.md
Steps:
1. Create pyproject.toml: project name quiclite, version 0.1.0, requires-python ">=3.10", dependency "cryptography>=42"; optional dependency groups dev = [pytest, pytest-timeout, hypothesis, ruff, mypy], bench = [matplotlib], demo = [rich]; build-system setuptools>=68 with src layout (tool.setuptools.packages.find where = ["src"]).
2. In pyproject.toml add: [tool.pytest.ini_options] pythonpath = ["src", "."], testpaths = ["tests"], addopts = "--import-mode=importlib -q", timeout = 120. [tool.ruff] line-length = 100, target-version = "py310"; [tool.ruff.lint] select = ["E","F","I","B","UP"]. [tool.mypy] python_version = "3.10", strict = true, mypy_path = "src", files = ["src/quiclite/wire", "src/quiclite/core"].
3. Create Makefile (recipe lines start with a TAB). Targets: setup = python -m pip install -e ".[dev,bench,demo]"; lint = ruff check .; types = mypy; imports = python tools/check_imports.py; test = pytest; check = lint types imports test (run in that order); bench = python bench/run.py; soak = python tools/soak.py --seeds 1000.
4. Create .gitignore: .venv/, __pycache__/, *.egg-info/, .mypy_cache/, .ruff_cache/, .pytest_cache/, progress/.current
5. Create the virtual environment and install: `python -m venv .venv`, activate it, `make setup`. Log the output of `python --version` and `pip list`.
6. Write docs/manual/00-environment.md: OS tested, Python version, every command from step 5 in order, how to run `make check`, a note that Windows users use WSL2.
Done when: `python scripts/agentkit.py run -- make setup` exits 0, and `python scripts/agentkit.py run -- python -c "import cryptography, pytest, hypothesis; print('ok')"` exits 0.

### A-W1-02 - Package tree and stub files
Depends on: A-W1-01
Files: every file listed in step 1 (nothing else)
Read: docs/spec/02-contracts.md
Steps:
1. Create these files. Empty `__init__.py` files are empty. For a file that has a code block in docs/spec/02-contracts.md (marked `# FILE: <path>`), copy that block EXACTLY (without the `# FILE:` line). For other files write only a one-line module docstring plus `from __future__ import annotations`.
   - src/quiclite/__init__.py, src/quiclite/wire/__init__.py, src/quiclite/core/__init__.py, src/quiclite/io/__init__.py (all empty)
   - wire: errors.py, varint.py, header.py, frames.py (contract blocks)
   - core: interfaces.py, connection.py, ack_tracker.py (contract blocks)
   - core/streams: __init__.py and manager.py (contract blocks); send_stream.py, recv_stream.py (docstring only)
   - core/recovery: __init__.py and loss.py (contract blocks); rtt.py, sent_packets.py, newreno.py (docstring only)
   - core/crypto: __init__.py, aead.py, keys.py, handshake.py (contract blocks)
   - io: endpoint.py, api.py, clock.py (docstring only)
   - tools/__init__.py, tools/lossy_proxy.py, tools/sim/__init__.py, tools/sim/clock.py, tools/sim/link.py, tools/sim/runner.py, tools/apps/__init__.py, tools/tcp_baseline/__init__.py (docstring only), tools/netem/README.md (one line: "netem scripts go here")
   - bench/run.py and bench/plot.py: each has a docstring, `def main() -> None: raise NotImplementedError` and `if __name__ == "__main__": main()`; bench/scenarios/.gitkeep, bench/results/.gitkeep
   - tests/unit/wire/.gitkeep, tests/unit/streams/.gitkeep, tests/unit/recovery/.gitkeep, tests/unit/crypto/.gitkeep, tests/sim/.gitkeep, tests/e2e/.gitkeep
2. Check that every module imports: `python -c "import pkgutil, quiclite; [__import__(m.name) for m in pkgutil.walk_packages(quiclite.__path__, 'quiclite.')]; print('all imports ok')"`
3. Run `make lint` and `make types`. Fix only problems in the files you just created.
4. Tell the human to tell B, C, D, E that stubs are pushed (log it).
Done when: step 2 prints `all imports ok` (run it with `run --`), and `make lint` and `make types` exit 0.

### A-W1-03 - CI workflow and the import-check script
Depends on: A-W1-02
Files: tools/check_imports.py, tests/unit/test_check_imports.py, .github/workflows/ci.yml
Read: docs/agent/03-coding-rules.md (Sans-I/O rule)
Steps:
1. Write tools/check_imports.py. Usage `python tools/check_imports.py [dir ...]`; default dirs are src/quiclite/wire and src/quiclite/core. Parse every .py file with the `ast` module. For each `import X` and `from X import ...`, take the top-level module name. If it is one of socket, asyncio, time, random print `<path>:<line>: forbidden import <name>` and finally exit 1; otherwise print `imports ok` and exit 0.
2. Write tests/unit/test_check_imports.py with 3 tests using pytest `tmp_path`: a clean file passes; a file with `import time` fails; a file with `from random import Random` fails. Call the script with `subprocess.run([sys.executable, "tools/check_imports.py", str(tmp_path)])`.
3. Write .github/workflows/ci.yml: runs on push and pull_request; matrix python-version ["3.10", "3.12"]; steps checkout, setup-python, `pip install -e ".[dev]"`, then `make lint`, `make types`, `make imports`, `make test`.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_check_imports.py` exits 0 and `python scripts/agentkit.py run -- make imports` exits 0.

### A-W1-04 - CODEOWNERS and team setup (human steps inside)
Depends on: A-W1-01
Human: yes
Files: CODEOWNERS, docs/manual/01-team-setup.md
Read: docs/spec/00-original-plan.md (section "Roles, ownership and contracts")
Steps:
1. Write CODEOWNERS with the placeholder handles @HANDLE_A ... @HANDLE_E. One line per path: /src/quiclite/wire/ and /src/quiclite/core/connection.py and /src/quiclite/core/interfaces.py and /src/quiclite/core/ack_tracker.py and /tests/unit/wire/ and /docs/ and the root files (/pyproject.toml, /Makefile, /CODEOWNERS) -> A; /src/quiclite/core/streams/ and /tests/unit/streams/ -> B; /src/quiclite/core/recovery/ and /tests/unit/recovery/ -> C; /src/quiclite/core/crypto/ and /src/quiclite/io/ and /tests/unit/crypto/ -> D; /tools/ and /tests/sim/ and /tests/e2e/ and /bench/ and /.github/ -> E.
2. Write docs/manual/01-team-setup.md with the human steps: replace each @HANDLE_X with the real GitHub username; in GitHub open Settings, Branches, add a rule for `main`: require a pull request with 1 approval, require status checks (the CI job) to pass, require review from Code Owners. Also the reviewer table: A is reviewed by C, B by A, C by B, D by E, E by D.
3. STOP and tell the human: "CODEOWNERS has placeholder handles; follow docs/manual/01-team-setup.md steps 1-3".
Done when: `python scripts/agentkit.py run -- test -f CODEOWNERS` exits 0 and `python scripts/agentkit.py run -- test -f docs/manual/01-team-setup.md` exits 0.

### A-W1-05 - errors.py check and package exports
Depends on: A-W1-02
Files: src/quiclite/wire/errors.py, tests/unit/wire/test_errors.py
Read: docs/spec/02-contracts.md (wire/errors.py)
Steps:
1. Open wire/errors.py (copied in A-W1-02). Confirm it matches the contract exactly. Do not change names.
2. Write tests/unit/wire/test_errors.py: DecodeError, AuthError, ProtocolError and ReceiveWindowExceeded are all subclasses of QuicLiteError; ERR_* constants have the values in docs/spec/01-wire-format.md section 7.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/wire/test_errors.py` exits 0.

### A-W1-06 - Varint codec
Depends on: A-W1-05
Files: src/quiclite/wire/varint.py, tests/unit/wire/test_varint.py
Read: docs/spec/01-wire-format.md (section 2)
Steps:
1. Write the tests first: the 7 known answers in section 2 (encode and decode); round trip for 0, 63, 64, 16383, 16384, 2**30 - 1, 2**30, 2**62 - 1; `encode_varint(-1)` and `encode_varint(2**62)` raise ValueError; decoding truncated bytes (for example b"\x40") raises DecodeError; `decode_varint(b"\x00\x05", 1)` returns (5, 2); varint_size matches len(encode_varint(n)).
2. Run the tests and watch them fail (log it).
3. Implement encode_varint, decode_varint, varint_size in varint.py.
4. Run the tests until they pass.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/wire/test_varint.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### A-W1-07 - Header and packet codec
Depends on: A-W1-06
Files: src/quiclite/wire/header.py, tests/unit/wire/test_header.py
Read: docs/spec/01-wire-format.md (section 3)
Steps:
1. Write tests: encode_header gives exactly 17 bytes; layout is flags, 8-byte cid, 8-byte big-endian pn; round trip with decode_packet(encode_packet(h, b"abc")) returns (h, b"abc"); a packet shorter than 17 bytes raises DecodeError; flags 0x00, 0x03, 0xff raise DecodeError; pn 2**64 - 1 round trips; encode_header with a cid that is not 8 bytes raises ValueError; pn out of range raises ValueError.
2. Implement encode_header, encode_packet, decode_packet in header.py (use int.to_bytes and int.from_bytes with "big").
3. Run the tests until they pass.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/wire/test_header.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### A-W1-08 - Frame encoders
Depends on: A-W1-07
Files: src/quiclite/wire/frames.py, tests/unit/wire/test_frames_encode.py
Read: docs/spec/01-wire-format.md (section 5)
Steps:
1. Write tests with exact expected bytes: PingFrame -> b"\x01"; PaddingFrame(3) -> b"\x00\x00\x00"; StreamFrame(4, 0, b"hi") -> 08 04 00 02 'h' 'i'; same with fin=True starts with 09; CryptoFrame(0, b"x") -> 06 00 01 'x'; CloseFrame(2, "no") -> 1c 02 02 'n' 'o'; AckFrame(5, 100, ((3, 5), (0, 1))) -> 02 05 40 64 02 03 05 00 01 (100 needs the 2-byte varint form: prefix 0x40 then 0x64; one byte holds at most 63); AckFrame(5, 5, ((3, 5), (0, 1))) -> 02 05 05 02 03 05 00 01 (a one-byte delay). Also encoded_size(frame) == len(encode_frame(frame)); is_ack_eliciting is True only for STREAM, CRYPTO, PING.
2. Implement encode_frame, encoded_size, is_ack_eliciting. For AckFrame raise ValueError if the ranges break the rules in section 5 (this protects the encoder).
3. Run the tests until they pass.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/wire/test_frames_encode.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### A-W1-09 - Frame decoder
Depends on: A-W1-08
Files: src/quiclite/wire/frames.py, tests/unit/wire/test_frames_decode.py
Read: docs/spec/01-wire-format.md (section 5)
Steps:
1. Write tests: decode_frames(encode_frames(list)) round trips every frame type; a run of 5 zero bytes decodes to ONE PaddingFrame(5); two frames back to back decode in order; unknown type byte 0x7f raises DecodeError; truncated STREAM frame (length says 10 but 3 bytes left) raises DecodeError; ACK with count 0, count 65, start > end, wrong order, or ranges[0].end != largest raises DecodeError; CloseFrame with invalid UTF-8 reason decodes without error.
2. Implement decode_frames in frames.py using decode_varint. Never index past the end of the buffer.
3. Run the tests until they pass.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/wire` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### A-W1-10 - Codec fuzz tests (R1)
Depends on: A-W1-09
Files: tests/unit/wire/test_codec_fuzz_r1.py
Read: docs/spec/04-test-catalog.md (row R1)
Steps:
1. Write a hypothesis strategy that builds random valid frames (stream ids and offsets up to 2**62 - 1, data up to 100 bytes, valid ACK ranges).
2. Test 1: encode then decode a random list of frames returns the same list (padding runs merge: compare after merging adjacent PaddingFrames).
3. Test 2: `decode_frames(random_bytes)` and `decode_packet(random_bytes)` either return a value or raise DecodeError, and nothing else (catch DecodeError only; any other exception fails the test).
4. Test 3: take a valid encoded frame list and cut it at a random position; decoding must return or raise DecodeError.
5. Use `@settings(max_examples=10000, deadline=None)` on test 1 and test 2.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/wire/test_codec_fuzz_r1.py` exits 0.

### A-W1-11 - Freeze the contracts
Depends on: A-W1-10, A-W1-03
Files: tests/unit/test_contracts_frozen.py, docs/spec/FROZEN.md
Read: docs/spec/02-contracts.md (section "Contract-lock table")
Steps:
1. Write tests/unit/test_contracts_frozen.py. For each line of the contract-lock table, use `inspect.signature(Class.method)` and assert the list of parameter names (without `self`) equals the table. Also assert these classes and functions are importable: Connection, StreamManager, Recovery, Handshake, PacketKeys, derive_keys, AckTracker, Config, SentPacket, AckResult, HandshakeDone, StreamData, Closed, and in wire: encode_varint, decode_varint, encode_packet, decode_packet, encode_frame, decode_frames.
2. Write docs/spec/FROZEN.md: today's date, the commit hash (`git rev-parse HEAD`), and the sentence "Signatures are frozen. A change needs an ADR (python scripts/agentkit.py adr) and a message to every caller."
3. Run `make check`. Then create the tag: `git tag contracts-v1` (do not push the tag unless the human says so).
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_contracts_frozen.py` exits 0 and `python scripts/agentkit.py run -- git tag --list contracts-v1` prints contracts-v1.

### A-W1-12 - Connection stub that exchanges PING
Depends on: A-W1-07, A-W1-09
Files: src/quiclite/core/connection.py, tests/unit/test_connection_ping.py
Read: docs/spec/03-algorithms.md (sections 3 and 4 only the parts about HANDSHAKE packets and stats)
Steps:
1. Implement a MINIMAL Connection (no streams, no recovery yet). __init__: remember is_client, config, rng, qlog; `cid = rng.randbytes(8)` for the client, `b"\x00" * 8` until the first packet for the server; `stats` is a dict subclass or defaultdict(int) that returns 0 for unknown keys; pn counter starts at 0.
2. `datagrams_to_send(now)`: the client returns ONE HANDSHAKE packet containing a PingFrame the first time it is called, then `[]`. The server returns one HANDSHAKE packet with a PingFrame after it has received a packet (once), else `[]`.
3. `receive_datagram(data, now)`: decode_packet; on DecodeError count `stats["decode_errors"]`; for a HANDSHAKE packet decode the frames and for each PingFrame do `stats["pings_received"] += 1`. The server copies the cid from the first packet.
4. `next_timeout()` returns None, `handle_timeout(now)` does nothing, `next_event()` returns None, other methods stay `raise NotImplementedError`.
5. Test: create a client and a server with `random.Random(1)`; move the client's datagram into the server and the server's reply back; both have `stats["pings_received"] == 1`. Test garbage bytes -> `stats["decode_errors"] == 1`.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_ping.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W1-99 - Gate G1
Depends on: ALL-WEEK-1
Files: progress/gates/G1.md
Read: docs/spec/05-gates.md (row G1)
Steps:
1. Run each criterion command of G1 with `run --`. Include `make check`.
2. Write progress/gates/G1.md: a table with one row per criterion: command, exit code, PASS or FAIL.
3. All PASS: finish the task normally. Any FAIL: write which role owns each FAIL (by directory in CODEOWNERS), run `python scripts/agentkit.py blocked A-W1-99 "G1 failed: <list>"` and tell the human; owners then use task id `<ROLE>-W1-80` to fix.
Done when: every command in the table of progress/gates/G1.md has exit code 0.

## Week 2 - Reliable plaintext in the simulator

### A-W2-01 - AckTracker
Depends on: A-W1-11
Files: src/quiclite/core/ack_tracker.py, tests/unit/test_ack_tracker.py
Read: docs/spec/02-contracts.md (core/ack_tracker.py), docs/spec/01-wire-format.md (ACK rules)
Steps:
1. Tests first: receiving pns 0,1,2 gives ranges ((0, 2),); receiving 0,1,3,4,7 gives ((7, 7), (3, 4), (0, 1)); is_duplicate(3) is True after receiving 3; out-of-order arrival merges ranges; should_send_ack is True only after an ack-eliciting packet and False after on_ack_sent; build_ack returns None when nothing was received; build_ack keeps at most 16 ranges (newest first); delay_us is (now - arrival time of the largest pn) * 1_000_000 as an int, never negative.
2. Implement AckTracker (keep a sorted list of disjoint ranges; merge neighbours).
3. Run tests until they pass; run `make types`.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_ack_tracker.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### A-W2-02 - Connection receive path (plaintext)
Depends on: A-W2-01, B-W2-03, C-W2-02, D-W2-02
Files: src/quiclite/core/connection.py, tests/unit/test_connection_receive.py
Read: docs/spec/03-algorithms.md (section 4), docs/spec/02-contracts.md (core/connection.py)
Steps:
1. Replace the stub __init__: create `StreamManager(is_client, config)`, `Recovery(config)`, `Handshake(is_client, rng)`, `AckTracker()`, an event queue (collections.deque), `pn` counter, `closed` flag.
2. Implement receive_datagram following section 4, for plaintext mode only (`config.encrypt=False`; sealed packets come in week 3): decode_packet, frames, dedup, then dispatch STREAM, ACK, CRYPTO, PING, CLOSE as in step 6 of section 4. Lost packets from an AckResult: call `streams.on_frames_lost` and re-queue lost CryptoFrames (keep a list `crypto_queue`).
3. Implement next_event (pop from the queue) and fill the queue from `streams.read_ready()` as StreamData events.
4. Tests: feed hand-built datagrams (use wire encoders) for STREAM, CRYPTO, ACK, PING, CLOSE; assert stats, events, duplicates ignored, garbage ignored, a CLOSE frame gives one Closed event and later datagrams are ignored.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_receive.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### A-W2-03 - Connection send path (plaintext) and qlog
Depends on: A-W2-02
Files: src/quiclite/core/connection.py, tests/unit/test_connection_send.py
Read: docs/spec/03-algorithms.md (section 3), docs/spec/02-contracts.md (section qlog)
Steps:
1. Implement `datagrams_to_send(now)` following section 3, plaintext mode: ACK frames, CRYPTO from `crypto_queue` in HANDSHAKE packets, stream frames in ONE_RTT packets only after the handshake is complete, the client's padded first datagram, `recovery.on_packet_sent` for ack-eliciting packets, pn increments, at most 20 packets per call. Skip cwnd gating for now (always allowed); week 4 adds it.
2. Implement open_stream, send, close as thin calls to StreamManager (close queues a CloseFrame as in section 8). Data sent before the handshake completes just waits.
3. If `qlog` is not None emit `packet_sent` and `packet_received` events as in the qlog table (a small private method `_qlog(now, name, data)`).
4. Tests: first client datagram is exactly 1200 bytes; ACK-only packets are not tracked in recovery (`bytes_in_flight` stays 0); a packet never exceeds 1200 bytes with big writes; pn values increase by 1; qlog callback receives `packet_sent` with the keys pn, size, ack_eliciting, frames, stream_ids.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_send.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### A-W2-04 - Wire handshake, streams and recovery together
Depends on: A-W2-03, B-W2-04, C-W2-03, D-W2-02
Files: src/quiclite/core/connection.py, tests/unit/test_connection_pair.py
Read: docs/spec/03-algorithms.md (sections 3, 4, 8)
Steps:
1. Make the client start the handshake on construction (`handshake.start()` frames go to `crypto_queue`). The server answers a ClientHello with the ServerHello (queued CRYPTO). Emit HandshakeDone as in section 4 step 10 (in plaintext mode the server emits it on the first ONE_RTT packet).
2. Route AckResult correctly: acked packets -> `streams.on_frames_acked`; lost packets -> `streams.on_frames_lost` + CRYPTO re-queue.
3. Implement probe sending (section 3 step e): when `recovery.probe_needed`, send two probe packets and clear the flag.
4. Test with a tiny in-test loop (no simulator): move datagrams between a client and a server until both have HandshakeDone; then send b"hello" on a stream and check the server gets StreamData(0, b"hello", False). Use `Config(encrypt=False)`.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_pair.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W2-05 - Timers: next_timeout and handle_timeout
Depends on: A-W2-04
Files: src/quiclite/core/connection.py, tests/unit/test_connection_timers.py
Read: docs/spec/03-algorithms.md (section 8)
Steps:
1. Implement `next_timeout()` (earliest of recovery timeout and idle deadline, None when closed) and `handle_timeout(now)` (idle first; else `recovery.on_timeout(now)` and route the lost packets like acked/lost in A-W2-04).
2. Idle timeout: emit `Closed(ERR_IDLE_TIMEOUT, "idle timeout")` once and close silently.
3. Tests: after the client sends a packet and nothing returns, `next_timeout()` is not None and `handle_timeout` at that time sets `recovery.probe_needed` so the next `datagrams_to_send` returns probe packets; with `Config(idle_timeout=1.0)` an idle connection closes after 1.0 seconds of virtual time and emits Closed once.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_timers.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W2-99 - Gate G2
Depends on: ALL-WEEK-2
Files: progress/gates/G2.md
Read: docs/spec/05-gates.md (row G2)
Steps:
1. Run each G2 criterion command with `run --`. Include `make check`.
2. Write progress/gates/G2.md (table: command, exit code, PASS/FAIL, owner role if FAIL).
3. All PASS: finish. Any FAIL: `python scripts/agentkit.py blocked A-W2-99 "G2 failed: <list>"` and tell the human.
Done when: every command in the table of progress/gates/G2.md has exit code 0.

## Week 3 - Walking skeleton on real UDP

### A-W3-01 - Seal and open packets
Depends on: A-W2-99, D-W1-01
Files: src/quiclite/core/connection.py, tests/unit/test_connection_crypto.py
Read: docs/spec/03-algorithms.md (sections 3 and 4), docs/spec/01-wire-format.md (section 4)
Steps:
1. When the handshake gives `keys`, install them (`qlog` event `key_installed`). With `config.encrypt=True` (the default), ONE_RTT payloads are sealed with `keys.seal(encode_header(header), pn, plaintext_frames)` and received ONE_RTT packets are opened with `keys.open(header_bytes, pn, body)`.
2. `AuthError` -> drop the packet, `stats["auth_failures"] += 1`, qlog `auth_failure`, change nothing else. Sealed packet before keys exist -> drop.
3. Packet budget for sealed packets is 1200 - 17 - 16 bytes of frames.
4. Tests (client and server in a loop, encrypt=True): data arrives; the stream bytes never appear in plaintext in any datagram (search all datagrams for a marker); flipping one bit in a sealed datagram increments auth_failures and the connection still works afterwards; replaying a sealed datagram increments duplicates and does not deliver data twice.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_crypto.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W3-02 - CONNECTION_CLOSE and idle timeout on real data
Depends on: A-W3-01
Files: src/quiclite/core/connection.py, tests/unit/test_connection_close.py
Read: docs/spec/03-algorithms.md (section 8)
Steps:
1. Make `close(code, reason)` send exactly one sealed CLOSE packet on the next `datagrams_to_send`, then ignore everything. A received valid CLOSE emits `Closed(code, reason)` once.
2. A CLOSE that fails authentication must NOT close the connection.
3. Tests: close from the client gives Closed on the server with the same code and reason; two CLOSE packets give one Closed event; datagrams after close change nothing; a forged CLOSE (bit flipped) is ignored.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_close.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W3-99 - Gate G3
Depends on: ALL-WEEK-3
Files: progress/gates/G3.md
Read: docs/spec/05-gates.md (row G3)
Steps:
1. Run each G3 criterion command with `run --`. Include `make check`.
2. Write progress/gates/G3.md (table: command, exit code, PASS/FAIL, owner role if FAIL).
3. All PASS: finish. Any FAIL: `python scripts/agentkit.py blocked A-W3-99 "G3 failed: <list>"` and tell the human. If G3 slips, tell the human the plan says congestion control waits and week 4 goes to integration.
Done when: every command in the table of progress/gates/G3.md has exit code 0.

## Week 4 - Congestion control and first benchmark

### A-W4-01 - Gate sending on the congestion window
Depends on: A-W3-99, C-W4-02
Files: src/quiclite/core/connection.py, tests/unit/test_connection_cwnd.py
Read: docs/spec/03-algorithms.md (section 3 steps d and 5), docs/spec/03-algorithms.md (section 7)
Steps:
1. In `datagrams_to_send`, only add STREAM data when `recovery.can_send(max_datagram_size)`; probes still bypass the window.
2. Emit qlog `metrics` (cwnd, ssthresh, smoothed_rtt, bytes_in_flight) whenever one of them changed after an ACK, a loss or a send.
3. Tests: with a 1 MB write, the first call to datagrams_to_send returns at most 10 packets (initial cwnd 12000 bytes) and stops; after feeding ACKs, more packets are released; a PTO probe is still sent when the window is full.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_cwnd.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W4-02 - Fix integration bugs found by G3 and week 4
Depends on: A-W4-01, E-W3-02
Files: src/quiclite/core/connection.py, tests/unit/test_connection_regressions.py
Read: progress/gates/G3.md, progress/BLOCKERS.md, progress/triage/ (if it exists)
Steps:
1. List the open problems that belong to Connection from G3.md, BLOCKERS.md and the E-role triage notes. If there are none, run `python scripts/agentkit.py run -- pytest tests/sim tests/e2e` and note the result; then write the journal and finish.
2. For each problem: write a failing test in tests/unit/test_connection_regressions.py named `test_regression_<short_name>`, fix the code, re-run. One problem at a time; log each.
Done when: `python scripts/agentkit.py run -- pytest tests/unit tests/sim` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W4-99 - Gate G4
Depends on: ALL-WEEK-4
Files: progress/gates/G4.md
Read: docs/spec/05-gates.md (row G4)
Steps:
1. Run each G4 criterion command with `run --`. Include `make check`.
2. Write progress/gates/G4.md (table: command, exit code, PASS/FAIL, owner role if FAIL).
3. All PASS: finish. Any FAIL: `python scripts/agentkit.py blocked A-W4-99 "G4 failed: <list>"` and tell the human.
Done when: every command in the table of progress/gates/G4.md has exit code 0.

## Week 5 - Hardening

### A-W5-01 - Close during loss and packets after close
Depends on: A-W4-99
Files: src/quiclite/core/connection.py, tests/sim/test_connection_close_edge.py
Read: docs/spec/03-algorithms.md (section 8), docs/spec/04-test-catalog.md (R7)
Steps:
1. Using the simulator (tools/sim, built by E), write tests: close while 20 % of packets are lost still ends with both sides closed or idle-timed-out; packets arriving after close are ignored; a close during the handshake gives a Closed event, never a hang.
2. Run them. If one fails, fix connection.py with the smallest change. Log each fix.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_connection_close_edge.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W5-02 - Handshake retransmit review
Depends on: A-W5-01, D-W4-01
Files: src/quiclite/core/connection.py, tests/sim/test_connection_handshake_retx.py
Read: docs/spec/03-algorithms.md (section 2 step 6, section 3 step e)
Steps:
1. Write simulator tests: lose the first client datagram; lose the ServerHello; lose both once; duplicate the ClientHello. In every case the connection ends with HandshakeDone on both sides.
2. Fix connection.py if needed (probe = resend unacked CRYPTO while the handshake is incomplete; a duplicate ClientHello makes the server resend the ServerHello).
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_connection_handshake_retx.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W5-80 - Oversized probe packets and CRYPTO after the handshake
Depends on: A-W5-02, E-W5-03
Files: src/quiclite/core/connection.py, tests/unit/test_connection_pair.py, docs/spec/03-algorithms.md, docs/adr/0006-*.md
Read: progress/triage/INDEX.md, docs/adr/0005-*.md
Steps:
1. Fix the oversized datagram: `StreamManager.oldest_unacked(max_bytes)` limits the STREAM payload but not the frame header, so a PTO tail probe produced 1208-byte datagrams with `max_datagram_size = 1200` (soak seed 4, t=17.0 s, pn 431; `progress/triage/seed-4.md`). Trim the re-sent range in `Connection._probe_frames` so the ENCODED frame fits the packet budget, and never claim FIN on a trimmed range. Add a regression test that no datagram exceeds `max_datagram_size`.
2. Fix CRYPTO after the handshake: `_route_lost` re-queues lost CRYPTO frames and `_handle_frame` accepts them even when the handshake is complete, so a client kept sending `['CRYPTO']` HANDSHAKE packets past the send gate (soak seed 56, pn 19, t=3.3 s). Clear `crypto_queue` on handshake completion, stop re-queueing lost CRYPTO after it, ignore received CRYPTO after it, and keep CRYPTO inside the packet budget (spec 03 section 3 step 3c).
3. Update `docs/spec/03-algorithms.md` section 3 steps 3a and 3c to match, and write `docs/adr/0006-*.md`.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_pair.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W5-99 - Gate G5
Depends on: ALL-WEEK-5
Files: progress/gates/G5.md
Read: docs/spec/05-gates.md (row G5)
Steps:
1. Run each G5 criterion command with `run --` (the 1000-seed soak can take several minutes; use `--timeout 3600`).
2. Write progress/gates/G5.md (table: command, exit code, PASS/FAIL, owner role if FAIL).
3. All PASS: finish. Any FAIL: `python scripts/agentkit.py blocked A-W5-99 "G5 failed: <list>"` and tell the human.
Done when: every command in the table of progress/gates/G5.md has exit code 0.

## Week 6 - Benchmarks and the HoL proof

### A-W6-01 - qlog completeness
Depends on: A-W5-99
Files: src/quiclite/core/connection.py, tests/unit/test_connection_qlog.py
Read: docs/spec/02-contracts.md (section qlog)
Steps:
1. Check that every event name in the qlog table is emitted by Connection with exactly the listed data keys (`packet_sent`, `packet_received`, `packet_lost`, `metrics`, `stream_data`, `key_installed`, `auth_failure`, `connection_closed`). `packet_lost` comes from AckResult.lost and timeout losses.
2. Write a test that runs a small encrypted transfer with 5 % loss using tools/sim and asserts that every name appears at least once and every event has `t`, `name`, `data`.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_qlog.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### A-W6-02 - Remove hotspots found by profiling
Depends on: A-W6-01
Files: src/quiclite/core/connection.py, src/quiclite/wire/frames.py, src/quiclite/wire/varint.py, docs/report/profile-notes-A.md
Read: docs/report/throughput-ceiling.md
Steps:
1. Profile a 20 MB single-stream transfer in the simulator: `python -m cProfile -o /tmp/a.prof -m pytest tests/sim/test_r3_bulk.py -k bulk` then print the top 15 by cumulative time with `python -c "import pstats; pstats.Stats('/tmp/a.prof').sort_stats('cumtime').print_stats(15)"`. Save the 15 lines in docs/report/profile-notes-A.md.
2. Choose at most 3 hotspots in YOUR files. Make one small optimisation at a time (for example avoid re-encoding frames twice; use `bytearray` joins; cache `varint_size` results for small numbers). After each: run `make test`; if a test fails, undo the change.
3. Record the time before and after in profile-notes-A.md.
Done when: `python scripts/agentkit.py run -- make check` exits 0 and docs/report/profile-notes-A.md contains a before/after time.

### A-W6-99 - Gate G6
Depends on: ALL-WEEK-6
Files: progress/gates/G6.md
Read: docs/spec/05-gates.md (row G6)
Steps:
1. Run each G6 criterion command with `run --` (`make bench` can be slow; use `--timeout 7200`).
2. Write progress/gates/G6.md (table: command, exit code, PASS/FAIL, owner role if FAIL).
3. All PASS: finish. Any FAIL: `python scripts/agentkit.py blocked A-W6-99 "G6 failed: <list>"` and tell the human.
Done when: every command in the table of progress/gates/G6.md has exit code 0.

## Week 7 - Polish

### A-W7-01 - Wire-format chapter of the report
Depends on: A-W6-99
Files: docs/report/01-wire-format.md
Read: docs/spec/01-wire-format.md, docs/spec/03-algorithms.md (sections 3 and 4)
Steps:
1. Write docs/report/01-wire-format.md for a reader who has never seen the project: why UDP, the 17-byte header (a table), each frame (a table), a worked example with real bytes (encode one STREAM frame by hand and show the hex), packet send and receive flow in 8 plain sentences, and what differs from real QUIC (one packet number space, no header protection, own handshake, fixed header).
2. Verify the hex example by running a short Python command with `run --` and paste the output into the chapter.
Done when: `python scripts/agentkit.py run -- test -s docs/report/01-wire-format.md` exits 0 and the chapter contains the verified hex example.

### A-W7-02 - Clean-clone build test
Depends on: A-W7-01
Files: docs/manual/02-clean-clone.md
Read: docs/manual/00-environment.md
Steps:
1. In an empty temp directory run `git clone <path-to-this-repo> clean && cd clean`, create a venv, `make setup`, `make check`. Record every command and result with `run --` (use `run -- bash -c "..."` for multi-command lines).
2. Add the demo start command once E-W7-01 exists (see its journal) and run it for 10 seconds.
3. Write docs/manual/02-clean-clone.md: the exact commands, the expected last line of each, and the time each took.
Done when: `python scripts/agentkit.py run -- test -s docs/manual/02-clean-clone.md` exits 0 and the journal shows a successful `make check` from the clean clone.

### A-W7-80 - Debug and tech-debt audit
Depends on: E-W7-01
Files: progress/audit/INDEX.md, progress/audit/*.md
Read: docs/spec/01-wire-format.md, docs/spec/02-contracts.md, docs/spec/03-algorithms.md, docs/adr/0002-*.md to docs/adr/0011-*.md, docs/agent/03-coding-rules.md
Steps:
1. Record the baseline with `run --`: `make check` (must be green before auditing).
2. Spec-conformance review of src/quiclite (wire, core, io), tools/, bench/, tests/ against specs 01-03 and ADRs 0002-0011. Also look for weak or always-true tests and for 03-coding-rules violations.
3. Probes, kept outside the repo: hypothesis fuzzing of every wire codec (2,000 examples each), `run -- python tools/soak.py --start 1000 --seeds 1000` (new seeds), and edge-case connection pairs. Each finding's file quotes its probe code in full so a student can rerun it.
4. One file per finding: progress/audit/AUD-NN.md with severity (S1 wrong results or crash, S2 spec deviation or hidden bug, S3 debt that puts the demo or report at risk, S4 structure to fix after week 8), owner role, file:line, spec reference, evidence (exact command and real output), and a fix written as a ready-to-paste task block.
5. progress/audit/INDEX.md: a table of all findings sorted by severity, plus a short "process/traceability debt" section.
6. Change no code in src/, tools/, bench/ or tests/. Fixes become their own later tasks.
Done when: `python scripts/agentkit.py run -- test -s progress/audit/INDEX.md` exits 0 and every AUD-NN.md listed in the index has an evidence section with a real recorded command.

### A-W7-99 - Gate G7
Depends on: ALL-WEEK-7
Files: progress/gates/G7.md
Read: docs/spec/05-gates.md (row G7)
Steps:
1. Run each G7 criterion command with `run --`. Include `make check`.
2. Write progress/gates/G7.md (table: command, exit code, PASS/FAIL, owner role if FAIL).
3. All PASS: finish and tell the human feature freeze starts now. Any FAIL: `python scripts/agentkit.py blocked A-W7-99 "G7 failed: <list>"`.
Done when: every command in the table of progress/gates/G7.md has exit code 0.

## Week 8 - Freeze and present

### A-W8-01 - Code freeze and release tag (human steps inside)
Depends on: A-W7-99
Human: yes
Files: docs/manual/03-release.md
Read: docs/spec/05-gates.md (Definition of done)
Steps:
1. Run `make check` and `python tools/soak.py --seeds 1000` with `run --`. Both must exit 0.
2. Walk the Definition of done checklist in docs/spec/05-gates.md. Write docs/manual/03-release.md with one line per item: DONE or NOT DONE plus the proof (command or file).
3. Write in the manual the human steps: announce code freeze in the team chat, then `git tag v1.0 && git push origin v1.0`, then the clean-clone test from docs/manual/02-clean-clone.md on a second laptop.
4. STOP and tell the human: "Freeze steps are in docs/manual/03-release.md; I did not push any tag."
Done when: `python scripts/agentkit.py run -- make check` exits 0 and docs/manual/03-release.md lists every Definition-of-done item.
