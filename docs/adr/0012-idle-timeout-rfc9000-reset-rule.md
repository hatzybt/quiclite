# ADR 0012: RFC 9000 §10.1 idle timer reset rule

- Date: 2026-12-22
- Author: role A (blocker audit fix for AUD-06)
- Status: accepted

## Context

`docs/spec/03-algorithms.md` §8 originally stated:

> Idle: `idle_deadline = last_activity + config.idle_timeout`; activity = a valid packet
> received or an ack-eliciting packet sent.

In `Connection._emit_packet()`, every ack-eliciting packet — including repeated PTO probes —
unconditionally updated `self._last_activity = now`. Once a connection completed its handshake
on a normal link (for example 50 ms RTT), the capped maximum PTO interval
(`64 * pto_interval ≈ 4.8–7.4 s`) was much shorter than the default `idle_timeout = 30.0 s`.
Under a permanent 100 % blackhole, PTO probes fired every few seconds and kept resetting
`_last_activity`, so an established connection **never** idled out (probing indefinitely and
leaking `ServerEndpoint.drivers` entries for dead peers).

RFC 9000 §10.1 defines the exact rule that prevents this: an endpoint restarts its idle timer
when receiving a valid packet, and when sending an ack-eliciting packet **only if** a valid
packet has been received since the previous send-side reset.

## Decision

1. Track `_idle_reset_on_send: bool` in `Connection` (initially `True` at construction, set
   `True` in `receive_datagram()` upon accepting a valid packet, and cleared to `False` after
   resetting `_last_activity = now` on an ack-eliciting send in `_emit_packet()`).
2. Repeated PTO probes sent without any intervening peer reply never extend `idle_deadline`,
   so established connections under permanent blackhole close cleanly with `ERR_IDLE_TIMEOUT`
   at `last_activity + config.idle_timeout`.
3. Update `docs/spec/03-algorithms.md` §8 to document this rule and cite ADR 0012.

## Consequences

- Matches RFC 9000 §10.1 and satisfies test catalog R7 both before and after handshake completion.
- Idle connections that wake up after receiving a peer packet still get a full `idle_timeout`
  window to receive a reply to their first newly sent ack-eliciting packet.
- No frozen contract signatures change.

## How to check it by hand

```bash
.venv/bin/pytest tests/sim/test_r7_blackhole.py tests/unit/test_connection_timers.py -q
```

Expect all tests to pass, including the post-handshake 50 ms RTT permanent blackhole test
closing both peers with `ERR_IDLE_TIMEOUT` near 30 s.
