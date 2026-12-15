# Wire format (pinned) - owner A

Source of truth for bytes on the wire. Everything is big-endian. If the original plan and this file disagree, THIS FILE wins.
A change needs an ADR (`python scripts/agentkit.py adr "title"`) and a message to every caller.

## 1. Conventions
- Datagram size: at most 1200 bytes. One QUIC-lite packet per UDP datagram (no coalescing).
- Inside `core/` and `wire/`, time is a `float` in SECONDS. Only the ACK field `delay_us` is in microseconds.
- Bad input never crashes: it raises `DecodeError` (see `wire/errors.py`).

## 2. Varint (same as RFC 9000 section 16)
First byte's top 2 bits give the length: `00` = 1 byte (max 63), `01` = 2 bytes (max 16383), `10` = 4 bytes (max 2^30-1), `11` = 8 bytes (max 2^62-1). The remaining bits are the number, big-endian.
- `encode_varint(n)` uses the SMALLEST form. `n < 0` or `n >= 2**62` raises `ValueError`.
- `decode_varint(buf, pos)` returns `(value, new_pos)`. Truncated input raises `DecodeError`. Non-minimal encodings (e.g. 5 written in 2 bytes) ARE accepted.
- `varint_size(n)` returns how many bytes `encode_varint(n)` would take.
- Known answers: `0 -> 00`, `63 -> 3f`, `64 -> 40 40`, `16383 -> 7f ff`, `16384 -> 80 00 40 00`, `494878333 -> 9d 7f 3e 7d`, `151288809941952652 -> c2 19 7c 5e ff 14 e8 8c`.

## 3. Packet header (17 bytes, always plaintext)
| bytes | field | notes |
| --- | --- | --- |
| 0 | flags | `0x01` = HANDSHAKE (plaintext payload), `0x02` = ONE_RTT (payload sealed, unless `Config.encrypt` is False). Any other value -> `DecodeError`. |
| 1..8 | connection id (CID) | 8 bytes. The client picks it with `rng.randbytes(8)`; the server uses the same CID for the whole connection. |
| 9..16 | packet number (pn) | 8-byte unsigned big-endian integer in `0 <= pn < 2**62` (matches ACK varint domain and RFC 9000 §12.3; ADR 0009). Values `>= 2**62` -> `DecodeError`. One counter per direction for the whole connection, starts at 0, +1 per packet, never reused. |

`HEADER_LEN = 17`. `encode_header(Header) -> bytes`. `encode_packet(header, payload) = encode_header(header) + payload`.
`decode_packet(data) -> (Header, body)`; data shorter than 17 bytes, bad flags, or `pn >= 2**62` -> `DecodeError`.

## 4. Sealing (ONE_RTT packets)
- Cipher: AES-128-GCM. Key and IV come from the key schedule (see `03-algorithms.md` section 2).
- `nonce = iv XOR (pn as a 12-byte big-endian number)` (12 bytes).
- AAD (associated data) = the 17 header bytes exactly as sent.
- Sealed payload = `ciphertext || 16-byte tag`. Shortest valid sealed payload: 16 bytes.
- Wrong tag, flipped header bit, wrong key -> `AuthError`.

## 5. Frames (a packet payload is a back-to-back list of frames)
| type byte | frame | body (after the type byte) |
| --- | --- | --- |
| `0x00` | PADDING | nothing. Each `0x00` byte is one padding byte. The decoder collapses a RUN of `0x00` into ONE `PaddingFrame(length=n)`. The encoder writes `length` bytes of `0x00`. |
| `0x01` | PING | nothing |
| `0x02` | ACK | varint `largest`, varint `delay_us`, varint `count`, then `count` times: varint `start`, varint `end` |
| `0x06` | CRYPTO | varint `offset`, varint `length`, `length` bytes |
| `0x08` | STREAM (no FIN) | varint `stream_id`, varint `offset`, varint `length`, `length` bytes |
| `0x09` | STREAM (FIN) | same as `0x08`; the type byte `0x09` means the stream ends at `offset + length` |
| `0x1c` | CONNECTION_CLOSE | varint `error_code`, varint `reason_len`, `reason_len` bytes UTF-8 (decode with `errors="replace"`) |

ACK rules (decoder raises `DecodeError` if broken): `1 <= count <= 64`; every range has `start <= end`; ranges are listed newest first with a gap: each next `end` is `< previous start - 1`; `ranges[0].end == largest`. (This is a simpler layout than RFC 9000's gap encoding on purpose.)
Other `DecodeError` cases: unknown type byte, any truncated field, a `length` larger than the bytes left.
- ack-eliciting frames: STREAM, CRYPTO, PING. Not ack-eliciting: ACK, PADDING, CONNECTION_CLOSE.
- `encoded_size(frame)` = `len(encode_frame(frame))`.

## 6. What may travel in which packet
- HANDSHAKE (flags `0x01`, plaintext): CRYPTO, ACK, PADDING, PING. Anything else in a HANDSHAKE packet -> ignore the packet.
- ONE_RTT (flags `0x02`): STREAM, ACK, PING, PADDING, CONNECTION_CLOSE. CRYPTO inside ONE_RTT -> protocol violation.
- Every CRYPTO frame, including retransmissions, always goes in a HANDSHAKE packet.

## 7. Error codes (CONNECTION_CLOSE `error_code`)
`0` NO_ERROR, `1` INTERNAL_ERROR, `2` PROTOCOL_VIOLATION, `3` FLOW_CONTROL_ERROR, `4` HANDSHAKE_FAILED. `0x100` IDLE_TIMEOUT is LOCAL ONLY (shown in a `Closed` event, never sent).

## 8. Stream ids
Client-opened streams: `0, 4, 8, 12, ...`. Server-opened streams: `1, 5, 9, 13, ...`. All streams are bidirectional.

## 9. Handshake messages (CRYPTO frame data)
- ClientHello: `0x01 || client_x25519_public_key (32 bytes)`, sent at CRYPTO offset 0. The client's first datagram is padded with PADDING to exactly 1200 bytes.
- ServerHello: `0x02 || server_x25519_public_key (32 bytes)`, sent at CRYPTO offset 0.
- (Optional stretch, needs an ADR) signed ServerHello: `0x03 || server_pub (32) || ed25519_signature (64)` over `client_pub || server_pub`.
