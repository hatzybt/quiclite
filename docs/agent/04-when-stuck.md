# When you are stuck (the "3 strikes" rule)

You are stuck if ANY of these is true:
- the same test or command failed 3 times in a row after you changed something each time;
- the task or the spec is unclear, or two documents disagree;
- you need to edit a file that is not in your task's `Files:` line;
- a command needs `sudo`, a password, a network you do not have, or a person (marked `Human: yes`);
- you do not understand what a step is asking.

## What to do (all steps, in order)
1. Stop changing code. Do not try a "creative" fix. Do not edit tests to make them pass.
2. Log it: `python scripts/agentkit.py log "STUCK: <one sentence>"`.
3. Write the problem in your journal section 5 "Problems and fixes" using this template:
   ```
   - Symptom: <exact error text, 5 lines max>
   - Command: <exact command that failed>
   - What I tried (3 attempts): 1) ... 2) ... 3) ...
   - My guess about the cause (one line, mark it as a guess):
   - What I need: <a decision / a file permission / a fix from role X / a human action>
   ```
4. Run: `python scripts/agentkit.py blocked <ID> "<one-line reason>"`. This writes to `progress/BLOCKERS.md`.
5. Tell the human: the one-line reason, the file `progress/BLOCKERS.md`, and what you need. Then STOP. Do not start another task.

## Good reasons to ask instead of guess
- A spec detail is missing -> role A decides and writes an ADR (`python scripts/agentkit.py adr "title"`).
- A test from another role fails because of THEIR code -> note the test name and the error, tell the human which role owns it.
- A task needs a human action (CODEOWNERS handles, branch protection, `sudo` for netem, rehearsals) -> do the part you can, write the exact human steps in the manual, then stop.

## After the human unblocks you
`python scripts/agentkit.py start <ID>` again (it continues the same journal), log `RESUMED: <what changed>`, continue at Step 5 of the task loop.
