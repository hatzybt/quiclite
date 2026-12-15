---
description: Weekly progress summary for humans
---
**Step 0 - gather the numbers.** Run these with the bash tool and use only their real output:

```
python scripts/agentkit.py report
cat progress/BLOCKERS.md 2>/dev/null || echo 'no blockers file yet'
```

Summarise for the team in at most 12 lines: how many tasks are done, what each role finished recently, what is blocked and who must unblock it, and what is next for each role. Do not edit any file. Do not invent numbers: use only the output above.
