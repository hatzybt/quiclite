# Chapter 1: Architecture, Wire Format, and Connection State Machine

> **Owner:** Role A (Wire Format & Core Connection) — Task `A-W7-01`
> **Assignment mapping:** Feeds **Chương 2 (Kiến trúc tổng thể & Đặc tả gói tin)** and **Chương 3 — Member A (Chi tiết cài đặt)**.
> **Primary sources:** `docs/spec/01-wire-format.md`, `docs/spec/02-contracts.md`, `docs/spec/03-algorithms.md` §§3–4, 8, `src/quiclite/wire/`, `src/quiclite/core/connection.py`, ADRs `0001`, `0006`, `0009`, `0012`, `0013`.

---

## 1. Why Build a Transport Protocol Over UDP?

TCP exposes a single ordered byte stream per connection. When an application multiplexes $N$ independent logical streams over one TCP connection (as HTTP/2 does), the loss of a single TCP segment carrying bytes for stream 0 forces the kernel to hold all subsequent in-flight segments in the receive buffer—even when those segments belong completely to streams $1 \dots N-1$—until the missing byte range is retransmitted. This is **transport-layer Head-of-Line (HoL) blocking**.

Building **QUIC-lite** in user space on top of UDP solves three problems at once:

1. **Per-stream ordering instead of per-connection ordering:** Each UDP datagram carries independently framed `STREAM` chunks identified by `(stream_id, offset)`. Dropping a datagram carrying stream 0 pauses only stream 0; streams 4, 8, 12, … deliver immediately.
2. **Packet-level reliability decoupled from stream bytes:** Packet numbers (`pn`) strictly increase on every transmission and are never reused. Retransmissions place lost *frames* into *new* packets with fresh packet numbers, eliminating TCP's retransmission ambiguity and letting loss recovery operate cleanly alongside independent streams.
3. **1-RTT integrated encryption & connection-ID demultiplexing:** Running over UDP lets the key exchange ride directly inside the first flight (`CRYPTO` frames), avoiding TCP's separate 3-way handshake + TLS 1.3 handshake (2 RTTs), while an explicit 8-byte Connection ID (`cid`) lets a single UDP server socket demultiplex connections independently of client IP/port churn.

---

## 2. Overall Sans-I/O Architecture

QUIC-lite enforces a strict three-layer **Sans-I/O** architecture across five team-owned modules:

```text
+-------------------------------------------------------------------+
|  io/  (Role D)  — asyncio UDP sockets, loop.time(), SystemRandom  |
|  api.py (connect/serve, QuicConnection, QuicServer)               |
+---------------------------------+---------------------------------+
                                  | bytes + float now + Event queue
                                  v
+-------------------------------------------------------------------+
|  core/Connection  (Role A)  — pure state machine, zero I/O        |
|  +---------------+  +---------------+  +------------------------+ |
|  | core/streams  |  | core/recovery |  | core/crypto            | |
|  | (Role B)      |  | (Role C)      |  | (Role D)               | |
|  | StreamManager |  | Recovery      |  | Handshake              | |
|  | (_SendState,  |  | (loss.py: RTT,|  | (X25519 + Ed25519)     | |
|  |  _RecvState)  |  | Loss, NewReno)|  | HKDF-SHA256+AES-128-GCM| |
|  +---------------+  +---------------+  +------------------------+ |
+---------------------------------+---------------------------------+
                                  | encode / decode
                                  v
+-------------------------------------------------------------------+
|  wire/  (Role A)  — varint.py, header.py, frames.py, errors.py    |
+-------------------------------------------------------------------+
```

**Why Sans-I/O matters:** `src/quiclite/wire/` and `src/quiclite/core/` are forbidden from importing `socket`, `asyncio`, `time`, or `random` (verified automatically by `tools/check_imports.py` on every CI run). Time enters solely as `now: float` (seconds) and randomness enters solely as `rng`. This allows the exact same `Connection` class to run inside:
- the deterministic virtual-clock simulator (`tools/sim/`, where 1,000 seeded soak runs complete in minutes and any failure replays bit-for-bit from its seed), and
- real Linux `asyncio` UDP sockets over `tc netem` namespaces (`src/quiclite/io/`).

