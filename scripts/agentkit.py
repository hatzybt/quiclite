#!/usr/bin/env python3
"""agentkit - tiny helper so every agent (and student) logs work the same way.

Standard library only. Run from anywhere inside the repo:
    python scripts/agentkit.py --help
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASK_DIR = ROOT / "docs" / "agent" / "tasks"
PROGRESS = ROOT / "progress"
JOURNAL_DIR = PROGRESS / "journal"
STATUS_FILE = PROGRESS / "status.json"
CURRENT_FILE = PROGRESS / ".current"
BLOCKERS = PROGRESS / "BLOCKERS.md"
REPORT = PROGRESS / "PROGRESS.md"
MANUAL = ROOT / "docs" / "manual" / "STEPS.md"
ADR_DIR = ROOT / "docs" / "adr"

HEAD_RE = re.compile(r"^### (?P<id>[A-E]-W\d-\d\d) - (?P<title>.+?)\s*$")
FIX_RE = re.compile(r"^(?P<role>[A-E])-W(?P<week>[1-7])-80$")
IMPLICIT_DEP = "A-W1-02"  # every task needs the repo skeleton first
NO_IMPLICIT = {"A-W1-01", "A-W1-02"}
FILL = "<FILL>"
ROLES = "ABCDE"
MARK = {"todo": "[ ]", "in_progress": "[~]", "done": "[x]", "blocked": "[!]"}


def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def die(msg: str, code: int = 2) -> None:
    print(msg)
    sys.exit(code)


# --------------------------------------------------------------------------- tasks
@dataclass
class Task:
    id: str
    title: str
    body: str
    role: str
    week: int
    num: int
    depends: list[str] = field(default_factory=list)
    human: bool = False
    optional: bool = False
    virtual: bool = False

    @property
    def is_gate(self) -> bool:
        return self.num >= 90


def fix_task(role: str, week: int) -> Task:
    """Gate-fix tasks (X-Wn-80) are not written in the task files; they are generated."""
    tid = f"{role}-W{week}-80"
    body = (
        f"### {tid} - Fix gate G{week} findings for role {role}\n"
        f"Depends on: none\nOptional: yes\n"
        f"Files: only files that role {role} owns (see CODEOWNERS), plus the tests next to them\n"
        f"Read: progress/gates/G{week}.md\n"
        "Steps:\n"
        f"1. Open progress/gates/G{week}.md. Find the FAIL rows that belong to role {role}'s folders.\n"
        "2. Pick ONE failing row. Reproduce it with the exact command in that row (use `run`).\n"
        "3. Fix the code with the smallest change. Log every change. Never weaken a test.\n"
        "4. Re-run the row's command until exit code 0. Then take the next FAIL row.\n"
        "5. FAIL rows that belong to other roles: do not touch them; list them in journal section 5.\n"
        f"Done when: every FAIL row owned by role {role} in progress/gates/G{week}.md passes when you re-run its command.\n"
    )
    return Task(tid, f"Fix gate G{week} findings for role {role}", body, role, week, 80, [], False, True, True)


def parse_tasks() -> dict[str, Task]:
    tasks: dict[str, Task] = {}
    if not TASK_DIR.exists():
        return tasks
    for path in sorted(TASK_DIR.glob("*.md")):
        cur: Task | None = None
        lines: list[str] = []

        def flush() -> None:
            nonlocal cur, lines
            if cur is None:
                return
            cur.body = "\n".join(lines).rstrip() + "\n"
            for ln in lines:
                m = re.match(r"^Depends on:\s*(.*)$", ln)
                if m:
                    cur.depends = [d.strip() for d in m.group(1).split(",") if d.strip() and d.strip().lower() != "none"]
                if re.match(r"^Human:\s*yes", ln, re.I):
                    cur.human = True
                if re.match(r"^Optional:\s*yes", ln, re.I):
                    cur.optional = True
            if cur.id in tasks:
                die(f"DUPLICATE task id {cur.id} in {path.name}", 1)
            tasks[cur.id] = cur
            cur = None
            lines = []

        for ln in path.read_text(encoding="utf-8").splitlines():
            m = HEAD_RE.match(ln)
            if m:
                flush()
                tid = m.group("id")
                role, wk, num = tid[0], int(tid[3]), int(tid[5:])
                cur = Task(tid, m.group("title"), "", role, wk, num)
                lines = [ln]
            elif ln.startswith("## ") or ln.startswith("# "):
                flush()
            elif cur is not None:
                lines.append(ln)
        flush()
    return tasks


def get_task(tasks: dict[str, Task], tid: str) -> Task:
    if tid in tasks:
        return tasks[tid]
    m = FIX_RE.match(tid)
    if m:
        return fix_task(m.group("role"), int(m.group("week")))
    die(f"Unknown task id '{tid}'. Try: python scripts/agentkit.py list")
    raise SystemExit(2)


def effective_deps(t: Task, tasks: dict[str, Task]) -> list[str]:
    deps: list[str] = []
    for d in t.depends:
        m = re.match(r"^ALL-WEEK-(\d)$", d)
        if m:
            wk = int(m.group(1))
            deps += [x.id for x in tasks.values() if x.week == wk and not x.is_gate and not x.optional]
        else:
            deps.append(d)
    if t.id not in NO_IMPLICIT and not t.virtual and IMPLICIT_DEP in tasks:
        deps.append(IMPLICIT_DEP)
    if t.week >= 2 and not t.virtual:
        gate = f"A-W{t.week - 1}-99"
        if gate in tasks:
            deps.append(gate)
    if t.virtual and t.week >= 2:
        gate = f"A-W{t.week - 1}-99"
        if gate in tasks:
            deps.append(gate)
    seen: set[str] = set()
    out = []
    for d in deps:
        if d != t.id and d not in seen:
            seen.add(d)
            out.append(d)
    return out


# --------------------------------------------------------------------------- status
def load_status() -> dict[str, dict[str, str]]:
    if STATUS_FILE.exists():
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    return {}


def save_status(st: dict[str, dict[str, str]]) -> None:
    PROGRESS.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(st, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def status_of(st: dict[str, dict[str, str]], tid: str) -> str:
    return st.get(tid, {}).get("status", "todo")


def set_status(tid: str, status: str) -> None:
    st = load_status()
    st[tid] = {"status": status, "updated": now()}
    save_status(st)


def unmet(t: Task, tasks: dict[str, Task], st: dict[str, dict[str, str]]) -> list[str]:
    return [d for d in effective_deps(t, tasks) if d in tasks and status_of(st, d) != "done"]


# --------------------------------------------------------------------------- journal
JOURNAL_TEMPLATE = """# {id} - {title}

