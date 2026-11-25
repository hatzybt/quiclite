# Role D - Crypto, handshake and I/O: core/crypto/ and io/

Owns: `src/quiclite/core/crypto/`, `src/quiclite/io/`, `tests/unit/crypto/`. Reviewed by E. Read docs/spec/03-algorithms.md section 2 and docs/spec/01-wire-format.md sections 4 and 9 before D tasks. Use only the `cryptography` package for crypto. Never write your own cipher or hash.

## Week 1 - Crypto proof of concept

### D-W1-01 - AEAD and key schedule with known-answer tests
Depends on: none
Files: src/quiclite/core/crypto/aead.py, src/quiclite/core/crypto/keys.py, tests/unit/crypto/test_aead_keys.py
Read: docs/spec/01-wire-format.md (section 4), docs/spec/03-algorithms.md (section 2), docs/spec/02-contracts.md (core/crypto)
Steps:
1. Tests first. (a) Round trip: seal then open returns the plaintext. (b) Flip one bit of header, ciphertext or tag: open raises AuthError (from quiclite.wire.errors). (c) Wrong pn raises AuthError. (d) Nonce test: write a helper in the test that builds `iv XOR pn` by hand and check that sealing with `AESGCM(key).encrypt(nonce, pt, aad)` gives the same bytes as `PacketKeys.seal`. (e) Key schedule known answer: use fixed private keys (bytes of 0x01 * 32 for the client and 0x02 * 32 for the server); compute the 4 HKDF outputs in the test with an INDEPENDENT HKDF written with the standard library `hmac` and `hashlib` (extract: `prk = HMAC(salt, ikm)`; expand: `T1 = HMAC(prk, info || 0x01)`, take the first N bytes; all lengths are at most 32 so one block is enough) and assert `derive_keys` equals it; client and server derive crossed-equal keys (`client.send == server.recv`).
2. Implement PacketKeys.seal and PacketKeys.open with `cryptography.hazmat.primitives.ciphers.aead.AESGCM`; catch `cryptography.exceptions.InvalidTag` and raise AuthError.
3. Implement derive_keys with `cryptography.hazmat.primitives.kdf.hkdf.HKDF` as in section 2.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_aead_keys.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### D-W1-02 - asyncio UDP echo proof of concept
Depends on: none
Files: src/quiclite/io/echo_poc.py, tests/unit/crypto/test_echo_poc.py
Read: docs/agent/05-glossary.md (UDP)
Steps:
1. Write `echo_poc.py` with `async def run_echo_server(host, port) -> asyncio.DatagramTransport`-style helper built on `loop.create_datagram_endpoint` and a `DatagramProtocol` that sends every datagram back to the sender. Add `async def echo_once(addr, payload, timeout=2.0) -> bytes` for the client side.
2. Test with `asyncio.run` on 127.0.0.1 with port 0 (the OS picks a free port; read it from `transport.get_extra_info("sockname")`): send b"hello", get b"hello" back; send 1200 bytes, get 1200 back.
3. Log the lesson: how the loop calls `datagram_received`; this is the model for endpoint.py in week 3.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_echo_poc.py` exits 0.

## Week 2 - Handshake

### D-W2-01 - Handshake client side and message parsing
Depends on: D-W1-01
Files: src/quiclite/core/crypto/handshake.py, tests/unit/crypto/test_handshake_client.py
Read: docs/spec/03-algorithms.md (section 2), docs/spec/01-wire-format.md (section 9)
Steps:
1. Implement `Handshake.__init__(is_client, rng)` (private key from `rng.randbytes(32)`), `start()` (client returns `[CryptoFrame(0, b"\x01" + public_bytes)]`, server returns `[]`) and the `keys` property (None until complete).
2. Client part of `on_crypto`: accept a ServerHello (`0x02` + 32 bytes), compute keys with derive_keys, return `[]`. Wrong first byte or wrong length raises ProtocolError. A second identical ServerHello changes nothing.
3. Tests: with `random.Random(1)` the ClientHello is deterministic and exactly 33 bytes; keys is None before the ServerHello; a bad message raises ProtocolError.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_handshake_client.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### D-W2-02 - Handshake server side and idempotence
Depends on: D-W2-01
Files: src/quiclite/core/crypto/handshake.py, tests/unit/crypto/test_handshake_pair.py
Read: docs/spec/03-algorithms.md (section 2 steps 5 to 7)
Steps:
1. Server part of `on_crypto`: on a ClientHello compute keys and return `[CryptoFrame(0, b"\x02" + server_pub)]`; `keys` is set immediately. The same ClientHello again returns the SAME ServerHello; a different ClientHello after completion returns `[]`.
2. Tests: client and server exchange frames in a loop; both have non-None keys; `client.keys.send_key == server.keys.recv_key` and the reverse; seal on one side, open on the other works; duplicate ClientHello returns an identical frame; garbage raises ProtocolError.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 3 - Real UDP

### D-W3-01 - Clock and endpoint core
Depends on: A-W2-99, D-W1-02
Files: src/quiclite/io/clock.py, src/quiclite/io/endpoint.py, tests/unit/crypto/test_endpoint_clock.py
Read: docs/spec/02-contracts.md (core/connection.py and io API), src/quiclite/io/echo_poc.py
Steps:
1. clock.py: `def monotonic_now() -> float` returning `time.monotonic()` (io/ is allowed to import time).
2. endpoint.py: a class `ConnectionDriver` that owns ONE `Connection` and a datagram transport. Methods: `on_datagram(data, addr)` calls `conn.receive_datagram(data, monotonic_now())` then `flush()`; `flush()` sends every datagram from `conn.datagrams_to_send(now)` to the peer address, then re-arms one timer with `loop.call_at` for `conn.next_timeout()` (cancel the old timer handle first; convert monotonic time with `loop.time()` consistently: use `loop.time()` as the clock for both). When the timer fires call `conn.handle_timeout(now)` then `flush()`.
3. Test with a fake transport object (collects sent datagrams) and a fake `Connection` (a small class in the test that returns canned datagrams and a timeout): flush sends datagrams; the timer is re-armed and cancelled correctly.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_endpoint_clock.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### D-W3-02 - Connection id demux on the server
Depends on: D-W3-01, A-W2-99
Files: src/quiclite/io/endpoint.py, tests/unit/crypto/test_endpoint_demux.py
Read: docs/spec/01-wire-format.md (section 3), docs/spec/03-algorithms.md (section 4)
Steps:
1. Add `class ServerEndpoint(asyncio.DatagramProtocol)`: a dict `cid -> ConnectionDriver`. For each datagram call `quiclite.wire.header.decode_packet` only to read the cid (DecodeError -> ignore the datagram). Unknown cid and flags HANDSHAKE -> create a server Connection and driver (rng = `random.SystemRandom()`), then feed the datagram. Unknown cid with ONE_RTT -> ignore. Remove a driver after its Closed event.
2. Tests with real sockets on 127.0.0.1: two clients (two Connection objects with different cids, driven by hand-written loops) talk to one server port; the server holds two drivers; garbage datagrams do not create drivers.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_endpoint_demux.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### D-W3-03 - Public async API
Depends on: D-W3-02
Files: src/quiclite/io/api.py, tests/unit/crypto/test_api.py
Read: docs/spec/02-contracts.md (section io public API)
Steps:
1. Implement `connect`, `serve`, `QuicServer.accept/close`, `QuicConnection.open_stream/send/recv_event/close` exactly as in the contract. `connect` returns after the `HandshakeDone` event. Events are put into an `asyncio.Queue` by the driver.
2. Test (real UDP on 127.0.0.1, `async def` tests run with `asyncio.run` inside plain test functions): connect, open a stream, send b"ping" with fin, the server receives `StreamData(0, b"ping", True)`, replies on the same stream, the client receives it; close gives `Closed` on the other side. Use `asyncio.wait_for(..., 5)` everywhere so a bug cannot hang the test.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_api.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 4 - Handshake loss and ceiling

### D-W4-01 - R6 handshake loss
Depends on: D-W3-03, E-W2-03
Files: tests/sim/test_r6_handshake_loss.py
Read: docs/spec/04-test-catalog.md (row R6), tools/sim/ (link filters)
Steps:
1. Simulator tests (encrypted): (a) drop the first client datagram; (b) drop the first server reply; separate runs, 20 seeds each. Assert both sides reach HandshakeDone after about one PTO (not later than 3 virtual seconds) and never hang.
2. If a test fails because of Connection or Recovery, write the failing seed and error in the journal and tell A or C through BLOCKERS (do not edit their files). Fix only your own handshake or io code.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_r6_handshake_loss.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### D-W4-02 - Close edge cases in io
Depends on: D-W4-01
Files: src/quiclite/io/endpoint.py, src/quiclite/io/api.py, tests/unit/crypto/test_api_close.py
Read: docs/spec/03-algorithms.md (section 8)
Steps:
1. Tests (real UDP): app close flushes the CLOSE packet before the transport closes; a server drops the driver and cancels its timer after Closed; `recv_event()` after close returns a final `Closed` and never hangs; closing twice is harmless.
2. Fix endpoint.py and api.py with the smallest changes.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_api_close.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### D-W4-03 - Measure the end-to-end throughput ceiling
Depends on: D-W4-02
Files: tests/unit/crypto/bench_loopback.py, docs/report/throughput-ceiling-e2e.md
Read: docs/report/throughput-ceiling.md
Steps:
1. Write bench_loopback.py (name does not start with test_): server and client on 127.0.0.1 via io/api.py, one stream, 20 MB, no proxy; print seconds, Mbit/s and the CPU percent of the process (`time.process_time()` / wall time).
2. Run it 3 times with `run --`. Write the median in docs/report/throughput-ceiling-e2e.md and a recommendation: "benchmark link rate = at most half of the measured Mbit/s, and never above 20 Mbit/s".
Done when: `python scripts/agentkit.py run -- test -s docs/report/throughput-ceiling-e2e.md` exits 0 and the journal contains 3 recorded runs.

## Week 5 - Hardening

### D-W5-01 - R7 blackhole
Depends on: D-W4-03, A-W4-99
Files: tests/sim/test_r7_blackhole.py
Read: docs/spec/04-test-catalog.md (row R7)
Steps:
1. Simulator tests: (a) 100 % loss for 5 virtual seconds in the middle of a transfer, then restore: the transfer completes byte-exact. (b) permanent 100 % loss: both sides end in `Closed` (idle timeout) with no more than a few thousand calls to the connection (count loop iterations in the test; a busy loop fails).
2. Report failures in the journal and BLOCKERS if they come from A or C code.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_r7_blackhole.py` exits 0.

