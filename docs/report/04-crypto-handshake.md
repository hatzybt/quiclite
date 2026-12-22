# Chapter 4: Cryptography, 1-RTT Handshake, Async I/O, and Threat Model

> **Owner:** Role D (Cryptography & Async UDP I/O) — Task `D-W7-01`
> **Assignment mapping:** Feeds **Chương 3 — Member D (Chi tiết cài đặt phân hệ mã hóa, bắt tay và I/O)** and security evaluation.
> **Primary sources:** `docs/spec/01-wire-format.md` §§4, 9, `docs/spec/03-algorithms.md` §2, `docs/adr/0007-ed25519-pinning.md`, `src/quiclite/core/crypto/`, `src/quiclite/io/`, `tools/apps/mitm_demo.py`, `docs/report/throughput-ceiling-e2e.md`.

---

## 1. Design Goals: Integrated 1-RTT Encryption

Standard TCP requires two sequential handshakes to reach encrypted application data: a TCP 3-way handshake (`SYN` → `SYN-ACK` → `ACK`, 1 RTT) followed by TLS 1.3 (`ClientHello` → `ServerHello/Finished`, 1 RTT) — **2 RTTs total** before the first application byte reaches the server.

QUIC-lite integrates key agreement directly into the transport handshake inside `HANDSHAKE` packets (`CRYPTO` frames, offset `0`), using modern primitives from the Python `cryptography` library:
- **Key exchange:** Ephemeral **X25519** Elliptic-Curve Diffie-Hellman (RFC 7748).
- **Key derivation:** **HKDF-SHA256** (RFC 5869) with transcript-bound salt (`client_pub || server_pub`).
- **Packet protection:** **AES-128-GCM** Authenticated Encryption with Associated Data (AEAD).
- **Optional server authentication (ADR 0007):** **Ed25519** signature over `client_pub || server_pub` checked against a client-pinned Ed25519 public key.

---

## 2. Numbered 1-RTT Handshake Flow

```text
Client (Role D Handshake)                                Server (Role D Handshake)
-------------------------                                -------------------------
1. Generate ephemeral X25519 keypair (c_priv, c_pub).
   Send HANDSHAKE packet (padded to 1200 B):
   CRYPTO(0, 0x01 || c_pub[32])
   --------------------------------------------------> 2. Validate ClientHello (33 B, 0x01).
                                                          Generate ephemeral X25519 (s_priv, s_pub).
                                                          Compute shared = X25519(s_priv, c_pub)
                                                          (reject all-zero weak secret).
                                                          Derive (c_key, c_iv, s_key, s_iv).
                                                          Send HANDSHAKE packet:
                                                          CRYPTO(0, 0x02 || s_pub[32])
                                                          (or 0x03 || s_pub[32] || Ed25519_sig[64]).
                                                          [Wait for client ONE_RTT before sending
   3. Validate ServerHello (and Ed25519 signature         STREAM data — no server 0-RTT (AUD-07).]
      if pinned_client). Compute shared secret.
      Derive identical (c_key, c_iv, s_key, s_iv).
      Emit HandshakeDone!
   4. Send first sealed ONE_RTT packet
      (ACK + STREAM data, AES-128-GCM):
   --------------------------------------------------> 5. Decrypt & authenticate ONE_RTT packet.
                                                          Emit HandshakeDone!
                                                          Flush queued server STREAM data.
```

**Loss resilience (test R6):**
- If `ClientHello` is lost, client PTO retransmits the identical `ClientHello` in a `HANDSHAKE` packet.
- If `ServerHello` is lost, either server PTO resends the cached `ServerHello` in a `HANDSHAKE` packet (`AUD-07`), or the client's PTO resends the same `ClientHello` and the server idempotently returns the cached `ServerHello` without re-deriving keys. A `ClientHello` with a *different* public key after completion is ignored.

---

## 3. HKDF-SHA256 Key Schedule & Verified Test Vector

