# ADR 0009: Cap wire packet numbers at 62 bits (< 2^62)

- Date: 2026-12-15
- Author: code audit follow-up (role A)
- Status: accepted

## Context
`docs/spec/01-wire-format.md` section 3 originally allowed unsigned 64-bit packet numbers
(`0 <= pn <= 2^64 - 1`), while section 2 and section 5 encode ACK `largest`, `start`, and `end`
fields as QUIC varints (`0 <= n <= 2^62 - 1`). An unauthenticated 18-byte plaintext `HANDSHAKE`
packet carrying `pn = 2^62` or `2^64 - 1` passed `decode_packet`, entered `AckTracker`, and then
crashed `Connection.datagrams_to_send` when `encode_frame(AckFrame(...))` raised
`ValueError: varint out of range`.

RFC 9000 section 12.3 caps QUIC packet numbers to the range `[0, 2^62 - 1]` for the same reason.

## Decision
1. Amend `docs/spec/01-wire-format.md` section 3: packet numbers remain 8 bytes big-endian on the
   wire, with valid domain `0 <= pn < 2^62`.
2. In `src/quiclite/wire/header.py`, set `_MAX_PN = (1 << 62) - 1`. `encode_header()` raises
   `ValueError` for `pn > _MAX_PN`, and `decode_packet()` raises `DecodeError` for `pn > _MAX_PN`.
3. Update `tests/unit/wire/test_header.py` to test the 62-bit upper bound (`2^62 - 1`) and
   rejection of `2^62` and `2^64 - 1`.

## Consequences
- Every decoded packet number is guaranteed to be representable in an `AckFrame` varint.
- Wire layout (17-byte header) and all frozen contract signatures remain unchanged.

## How to check it by hand
```bash
pytest tests/unit/wire/test_header.py tests/unit/test_connection_audit.py -q
```
Expect `2**62 - 1` to round-trip and `2**62` / `2**64 - 1` to raise `ValueError` on encode and
`DecodeError` on decode.
