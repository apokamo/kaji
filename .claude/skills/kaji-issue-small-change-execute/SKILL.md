---
description: Policy, implementation, and verification phase of the dev-small workflow. Uses the Issue's decisions as the source of truth for requirements, implements a small fix, passes the required pre-commit verification, then commits and reports. Does not require a design document.
name: kaji-issue-small-change-execute
---

# Issue Small Change Execute

The `change` / `fix-change` step of dev-small (`.kaji/wf/custom/dev/dev-small.yaml`).
Using the Issue body and human decisions as the source of truth for requirements, it does short policy → baseline scope evaluation → implementation and docs →
diff review → required pre-commit verification → commit → report in one phase.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | This skill |
|--------|------------|
| dev-small `change` (first run, RETRY re-entry) / `fix-change` (after a review-side RETRY) | ✅ |
| Implementation in standard dev (`dev.yaml`, any profile) | ❌ `/kaji-issue-implement` |
| docs-only (`type:docs`) | ❌ docs workflow |

**Position in the workflow**: start → prepare → baseline → **change** → review-change → (**fix-change** → verify-change) → pr → close

## Input

### Via the harness (context variables)

| Variable | Use |
|----------|-----|
| `issue_id` / `issue_ref` / `step_id` / `verdict_path` | Target Issue, phase (`change` / `fix-change`), where the verdict is saved |
| `worktree_dir` / `branch_name` / `default_branch` / `git_remote` | Work target (the diff base is `[git_remote]/[default_branch]`) |
| `cycle_count` / `max_iterations` | May be referenced |

Do not use `design_path` even if it is injected.

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

Only when `worktree_dir` is absent, get the absolute path with [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).
When `step_id` is absent, decide the phase from the verdict markers: if the latest `RETRY` of `review-change` / `verify-change` is
newer than the latest `fix-change` report, it is `fix-change`; otherwise it is `change`
(compare the `created_at` of `kaji issue resolve-verdict [issue_id] --step <step>`).
If a marker is missing and the result comes back with `source: "artifact"`,
compare `ended_at` as an ISO 8601 time; if it is `null` (time unknown) and a comparison is needed, do not guess; stop.

From here on, `[worktree_dir]` is the injected value or the resolved absolute path. Run Bash as `cd [worktree_dir] && ...` every time.

## What to read and when

