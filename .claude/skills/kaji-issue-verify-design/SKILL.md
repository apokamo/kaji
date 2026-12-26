---
description: Checks whether the design fix was done properly. New findings are limited to regressions caused by the fix (so that the review converges).
name: kaji-issue-verify-design
---

# Issue Verify Design

> **Important**: running this skill in a **different session** from the one that did the design or the fix is recommended.
> Running it in the same session can let the bias from the design work affect the verification.

Verifies the design after the fix.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

**Important**: this command checks only "whether the findings were fixed properly" and the **regressions caused by the fix** that the fix brought in.
New findings unrelated to both the fix and the previous findings are not included in the verdict. This guarantees that the review cycle converges.

The source of truth for judging Rebuttals, the result categories, and handling regressions is [_shared/rebuttal.md](../_shared/rebuttal.md). In this skill,
**regressions caused by the fix are included in the verdict** (`RETRY`).

## When to use

| Timing | Use this skill |
|--------|----------------|
| Verifying the fix after `/kaji-issue-fix-design` | ✅ Required |
| A new review is needed | ❌ Use `/kaji-issue-review-design` |

**Position in the workflow**: design → review-design → (fix → **verify**) → implement

## Input

### Through the harness (context variables)

**Always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

**Injected under conditions:**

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
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Through the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

`[design_dir]` is the directory part of `design_path`; in a manual run, it is the output of `kaji config design-dir`.

## Background to load

Read the following documents with the Read tool before starting the work.

1. **Development procedures**: resolve the `test` procedure (test size definitions and strategy) and the `develop`
   procedure (coding conventions) with [_shared/project-procedures.md](../_shared/project-procedures.md), and read only
   the linked sections. This step runs no tests: when a category is missing, write `<category>: not defined` in the
   report and continue

## Difference between verify and review

| Item | review | verify |
|------|--------|--------|
| Purpose | Full review | Fix verification only |
| New findings | Yes | **Only regressions caused by the fix** (included in the verdict) |
| Scope | The whole design | The rows of the Disposition table and the fix diff |
| When used | After the design is complete | After fix |

## Common rules

- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, judging Rebuttals, result categories, and handling regressions caused by the fix (source of truth)
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work (§ Use on the verifying side)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — judging an alternative fix, another path with the same cause, added responsibilities, the kinds of observations outside the verdict, and the conditional cumulative comparison (§ 5)

## Procedure

### Step 1: Get the context

1. Get the absolute path of the worktree by following [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).

2. **Get the previous findings**:
   ```bash
   kaji issue view [issue_id] --comments
   ```
   Check the **Disposition table** of the latest `step=fix-design` fix report ("Design fix report") and the input comment named in its header
   (the Remaining items of the latest `RETRY` comment of `step=review-design` or `step=verify-design`)
   ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2). If the Disposition table or the version is missing, mark the
   affected rows `Unresolved / remains` according to § 1.4.

   Look at the fix diff from the version line of the Disposition table with `git -C [worktree_dir] diff <pre-fix SHA>..<post-fix SHA> -- [design_dir]/`
   (do not use `HEAD~1` as the base). If the post-fix SHA differs from HEAD, treat it as "mismatch between the report and the actual state".

3. **Check the current design document**:
   ```bash
   cat [worktree_dir]/[design_dir]/issue-[issue_id]-*.md
   ```

### Step 2: Verify the fix

#### 2.1 Judge each row of the Disposition table

For each row (ID) of the Remaining items, judge the row of the Disposition table from the 3 viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4
(logic, technical, trade-off), and record a result category (`Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` /
`Rebuttal rejected / remains` / `Partially accepted`). Judge child IDs (`Finding N.1`, etc.) one by one.

- `Agree` rows: whether the fix meets the required outcome of the finding. When asked to add a primary source or the
  source of a decision, open the added source (or the copy or quote that "Accessibility rule for primary sources" in
  `kaji-issue-design` allows) and check that it supports the design claim named in the finding. If it cannot be opened or
  does not support the claim, the row is `Unresolved / remains`, not a new finding. Check only the claims the finding names
- `Rebuttal` rows: check the claimed condition, the evidence, the alternative, and the remaining risk. Do not ignore a Rebuttal.
  Under condition 4, check the three-item comparison independently ([_shared/review-proportionality.md](../_shared/review-proportionality.md) § 4)
- Apply [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5: a fix whose means differs from the example is `Fixed` when it meets the outcome; another path with the
  same cause that remains within the finding and the diff makes the row `Unresolved / remains` (not a `Regression N`); an
  added responsibility without a reason, or a simpler option, does not change the result and may be recorded as a
  `Suggestion on the fix`. Run the Cumulative comparison only under the condition in § 5; the judgment stays based on the current diff

#### 2.2 Check for regressions caused by the fix (included in the verdict)

Record a `Must Fix`-level defect newly brought in by the fix diff as a **regression caused by the fix**, separately from the original findings, with the number
`Regression N`, and **include it in the judgment** (`RETRY`). `Should Fix`-level issues in the places the fix changed are kept in the report but are not a reason for a send-back.

#### 2.3 Suggestions on the fix and unrelated new discoveries

An optional suggestion on a fix that meets the required outcome (`Suggestion on the fix`, [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 5) and discoveries
unrelated to both the previous findings and the fix (`Unrelated discovery`) are **not included in the verdict**; record them
under "Observations outside the verdict". Report unrelated discoveries following
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side.

### Step 3: Comment the verification result

**Always add the verdict marker (required)**: the judgment comment **always** gets `--verdict-step verify-design --verdict-status <STATUS>`. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `RETRY` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=verify-design status=<STATUS> -->` as body line 1, and `kaji issue resolve-verdict --step verify-design` and the runner's comment fallback identify the issuing step by this marker. Do not omit it on PASS either (adding it only under conditions is forbidden; [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Settle the judgment before posting, then decide the status.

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
Start the implementation with \`/kaji-issue-implement [issue_id]\`.

(For Changes Requested)
Fix again with \`/kaji-issue-fix-design [issue_id]\`.
EOF
```

### Step 4: Completion report

Report in the following format:

```
## Design fix verification complete

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Judgment | Approve / Changes Requested |

### Next step

- Approve: start the implementation with `/kaji-issue-implement [issue_id]`
- Changes Requested: fix again with `/kaji-issue-fix-design [issue_id]`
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
