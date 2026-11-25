# Human checklist (things agents cannot or must not do)

## Once, before anything
- [ ] Install Python 3.10+, git, make (Windows: use WSL2 with Ubuntu; netem needs Linux anyway).
- [ ] Install opencode and log in to a model provider (`opencode` then `/connect`, `/models`). Pick the strongest model you can afford for roles A and E; a cheaper one is fine for B, C, D tasks because tasks are tiny.
- [ ] Copy this kit into the root of your empty git repo. Run `git init` and make a first commit.
- [ ] NEVER run `/init` inside opencode (it rewrites AGENTS.md).
- [ ] Run `python scripts/agentkit.py check` - it must print `OK`.

## Per person
- [ ] Each student works as ONE role (A-E). Start opencode in the repo root and type `/begin <ROLE>`.
- [ ] After each finished task: look at `progress/journal/<ID>.md` and run the reproduce-by-hand steps yourself at least once per week (this is how you learn the project).
- [ ] Review pull requests with `/review <ID>` first, then read the diff yourself.

## Human-only tasks (marked `Human: yes` in the task files)
- A-W1-04: put the real GitHub handles in CODEOWNERS; turn on branch protection (require 1 review + green CI).
- E-W1-05, E-W4-02, E-W4-04: run netem scripts on a Linux machine/VM with root; paste output into the journal if the agent cannot use sudo.
- E-W7-03: record the fallback demo video. E-W8-01: do the two full rehearsals. A-W8-01: announce code freeze, push the release tag.

## When an agent goes off the rails
1. Do not argue with it. Type `/stuck` (or stop opencode).
2. `git status` and `git diff` to see what changed. `git restore <file>` / `git switch -` to undo what you do not want.
3. Start a fresh opencode session and type `/resume`.
4. Still bad: use a stronger model for that one task, or do the task by hand using the task text.
