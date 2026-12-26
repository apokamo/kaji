---
description: Confirms that the code fixes were made properly. New findings are limited to regressions caused by the fix and failures of the tests or the gate, both included in the verdict (so that the review converges).
name: kaji-issue-verify-code
---

# Issue Verify Code

> **Important**: it is recommended to run this skill in a **different session** from the one that did the implementation/fix.
> Running it in the same session may let the bias from the implementation affect the confirmation decisions.

Confirms the code after the fixes.

**Important**: this command decides only "whether the findings were fixed properly, without breaking anything".
The only new findings it makes are regressions caused by the fix (2.2) and failures of the tests or the gate (2.3).
This guarantees that the review cycle converges.

The source of truth for judging rebuttals, the result categories, and the handling of regressions is [_shared/rebuttal.md](../_shared/rebuttal.md).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| Confirming fixes after `/kaji-issue-fix-code` | ✅ Required |
| When a new review is needed | ❌ Use `/kaji-issue-review-code` |

**Position in the workflow**: implement → review-code → (fix → **verify**) → kaji-i-dev-final-check → kaji-i-pr → close

## Input

### Via the harness (context variables)

**Always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

**Injected conditionally:**

| Variable | Type | Condition | Description |
|----------|------|-----------|-------------|
| `cycle_count` | int | Steps inside a cycle only | Current iteration number |
| `max_iterations` | int | Steps inside a cycle only | Upper limit of the cycle |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise, use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). On a manual run, derive `#<issue_id>` from `issue_id`.

## Loading background knowledge

Before starting work, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) and read only the linked sections
(coding conventions, test conventions).

## Difference between verify and review

| Item | review | verify |
|------|--------|--------|
| Purpose | Full review | Confirming fixes only |
| New findings | Yes | **Only regressions caused by the fix, and failures of the tests or the gate** (both included in the verdict) |
| Scope | Whole code | The rows of the Disposition table, and the fix diff |
| When to use | After implementation completes | After fix |

## Common rules

- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, judging rebuttals, result categories, handling of regressions caused by the fix (source of truth)
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated issues found during the work (§ Use on the verifying side)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — judging an alternative fix, another path with the same cause, added responsibilities, the kinds of observations outside the verdict, and the conditional cumulative comparison (§ 5)

## Procedure

### Step 1: Get the context

1. Get the absolute path of the worktree following [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).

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
   The pass condition depends on the artifact
   ([_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact)):

   | Artifact | Pass condition |
   |----------|----------------|
   | `known_failures` | Every gate command other than the plain test run exits 0, and the comparison procedure that the repository documents returns `verdict: ok` and `regressions: []`. The known failures that remain do not fail it. Read the `verdict` too: a missing or stale baseline also gives exit code 0 and `regressions: []` |
   | `clean` / `not_applicable` | Every command of the full tests and the gate exits 0 (`not_applicable` gives no known-failure allowance) |
   | None, and you can confirm that the workflow has no baseline step | Same as `clean` |
   | Missing otherwise, unreadable, or stale | The required comparison is impossible (2.3) |

   When the condition is not met, sort the failure by 2.3. Do not search Issue comments as the source of truth.

4. **Check the fix diff**: use the versions line of the Disposition table (pre-fix SHA → post-fix SHA) as the base (not the single preceding commit).
   ```bash
   cd [worktree_dir] && git diff <pre-fix SHA>..<post-fix SHA>
   ```
   If they are the same SHA (all rebutted, no commit), there is no diff. If the post-fix SHA differs from HEAD, treat it as "a mismatch between the report and the actual state" and
   mark the affected rows `Unresolved / remains`.

### Step 2: Confirm the fixes

#### 2.1 Decision per row of the Disposition table

For each row (ID) of the Remaining items, judge the row of the Disposition table from the three viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4
(logic, technology, trade-off), and record it with a result category (`Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` /
`Rebuttal rejected / remains` / `Partially accepted`). Judge child IDs (`Finding N.1` etc.) one child at a time.

- `Agree` rows: does the fix meet the required outcome of the finding?
- `Rebuttal` rows: check the claimed condition and the evidence, alternative, and remaining risk. Do not ignore the rebuttal.
  Under condition 4, check the three-item comparison independently ([_shared/review-proportionality.md](../_shared/review-proportionality.md) § 4)