### D-W5-02 - Timer drift and resource cleanup
Depends on: D-W5-01
Files: src/quiclite/io/endpoint.py, src/quiclite/io/api.py, tests/unit/crypto/test_io_resources.py
Read: docs/agent/05-glossary.md
Steps:
1. Test with `-W error::ResourceWarning`: open and close 20 connections in a loop; no ResourceWarning, no pending asyncio tasks (`asyncio.all_tasks()` is empty at the end except the current one), the number of timer handles never grows.
2. Make sure a timer set for a time in the past fires immediately (clamp negative delays to 0).
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_io_resources.py -W error::ResourceWarning` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 6 - Stretch

### D-W6-01 - Stretch: Ed25519 server key pinning (E5)
Depends on: D-W5-02, A-W5-99
Optional: yes
Files: docs/adr/0003-ed25519-pinning.md, src/quiclite/core/crypto/handshake.py, tests/unit/crypto/test_handshake_pinning.py
Read: docs/spec/01-wire-format.md (section 9, signed ServerHello), docs/spec/00-original-plan.md (row E5)
Steps:
1. Ask A for the ADR first: create it with `python scripts/agentkit.py adr "ed25519 pinning"` and fill it. Do not touch handshake.py until the human says the ADR is accepted (log the wait, then STOP).
2. After approval: `Handshake` gets optional arguments `signing_key` (server) and `pinned_public_key` (client). The signed ServerHello is `0x03 || server_pub || signature` over `client_pub || server_pub`. A client with a pinned key rejects an invalid or missing signature with ProtocolError. Unpinned clients still work.
3. Tests: MITM swaps the server public key: unpinned client accepts (document it), pinned client raises.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/crypto/test_handshake_pinning.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 7 - Report

### D-W7-01 - Crypto chapter and threat model
Depends on: D-W5-02, E-W6-05
Files: docs/report/04-crypto-handshake.md
Read: docs/spec/03-algorithms.md (section 2), docs/spec/01-wire-format.md (sections 4 and 9)
Steps:
1. Write docs/report/04-crypto-handshake.md: the handshake as a numbered message flow; the key schedule in a table; the nonce rule and why packet numbers make it unique; what the header-as-AAD protects; a threat model table (what an attacker can do: read, modify, replay, drop, swap keys) with "protected / not protected" and why; known limitations (unauthenticated DH, no header protection, no 0-RTT, no key update).
2. Include the E5 demo result from E-W6-05 (copy the numbers) and, if D-W6-01 was done, the pinned result.
Done when: `python scripts/agentkit.py run -- test -s docs/report/04-crypto-handshake.md` exits 0.

## Week 8 - Present

### D-W8-01 - Slides and Q&A notes for crypto and handshake
Depends on: D-W7-01
Files: docs/report/slides-crypto.md
Read: docs/report/04-crypto-handshake.md
Steps:
1. Write docs/report/slides-crypto.md: 4 slides (title + 3 bullets each) and 8 likely questions with 2-sentence answers (why not TLS, what stops nonce reuse, what is the MITM weakness, why header as AAD, what is 1-RTT).
Done when: `python scripts/agentkit.py run -- test -s docs/report/slides-crypto.md` exits 0.