Cross-module boundaries were frozen at the end of Week 1 in `docs/spec/02-contracts.md` (git tag `contracts-v1`, enforced by `tests/unit/test_contracts_frozen.py`) so all five team members could develop and test modules in parallel.

---

## 3. Wire Format Specification

All multi-byte fields are **big-endian**. Every QUIC-lite UDP datagram carries **exactly one packet** (no packet coalescing) and never exceeds `Config.max_datagram_size = 1200` bytes (ADR 0006). Malformed or truncated wire input always raises `DecodeError` and never crashes the process (verified across 10,000+ Hypothesis fuzz cases in R1).

### 3.1 Variable-Length Integers (RFC 9000 §16)

Frame fields use QUIC's self-delimiting varint encoding (`src/quiclite/wire/varint.py`). The top two bits of the first byte encode total byte length:

| Top 2 Bits | Length (bytes) | Value Bits | Usable Range |
| :---: | :---: | :---: | --- |
| `00` | 1 | 6 | `0` .. `63` ($2^6 - 1$) |
| `01` | 2 | 14 | `0` .. `16,383` ($2^{14} - 1$) |
| `10` | 4 | 30 | `0` .. `1,073,741,823` ($2^{30} - 1$) |
| `11` | 8 | 62 | `0` .. `4,611,686,018,427,387,903` ($2^{62} - 1$) |

`encode_varint(n)` always emits the minimal form (e.g. `63 -> 3f`, `64 -> 40 40`, `100 -> 40 64`, `500 -> 41 f4`, `16383 -> 7f ff`). `decode_varint(buf, pos)` accepts non-minimal encodings per RFC 9000 and raises `DecodeError` on truncation.

### 3.2 Fixed 17-Byte Packet Header

Every packet starts with a fixed 17-byte plaintext header (`HEADER_LEN = 17`, `src/quiclite/wire/header.py`):

| Byte Offset | Size | Field | Description |
| :---: | :---: | --- | --- |
| `0` | 1 B | `flags` | `0x01` = `HANDSHAKE` (plaintext payload); `0x02` = `ONE_RTT` (AES-128-GCM sealed payload when `Config.encrypt=True`). Any other value raises `DecodeError`. |
| `1..8` | 8 B | `cid` | Connection ID chosen by the client (`rng.randbytes(8)`); echoed by the server for the lifetime of the connection. |
| `9..16` | 8 B | `pn` | Unsigned 64-bit big-endian packet number constrained to $0 \le \text{pn} < 2^{62}$ (ADR 0009, matching the ACK varint domain). Strictly monotonic per direction, starting at `0`, never reused. |

When `flags == 0x02` (`ONE_RTT`) and encryption is enabled, the 17 header bytes are passed verbatim as **Additional Authenticated Data (AAD)** into AES-128-GCM, and the body becomes `ciphertext || 16-byte tag`. Thus any 1-bit flip in `flags`, `cid`, `pn`, ciphertext, or tag triggers `AuthError`.

### 3.3 Frame Formats

A packet payload is a back-to-back sequence of frames (`src/quiclite/wire/frames.py`):

| Type Byte | Frame | Body Layout (after type byte) | Ack-Eliciting | Allowed In |
| :---: | --- | --- | :---: | --- |
| `0x00` | `PADDING` | Run of `0x00` bytes (collapsed into `PaddingFrame(length=n)`) | No | `HANDSHAKE`, `ONE_RTT` |
| `0x01` | `PING` | *(empty)* | **Yes** | `HANDSHAKE`, `ONE_RTT` |
| `0x02` | `ACK` | `varint(largest)`, `varint(delay_us)`, `varint(count)`, then `count` pairs `varint(start), varint(end)` | No | `HANDSHAKE`, `ONE_RTT` |
| `0x06` | `CRYPTO` | `varint(offset)`, `varint(length)`, `length` raw bytes | **Yes** | `HANDSHAKE` only |
| `0x08` | `STREAM` | `varint(stream_id)`, `varint(offset)`, `varint(length)`, `length` raw bytes (`fin=False`) | **Yes** | `ONE_RTT` only |
| `0x09` | `STREAM+FIN` | Same as `0x08`; marks `final_size = offset + length` (`fin=True`) | **Yes** | `ONE_RTT` only |
| `0x1c` | `CONNECTION_CLOSE` | `varint(error_code)`, `varint(reason_len)`, `reason_len` UTF-8 bytes | No | `ONE_RTT` (or pre-key `HANDSHAKE`) |

