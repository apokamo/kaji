---
description: Revises the design document, or argues against the findings, based on the findings of the design review.
name: kaji-issue-fix-design
---

# Issue Fix Design

Considers whether each finding of the design review is logically valid, then updates the design document.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

`issue_id`, `issue_ref`, `worktree_dir` and `design_path` are context variables.
`[design_dir]` below is the directory part of `design_path`.

In a manual run:

- `issue_id` is the first argument of `$ARGUMENTS`, and `issue_ref` is `#<issue_id>`
- `[design_dir]` is the output of `kaji config design-dir`

## Background to load

Read the following documents before starting the work.

1. **Development procedures**: resolve the `test` procedure (test size definitions and strategy) and the `develop`
   procedure (coding conventions) with [_shared/project-procedures.md](../_shared/project-procedures.md), and read only
   the linked sections. This step runs no tests: when a category is missing, write `<category>: not defined` in the
   report and continue

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a Rebuttal, and handing over Remaining items (the source of truth for handling Rebuttals)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — how far an `Agree` fix goes and how a Rebuttal under condition 4 compares benefit, cost, and remaining risk (§ 3, § 4)

## Procedure

### Step 1: Get the context

1. Use `[worktree_dir]` from the context variables. In a manual run, resolve it with [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).
   If the directory does not exist, stop with `ABORT` and point to `/kaji-issue-start [issue_id]`.

2. **Get the input (Remaining items)**: following [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, use as input only the
   Remaining items of **the latest one** of the marker-bearing `RETRY` comments whose body line 1 is
   `step=review-design` or `step=verify-design` (do not read earlier reports). Use `previous_verdict` (through the harness) only as a reference;
   the source of truth for the input is this comment.

```bash
kaji issue read-verdicts [issue_id] --for fix-design
```

   | Result | Handling |
   |--------|----------|
   | Exit code 0 | The input is `inputs[0].body` |
   | Exit code 4 | There is no marker-carrying `RETRY` comment of review-design / verify-design. Print a `---VERDICT---` block with `status: ABORT` |
   | Any other exit code | Do not go on. Print a `---VERDICT---` block with `status: ABORT`, with the exit code and stderr in the evidence |

   Record the HEAD at the start of the fix as the pre-fix SHA (the version in the Disposition table; § 1.1).

3. **Check the current design document**:
   ```bash
   cat [worktree_dir]/[design_dir]/issue-[issue_id]-*.md
   ```

### Step 2: Decide how to respond

Consider each finding.

#### When a finding asks for a source

| What is asked for | What to do |
|-------------------|------------|
| A primary source | Add its location, and the quote or summary that supports the claim named in the finding, to "References" of the design document. For a source that the reviewer cannot open, follow "Accessibility rule for primary sources" in `kaji-issue-design` |
| The source of a human decision | Search the Issue body, the human comments, and the existing contracts first. When you find it, write that reference in "Key decision provenance", following "Provenance record format" in [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) |
| A human decision that you cannot find | Do not write it as a human decision. If it can be changed later, write it as an AI assumption, with its grounds and where later steps check it. If it is hard to change later, if you cannot tell which it is, or if the sources of truth contradict each other, return `ABORT` |

When the design document gave a human decision whose source you cannot trace, the third row applies. Keep the policy itself,
and write in the grounds of the assumption that it was recorded as a human decision and no source was found.

#### Build the Disposition table

Decide `Agree` or `Rebuttal` **one at a time** for each row of the Remaining items, and build the Disposition table following [_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, and splitting into child IDs: § 1.1 / § 1.2
- Rebut only when § 2 allows it
- What to write in a `Rebuttal` row: § 3
- Choose the fix of each `Agree` row by [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 3
- To reject the request itself, follow [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 4
- A finding that needs a human decision (including an undecided one-way door) is not rebutted; return it as `ABORT`

### Step 3: Update the design document

Change the design document only for `Agree` rows. Do not change anything for `Rebuttal` rows.

### Step 4: Commit

Before committing, follow [_shared/project-procedures.md § Before every commit](../_shared/project-procedures.md#before-every-commit):
resolve the `commit` procedure in `[worktree_dir]` and, after the worktree preparation, run its gate commands unless the
repository's documents explicitly exempt this kind of commit (quote the exemption and its source in the report).
A failing gate command means do not commit. If `commit` is missing, stop before committing and return `ABORT`
with the missing-procedure report (reason, documents searched, and an example line to add to AGENTS.md).

```bash
cd [worktree_dir] && git add [design_dir]/ && git commit -m "docs: update design for [issue_ref]"
```

When every row is `Rebuttal` and there is no diff, do not create a commit (write the same SHA as pre-fix and post-fix in the version of the Disposition table).

### Step 5: Report the result

Comment on the Issue:

**Always** add `--verdict-step fix-design --verdict-status <STATUS>` to the decision comment, whatever the decision. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). Fix the decision before posting.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-design --verdict-status <STATUS> \
  --body-file - <<'EOF'
# Design fix report

### Disposition table

- Input: <URL of the comment with the Remaining items used as input>
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: (summary) | Agree | (why it is fixed; for an added responsibility, the requirement it meets or the risk that remains) | (changed section of the design document, commit SHA) |
| Finding 2: (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

## Next step

Please verify the fix with `/kaji-issue-verify-design [issue_id]`.
EOF
```

## Verdict output

After the run, output the verdict in the following format:

```
---VERDICT---
status: PASS
reason: |
  Fix complete
evidence: |
  Put every row of the Remaining items in the Disposition table (Agree rows were fixed; Rebuttal rows follow _shared/rebuttal.md)
suggestion: |
---END_VERDICT---
```

**Important**: output the verdict **to stdout as is**. Apart from the Issue comment and the Issue body update, leave the final verdict block on stdout.

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | Fix complete |
| ABORT | Cannot be fixed |
