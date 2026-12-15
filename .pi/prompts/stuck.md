---
description: Give up cleanly when stuck (3 strikes rule)
---
You are stuck. Do NOT try another idea. Follow `docs/agent/04-when-stuck.md` exactly.

**Step 0 - confirm the task.** Run `python scripts/agentkit.py current` with the bash tool and use its real output for `<ID>`.

1. Log `STUCK: <one sentence>`.
2. Write the problem in journal section 5 using the template.
3. Run `python scripts/agentkit.py blocked <ID> "<one-line reason>"`.
4. Tell the human: the reason, which file to read (`progress/BLOCKERS.md`), and what you need. Then STOP.