| Category | What to read | Condition |
|----------|--------------|-----------|
| Normal | Issue body and labels (`kaji issue view [issue_id] --json title,body,labels`) | Always |
| Normal | `git status --porcelain` / `git log --oneline [git_remote]/[default_branch]..HEAD` | Always |
| Normal | The latest one review-side `RETRY` report | `fix-change` |
| Normal | The latest one `RETRY` report of this step | RETRY re-entry of `change` |
| Conditional | The sections linked from the `develop` procedure, resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) | When writing code |
| Conditional | The sections linked from the `test` procedure, resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) (test size definitions and test strategy conventions) | When adding or changing tests |
| Conditional | The `test` / `commit` procedures, resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) | Before Step 7 |
| Exception | `docs/dev/baseline-check.md` | `--evaluate` is not `clean` / `not_applicable`, or the artifact is inconsistent |
| Exception | Human comments referenced by the Issue body | The body references them, or identifying the decisions is uncertain |
| Exception | [workflow_completion_criteria.md § Items to check additionally per type](../../../docs/dev/workflow_completion_criteria.md#items-to-check-additionally-per-type) | For a bug, when using a real log instead of the pre-fix Red |
| Exception | The relevant section of `docs/dev/documentation_update_criteria.md` | When unsure about the docs impact |
| Exception | The full related logs of a failed verification | When a verification fails |
| Exception | [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) | When you find an unrelated problem |

Do not read or require design documents (`draft/design/**`), the standard dev implementation procedure, the per-type guides, or the Pre-Handoff Review materials.
Do not reread the Issue's whole comment history unconditionally.

Getting the latest `RETRY` report (run only the line of this step):

```bash
kaji issue read-verdicts [issue_id] --for change      # when this step is change
kaji issue read-verdicts [issue_id] --for fix-change  # when this step is fix-change
```

| Result | Handling |
|--------|----------|
| `inputs` has one comment | `inputs[0].body` is the report. For `change`, this is a RETRY re-entry |
| `inputs` is empty (`change` only) | First run of `change`: there is no `RETRY` of this step |
| Exit code other than 0 | Do not go on. Print a `---VERDICT---` block with `status: ABORT`, with the exit code and stderr in the evidence. Exit code 4 means that `fix-change` has no input `RETRY` report |

## Procedure (change)

### Step 1: Check the prerequisites

- The worktree and branch exist.
- There is exactly one `type:*` label. Zero or several → ABORT. For `type:docs`, point to the docs workflow and ABORT
  (do not change the type).
- The "Working tree check on entry" below is satisfied.

### Step 2: Applicability check

If any of the following is not met, ABORT as out of scope (source of truth: [workflow_guide.md § dev-small applicability conditions](../../../docs/dev/workflow_guide.md)).

- The expected behavior, the target, and the acceptance criteria are clear in the Issue
- No major design decision remains (no decision on public compatibility, permission boundaries, data migration, resume handling, state persistence, merge conditions, etc.)
- The impact can be explained
- It can be checked with existing verification or a local regression test
- It can be undone with a normal revert
- The Completion criteria, excluding `### Post-workflow checks`, contain no item dev-small cannot satisfy
  (items that assume artifacts of phases dev-small does not have, such as creating a design document, conforming to a design document, or a design review.
  Examples: items from earlier kaji-issue-create templates such as "create the design document" and "cover S/M/L following the test strategy of the design document".
  Source of truth for the criteria: [workflow_guide.md § dev-small applicability conditions](../../../docs/dev/workflow_guide.md))

If the Completion criteria contain an item dev-small cannot satisfy, ABORT as out of scope **before implementing** (without going on to Step 3 or later).
When an item is hard to judge, lean toward ABORT and write the reason in the report. Do not rewrite, delete, or check the item in the Issue body.
In the report, state the matching item (quote the body text as is) and the phase it assumes that dev-small does not have, and state as a matter for humans to decide:
"change the item in the body to fit dev-small, or switch to standard dev".

### Step 3: Short policy (fix it before editing; do not wait for approval)

What to change / invariants to keep / paths to change / how to check (tests to add or change and the verification commands to run) / docs impact.
Show the Issue decisions you based it on.

### Step 4: baseline scope evaluation (once)

Repeat `--scope` for each path to change, and always pass `--worktree`.
Run the evaluator with the Python interpreter of the installed `kaji` command (the interpreter on the first line of its launcher),
which is the interpreter the agentless baseline step used. Do not use the shell's `python`: when kaji is installed in an isolated
environment (for example `uv tool install`), that `python` cannot import `kaji_harness`, and the repository's development environment
does not contain kaji either.

```bash
cd [worktree_dir] && \
  KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")") && \
  "$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \
    --evaluate --scope <path1> --scope <path2>
```

If `kaji` is not on `PATH`, the first line of its launcher does not name a Python interpreter, or that interpreter cannot import
`kaji_harness`, the evaluation cannot run: return ABORT with the command and its error. Do not skip the evaluation and do not
substitute another `python`.

- `verdict` is `missing_baseline` / `stale_baseline`, or `baseline_status` is `blocked` / `invalid` → ABORT
- `stop: true` in `known_failures`, or a known failure semantically related to the change target even with `stop: false` → ABORT
- `clean`, `not_applicable` (like `clean`, with no known-failure allowance), or unrelated `known_failures` → continue. `baseline_status` decides the Step 7 gate

### Step 5: Implement

- bug: put a regression test that fails before the fix, and confirm it passes after the fix (using a real log instead is limited to the existing escape clause)
- feature: add tests for the new behavior
- refactor: confirm with the existing tests that behavior does not change. If an improvement metric with no decided measurement method is needed, ABORT as out of scope
- Other types: same as feature
- Mark tests `small` / `medium` / `large` the way the repository's `test` conventions say. Finish docs updates in this phase

### Step 6: Implementer's diff review

With `git status` and `git diff` (including uncommitted changes), confirm there are no changes outside the Issue scope, no temporary files, and no secrets.
Do not write an auto-close hazard pattern (closing keyword + Issue number) in the commit message or the report.

### Step 7: Required pre-commit verification

Do not commit until it succeeds. If you edit after verification, verify again.

Run the `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) in `[worktree_dir]` (`cd [worktree_dir] && <resolved gate command>`).
If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).
A failing gate command is a failed verification, never a success.

- baseline `clean` / `not_applicable`: every resolved gate command PASSes as is (`not_applicable` gives no known-failure allowance)
- baseline `known_failures`: every resolved gate command other than the plain test run PASSes as is, and the comparison procedure the repository documents
  ([_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact)) replaces the plain test run and reports no regressions.
  Do not treat an empty array or the exit code alone as success. If no comparison procedure is documented, ABORT as a missing required procedure (`no_entry`)
- Additional verification depending on the change (for example a docs check if docs changed, a workflow definition check if workflow YAML changed): take the commands from the `test` procedure or the Issue, as [_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change) describes; write `<kind> check: not defined` if none is defined

### Step 8: Commit

Do this only when there is a diff to commit (in fix-change, if there is no diff, skip it and write "no new commit" and the reason in the report).
Stage the target paths explicitly and commit with the Conventional Commits prefix that matches the Issue type (feat / fix / refactor / test / docs / chore).
After the commit, confirm that `git status --porcelain` is empty, and get the full SHA of HEAD.

### Step 9: Report

Following "Report" below, leave it in this order: Issue comment → stdout → `kaji verdict publish` (publishing to `verdict_path`).

## Procedure (fix-change)

Only the differences from change are shown. Step 1 and Steps 6–9 are shared.

- The input is the Remaining items of the latest one review-side `RETRY` report (the latest one `RETRY` comment whose body has a first-line marker of
  `step=review-change` or `step=verify-change`). If it cannot be identified, ABORT.
  Following [_shared/rebuttal.md](../_shared/rebuttal.md), decide `Agree` or `Rebuttal` for each row of the Remaining items and build a Disposition table
  (format, versions, and child IDs: § 1.1 / § 1.2; conditions for a Rebuttal: § 2; what to write in a `Rebuttal` row: § 3). Fix only the `Agree` rows, and
  do not mix in improvements outside the findings. For a finding that needs a human decision, do not rebut it; ABORT. Note the HEAD at the start of the fix as the pre-fix SHA.
- For a "report SHA and HEAD mismatch" finding, check the diff of the additional commits, do Steps 6–7, and include it in the report.
  If HEAD already contains the reviewed diff and the working tree is clean, do not do the Step 8 commit (do not create an empty commit).
- If the fix produces no diff, for example because every finding was answered with a Rebuttal, do not do the Step 8 commit.
- Handle inherited dirty paths only when they were accepted by the "Working tree check on entry".
  - Implementation changes within the Issue scope (e.g., uncommitted changes from a stop before review): commit after the diff review and verification
  - Paths generated or changed by the review's verification: fix the cause (e.g., tests or settings rewriting tracked files), then
    restore to the HEAD content only the paths the report identified as coming from the verification
  - Changes outside the scope or whose intent cannot be determined: preserve them and ABORT
  - Record in the Disposition table which handling you applied
- If the fix turns out to need a major design decision, ABORT as out of scope. Also ABORT if a verification failure cannot be resolved (`fix-change` has no `RETRY`).
- Rerun the Step 4 scope evaluation only when the fix adds paths to change, and only for the added paths.

## Working tree check on entry

Do not take in a dirty tree unconditionally.

| Kind of entry | Input report | When the working tree is dirty |
|---------------|--------------|--------------------------------|
| First run of change (no report from this step) | None | Preserve as unknown changes and ABORT |
| RETRY re-entry of change | The latest `RETRY` report of this step | Inherit only if all three conditions below are met |
| fix-change | The latest review-side `RETRY` report | Inherit only if all three conditions below are met |

Conditions for inheriting:

1. The current HEAD full SHA matches the SHA written in the input report
2. Every path in the current `git status --porcelain` is in the dirty path list of the input report
3. The actual diff of each path does not contradict the cause written in the report (implementation in progress / uncommitted changes from a stop before review / changes made by verification, etc.)

If even one is not met, do not restore, stash, or commit; preserve the state and ABORT (report the affected paths and what did not match).
If the working tree is clean, on an entry with an input report check only that the written SHA matches HEAD, and ABORT the same way if it does not.

## Report

Put everything in one comment. The verdict marker on the first line is added by `kaji issue comment`.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step [step_id] --verdict-status <STATUS> --body-file - <<'EOF'
## Small change implementation report ([step_id])

(body)

---VERDICT---
(verdict block)
---END_VERDICT---
EOF
```

Items of the body:

- change: the policy (Step 3). fix-change: the following `### Disposition table` ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.1) and
  how inherited dirty paths were handled

  ```markdown
  ### Disposition table

  - Input: <URL of the comment with the Remaining items used as input>
  - Versions: pre-fix <SHA> → post-fix <SHA> (the same SHA if no commit was created)

  | Finding | Disposition | Reason | Evidence |
  |---------|-------------|--------|----------|
  | Finding 1: (summary) | Agree | (why it is fixed) | (path, commit SHA) |
  | Finding 2: (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |
  ```
