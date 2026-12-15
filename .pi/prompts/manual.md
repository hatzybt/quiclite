---
description: Polish the student manual entry of a finished task (usage /manual B-W2-03)
argument-hint: "<task ID, e.g. B-W2-03>"
---
You are making a student manual entry better. This command is the ONE exception to "never edit `docs/manual/STEPS.md` by hand": you may edit only the section titled `## $1 - ...` in that file.

**Step 0 - read the journal.** Run `cat progress/journal/$1.md` with the bash tool and use its real content. Never invent output.

Check the entry in `docs/manual/STEPS.md` for $1 against `docs/agent/02-logging-and-manual.md`. For every step it must have: the exact command, the expected result, and one sentence why. Fix what is missing using ONLY facts from the journal (never invent output). Then run the commands of the entry that are safe to run (nothing destructive: no `rm -rf`, no `git reset`), and add a line `Checked by <date>: steps 1-N run OK` or list what did not work. Tell the human what you changed in two sentences and STOP.