Given `shared = X25519(my_priv, peer_pub)` (32 bytes, rejected via constant-time `hmac.compare_digest` if all-zero) and `salt = client_pub || server_pub` (64 bytes), `derive_keys()` (`src/quiclite/core/crypto/keys.py`) derives four directional secrets:

| HKDF `info` Label | Output Length | Client Role | Server Role |
| --- | :---: | --- | --- |
| `b"quiclite c key"` | 16 bytes (128-bit) | `send_key` | `recv_key` |
| `b"quiclite c iv"` | 12 bytes (96-bit) | `send_iv` | `recv_iv` |
| `b"quiclite s key"` | 16 bytes (128-bit) | `recv_key` | `send_key` |
| `b"quiclite s iv"` | 12 bytes (96-bit) | `recv_iv` | `send_iv` |

Using separate directional keys prevents reflection attacks (an attacker cannot bounce client-sealed packets back to the client).

**Verified deterministic vector** (`Handshake(True, random.Random(1))` ↔ `Handshake(False, random.Random(2))`):
- `ClientHello` (33 B): starts with `01 3e 4a 7d e0 ...`
- `ServerHello` (33 B): starts with `02 ea 2e 41 36 ...`
- `c_key = 4412b993ff4de310dd59308a89044a12`, `c_iv = b67cce8bb8515f91ac5c9e7b`
- `s_key = f72055fbc892875365e19be6a015123c`, `s_iv = 9924352adcec941f27ef6ea3`
- Client `send_key ==` Server `recv_key` and Client `recv_key ==` Server `send_key`: **`True`**.

---

## 4. AES-128-GCM Packet Protection (`src/quiclite/core/crypto/aead.py`)

Every `ONE_RTT` packet payload is sealed with AES-128-GCM:

1. **Nonce construction (RFC 9001 §5.3):**
   $$\text{nonce} = \text{iv} \oplus \text{be}_{12}(\text{pn})$$
   where $\text{be}_{12}(\text{pn})$ is the packet number zero-padded to 12 bytes big-endian. Because `pn` is strictly monotonic per direction ($0 \le \text{pn} < 2^{62}$, never reused) and `send_key`/`send_iv` are directional, **no `(key, nonce)` pair can ever repeat** (verified across 100,000 consecutive packets in test E4).
2. **Header as AAD:** The 17-byte plaintext header (`flags || cid || pn`) is passed verbatim as Additional Authenticated Data (`AESGCM.encrypt(nonce, plaintext, header_bytes)`).
   - **What AAD protects:** Even though the header travels in plaintext, modifying any bit of `flags`, `cid`, or `pn` causes GCM authentication to fail with `AuthError`.
   - **Failure handling (test E2):** An `AuthError` drops the forged datagram silently, increments `stats["auth_failures"]`, logs an `auth_failure` qlog event, and **keeps the connection alive** so legitimate retransmissions still deliver byte-exact data.

---

## 5. Ed25519 Server Pinning & MITM Demonstration (ADR 0007, E5)

Bare X25519 Diffie-Hellman provides confidentiality and integrity against passive observers and blind tamperers, but **not** peer authentication: an active on-path attacker (MITM) can intercept `ClientHello`, complete separate X25519 handshakes with both client and server, and read/modify all traffic.

QUIC-lite explicitly demonstrates both the attack and the fix (`tools/apps/mitm_demo.py`, `tests/sim/test_e5_mitm.py`):
- **Unpinned mode (`0x02` bare `ServerHello`):** The MITM proxy swaps public keys and transparently decrypts the client's secret message (`E5` part 1 — documented limitation of unauthenticated DH).
- **Pinned mode (`0x03` signed `ServerHello`, ADR 0007):** Using `signing_server(rng, ed25519_priv)` and `pinned_client(rng, pinned_ed25519_pub)`, the server signs `client_pub || server_pub` (binding the signature to both ephemeral keys to prevent replay across sessions). `enable_pinning()` validates canonical Edwards25519 curve encoding and explicitly rejects all 8 small-order points. When the MITM swaps the server's X25519 key, signature verification fails with `ProtocolError("bad ServerHello signature")` and the client aborts the handshake before sending any data.

---

## 6. Threat Model

