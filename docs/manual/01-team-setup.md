# Team setup (GitHub)

This page is for **one person only**: whoever has admin rights on the QUIC-lite
GitHub repository (normally the tech lead, role A). Do the steps in order.
You do not need to know Python for this page.

After these steps GitHub will:

- ask the right owner to review every pull request, and
- refuse to merge into `main` until a pull request has 1 approval and the CI
  checks are green.

The file `CODEOWNERS` in the repository root already lists every path and its
owner. It still contains **placeholder** handles (`@HANDLE_A` ... `@HANDLE_E`),
so GitHub cannot use it yet.

## Who reviews whom

| Role | Owns | Reviewer |
| --- | --- | --- |
| A: tech lead, wire and connection core | `src/quiclite/wire/`, `src/quiclite/core/connection.py`, `src/quiclite/core/interfaces.py` | C |
| B: streams | `src/quiclite/core/streams/` | A |
| C: recovery and congestion | `src/quiclite/core/recovery/` | B |
| D: crypto, handshake and I/O | `src/quiclite/core/crypto/`, `src/quiclite/io/` | E |
| E: simulation, tests and benchmarks | `tests/`, `tools/`, `bench/`, CI | D |

## Step 1 - Put the real GitHub usernames in CODEOWNERS

Ask every team member for their GitHub username (the name that appears in their
profile URL, for example `https://github.com/anna` -> `anna`).

Edit `CODEOWNERS` and replace each placeholder with the real username, keeping
the `@`:

```text
/src/quiclite/wire/            @HANDLE_A   ->   /src/quiclite/wire/            @anna
```

You can do it by hand in any editor, or with one command per role (run it in the
repository root, replace `anna` with the real username):

```bash
sed -i 's/@HANDLE_A/@anna/g' CODEOWNERS
sed -i 's/@HANDLE_B/@bob/g'  CODEOWNERS
sed -i 's/@HANDLE_C/@cara/g' CODEOWNERS
sed -i 's/@HANDLE_D/@dan/g'  CODEOWNERS
sed -i 's/@HANDLE_E/@eva/g'  CODEOWNERS
```

Expected output: no output. Check that nothing is left:

```bash
grep HANDLE CODEOWNERS
```

Expected output: no output. If a line appears, that placeholder is still there.

Why: GitHub only accepts usernames that really exist. A leftover placeholder
makes the line "Unknown owner" and a pull request can then never get the
code-owner approval it needs.

Commit this change on a branch and open a pull request, so the change is
reviewed like any other. (Do not push straight to `main`.)

## Step 2 - Protect the `main` branch

1. Open the repository on GitHub.
2. Click **Settings** (top bar of the repository, needs admin rights).
3. In the left menu click **Branches** (on newer GitHub versions:
   **Rules** -> **Rulesets**, then **New ruleset** -> **New branch ruleset**).
4. Add a rule that targets the branch `main`.
5. Switch on these options:
   - **Require a pull request before merging**.
   - **Require approvals** = **1**.
   - **Require review from Code Owners**.
   - **Require status checks to pass before merging**, and select the CI job
     (the check that runs `make check`; its name starts with `CI`).
   - **Do not allow bypassing the above settings** (so admins are bound too).
6. Save the rule.

Expected result: the page shows one active rule for `main`. On a pull request,
the green **Merge** button stays grey until 1 approval and the CI check are
there.

Why: `main` must always stay green. Nobody should be able to merge their own
untested code, and every change must be read by the reviewer from the table
above.

## Step 3 - Check that it works

1. Create a small branch, change one line (for example a typo in a comment) and
   open a pull request against `main`.
2. Look at the right side of the pull request page.

Expected result:

- **Reviewers**: GitHub already requested a review from the owner of the
  changed path (the person from the table above).
- **Checks**: the CI job runs; the merge button is grey while it runs.
- Ask the reviewer to approve. Only then the merge button turns green.

If the reviewer is not requested automatically, the handle in `CODEOWNERS` is
still wrong or the rule from Step 2 is not saved. Fix that first.

Why: a rule nobody tested is often a rule that does not work.

## Done

`CODEOWNERS` has real usernames and `main` is protected. Nothing else on this
page needs to be repeated.
