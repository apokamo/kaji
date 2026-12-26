---
description: Checks whether the design fix was done properly. New findings are limited to regressions caused by the fix (so that the review converges).
name: kaji-issue-verify-design
---

# Issue Verify Design

For a manual run, a different session from the one that did the design or the fix is recommended.

Checks whether the findings of the design review were resolved, and whether the fix broke anything.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

`issue_id`, `worktree_dir` and `design_path` are context variables.
`[design_dir]` below is the directory part of `design_path`.

In a manual run:

- `issue_id` is the first argument of `$ARGUMENTS`
- `[design_dir]` is the output of `kaji config design-dir`

## Background to load

Read the following documents before starting the work.

1. **Development procedures**: resolve the `test` procedure (test size definitions and strategy) and the `develop`
   procedure (coding conventions) with [_shared/project-procedures.md](../_shared/project-procedures.md), and read only
   the linked sections. This step runs no tests: when a category is missing, write `<category>: not defined` in the
   report and continue

## Common rules

- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, judging Rebuttals, result categories, and handling regressions caused by the fix (source of truth)
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work (§ Use on the verifying side)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — judging an alternative fix, another path with the same cause, added responsibilities, the kinds of observations outside the verdict, and the conditional cumulative comparison (§ 5)

## Procedure

### Step 1: Get the context

1. Use `[worktree_dir]` from the context variables. In a manual run, resolve it with [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).
   If the directory does not exist, stop with `ABORT` and point to `/kaji-issue-start [issue_id]`.

2. **Get the previous findings**:
   ```bash
   kaji issue view [issue_id] --comments
   ```
   Check the **Disposition table** of the latest `step=fix-design` fix report ("Design fix report") and the input comment named in its header
   (the Remaining items of the latest `RETRY` comment of `step=review-design` or `step=verify-design`)
   ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2). If the Disposition table or the version is missing, mark the
   affected rows `Unresolved / remains` according to § 1.4.

   Look at the fix diff from the version line of the Disposition table with `git -C [worktree_dir] diff <pre-fix SHA>..<post-fix SHA> -- [design_dir]/`
   ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.3). When the post-fix SHA differs from HEAD, § 1.3 applies too.
   When a recorded version cannot be referenced, follow § 1.4.

3. **Check the current design document**:
   ```bash
   cat [worktree_dir]/[design_dir]/issue-[issue_id]-*.md
   ```

### Step 2: Verify the fix

#### 2.1 Judge each row of the Disposition table

Give each row (ID) of the Remaining items one result category of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 and the
reason. Child IDs: § 1.2.

- `Agree` rows: decide by [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5 whether the fix meets the
  required outcome, also when its means differs from the example or another path with the same cause remains
- When the finding asked for a source, check only the claims that the finding names:

  | What the fix did | `Fixed` when |
  |------------------|--------------|
  | Added a primary source, or the source of a human decision | You opened it (or the copy or quote that "Accessibility rule for primary sources" in `kaji-issue-design` allows), and it supports the claim. If it cannot be opened or does not support the claim, the row is `Unresolved / remains`, not a new finding |
  | Found no human decision, and rewrote the row as an AI assumption | The rewrite follows "When a finding asks for a source" in `kaji-issue-fix-design`. For every row: you find no human decision in the places it names either, the policy itself is unchanged, and the grounds and where later steps check it are written. Only when the pre-fix design document presented the policy as a human decision, in any column: the grounds also say so and that no source was found. If a condition that applies to the row is not met, the row is `Unresolved / remains`. This does not replace a missing primary source |

- `Rebuttal` rows: never ignore one. Judge it from the three viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4.
  For condition 4 and `Not a Must Fix`, also follow [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5
- Cumulative comparison: only under the condition in [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5

#### 2.2 New findings

Follow [_shared/rebuttal.md](../_shared/rebuttal.md) § 5. A new finding is included in the verdict (`RETRY`) only when it is a
`Must Fix`-level regression caused by the fix (`Regression N`).

The following are not a reason for a send-back:

- A `Should Fix`-level issue in the places the fix changed: keep it in the report
- A `Suggestion on the fix` or an `Unrelated discovery` ([_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5): write it under
  "Observations outside the verdict". Report an `Unrelated discovery` following
  [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side

### Step 3: Comment the verification result

**Always** add `--verdict-step verify-design --verdict-status <STATUS>` to the judgment comment, whatever the judgment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `RETRY` / `ABORT`). Settle the judgment before posting.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step verify-design --verdict-status <STATUS> \
  --body-file - <<'EOF'
# Design fix verification result

## Judgment of the Disposition table

- Input: <URL of the fix report> (input Remaining items: <URL>)
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` | (basis that the fix meets the intent of the finding) |
| Finding 2 | `Rebuttal accepted / finding withdrawn` | (judgment on logic, technical, trade-off) |
| Finding 3 | `Rebuttal rejected / remains` | (viewpoints not met and the reason) |
| Regression 1 | (included in the verdict) | (which Disposition table row's fix brought it in) |

## Remaining items (for Changes Requested)

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 3 | (the minimum fix required, written as the outcome not met yet) | (path and version) | `Rebuttal rejected / remains` |
| Regression 1 | (the defect) | (Disposition table row, path and version) | `Regression` |

## Observations outside the verdict (for reference)

> **Note**: the following do not affect this judgment. Regressions caused by the fix are included in the judgment above, so they are not listed here.
> Start the Discovery column with the kind: `Suggestion on the fix` (an optional suggestion on a fix that meets the required outcome; not a reason for a send-back)
> or `Unrelated discovery` (unrelated to both the previous findings and the fix).

| Discovery | Severity | Recommended action |
|-----------|----------|--------------------|
| Suggestion on the fix: (the suggestion and the Disposition table row) | Low | Optional / consider in the future |
| Unrelated discovery: (summary of the problem) | High/Medium/Low | File a separate Issue / handle in the next phase / consider in the future |

## Judgment

[ ] Approve (ready to implement)
[ ] Changes Requested (another fix is needed)

## Next step

(For Approve)
Start the implementation with `/kaji-issue-implement [issue_id]`.

(For Changes Requested)
Fix again with `/kaji-issue-fix-design [issue_id]`.
EOF
```

## Verdict output

After the run, output the verdict in the following format:

```
---VERDICT---
status: PASS
reason: |
  The fix was done properly
evidence: |
  Confirmed the fixes of all Must Fix items
suggestion: |
---END_VERDICT---
```

**Important**: output the verdict **to stdout as is**. Apart from the Issue comment and the Issue body update, leave the final verdict block on stdout.

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | Approve (every row is `Fixed` or `Rebuttal accepted / finding withdrawn`, and there is no regression caused by the fix) |
| RETRY | One or more of `Unresolved / remains` / `Rebuttal rejected / remains` / the rest of `Partially accepted`, or one or more regressions caused by the fix |
| ABORT | A serious problem |
