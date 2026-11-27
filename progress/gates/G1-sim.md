# G1 simulator verification note (owner E, task E-W1-99)

## Simulator tests

| Command | Exit code | Passing tests |
| --- | --- | --- |
| `pytest tests/sim` | 0 | 24 passed in 0.14s |

Run through `python scripts/agentkit.py run -- pytest tests/sim`; the full output and exit code are
recorded in `progress/journal/E-W1-99.md`. This covers the Week 1 simulator work, including the
G1 criterion (d) PING exchange test in `tests/sim/test_g1_ping.py`.

## Netem status reported by students

No per-student netem table has been filled in. `docs/manual/04-netem.md` has a "Results table
(fill in by hand)" with three blank rows and no laptop, OS or yes/no values. The only netem
evidence in the repository is pasted output from one unnamed human in
`progress/journal/E-W1-05.md` under "Human ran".

| Student / laptop | OS | Reported netem status | Evidence |
| --- | --- | --- | --- |
| One person, name and laptop not recorded | Not recorded | Works: yes — 5 packets sent, 5 received, 0% packet loss, average RTT 120.179 ms (about 100 ms expected) | `progress/journal/E-W1-05.md`, "Human ran" section |
| All other students | — | No status reported; the results table in `docs/manual/04-netem.md` is still blank | `docs/manual/04-netem.md`, lines 71–77 |

This is a faithful summary, not a guess: no student names, laptop models or OS values were found
anywhere in the repository, so none are invented here. The AI agent could not run the privileged
check itself: `sudo -n true` failed with "a password is required" in task E-W1-05. Netem is only
needed for the final TCP comparison; the simulator and seeded proxy work on any OS.

## Conclusion

The simulator half of G1 is green: 24 simulator tests pass. Netem is confirmed working by one
pasted human run, but the per-student verification table is still empty and should be filled by
the students themselves before the final TCP benchmark.
