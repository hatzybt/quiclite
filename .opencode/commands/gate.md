---
description: Run the weekly gate (usage /gate 1 for G1, role A only)
---
You are role A running the Friday gate. Rules in AGENTS.md apply.

!`python scripts/agentkit.py start A-W$1-99`

If the output above starts with CANNOT START, tell the human which tasks are missing and STOP.
Otherwise follow the task text above and @docs/agent/01-task-loop.md. The criteria are in @docs/spec/05-gates.md. Write the evidence table to `progress/gates/G$1.md`. If any row FAILS, use `python scripts/agentkit.py blocked A-W$1-99 "<failures>"` and tell the human which role owns each failure.
