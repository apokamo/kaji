---
description: The independent review and final check step of the dev-small workflow. In a context separate from the implementation session, it checks the actual diff against the acceptance conditions, runs the quality checks itself, and judges the PR prerequisites and the completion criteria. It does not edit tracked files.
name: kaji-issue-small-change-review
---

# Issue Small Change Review

The `review-change` / `verify-change` steps of dev-small (`.kaji/wf/custom/dev/dev-small.yaml`).
Do not review in the same context as the session that implemented the change (the workflow starts this step in a separate session).
Compare the Issue's decisions and acceptance conditions with the actual diff, run the quality checks yourself once against HEAD,
check the PR prerequisites and the completion criteria, and judge. If a fix is needed, send it back to the implementation side (`fix-change`).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | This skill |
|--------|-----------|
| dev-small `review-change` (after `change` PASS) / `verify-change` (after `fix-change` PASS) | ✅ |
| Code review in the standard dev workflow | ❌ `/kaji-issue-review-code` |
| Review on the PR | ❌ `/kaji-review` / `/kaji-pr-verify` |

**Position in the workflow**: change → **review-change** → (fix-change → **verify-change**) → pr → review-poll → close

## Input

### Through the harness (context variables)

| Variable | Use |
|----------|-----|
| `issue_id` / `issue_ref` / `step_id` / `verdict_path` | The target Issue, the phase (`review-change` / `verify-change`), where the verdict is saved |
| `worktree_dir` / `branch_name` / `default_branch` / `git_remote` | What is reviewed (the base of the diff range is `[git_remote]/[default_branch]`) |
| `cycle_count` / `max_iterations` | May be referenced |

Do not use `design_path` even if it is injected.

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

Only when there is no `worktree_dir`, get the absolute path with [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).
When there is no `step_id`, decide the phase from the verdict markers: if the latest `fix-change` `PASS` is newer than the latest review-type report,
use `verify-change`; otherwise use `review-change` (compare the `created_at` of `kaji issue resolve-verdict [issue_id] --step <step>`).
If a marker is missing and the result comes back with `source: "artifact"`,
compare `ended_at` as an ISO 8601 time; if it is `null` (time unknown) and a comparison is needed, stop instead of guessing.

From here on, `[worktree_dir]` is the injected value or the resolved absolute path. Run Bash as `cd [worktree_dir] && ...` every time.

## What to read