**Key invariants:**
- **ACK range rules:** `1 <= count <= 64`, every range satisfies `start <= end`, ranges are sorted newest-first with at least a 1-packet gap (`next.end < prev.start - 1`), and `ranges[0].end == largest`.
- **Stream ID parity:** Client-initiated bidirectional streams use `0, 4, 8, 12, ...`; server-initiated bidirectional streams use `1, 5, 9, 13, ...`.
- **Error codes:** `0` `NO_ERROR`, `1` `INTERNAL_ERROR`, `2` `PROTOCOL_VIOLATION`, `3` `FLOW_CONTROL_ERROR`, `4` `HANDSHAKE_FAILED`. `0x100` (`ERR_IDLE_TIMEOUT`) is local-only and never transmitted on the wire.

---

## 4. Worked Wire-Encoding Example (Verified Bytes)

Every byte below was produced directly by `quiclite.wire.header.encode_header` and `quiclite.wire.frames.encode_frame`:

### 4.1 17-Byte `ONE_RTT` Header (`cid = 0102030405060708`, `pn = 42`)

```text
02  01 02 03 04 05 06 07 08  00 00 00 00 00 00 00 2a
--  -----------------------  -----------------------
|   |                        +-- pn = 42 (0x2a, 8-byte big-endian)
|   +-- 8-byte Connection ID
+-- flags = 0x02 (ONE_RTT)
```

### 4.2 `StreamFrame(stream_id=4, offset=100, data=b"hello", fin=True)` (10 bytes)

```text
09  04  40 64  05  68 65 6c 6c 6f
--  --  -----  --  --------------
|   |   |      |   +-- UTF-8 payload "hello" (5 bytes)
|   |   |      +-- length = 5 (1-byte varint: 0x05)
|   |   +-- offset = 100 > 63 -> 2-byte varint (0x4000 | 100 = 0x40 0x64)
|   +-- stream_id = 4 (1-byte varint: 0x04)
+-- frame type = 0x09 (STREAM with FIN=True)
```

### 4.3 `AckFrame(largest=10, delay_us=500, ranges=((8, 10), (0, 5)))` (9 bytes)

```text
02  0a  41 f4  02  08 0a  00 05
--  --  -----  --  -----  -----
|   |   |      |   |      +-- range[1]: [0, 5] (gap at 6, 7)
|   |   |      |   +-- range[0]: [8, 10] (ends at largest=10)
|   |   |      +-- count = 2 ranges
|   |   +-- delay_us = 500 -> 2-byte varint (0x4000 | 500 = 0x41 0xf4)
|   +-- largest = 10 (0x0a)
+-- frame type = 0x02 (ACK)
```

With AES-128-GCM enabled, the 19-byte plaintext payload (`StreamFrame || AckFrame`) is sealed with `nonce = send_iv XOR pn(42)` and `AAD = header(17 B)`, producing `17 + 19 + 16 = 52` bytes on the UDP wire.

---

## 5. Connection Send & Receive Pipelines

`Connection` (`src/quiclite/core/connection.py`) coordinates all four subsystems without performing I/O.

### 5.1 Sending (`datagrams_to_send(now)`)

1. If the connection is closed, return `[]`. If a `CONNECTION_CLOSE` is pending, emit one packet containing a budget-fitted `CloseFrame`, mark the connection closed, and return it.
2. Otherwise build up to 20 datagrams per call. Each datagram computes `budget = max_datagram_size - 17 - (16 if sealed else 0)`.
3. If `ack_tracker.should_send_ack()` is true, append an `AckFrame` (whose `delay_us` measures time since the largest packet arrived) and mark the ACK sent.
4. If `handshake.has_pending()` is true, pack queued `CRYPTO` frames via `handshake.pop_crypto(budget_left)` into a plaintext `HANDSHAKE` packet. The client's very first datagram (`ClientHello`) is padded with `PaddingFrame` to exactly 1,200 bytes (anti-amplification / MTU probe).
5. Otherwise, once `handshake.done` is true (client: keys derived; server: first `ONE_RTT` packet accepted — no 0-RTT server data, fixing `AUD-07`) and either `recovery.can_send(1200)` or a PTO probe (`recovery.probe_needed`) is pending, pull `STREAM` frames from `streams.pop_frames(budget_left)`.
6. If a PTO probe is active and no ack-eliciting frame was added yet, `_probe_frames()` selects: `handshake.probe_frames()` while `handshake.done` is false, else fresh stream data, else `streams.oldest_unacked(budget_left)` (ADRs 0003, 0006, 0010, 0013), else `PingFrame`. Two probe packets are emitted per PTO, calling `recovery.consume_probe()` after each emitted probe.
7. Encode frames, seal with AES-128-GCM if `ONE_RTT` and `encrypt=True`, assign the next monotonic `pn`, and track ack-eliciting packets in `Recovery` (ACK-only packets are never tracked).
8. Update `_last_activity` on an ack-eliciting send **only if** a valid packet has been received since the previous send-reset (ADR 0012 / RFC 9000 §10.1), preventing repeated PTO probes from extending `idle_deadline` under a permanent blackhole (`AUD-06`).

