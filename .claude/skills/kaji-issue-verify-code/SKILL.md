---
description: Confirms that the code fixes were made properly. New findings are limited to regressions caused by the fix, failures of the tests or the gate, and Completion criteria found unmet, all included in the verdict (so that the review converges).
name: kaji-issue-verify-code
---

# Issue Verify Code

For a manual run, a different session from the one that did the implementation or the fix is recommended.

Checks whether the findings of the code review were resolved, and whether the fix broke anything.
The version it passes goes into the PR without another review.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

`issue_id` and `worktree_dir` are context variables.

In a manual run, `issue_id` is the first argument of `$ARGUMENTS`.

## Loading background knowledge

Before starting work, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) and read only the linked sections
(coding conventions, test conventions).

## Common rules

- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, judging rebuttals, result categories, handling of regressions caused by the fix (source of truth)
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated issues found during the work (§ Use on the verifying side)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — judging an alternative fix, another path with the same cause, added responsibilities, the kinds of observations outside the verdict, and the conditional cumulative comparison (§ 5)

## Procedure

### Step 1: Get the context

1. Use `[worktree_dir]` from the context variables. In a manual run, resolve it with [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).
   If the directory does not exist, stop with `ABORT` and point to `/kaji-issue-start [issue_id]`.

2. **Get the previous findings**:
   ```bash
   kaji issue view [issue_id] --comments
   ```
   Check the **Disposition table** of the latest `step=fix-code` fix report ("Response to review findings"), and the input comment named in its header
   (the Remaining items of the latest `step=review-code` or `step=verify-code` `RETRY` comment)
   ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2). If the Disposition table or the versions are missing, mark the
   affected rows `Unresolved / remains` following § 1.4.

3. **Check the baseline artifact**:
   Check the artifact at the fixed path following [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md).
   To judge the tests and the gate, resolve the `test` and `commit` procedures with
   [_shared/project-procedures.md](../_shared/project-procedures.md) and run them from `[worktree_dir]`.
   If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).
   Which commands to run depends on the artifact:
   [_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact).
   A missing artifact means a workflow without a baseline step only when you can confirm that.
   Do not search Issue comments as the source of truth.
   This is the last full run before the PR. Also run every `test` command that the gate does not run, and the checks for
   each kind of change in the branch diff
   ([_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change)).
   Before the runs, record `git rev-parse HEAD` and the output of `git status --porcelain --untracked-files=normal`: a
   change that disappears during the runs cannot be seen afterwards.

   **Pass condition**: every command to run exits 0, after the runs HEAD is still the recorded one, and both before and
   after the runs, `git status --porcelain --untracked-files=normal` prints nothing. When the comparison procedure
   replaces the plain test run (`known_failures`), it must also return `verdict: ok` and `regressions: []`; the known
   failures that remain do not fail it. Read the `verdict` too: a missing or stale baseline also gives exit code 0 and
   `regressions: []`.

   When the condition is not met, sort the failure by 2.3. When the artifact is missing otherwise, unreadable, or stale,
   the required comparison is impossible (2.3).

4. **Check the fix diff** from the versions line of the Disposition table ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.3).
   ```bash
   cd [worktree_dir] && git diff <pre-fix SHA>..<post-fix SHA>
   ```
   If the post-fix SHA differs from HEAD, treat it as "a mismatch between the report and the actual state" and
   mark the affected rows `Unresolved / remains`. When a recorded version cannot be referenced, follow § 1.4.

### Step 2: Confirm the fixes

#### 2.1 Decision per row of the Disposition table

Give each row (ID) of the Remaining items one result category of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 and the
reason. Child IDs: § 1.2.