| Attacker Capability | Protected? | Mechanism & Verification |
| --- | :---: | --- |
| **Passive eavesdropping** (sniffing UDP datagrams) | **Protected** | All `STREAM` / `ACK` / `CLOSE` payloads in `ONE_RTT` packets are encrypted with AES-128-GCM; only ephemeral public keys travel in `HANDSHAKE` (verified by test E1: 0 plaintext hits across 1,000 transmissions). |
| **In-flight bit flip / header tampering** (`flags`, `cid`, `pn`, ciphertext, tag) | **Protected** | 128-bit GCM authentication tag covers ciphertext + 17-byte header AAD; tampered packets raise `AuthError` and are dropped without breaking the connection (test E2: 1,000 corrupted packets). |
| **Packet replay** (re-sending captured valid `ONE_RTT` packets) | **Protected** | `AckTracker.is_duplicate(pn)` drops any already-seen packet number before frame dispatch, leaving stream and ACK state unchanged (test E3). |
| **Packet drop / blackhole / reordering** | **Protected (availability)** | Loss detection + PTO recover transient loss (R3–R6, R8); permanent blackhole closes cleanly via RFC 9000 §10.1 idle timeout without busy loops or server driver leaks (R7, ADR 0012 / `AUD-06`). |
| **Active MITM key swap (unpinned `0x02`)** | **NOT protected** | Unauthenticated X25519 cannot identify the server; MITM succeeds and is demonstrated explicitly in `mitm_demo.py` (E5). |
| **Active MITM key swap (Ed25519 pinned `0x03`)** | **Protected** | Server signs `client_pub || server_pub` with Ed25519; forged/swapped keys fail signature verification with `ProtocolError` (ADR 0007, test E5). |
| **Traffic analysis of `pn` / `cid` / packet lengths** | **NOT protected** | Fixed 17-byte header has no RFC 9001 header protection; packet numbers and CIDs are visible in plaintext. |

---

## 7. Async UDP I/O Layer (`src/quiclite/io/api.py`)

The I/O layer wraps the sans-I/O `Connection` directly inside `src/quiclite/io/api.py` (folding `endpoint.py` into `api.py` per ADR 0013):
- **`QuicConnection` (`api.py`):** Owns one `Connection`, one UDP transport, and one `asyncio.TimerHandle` driven strictly by `loop.time()` (avoiding clock drift between `now` and `call_at`). Only updates `peer_addr` after a packet is accepted (`packets_received` increases), preventing off-path address hijacking. Exposes `open_stream`, `send`, `recv_event`, and `close`.
- **`QuicServer` (`api.py`):** Demultiplexes incoming UDP datagrams by 8-byte `cid` on a single socket, validates `ClientHello` before allocating a `QuicConnection` (capping `max_connections = 1024`), and auto-removes connections on close or idle timeout.
- **Public entry points (`api.py`):** Exposes `await serve(addr, config)` and `await connect(addr, config)`. `connect()` selects `AF_INET`/`AF_INET6` cleanly and binds `peer_addr` to `transport.get_extra_info("peername")` so hostname targets like `("localhost", port)` work without `ValueError` (`AUD-09`).
- **Measured loopback CPU ceiling (`docs/report/throughput-ceiling-e2e.md`):** On CPython 3.14 (Ryzen 7 4800HS), single-process end-to-end loopback throughput saturates 1 CPU core at **7.66 Mbit/s** (median of 3 × 20 MB runs), which sets a hard engineering boundary on benchmark link rates (detailed in Chapter 5).

---

## 8. Known Limitations

- **No X.509 / PKI certificate chain:** Server authentication relies on out-of-band Ed25519 key pinning rather than CA-signed certificates and SNI.
- **No key update / forward-secrecy rotation within a connection:** A single pair of AES-128-GCM keys protects the connection lifetime (safe up to GCM's $2^{23}$-packet confidentiality limit, far above our test transfers).
- **No header protection or 0-RTT:** Packet numbers and CIDs remain plaintext, and application data always waits for the 1-RTT handshake (`AUD-07`).