Status: in_progress
Role: {role}   Week: {week}
Started: {ts}

## 0. Task text (copied, do not edit)
````text
{body}````

## 1. Goal in my own words
{fill}

## 2. Files changed
{fill}

## 3. Result
{fill}

## 4. Reproduce by hand (for students)
{fill}

## 5. Problems and fixes
none yet

## 6. Step log (written by the helper script; add lines with `log`)
- [{ts}] STARTED
"""


def journal_path(tid: str) -> Path:
    return JOURNAL_DIR / f"{tid}.md"


def current_id() -> str | None:
    if CURRENT_FILE.exists():
        v = CURRENT_FILE.read_text(encoding="utf-8").strip()
        return v or None
    return None


def append_journal(tid: str, text: str) -> None:
    p = journal_path(tid)
    with p.open("a", encoding="utf-8") as f:
        f.write(text)


def section(text: str, n: int) -> str:
    m = re.search(rf"^## {n}\. .*?\n(.*?)(?=^## \d+\. |\Z)", text, re.S | re.M)
    return m.group(1).strip() if m else ""


# --------------------------------------------------------------------------- commands
def cmd_list(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    st = load_status()
    shown = 0
    for t in tasks.values():
        if a.role and t.role != a.role.upper():
            continue
        if a.week and t.week != a.week:
            continue
        s = status_of(st, t.id)
        if a.status and s != a.status:
            continue
        ready = "*" if s != "done" and not unmet(t, tasks, st) else " "
        tags = (" (HUMAN)" if t.human else "") + (" (optional)" if t.optional else "")
        print(f"{MARK[s]} {ready} {t.id}  {t.title}{tags}")
        shown += 1
    print(f"-- {shown} tasks. [x]=done [~]=in progress [!]=blocked [ ]=todo, *=ready to start")


def cmd_show(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    t = get_task(tasks, a.id)
    st = load_status()
    print(t.body)
    deps = effective_deps(t, tasks)
    if deps:
        print("All dependencies (explicit + implicit): " + ", ".join(f"{d}[{status_of(st, d)}]" for d in deps))


def cmd_next(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    st = load_status()
    role = a.role.upper() if a.role else None
    pool = [t for t in tasks.values() if (role is None or t.role == role)]
    for t in pool:
        if status_of(st, t.id) == "in_progress":
            print(f"RESUME: {t.id} - {t.title} (already in progress)")
            print(f"Run: python scripts/agentkit.py current")
            return
    blocked = [t for t in pool if status_of(st, t.id) == "blocked"]
    if blocked:
        print("NOTE: blocked tasks exist (see progress/BLOCKERS.md): " + ", ".join(t.id for t in blocked))
    ready = [t for t in pool if status_of(st, t.id) == "todo" and not t.optional and not unmet(t, tasks, st)]
    ready.sort(key=lambda t: (t.week, t.role, t.num))
    if ready:
        t = ready[0]
        print(f"NEXT TASK: {t.id} - {t.title}" + ("   (HUMAN STEPS INSIDE)" if t.human else ""))
        print(f"Start it with: /task {t.id}   or   python scripts/agentkit.py start {t.id}")
        return
    waiting = [t for t in pool if status_of(st, t.id) != "done" and not t.optional]
    if not waiting:
        print("ALL TASKS DONE for this selection. Tell the human.")
        return
    waiting.sort(key=lambda t: (t.week, t.role, t.num))
    print("NOTHING READY. Waiting on other tasks. Tell the human. First waiting tasks:")
    for t in waiting[:5]:
        print(f"  {t.id} - {t.title}  waits for: {', '.join(unmet(t, tasks, st)[:6])}")


def cmd_start(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    st = load_status()
    t = get_task(tasks, a.id)
    s = status_of(st, t.id)
    if s == "done":
        die(f"{t.id} is already DONE. Do not redo it. Run: python scripts/agentkit.py next {t.role}")
    cur = current_id()
    if cur and cur != t.id and status_of(st, cur) == "in_progress":
        die(f"Another task is still in progress: {cur}. Finish it (done) or give up cleanly (blocked), then start {t.id}.")
    missing = unmet(t, tasks, st)
    if missing and not a.force:
        die(f"CANNOT START {t.id}. These must be done first: {', '.join(missing)}\n"
            f"Tell the human which tasks are missing. Do not work around this.")
    JOURNAL_DIR.mkdir(parents=True, exist_ok=True)
    jp = journal_path(t.id)
    if not jp.exists():
        jp.write_text(JOURNAL_TEMPLATE.format(id=t.id, title=t.title, role=t.role, week=t.week, ts=now(),
                                              body=t.body, fill=FILL), encoding="utf-8")
        resumed = False
    else:
        append_journal(t.id, f"- [{now()}] RESUMED (status was {s})\n")
        resumed = True
    set_status(t.id, "in_progress")
    CURRENT_FILE.write_text(t.id + "\n", encoding="utf-8")
    print(f"{'RESUMED' if resumed else 'STARTED'} {t.id}. Journal: {jp.relative_to(ROOT)}")
    if t.human:
        print("*** HUMAN TASK: part of this task needs a person (see Steps). Do the parts you can, write the exact "
              "human steps in the manual, then STOP and tell the human. ***")
    print("-" * 60)
    print(t.body)
    print("-" * 60)
    print("Reminders: log after every step | run commands with `run --` | fill journal sections 1-4 | then `done`.")


def cmd_current(a: argparse.Namespace) -> None:
    cur = current_id()
    if not cur:
        print("No task in progress. Run: python scripts/agentkit.py next <ROLE>")
        return
    print(f"CURRENT TASK: {cur}\nJournal: {journal_path(cur).relative_to(ROOT)}\n--- last 25 lines of journal ---")
    lines = journal_path(cur).read_text(encoding="utf-8").splitlines()
    print("\n".join(lines[-25:]))


def need_current() -> str:
    cur = current_id()
    if not cur or not journal_path(cur).exists():
        die("No task in progress. Start one first: python scripts/agentkit.py start <ID>")
    assert cur is not None
    return cur


def cmd_log(a: argparse.Namespace) -> None:
    cur = need_current()
    msg = " ".join(a.text).strip()
    if not msg:
        die("Empty log text.")
    append_journal(cur, f"- [{now()}] {msg}\n")
    print(f"logged to {journal_path(cur).relative_to(ROOT)}")


def cmd_run(a: argparse.Namespace) -> None:
    cmd = list(a.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        die("Usage: python scripts/agentkit.py run -- <command> [args]")
    shell = len(cmd) == 1
    shown = " ".join(cmd)
    try:
        p = subprocess.run(cmd[0] if shell else cmd, shell=shell, cwd=ROOT, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True, errors="replace", timeout=a.timeout)
        code, out = p.returncode, p.stdout
    except subprocess.TimeoutExpired as e:
        code = 124
        out = (e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")) + f"\n[TIMEOUT after {a.timeout}s]"
    except FileNotFoundError as e:
        code, out = 127, f"command not found: {e}"
    lines = out.splitlines()
    print("\n".join(lines[-200:]))
    print(f"[exit code {code}]")
    cur = current_id()
    if cur and journal_path(cur).exists():
        tail = "\n".join(lines[-40:])
        trimmed = "" if len(lines) <= 40 else f"(... {len(lines) - 40} earlier lines trimmed)\n"
        append_journal(cur, f"### [{now()}] RUN: {shown}\nexit code: {code}\n````text\n{trimmed}{tail}\n````\n")
    else:
        print("WARNING: no task in progress, this run was NOT recorded. Start a task first.")
    sys.exit(code)


def check_done(tid: str) -> list[str]:
    text = journal_path(tid).read_text(encoding="utf-8")
    problems: list[str] = []
    for n, name, minlen in ((1, "Goal in my own words", 20), (2, "Files changed", 5), (3, "Result", 20),
                            (4, "Reproduce by hand", 60)):
        body = section(text, n)
        if FILL in body or len(body) < minlen:
            problems.append(f"Journal section {n} ({name}) is empty or still has {FILL}.")
    s2 = section(text, 2)
    if FILL not in s2 and not re.search(r"^\s*[-*] \S", s2, re.M):
        problems.append("Section 2 must list files as lines starting with '- '.")
    s4 = section(text, 4)
    if FILL not in s4:
        if len(re.findall(r"^\s*\d+\.\s+\S", s4, re.M)) < 3:
            problems.append("Section 4 needs at least 3 numbered steps ('1.', '2.', '3.').")
        if "```" not in s4:
            problems.append("Section 4 needs at least one fenced code block with the real commands.")
    log = text.split("## 6. ", 1)[-1]
    codes = re.findall(r"^exit code: (-?\d+)$", log, re.M)
    if not codes:
        problems.append("No command was recorded. Run the 'Done when' commands with: python scripts/agentkit.py run -- <cmd>")
    elif codes[-1] != "0":
        problems.append(f"The LAST recorded command exited with code {codes[-1]}, not 0. Fix it and re-run it with `run`.")
    steps = len(re.findall(r"^- \[[^\]]+\] STEP", log, re.M))
    if steps < 2:
        problems.append("Log at least 2 steps with: python scripts/agentkit.py log \"STEP n: ...\"")
    return problems


def cmd_done(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    t = get_task(tasks, a.id)
    jp = journal_path(t.id)
    if not jp.exists():
        die(f"No journal for {t.id}. Did you run start?")
    problems = check_done(t.id)
    if problems:
        print(f"NOT DONE: {t.id}")
        for p in problems:
            print(f"  - {p}")
        sys.exit(1)
    text = jp.read_text(encoding="utf-8")
    text = text.replace("Status: in_progress", "Status: done", 1)
    jp.write_text(text, encoding="utf-8")
    append_journal(t.id, f"- [{now()}] DONE\n")
    set_status(t.id, "done")
    if current_id() == t.id:
        CURRENT_FILE.write_text("", encoding="utf-8")
    MANUAL.parent.mkdir(parents=True, exist_ok=True)
    if not MANUAL.exists():
        MANUAL.write_text("# STEPS - the project, task by task\n\n", encoding="utf-8")
    with MANUAL.open("a", encoding="utf-8") as f:
        f.write(f"\n## {t.id} - {t.title}\n_Finished: {now()}_\n\n**Files**\n{section(text, 2)}\n\n"
                f"**What to do**\n{section(text, 4)}\n\n---\n")
    write_report()
    print(f"DONE {t.id}. Manual updated: {MANUAL.relative_to(ROOT)}")
    print(f'Now run:  git add -A && git commit -m "{t.id}: {t.title}"')


def cmd_blocked(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    t = get_task(tasks, a.id)
    reason = " ".join(a.reason).strip() or "(no reason given)"
    set_status(t.id, "blocked")
    if journal_path(t.id).exists():
        append_journal(t.id, f"- [{now()}] BLOCKED: {reason}\n")
    BLOCKERS.parent.mkdir(parents=True, exist_ok=True)
    if not BLOCKERS.exists():
        BLOCKERS.write_text("# Blockers (humans: read this first)\n\n", encoding="utf-8")
    with BLOCKERS.open("a", encoding="utf-8") as f:
        f.write(f"- [{now()}] **{t.id}** ({t.title}): {reason}  -> journal: progress/journal/{t.id}.md\n")
    if current_id() == t.id:
        CURRENT_FILE.write_text("", encoding="utf-8")
    write_report()
    print(f"BLOCKED {t.id}. Written to progress/BLOCKERS.md. STOP NOW and tell the human what you need.")


def cmd_reopen(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    t = get_task(tasks, a.id)
    set_status(t.id, "todo")
    if journal_path(t.id).exists():
        append_journal(t.id, f"- [{now()}] REOPENED by human/lead\n")
    write_report()
    print(f"{t.id} is back to todo.")


def write_report() -> None:
    tasks = parse_tasks()
    st = load_status()
    real = [t for t in tasks.values() if not t.optional]
    done = [t for t in real if status_of(st, t.id) == "done"]
    lines = [f"# Progress report (generated {now()} - do not edit by hand)", "",
             f"**Overall: {len(done)} / {len(real)} required tasks done ({100 * len(done) // max(1, len(real))} %)**", "",
             "| Role | Done | In progress | Blocked | Todo |", "| --- | --- | --- | --- | --- |"]
    for r in ROLES:
        rt = [t for t in real if t.role == r]
        c = {k: sum(1 for t in rt if status_of(st, t.id) == k) for k in MARK}
        lines.append(f"| {r} | {c['done']} | {c['in_progress']} | {c['blocked']} | {c['todo']} |")
    for title, key in (("In progress", "in_progress"), ("Blocked", "blocked")):
        lines += ["", f"## {title}"]
        items = [t for t in tasks.values() if status_of(st, t.id) == key]
        lines += [f"- {t.id} - {t.title}" for t in items] or ["- none"]
    lines += ["", "## Next ready task per role"]
    for r in ROLES:
        ready = [t for t in real if t.role == r and status_of(st, t.id) == "todo" and not unmet(t, tasks, st)]
        ready.sort(key=lambda t: (t.week, t.num))
        lines.append(f"- {r}: " + (f"{ready[0].id} - {ready[0].title}" if ready else "nothing ready"))
    recent = sorted(done, key=lambda t: st[t.id].get("updated", ""), reverse=True)[:15]
    lines += ["", "## Recently finished"] + ([f"- {t.id} - {t.title} ({st[t.id].get('updated', '')})" for t in recent] or ["- none yet"])
    PROGRESS.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def cmd_report(a: argparse.Namespace) -> None:
    write_report()
    print(REPORT.read_text(encoding="utf-8"))


def cmd_adr(a: argparse.Namespace) -> None:
    title = " ".join(a.title).strip()
    if not title:
        die("Usage: python scripts/agentkit.py adr \"short title\"")
    ADR_DIR.mkdir(parents=True, exist_ok=True)
    nums = [int(p.name[:4]) for p in ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")]
    n = max(nums + [0]) + 1
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50]
    path = ADR_DIR / f"{n:04d}-{slug}.md"
    tpl = ADR_DIR / "0000-template.md"
    base = tpl.read_text(encoding="utf-8") if tpl.exists() else "# ADR NNNN: <title>\n"
    path.write_text(base.replace("NNNN", f"{n:04d}").replace("<title>", title).replace("<YYYY-MM-DD>", dt.date.today().isoformat()),
                    encoding="utf-8")
    print(f"Created {path.relative_to(ROOT)}. Fill in every section.")


def cmd_check(a: argparse.Namespace) -> None:
    tasks = parse_tasks()
    errors: list[str] = []
    for t in tasks.values():
        for key in ("Files:", "Done when:"):
            if not re.search(rf"^{re.escape(key)}", t.body, re.M):
                errors.append(f"{t.id}: missing '{key}' line")
        if "Depends on:" not in t.body:
            errors.append(f"{t.id}: missing 'Depends on:' line")
        for d in t.depends:
            if re.match(r"^ALL-WEEK-\d$", d):
                continue
            if d not in tasks:
                errors.append(f"{t.id}: depends on unknown task {d}")
        if "```" in t.body:
            errors.append(f"{t.id}: task bodies must not contain triple backticks")
    # cycle check
    state: dict[str, int] = {}

    def visit(x: str, trail: list[str]) -> None:
        if state.get(x) == 2:
            return
        if state.get(x) == 1:
            errors.append("dependency cycle: " + " -> ".join(trail + [x]))
            return
        state[x] = 1
        for d in effective_deps(tasks[x], tasks):
            if d in tasks:
                visit(d, trail + [x])
        state[x] = 2

    for tid in tasks:
        visit(tid, [])
    if errors:
        print("PROBLEMS:")
        for e in errors:
            print("  -", e)
        sys.exit(1)
    print(f"OK: {len(tasks)} tasks, no cycles, all dependencies exist.")


def main() -> None:
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # quiet when output is piped to head
    ap = argparse.ArgumentParser(description="Task, log and progress helper for the QUIC-lite agent kit.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list", help="list tasks"); p.add_argument("--role"); p.add_argument("--week", type=int)
    p.add_argument("--status", choices=list(MARK)); p.set_defaults(f=cmd_list)
    p = sub.add_parser("show", help="print one task"); p.add_argument("id"); p.set_defaults(f=cmd_show)
    p = sub.add_parser("next", help="next ready task"); p.add_argument("role", nargs="?"); p.set_defaults(f=cmd_next)
    p = sub.add_parser("start", help="start a task"); p.add_argument("id"); p.add_argument("--force", action="store_true")
    p.set_defaults(f=cmd_start)
    p = sub.add_parser("current", help="show the task in progress"); p.set_defaults(f=cmd_current)
    p = sub.add_parser("log", help="add a line to the journal"); p.add_argument("text", nargs="+"); p.set_defaults(f=cmd_log)
    p = sub.add_parser("run", help="run a command and record it"); p.add_argument("--timeout", type=int, default=900)
    p.add_argument("cmd", nargs=argparse.REMAINDER); p.set_defaults(f=cmd_run)
    p = sub.add_parser("done", help="finish a task"); p.add_argument("id"); p.set_defaults(f=cmd_done)
    p = sub.add_parser("blocked", help="give up cleanly"); p.add_argument("id"); p.add_argument("reason", nargs="*")
    p.set_defaults(f=cmd_blocked)
    p = sub.add_parser("reopen", help="set a task back to todo (human/lead)"); p.add_argument("id"); p.set_defaults(f=cmd_reopen)
    p = sub.add_parser("report", help="regenerate progress/PROGRESS.md"); p.set_defaults(f=cmd_report)
    p = sub.add_parser("adr", help="create the next ADR file"); p.add_argument("title", nargs="+"); p.set_defaults(f=cmd_adr)
    p = sub.add_parser("check", help="validate the task files"); p.set_defaults(f=cmd_check)
    args = ap.parse_args()
    args.f(args)


if __name__ == "__main__":
    main()