- Apply [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5: a fix whose means differs from the example is `Fixed` when it meets the outcome; another path with the
  same cause that remains within the finding and the diff makes the row `Unresolved / remains` (not a `Regression N`); an
  added responsibility without a reason, or a simpler option, does not change the result and may be recorded as a
  `Suggestion on the fix`. Run the Cumulative comparison only under the condition in § 5; the judgment stays based on the current diff

#### 2.2 Regressions caused by the fix (included in the verdict)

Record a defect equivalent to `Must Fix` that the fix diff newly brought in as a **regression caused by the fix**, separately from the original findings, with the number
`Regression N`, and **include it in the verdict** (`RETRY`). `Should Fix`-level issues in the places the fix changed stay in the report but are not a reason for a send-back.

#### 2.3 Failures of the tests or the gate (included in the verdict)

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

#### 2.4 Suggestions on the fix and unrelated new discoveries

Do **not include in the decision** an optional suggestion on a fix that meets the required outcome (`Suggestion on the fix`,
[_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5) or discoveries that relate neither to the previous findings nor to the fixes (`Unrelated discovery`); record them
under "Observations outside the verdict" with their kind. Report unrelated discoveries following
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side.
A failure of 2.3 is not such a discovery.

### Step 3: Comment the confirmation result

**Unconditionally add the verdict marker (required)**: **always** add `--verdict-step verify-code --verdict-status <STATUS>` to the decision comment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `RETRY` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=verify-code status=<STATUS> -->` to line 1 of the body, and `kaji issue resolve-verdict --step verify-code` and the runner's comment fallback identify the issuing step by this marker. Do not omit it even for PASS (conditional adding is forbidden. [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Fix the decision before posting, then decide the status.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step verify-code --verdict-status <STATUS> \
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
| Finding 4 | (included in the verdict) | (failure of the tests or the gate whose cause cannot be confirmed, 2.3) |

## Remaining items (for Changes Requested)

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 3 | (minimal fix requested, written as the outcome not met yet) | (path and version) | `Unresolved / remains` |
| Regression 1 | (required outcome and the reason) | (Disposition table row, path and version) | `Regression` |
| Finding 4 | (required outcome and the reason) | (failed command and its result, version) | `Initial` |

## Observations outside the verdict (for reference)

> **Note**: the following does not affect this decision. Regressions caused by the fix are included in the decision above, and so are failures of the
> tests or the gate, so they are not listed here. It records optional suggestions on a fix that meets the required outcome (`Suggestion on the fix`;
> not a reason for a send-back) and discoveries that relate neither to the previous findings nor to the fixes (`Unrelated discovery`).

| ID / discovery | Kind | Basis | Recommended action |
|----------------|------|-------|--------------------|
| (the suggestion) | Suggestion on the fix | (row of the Disposition table, path and version) | Optional / consider in the future |
| (summary of the issue) | Unrelated discovery | (path) | File a separate Issue / consider in the future |

## Decision

[ ] Approve (go to kaji-i-dev-final-check)
[ ] Changes Requested (fixes needed again)

## Next step

(For Approve)
Run the final check with `/kaji-i-dev-final-check [issue_id]`.

(For Changes Requested)
Fix again with `/kaji-issue-fix-code [issue_id]`.
EOF
```

### Step 4: Completion report

```
## Code fix confirmation complete

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Decision | Approve / Changes Requested |

### Next step

- Approve: final check with `/kaji-i-dev-final-check [issue_id]`
- Changes Requested: fix again with `/kaji-issue-fix-code [issue_id]`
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
| PASS | Approve (every row is `Fixed` or `Rebuttal accepted / finding withdrawn`, there is no regression caused by the fix, and the tests and the gate meet the pass condition of Step 1) |
| RETRY | One or more rows in the Remaining items: `Unresolved / remains` / `Rebuttal rejected / remains` / the rest of `Partially accepted`, a `Regression N`, or a new `Finding N` of 2.3 |
| ABORT | The required comparison is impossible, a failure that changing this branch does not fix (2.3), a missing required procedure, a finding that needs a human decision (including an undecided one-way door), or another serious problem |
