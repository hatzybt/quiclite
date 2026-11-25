# The task loop (follow every step, in order)

Replace `<ROLE>` with your role letter (A, B, C, D or E) and `<ID>` with the task id (like `B-W2-03`).

## Step 0 - Check the ground (30 seconds)
```
python --version
git status --short
git branch --show-current
```
If `git status` shows many changed files that are not yours, tell the human and STOP.

## Step 1 - Find your task
```
python scripts/agentkit.py next <ROLE>
```
Or use the id the human gave you. If the answer says "nothing ready", read the "waiting on" lines to the human and STOP.

## Step 2 - Start it
```
python scripts/agentkit.py start <ID>
```
This prints the task and creates `progress/journal/<ID>.md`. Read the whole output. It will refuse to start if a dependency is not done or if another task is still in progress. That refusal is correct: do not work around it.

## Step 3 - Read only what the task says
Open the files after `Read:` in the task. Do not read the whole repository. Then edit journal section "1. Goal in my own words" (replace `<FILL>` with 2-4 sentences). If you cannot explain the goal, STOP (04-when-stuck.md).

## Step 4 - Make a branch
```
git switch -c <role-lowercase>/<ID>
```
(example: `git switch -c b/B-W2-03`). If the branch already exists use `git switch <name>`.
```
python scripts/agentkit.py log "STEP 4: on branch <name>"
```

## Step 5 - Do the task steps, one at a time
For each numbered step in the task:
1. Do only that step.
2. Log it: `python scripts/agentkit.py log "STEP n: what I did; which file; why"`.
3. If the step creates or changes code, immediately run the smallest test that covers it with `run`:
   `python scripts/agentkit.py run -- pytest tests/unit/<area>/<file>.py -q`
4. Test fails? Read the error. Fix the CODE (not the test, unless the task says the test is wrong). Run again. Log what you changed.
   Same failure 3 times -> go to `04-when-stuck.md`.

## Step 6 - Run the final checks
Run every command in the task's `Done when:` line, each with `python scripts/agentkit.py run -- ...`.
Once task A-W1-01 is done, ALSO run `python scripts/agentkit.py run -- make check` (lint + types + import check + all tests). If `make check` fails because of a file that is not yours, log it and tell the human; do not fix other people's files.

## Step 7 - Fill the journal
Open `progress/journal/<ID>.md` and replace every `<FILL>` in sections 1 to 4:
- 1. Goal in my own words
- 2. Files changed (one `- path: what changed` line per file; use `git status --short` to be sure)
- 3. Result (what works, what you tested, the exact test counts you saw)
- 4. Reproduce by hand (see `02-logging-and-manual.md`: numbered steps, commands, expected output, why)
Section 5 "Problems and fixes": write what went wrong and how it was fixed (or `none`).

## Step 8 - Close the task
```
python scripts/agentkit.py done <ID>
```
If it prints `NOT DONE:` lines, fix exactly those things and run it again.
When it says `DONE`, commit:
```
git add -A
git commit -m "<ID>: <task title>"
```
If `git remote -v` shows a remote, also run `git push -u origin <branch>`. Never force-push.

## Step 9 - Stop
Tell the human: `Task <ID> done. Journal: progress/journal/<ID>.md. Next task: <ID> - <title>.` (use `python scripts/agentkit.py next <ROLE>` for the next one). Do NOT start another task unless the human says so.

## If the session was interrupted
Run `python scripts/agentkit.py current`. It shows your unfinished task and the end of its journal. Continue from the last logged step (Step 5), do not start over.
