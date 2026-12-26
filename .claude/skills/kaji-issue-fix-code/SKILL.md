---
description: Considers the technical validity of review findings, then fixes them (or rebuts them).
name: kaji-issue-fix-code
---

# Issue Fix Code

Fixes the implementation based on the review findings.
Rather than accepting the findings blindly, it considers their technical validity and uses fixes and rebuttals as appropriate.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

`issue_id`, `issue_ref` and `worktree_dir` are context variables.

In a manual run, `issue_id` is the first argument of `$ARGUMENTS`, and `issue_ref` is `#<issue_id>`.

## Loading background knowledge

Before starting work, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) and read only the linked sections
(coding conventions, test conventions).

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated issues found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a Rebuttal, handing over the Remaining items (source of truth for handling rebuttals)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — how far an `Agree` fix goes and how a Rebuttal under condition 4 compares benefit, cost, and remaining risk (§ 3, § 4)

## Procedure

### Step 1: Get the context

1. Use `[worktree_dir]` from the context variables. In a manual run, resolve it with [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).
   If the directory does not exist, stop with `ABORT` and point to `/kaji-issue-start [issue_id]`.

2. **Get the input (Remaining items)**: following [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, take as input only the
   Remaining items of **the latest one** of the marker-carrying `RETRY` comments whose body line 1 is
   `step=review-code` or `step=verify-code` (do not read earlier reports. Regressions found by verify-code are outside the verdict, so they are not in the Remaining items).
   `previous_verdict` (via the harness) is for reference only; the source of truth for the input is this comment.

```bash
kaji issue read-verdicts [issue_id] --for fix-code
```

   | Result | Handling |
   |--------|----------|
   | Exit code 0 | The input is `inputs[0].body` |
   | Exit code 4 | There is no marker-carrying `RETRY` comment of review-code / verify-code. Print a `---VERDICT---` block with `status: ABORT` |
   | Any other exit code | Do not go on. Print a `---VERDICT---` block with `status: ABORT`, with the exit code and stderr in the evidence |

   Note the HEAD at the start of the fix as the pre-fix SHA (the version in the Disposition table. § 1.1).

3. **Understand the current state**:

   Check the code around what the findings point at.

### Step 2: Decide how to respond

Decide `Agree` or `Rebuttal` **one at a time** for each row of the Remaining items, and build the Disposition table following [_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, splitting into child IDs: § 1.1 / § 1.2
- Rebut only when § 2 allows it
- What to write in a `Rebuttal` row: § 3
- Choose the fix of each `Agree` row by [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 3
- To reject the request itself, follow [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 4
- For findings that need a human decision (including an undecided one-way door), do not rebut; return `ABORT`

### Step 3: Make the fixes

1. **Check the changes that are already there**, before you change any file:

   ```bash
   git -C [worktree_dir] status --porcelain --untracked-files=all
   ```

   | Listed file | Handling |
   |-------------|----------|
   | Changed for the `Agree` rows of this fix (for example, an interrupted earlier fix) | Continue from it, and include it in the commit |
   | Any other change, or one you cannot tell, in a file you are not going to fix | Leave the file and its staged state as they are, and keep it out of the commit |
   | Any other change, or one you cannot tell, in a file you are going to fix | Stop before changing that file: do not commit, and return `ABORT`. In the `suggestion`, name the file and say to commit or move the existing change, then run this skill again |

   When it turns out during the fix that another file must change, check it against this list before changing it.

2. **Fix the code**:
   Fix the code only for `Agree` rows. Do not fix `Rebuttal` rows.

3. **Quality check (required before committing)**:

   Run the `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md)
   in `[worktree_dir]`, and **do not commit until all criteria are met**. If something fails, fix the cause and run it again.
   If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).

   - If a non-destructive format check of the gate FAILs on formatting differences, format with the formatter
     that the repository's procedures name, include the resulting diff in the commit, and check again.
   - How the baseline artifact changes the gate and the tests:
     [_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact).
     When a comparison is needed, it must report 0 regressions.
   - A missing artifact means a workflow without a baseline step only when you can confirm that; otherwise the baseline
     is missing. A missing or stale baseline is a failed gate, not a pass
     (stale: [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md)).

### Step 4: Commit

```bash
cd [worktree_dir] && git --literal-pathspecs add -- <fix-files> && git --literal-pathspecs commit -m "fix: address review feedback for [issue_ref]" -- <fix-files>
```

`<fix-files>` are the files changed for the `Agree` rows, including formatted, added and deleted files, and both paths of a
rename. Leave out the files that Step 3 keeps out of the commit, even if the formatter changed them. `git add` fails on a path
that `git rm` or `git mv` already removed; leave such a path out of `git add` only.

Quote each path for the shell, and keep `--literal-pathspecs`: otherwise a name such as `[id].tsx` also matches `i.tsx`, and
the staged state of that file is lost.

If every row is `Rebuttal` and there is no diff, do not create a commit (write the same SHA as the pre-fix and post-fix versions of the Disposition table).

### Step 5: Report the result

Comment on the Issue:

**Always** add `--verdict-step fix-code --verdict-status <STATUS>` to the decision comment, whatever the decision. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). Fix the decision before posting.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-code --verdict-status <STATUS> \
  --body "$(cat <<'EOF'
# Response to review findings

### Disposition table

- Input: <URL of the comment with the Remaining items used as input>
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: (summary) | Agree | (why it is fixed; for an added responsibility, the requirement it meets or the risk that remains) | (path:line, commit SHA) |
| Finding 2: (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

## Quality check results

```
(paste the output of the resolved gate commands as is, with the commands and their sources)
```

## Next step

Please confirm the fixes with `/kaji-issue-verify-code [issue_id]`.
EOF
)"
```

## Verdict output

After finishing, output the verdict in the following format:

---VERDICT---
status: PASS
reason: |
  Fixes complete
evidence: |
  Put every row of the Remaining items in the Disposition table (Agree rows fixed, Rebuttal rows follow _shared/rebuttal.md)
suggestion: |
---END_VERDICT---

**Important**: output the verdict **to stdout as is**. Separately from the Issue comment and Issue body updates, leave the final verdict block on stdout.

### Choosing the status

| status | Condition |
|--------|-----------|
| PASS | Fixes complete |
| ABORT | Cannot be fixed |