### 5.2 Receiving (`receive_datagram(data, now)`)

1. Decode the 17-byte header (`DecodeError` increments `stats["decode_errors"]` and drops silently). Drop packets if closed or if a plaintext `HANDSHAKE` packet arrives after handshake completion.
2. For sealed `ONE_RTT` packets, verify keys exist and open with `keys.open(header_bytes, pn, body)`. `AuthError` increments `stats["auth_failures"]`, emits a qlog `auth_failure` event, and drops the packet without changing connection state.
3. Validate CID, decode frames (a malformed frame inside an authenticated packet closes with `ERR_PROTOCOL_VIOLATION`), and enforce packet-type frame rules (`CRYPTO` inside `ONE_RTT` triggers `ERR_PROTOCOL_VIOLATION`).
4. Drop duplicate packet numbers (`ack_tracker.is_duplicate(pn)`) before mutating any state (replay protection, incrementing `stats["duplicates"]`).
5. Atomically pre-check all `STREAM` frames against stream/connection receive windows and `max_concurrent_streams` (`streams.check_frames`); if `ReceiveWindowExceeded` is raised, drop the entire packet **without ACKing it** so the sender backs off and retransmits once buffer space frees.
6. Dispatch frames in wire order: `STREAM` → `StreamManager`; `ACK` → `Recovery` (rejecting forged ACKs where `largest > max_sent_pn`), routing acked/lost frames back to `StreamManager` and qlog; `CRYPTO` → `Handshake`; `CLOSE` → emit `Closed`.
7. Record packet receipt in `AckTracker`, reset `_last_activity = now` and `_idle_reset_on_send = True`, drain contiguous `streams.read_ready()` chunks into `StreamData` events, and emit `HandshakeDone` once when ready.

---

## 6. Differences from Full RFC 9000 QUIC & Known Limitations

| Area | Full QUIC (RFC 9000/9001/9002) | QUIC-lite (This Project) | Rationale / Trade-off |
| --- | --- | --- | --- |
| **Packet number spaces** | 3 spaces (Initial, Handshake, Application) | Single monotonic `pn` space (`0 .. 2^62 - 1`) | Simpler recovery & ACK tracking; still prevents nonce reuse |
| **Header format & protection** | Variable-length long/short headers + AEAD header protection | Fixed 17-byte plaintext header authenticated as AAD | Simplifies debugging & Wireshark/qlog inspection; `pn`/`cid` remain visible to observers |
| **Packet coalescing** | Multiple QUIC packets per UDP datagram | 1 packet per UDP datagram (`<= 1200 B`) | Eliminates coalescing parser complexity |
| **Path MTU discovery** | Dynamic DPLPMTUD | Fixed 1,200-byte MTU | Safe minimum IPv6/IPv4 internet path MTU |
| **Connection migration & 0-RTT** | Supported via CID retirement & early data | No migration or 0-RTT data | Keeps security model simple (no 0-RTT replay risk) |
| **ACK encoding** | Gap-encoded ACK ranges | Explicit `(start, end)` range pairs (max 64) | Easier for students to encode/decode and audit by hand |

*Profiling & engineering notes for Role A's hot-path optimizations (`SentPacketTable` bisect lookup and `AckTracker` range merging) are documented in `docs/report/profile-notes-A.md`.*