- The target commit (full SHA) and a summary of the changed files
- Verification: the resolved commands and their sources, exit status, test totals, and the key points of the `--evaluate` JSON and of the comparison output. On success, do not paste the full logs; on failure, quote the relevant parts
- Docs updates and unresolved matters
- Handover state: the HEAD full SHA at the time of the report and the working tree (clean, or the cause for each dirty path)
- On ABORT: the reason for stopping (the matching condition and its basis; for a mismatch between the Completion criteria and dev-small, a quote of the item and the phase it assumes),
  matters humans need to decide (for a mismatch, the choice between changing the body and switching to standard dev), completed / not completed work, the branch, the worktree path,
  the HEAD full SHA, a summary of `git status --porcelain`, references to related reports, and a note that "a rerun starts from the beginning"

Do not copy the same explanation in full into other phases or the PR. If posting the Issue comment fails, ABORT, print the verdict to stdout, and publish it with `kaji verdict publish`.

## Side-effect boundary

Only edits and commits inside the target worktree, and posting Issue comments. Do not rewrite existing commits (amend / rebase / reset).
Do not push, create PRs, merge, change labels, create/delete worktrees, edit the Issue body, edit session-state, or start other workflows.
Even on an out-of-scope ABORT, preserve the worktree, the branch, and dirty changes.

