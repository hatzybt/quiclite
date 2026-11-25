# ADR 0001: Details pinned by the agent kit where the plan was silent

- Date: 2026-11-23
- Status: accepted
- Author: kit author (for the team; any change needs a new ADR)

## Context
The 8-week plan fixes the design but not every byte or signature. Weak agents (and new students) need exact answers, so the kit pins them. Nothing here changes the plan's goals.

## Decision (all of these are now law)
1. Frame type bytes, ACK layout (absolute `(start, end)` ranges), header flag values, error codes, stream-id scheme, handshake message format: see `docs/spec/01-wire-format.md`.
2. Extra public functions in `wire/`: `encode_header`, `decode_packet`, `varint_size`, `encoded_size`, `is_ack_eliciting`. `PaddingFrame` has a `length` field (default 1).
3. Extra errors in `wire/errors.py`: `QuicLiteError`, `DecodeError`, `AuthError`, `ProtocolError`, `ReceiveWindowExceeded`.
4. `core/interfaces.py` also holds `Config`, `SentPacket`, `AckResult`, the events, the `Rng` protocol and the qlog sink type. `Config.encrypt=False` gives a plaintext test mode used in week 2.
5. Key schedule labels and layout: `docs/spec/03-algorithms.md` section 2.
6. Receive caps are WINDOWS on buffered, unread bytes. Data that does not fit raises `ReceiveWindowExceeded`; `Connection` then drops the whole packet WITHOUT acknowledging it, so the sender retransmits later.
7. `StreamManager` also has `__init__(is_client, config)`, `open_stream()` and `has_pending()`. The `Recovery` class lives in `core/recovery/loss.py`, `StreamManager` in `core/streams/manager.py`, `Handshake` in `core/crypto/handshake.py`, `PacketKeys` in `core/crypto/aead.py`, `derive_keys` in `core/crypto/keys.py`; each package `__init__.py` re-exports its class.
8. `Connection` takes an optional `qlog` sink and exposes `stats` and `cid`. qlog event names: `docs/spec/02-contracts.md` section "qlog".
9. Extra file `core/ack_tracker.py` (owner A). Simulator lives in `tools/sim/` (owner E).
10. Only ack-eliciting packets are tracked by `Recovery`; ACK-only packets are never tracked.
11. PTO probes: handshake not done -> resend unacked CRYPTO; else new stream data; else PING. Two probe packets per PTO.
12. Python >= 3.10, dependencies: see `docs/agent/03-coding-rules.md`.

## Consequences
All roles read `docs/spec/` before coding. A owns this folder.
