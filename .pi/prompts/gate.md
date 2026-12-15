---
description: Run the weekly gate (usage /gate 1 for G1, role A only)
argument-hint: "<week number, e.g. 1>"
---
You are role A running the Friday gate. Rules in `AGENTS.md` apply.

**Step 0 - start the gate task.** Run `python scripts/agentkit.py start A-W$1-99` with the bash tool and read the task text it prints.

If the output starts with CANNOT START, tell the human which tasks are missing and STOP.
Otherwise follow the task text above and `docs/agent/01-task-loop.md`. The criteria are in `docs/spec/05-gates.md`. Write the evidence table to `progress/gates/G$1.md`. If any row FAILS, use `python scripts/agentkit.py blocked A-W$1-99 "<failures>"` and tell the human which role owns each failure.