- `Agree` rows: decide by [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5 whether the fix meets the
  required outcome, also when its means differs from the example or another path with the same cause remains
- `Rebuttal` rows: never ignore one. Judge it from the three viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4.
  For condition 4 and `Not a Must Fix`, also follow [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5
- Cumulative comparison: only under the condition in [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5

#### 2.2 New findings

Follow [_shared/rebuttal.md](../_shared/rebuttal.md) § 5. Only these are included in the verdict:

- A `Must Fix`-level regression caused by the fix (`Regression N`): `RETRY`
- A failure of the tests or the gate: sort it by 2.3
- A Completion criterion that you find unmet while checking the fixes, even when it relates neither to the findings nor
  to the fix: a new row `Finding N` (the next number not used in this cycle) with the Origin `Initial`, and `RETRY`. No
  later step checks the criteria. Do not check every criterion again for this, do not reopen closed findings, and leave
  out the post-workflow checks

The following are not a reason for a send-back:

- A `Should Fix`-level issue in the places the fix changed: keep it in the report
- A `Suggestion on the fix` or an `Unrelated discovery` ([_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5): write it under
  "Observations outside the verdict". Report an `Unrelated discovery` following
  [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side

#### 2.3 Failures of the tests or the gate

When the pass condition of Step 1 is not met, never return `PASS`, whatever the cause. Sort each failure by its cause:

| Cause | Handling |
|-------|----------|
| It comes from an input finding | Use the failure as evidence for that row. Choose the result category by [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 and keep the original ID (including a child ID). Do not add a row |
| The fix diff brought it in | `Regression N` (2.2) |
| It cannot be confirmed as either of the above, but changing this branch fixes it | A new row `Finding N` (the next number not used in this cycle) with the Origin `Initial` |
| Changing this branch does not fix it (a broken environment, an external service that is down) | No row. `ABORT` |
| The required comparison is impossible | No row. `ABORT`: the baseline cannot be measured again after the implementation |

In the row, write the failed command and its result in the Basis, and the required outcome and the reason in the Summary
([_shared/review-proportionality.md](../_shared/review-proportionality.md) § 2).

### Step 3: Comment the confirmation result

**Always** add `--verdict-step verify-code --verdict-status <STATUS>` to the decision comment, whatever the decision. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `RETRY` / `ABORT`). Fix the decision before posting.
For `PASS`, `head` (the full SHA recorded in Step 1) is required: `kaji issue prepare-pr` puts exactly that version into the PR.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step verify-code --verdict-status <STATUS> \
  --verdict-meta head=<SHA> \
  --body-file - <<'EOF'
# Code fix confirmation result

## Decision on the Disposition table

- Input: <URL of the fix report> (input Remaining items: <URL>)
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` | (basis that the fix meets the intent of the finding) |
| Finding 2 | `Rebuttal accepted / finding withdrawn` | (judgment on logic, technology, trade-off) |
| Finding 3 | `Unresolved / remains` | (concrete reason the fix is insufficient) |
| Regression 1 | (included in the verdict) | (which Disposition table row's fix brought it in) |
| Finding 4 | (included in the verdict) | (failure of the tests or the gate whose cause cannot be confirmed, 2.3, or a Completion criterion found unmet, 2.2) |

## Remaining items (for Changes Requested)

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 3 | (minimal fix requested, written as the outcome not met yet) | (path and version) | `Unresolved / remains` |
| Regression 1 | (required outcome and the reason) | (Disposition table row, path and version) | `Regression` |
| Finding 4 | (required outcome and the reason) | (failed command and its result, or the unmet criterion; version) | `Initial` |

## Observations outside the verdict (for reference)

> **Note**: the following does not affect this decision. Regressions caused by the fix are included in the decision above, and so are failures of the
> tests or the gate and Completion criteria found unmet, so they are not listed here. It records optional suggestions on a fix that meets the required outcome (`Suggestion on the fix`;
> not a reason for a send-back) and discoveries that relate neither to the previous findings nor to the fixes (`Unrelated discovery`).

| ID / discovery | Kind | Basis | Recommended action |
|----------------|------|-------|--------------------|
| (the suggestion) | Suggestion on the fix | (row of the Disposition table, path and version) | Optional / consider in the future |
| (summary of the issue) | Unrelated discovery | (path) | File a separate Issue / consider in the future |

## Decision

[ ] Approve (go to kaji-i-pr)
[ ] Changes Requested (fixes needed again)

## Next step

(For Approve)
Create the PR with `/kaji-i-pr [issue_id]`.

(For Changes Requested)
Fix again with `/kaji-issue-fix-code [issue_id]`.
EOF
```

## Verdict output

After finishing, output the verdict in the following format:

---VERDICT---
status: PASS
reason: |
  The fixes were made properly
evidence: |
  Confirmed the fixes of all Must Fix items; no regression caused by the fix; the tests and the gate meet the pass condition
suggestion: |
---END_VERDICT---

**Important**: output the verdict **to stdout as is**. Separately from the Issue comment and Issue body updates, leave the final verdict block on stdout.

### Choosing the status

`ABORT` takes priority over `RETRY`: with an `ABORT` condition, sending the work back to fix-code alone cannot move it forward.

| status | Condition |
|--------|-----------|
| PASS | Approve (every row is `Fixed` or `Rebuttal accepted / finding withdrawn`, there is no regression caused by the fix, no Completion criterion was found unmet, and the tests and the gate meet the pass condition of Step 1) |
| RETRY | One or more rows in the Remaining items: `Unresolved / remains` / `Rebuttal rejected / remains` / the rest of `Partially accepted`, a `Regression N`, or a new `Finding N` of 2.2 or 2.3 |
| ABORT | The required comparison is impossible, a failure that changing this branch does not fix (2.3), a missing required procedure, a finding that needs a human decision (including an undecided one-way door), or another serious problem |