## Verdict output

Leave the same content at the end of the work report comment and on stdout, then finally publish it to `verdict_path` with the prompt's `kaji verdict publish` (do not write `verdict_path` directly).

```text
---VERDICT---
status: PASS
reason: |
  Implemented as planned, passed the required verification, and committed
evidence: |
  HEAD <full SHA>, resolved commit gate exit 0 (N tests passed), working tree clean
suggestion: |
---END_VERDICT---
```

| step | status | Condition |
|------|--------|-----------|
| change | PASS | Implementation, required verification, commit, and report are complete, and the working tree is clean |
| change | RETRY | Implementation, verification, or reporting failures that a new session can resolve remain (dirty paths are reported with their causes) |
| change | ABORT | Out of scope (including a mismatch between the Completion criteria and dev-small), invalid type label, baseline prerequisite violation or stop, a missing required procedure (`test` / `commit`), a dirty tree or HEAD mismatch that does not meet the inheriting conditions, provider failure |
| fix-change | PASS | Every row of the Remaining items is in the Disposition table (Agree rows fixed, Rebuttal rows following § 2 and § 3), required verification and report are complete (committed if there was a diff), and the working tree is clean |
| fix-change | ABORT | Out of scope, a verification failure that cannot be resolved, a missing required procedure (`test` / `commit`), the input RETRY report cannot be identified, a dirty tree or HEAD mismatch that does not meet the inheriting conditions, uncommitted changes outside the scope or of unknown intent, provider failure |