| Kind | What to read | Condition |
|------|--------------|-----------|
| Normal | Issue body and labels (`kaji issue view [issue_id] --json title,body,labels`) | Always |
| Normal | The latest `change` `PASS` report | review-change |
| Normal | The latest `fix-change` `PASS` report, and the latest review-type `RETRY` report just before it that it responded to | verify-change |
| Normal | `git diff [git_remote]/[default_branch]...HEAD` and the changed files themselves | review-change |
| Normal | `git diff <fully reviewed SHA>..HEAD` and the changed files themselves | verify-change (the starting point is below) |
| Normal | Your own verification output (on success: exit status, totals, JSON) | Always |
| Exception | `docs/dev/baseline-check.md` | `known_failures` / baseline mismatch |
| Exception | The full related log of a failed verification | When a verification fails |
| Exception | The sections linked from the `test` / `develop` procedures, resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) | When you need to judge whether tests are adequate or whether conventions are broken |
| Exception | [shared_skill_rules.md § Avoiding auto close keywords](../../../docs/dev/shared_skill_rules.md#auto-close-keyword-avoidance) | When you are unsure how to judge a hazard pattern |
| Exception | [workflow_completion_criteria.md § When the body has no checkboxes](../../../docs/dev/workflow_completion_criteria.md#when-the-body-has-no-checkboxes) | When the completion criteria are not in checkbox form |
| Normal | [_shared/rebuttal.md](../_shared/rebuttal.md) (the source of truth for the Disposition table, judging Rebuttals, result categories, and how regressions caused by a fix are handled) | verify-change |
| Exception | [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) | When you find an unrelated problem |

Do not read or require the design document, the Pre-Handoff Review report, or the final-check report. Do not reread the whole comment history of the Issue unconditionally.

Getting the input reports (match the verdict marker on line 1 exactly, and take the latest one):

```bash
# review-change: the latest change PASS
kaji issue view [issue_id] --json comments \
  | jq -r '[.comments[] | select(.body | test("^<!-- kaji-verdict: step=change status=PASS -->"))] | last | .body'
# verify-change: the latest fix-change PASS, and the latest review-type report (RETRY findings and the fully reviewed range)
kaji issue view [issue_id] --json comments \
  | jq -r '[.comments[] | select(.body | test("^<!-- kaji-verdict: step=fix-change status=PASS -->"))] | last | .body'
kaji issue view [issue_id] --json comments \
  | jq -r '[.comments[] | select(.body | test("^<!-- kaji-verdict: step=(review-change|verify-change) status=RETRY -->"))] | last | .body'
```

## Procedure (review-change)

### Step 1: Check the prerequisites

- There must be exactly one `type:*` label. Zero, several, or `type:docs` → ABORT.
- If there is no input report (the latest `step=change status=PASS` marker) → ABORT.

### Step 2: Check the state

- Record the full HEAD SHA. If it does not match the SHA in the input report, include the range of the extra commits in the findings.
- If `git status --porcelain` is not empty, read the diff for each path and write the cause (uncommitted changes from a stop before review / cause unknown, etc.)
  in the findings. Do not touch the files.
- In either case, do not stop the review; run the full review in Step 3 against the committed `[git_remote]/[default_branch]...HEAD`
  (uncommitted changes are outside the review and stay in the findings).

### Step 3: Review viewpoints (all of `[git_remote]/[default_branch]...HEAD`)

| Viewpoint | What to check |
|-----------|---------------|
| (a) Requirements met | The Issue's decisions, acceptance conditions, and invariants are met |
| (b) Scope mixing | There are no changes outside the Issue scope, outside the type's responsibility, or unrelated side fixes |
| (c) Adequate verification | A regression test for a bug, tests of the new behavior for a feature, no behavior change for a refactor, change-specific verification for docs / metadata-only |
| (d) Docs consistency | Docs that correspond to a change in behavior or operation are updated |
| (e) Auto-close rules | Commit messages, added / changed files, and reports have no hazard pattern (a closing keyword + an Issue number) |
| (f) Applicability still holds | No large design decision (public compatibility, permission boundaries, data migration, etc.) has appeared |
| (g) Reports match reality | The SHA, changed files, and verification in the report match the actual ones |

(b) and (e) gather the Pre-Handoff Review viewpoints of the standard dev workflow into this independent review.

Example of a mechanical hazard pattern check:

```bash
cd [worktree_dir] && git log [git_remote]/[default_branch]..HEAD --format='%B' | \
  grep -iE '\b(clos(e[sd]?|ing)|fix(e[sd]|ing)?|resolv(e[sd]?|ing)|implement(s|ing|ed)?)\s*:?\s*#[0-9]'
```

### Step 4: Your own quality checks (once, against HEAD)

If the working tree was dirty in Step 2, the results would not correspond to HEAD, so do not run them; record "not run (dirty tree)"
(this is never PASS. The next verify-change runs them on HEAD).

1. Scope evaluation: pass each path of `git diff --name-only [git_remote]/[default_branch]...HEAD` to `--scope`, one flag per path. Always pass `--worktree`.
   Run the evaluator with the Python interpreter of the installed `kaji` command (the interpreter on the first line of its launcher),
   which is the interpreter the agentless baseline step used. Do not use the shell's `python`: when kaji is installed in an isolated
   environment (for example `uv tool install`), that `python` cannot import `kaji_harness`.

   ```bash
   cd [worktree_dir] && \
     KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")") && \
     "$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \
       --evaluate --scope <path1> --scope <path2>
   ```

   If `kaji` is not on `PATH`, the first line of its launcher does not name a Python interpreter, or that interpreter cannot import
   `kaji_harness`, the evaluation cannot run: return ABORT with the command and its error (do not skip it and do not substitute another `python`).

   `missing_baseline` / `stale_baseline` / `blocked` / `invalid`, or `known_failures` with `stop: true` or a semantic relation → ABORT.
   `clean` / `not_applicable` (no known-failure allowance) / unrelated `known_failures` → continue.
2. gate: run the `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) in `[worktree_dir]` (`cd [worktree_dir] && <resolved gate command>`).
   If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).
   - `clean` / `not_applicable`: every resolved gate command PASSes as is
   - `known_failures`: every resolved gate command other than the plain test run PASSes as is, and the comparison procedure the repository documents
     ([_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact)) replaces the plain test run and reports no regressions.
     Do not treat an empty array or an exit code alone as success. If no comparison procedure is documented, ABORT as a missing required procedure (`no_entry`)
3. Extra verification for the change (for example a docs check when docs change, a workflow definition check when workflow YAML changes): take the commands from the `test` procedure or the Issue, as [_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change) describes; write `<kind> check: not defined` if none is defined.

On failure, quote the related log and return RETRY. After verification, check `git status --porcelain` again; if a tracked file changed, write the changed paths
and the cause "changed by verification (<command name>)" in the findings, keep the changes, and return RETRY (do not revert, do not commit).

### Step 5: Judge

Evaluate in this order.

- **First**, whether or not there are blocking findings, scan the completion criteria except `### Post-workflow checks`;
  if any item cannot be met on the lightweight route (items that assume an artifact of a step dev-small does not have, such as writing a design document,
  following a design document, or a design review. Source of truth for the criteria: the applicability of dev-small in [workflow_guide.md](../../../docs/dev/workflow_guide.md)), return ABORT. This takes priority over RETRY.
  When you are unsure about an item, lean toward ABORT and write the basis of the judgment in the report.
  - In the report, write the item (quote the body text as is), the step dev-small does not have that it assumes, and what a person must decide
    (whether to change the item in the body to fit dev-small, or to switch to the standard dev workflow).
    List any blocking findings found at the same time separately from the ABORT reason (do not make them RETRY).
  - Do not rewrite, delete, or check items in the Issue body.
- There is a blocking finding → RETRY. Write each finding as `Finding N` with file:line, basis, and the expected fix. Do not return RETRY for preferences,
  out-of-scope improvements, or future improvements alone (they may be written as non-blocking observations).
- Not applicable (it turns out that a large design decision, public compatibility, permission boundaries, etc. are needed) → ABORT.
- No findings →
  1. Check every item of the completion criteria except `### Post-workflow checks` against HEAD. An unmet item that can be met is RETRY
     (items that cannot be met on the lightweight route were already ABORTed by the first check).
  2. PR prerequisites: the working tree is clean, HEAD == the verified SHA, and there is at least one commit ahead of `[default_branch]`.
  3. Fetch the Issue body again and update only the checked items to `[x]`. Leave the post-workflow items as `[ ]`. On failure, ABORT.

     ```bash
     kaji issue view [issue_id] --json body -q '.body' > <tmp>/issue-body.md
     # Change "- [ ]" to "- [x]" only for the checked items
     kaji issue edit [issue_id] --commit --body-file <tmp>/issue-body.md
     ```

  4. PASS.

### Step 6: Report

Following "Report" below, leave the result in this order: Issue comment → stdout → `kaji verdict publish` (publishing to `verdict_path`).

## Procedure (verify-change)

Only the differences from review-change are shown. The input report for Step 1 is the latest `fix-change` `PASS` report (ABORT if there is none). Steps 2 and 4–6 are shared.

- Starting point of the check range: use the **fully reviewed SHA** recorded in the latest review-type report.
  If none is recorded (the first full review has not finished), or that SHA is not an ancestor of HEAD
  (`git merge-base --is-ancestor <SHA> HEAD` is non-zero), run the full review of Step 3 against `[git_remote]/[default_branch]...HEAD`
  under the same rules as review-change (new findings allowed), and record its completion in the report.
- **Judging the Disposition table (required on both paths)**: whether or not there is a fully reviewed SHA, judge the fix-change **Disposition table**
  for each finding in the previous RETRY report (each row of the Remaining items) row by row on the
  3 viewpoints (logic, technical, trade-off) of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4, and record a result category (`Fixed` / `Unresolved / remains` /
  `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted`). Even when you go on to the full review above, do this judgment
  separately from the full review, and put rows that are not closed in the Remaining items with their original IDs (including child IDs) (keep them apart from findings found in the full review).
  If the Disposition table or the versions are missing, mark those rows `Unresolved / remains` following § 1.4. The versions in the Disposition table are used to compare the report with reality.
  Do not reopen closed findings.
- When there is a fully reviewed SHA, the check range is the Disposition table judgment above and the effect of the fixes in `git diff <fully reviewed SHA>..HEAD`
  (regressions, scope, auto-close rules).
  New RETRY is allowed only for regressions caused by a fix, verification failure on HEAD, completion criteria unmet on HEAD, mismatch between the report and reality,
  and a dirty working tree (so that the review cycle converges). Record a **regression caused by the fix** with a `Regression N`
  number, apart from the original findings; it is **included in the verdict** (`RETRY`). Findings unrelated to both the previous findings and the fixes are not included in the verdict;
  only report them, following the verify-side usage in [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md)
  (this limit does not apply to the full review above or to the checks on HEAD).
- However, this narrowed check range does not apply to the check in the first part of Step 5 for "completion criteria that cannot be met on the lightweight route".
  Run it every time against the Issue body at HEAD; if found, ABORT, which takes priority over RETRY.
- Update the fully reviewed range in the report to the HEAD you finished checking.

## Report

Put it all in one comment. `kaji issue comment` adds the verdict marker on line 1.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step [step_id] --verdict-status <STATUS> --body-file - <<'EOF'
## Small change review result ([step_id])

(body)

---VERDICT---
(verdict block)
---END_VERDICT---
EOF
```

Items in the body:

- The full SHA reviewed, references to the input reports (step, created_at), the verdict
- Findings (`Finding N`: file:line, basis, expected fix) or observations. For verify-change, the result category of each Disposition table row, and regressions caused by a fix (`Regression N`)
- On RETRY: Remaining items (`| ID | Summary | Basis | Origin |`. Rows that are not closed, and regressions and new findings included in the verdict)
- Observations outside the verdict for verify-change (findings unrelated to both the previous findings and the fixes. Not included in the verdict)
- Your own verification: the resolved commands and their sources, exit status, totals, the key points of the `--evaluate` JSON and of the comparison output, or "not run" and why
- The result of checking the completion criteria and of updating the body, the PR prerequisites
- **Fully reviewed range**: the SHA up to which the full review of `[default_branch]...<SHA>` finished. If it has not finished, "not completed" with the range not reviewed and why
- Handoff state: the full HEAD SHA at report time and the working tree (clean, or the cause for each dirty path)
- On ABORT: the reason for stopping (the condition and its basis), what a person needs to decide, the branch, worktree path, full HEAD SHA,
  a summary of `git status --porcelain`, references to the related reports, and the note "rerun from the beginning"

Do not paste the full verification log on success. If posting the Issue comment fails, return ABORT, print the verdict to stdout, and publish it with `kaji verdict publish`.

## Side-effect boundary

Only posting the Issue comment and, on `PASS`, updating the checkboxes in the Issue body. Do not edit tracked files, commit, push, create a PR, merge,
change labels, create/remove worktrees, edit session-state, or start other workflows. A human review does not replace the verification and judgment of this step.

## Verdict output

Leave the same content at the end of the work report comment and on stdout, and finally publish it to `verdict_path` with the prompt's `kaji verdict publish` (do not write `verdict_path` directly).

```text
---VERDICT---
status: PASS
reason: |
  The full review found nothing, my own verification on HEAD succeeded, and the completion criteria were checked
evidence: |
  HEAD <full SHA>, resolved commit gate exit 0 (N tests passed), N completion criteria items updated to [x]
suggestion: |
---END_VERDICT---
```

| status | Condition (shared by review-change / verify-change) |
|--------|------|
| PASS | The full review of `[git_remote]/[default_branch]...HEAD` has finished, no findings, the working tree is clean, your own verification on HEAD succeeded, every completion criteria item was checked and the body updated, and the PR prerequisites are met |
| RETRY | A blocking finding that needs a specific fix (including uncommitted changes, SHA mismatch, verification failure, a tracked file changed by verification, and unmet completion criteria that can be met on the lightweight route) |
| ABORT | Not applicable, completion criteria that cannot be met on the lightweight route (takes priority over RETRY whether or not there are blocking findings), missing input report, baseline stop criteria, a missing required procedure (`test` / `commit`), invalid type label, failure to update the Issue body or post the comment |
