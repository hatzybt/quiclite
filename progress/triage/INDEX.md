# Soak triage index - E-W5-03 (1000 seeds)

Run: `python tools/soak.py --seeds 1000` -> **34 failures out of 1000** (exit 1, 6m15s).
Every failure is a harness (E) problem; no A/B/C/D code was implicated. Details per seed
in `seed-<n>.md`. Replay any seed with `python tools/soak.py --seed <n>`.

## Two root causes

1. **30 seeds - the checker stops crediting probes when `pto_count` resets.** The overshoot
   is exactly the two probe packets still unacked (2394 or 2400 bytes); an ACK that does
   not cover them resets `pto_count` to 0 while their bytes stay in flight, so `C4Checker`
   in `tools/soak.py` (ADR 0004) reports a false violation.
2. **4 seeds - the soak ran with the default `idle_timeout=30.0`.** At 20 % loss the PTO
   backoff (`pto_interval * 2^pto_count`, spec 03 section 6) outlives 30 s, so the
   connection closes idle mid-transfer. Every other lossy simulator test uses
   `IDLE_TIMEOUT = 300.0`; with that, all four seeds finish byte-exact (see the files).

## Fixes needed (both role E, e.g. `E-W5-80`)

- `tools/soak.py`: credit probe bytes per *unacked probe packet* (track the pns sent while
  `recovery.probe_needed` was set and subtract them only when they leave
  `recovery._sent`), not `2400 * pto_count`.
- `tools/soak.py`: use `idle_timeout=300.0` like the other lossy simulator tests, and make
  the 60 s stall watchdog scale with the current PTO interval.
- After that, re-run `python tools/soak.py --seeds 1000` (E-W5-03 re-open or E-W5-80).

## Seeds

| seed | owner | one-line symptom |
| --- | --- | --- |
| [70](seed-70.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [85](seed-85.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [111](seed-111.md) | E | checker: probe bytes still in flight not credited (client: in_flight 4800 over limit 4071 (cwnd 2871, ceiling 0, pto 0)) |
| [168](seed-168.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [186](seed-186.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [206](seed-206.md) | E | idle timeout too short for 20 % loss backoff: incomplete after 84.6s (508826 of 779368 bytes delivered) |
| [225](seed-225.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10800 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [229](seed-229.md) | E | idle timeout too short for 20 % loss backoff: stalled 61.7s at t=252.0s |
| [232](seed-232.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10800 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [259](seed-259.md) | E | checker: probe bytes still in flight not credited (client: in_flight 4800 over limit 4432 (cwnd 3232, ceiling 0, pto 0)) |
| [283](seed-283.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [292](seed-292.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [317](seed-317.md) | E | idle timeout too short for 20 % loss backoff: incomplete after 142.7s (1618020 of 1979042 bytes delivered) |
| [378](seed-378.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [398](seed-398.md) | E | checker: probe bytes still in flight not credited (client: in_flight 4800 over limit 3813 (cwnd 2613, ceiling 0, pto 0)) |
| [442](seed-442.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [479](seed-479.md) | E | checker: probe bytes still in flight not credited (client: in_flight 9600 over limit 9000 (cwnd 7800, ceiling 0, pto 0)) |
| [616](seed-616.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [623](seed-623.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [650](seed-650.md) | E | checker: probe bytes still in flight not credited (client: in_flight 4800 over limit 4378 (cwnd 3178, ceiling 0, pto 0)) |
| [651](seed-651.md) | E | checker: probe bytes still in flight not credited (client: in_flight 6000 over limit 4800 (cwnd 3600, ceiling 0, pto 0)) |
| [657](seed-657.md) | E | idle timeout too short for 20 % loss backoff: stalled 89.9s at t=155.1s |
| [721](seed-721.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [736](seed-736.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [802](seed-802.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10800 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [810](seed-810.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [854](seed-854.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [866](seed-866.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [899](seed-899.md) | E | checker: probe bytes still in flight not credited (client: in_flight 6000 over limit 5732 (cwnd 4532, ceiling 0, pto 0)) |
| [926](seed-926.md) | E | checker: probe bytes still in flight not credited (client: in_flight 4800 over limit 3653 (cwnd 2453, ceiling 0, pto 0)) |
| [948](seed-948.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [970](seed-970.md) | E | checker: probe bytes still in flight not credited (client: in_flight 4800 over limit 4543 (cwnd 3343, ceiling 0, pto 0)) |
| [976](seed-976.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
| [988](seed-988.md) | E | checker: probe bytes still in flight not credited (client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)) |
