# AUD-03 - H1 TCP iptables rule drops TCP SYN (packet 0) and 2% of all packets continuously

- **ID:** AUD-03
- **Severity:** S1 (wrong results — H1 compares 1 dropped packet on QUIC-lite against SYN drop + 2% continuous loss on TCP)
- **Owner role:** E
- **Location:** `bench/run.py:523-529`, `bench/run.py:561-568`
- **Spec reference:** `docs/spec/04-test-catalog.md` (H1: *"at t = 2 s drop exactly one packet carrying stream 0 data; RTT 50 ms"*)

## Problem

For H1 on QUIC-lite, `DropHook(2.0, 0)` drops **exactly one** datagram at `t = 2.0 s` (`bench/drop_hook.py:54-64`).
For H1 on `tcp_single`, `bench/run.py:523-529` builds:

```text
-p tcp --dport 4433 -m statistic --mode nth --every 50 --packet 0 -j DROP
```

and `bench/run.py:561-568` installs this `iptables` rule **before** launching the TCP client and keeps it active for the entire run. Because `--packet 0` matches the very first matching packet:
1. Packet #0 (the client's **TCP SYN**) is dropped immediately, stalling connection setup by a ~1 s SYN RTO before the experiment even starts.
2. Every 50th TCP packet thereafter (~2% sustained packet loss across the whole 5-second transfer, dozens of drops) is dropped, not a single packet at `t = 2 s`.

This makes the H1 TCP timeline and p99 numbers incomparable to the single-drop QUIC-lite run.

## Evidence

Recorded via `python scripts/agentkit.py run --` in `progress/journal/A-W7-80.md`:

```bash
.venv/bin/python -c "import bench.run as r; print('iptables_rule:', ' '.join(r._iptables_drop_rule(4433)))"
```

Real recorded output:

```text
iptables_rule: -p tcp --dport 4433 -m statistic --mode nth --every 50 --packet 0 -j DROP
```

And in `bench/run.py:561-568`, `_run(["ip", "netns", "exec", "qa", "iptables", "-A", "OUTPUT", *ipt_rule], check=False)` executes immediately before `client = subprocess.Popen(client_cmd, ...)` and is only deleted in `finally:` after the entire transfer finishes.

## Suggested fix (ready-to-paste task block)

```text
### E-W7-83 - Inject exactly one TCP packet drop at t=drop_at_s in H1 (AUD-03)
Depends on: A-W7-80
Files: bench/run.py, tests/e2e/test_bench_runner_loopback.py
Read: progress/audit/AUD-03.md, docs/spec/04-test-catalog.md (H1)
Steps:
1. Replace the pre-launch continuous `--mode nth --every 50 --packet 0` rule in `bench/run.py` with a timed single-drop helper: wait `scenario["drop_at_s"]` seconds after the client starts, install a rule matching one established data segment (e.g. `-p tcp --dport 4433 ! --syn -m statistic --mode nth --every 100000 --packet 0 -j DROP` or `-m limit` + delete immediately once `iptables -L OUTPUT -v -n -x` shows packet count >= 1), and record the exact `dropped_at_s` timestamp in `info["drop"]` so `bench/plot.py` draws the vertical drop line on TCP too.
2. Ensure the rule is always cleaned up in `finally:` even if the client exits early.
3. Add a unit test verifying `_iptables_drop_rule` excludes `--syn` and does not drop every 50th packet continuously.
Done when: `python scripts/agentkit.py run -- pytest tests/e2e/test_bench_runner_loopback.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
