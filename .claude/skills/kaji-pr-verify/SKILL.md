---
description: Confirms that PR review fixes were made properly. New findings are limited to regressions from the fix and failures of the tests or the gate, both included in the verdict (for review convergence).
name: kaji-pr-verify
---

# PR Verify

For a manual run, a different session from the one that made the fixes is recommended.

Checks whether the findings of the PR review were resolved, whether the fix broke anything, and whether the tests and the gate
pass on the head of the PR. The version it passes is merged without another check.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

In a workflow, use the context variables. In a manual run, `issue_id` is the first argument of `$ARGUMENTS`; Step 1 gets the PR.

## Load prerequisite knowledge

Depending on what is being changed, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) before starting work, and read only the
linked sections (coding conventions such as type hints, docstrings, and error handling; test conventions).

## Common rules

- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, judging rebuttals, result categories, handling regressions from the fix (source of truth)
- [_shared/verify-gate.md](../_shared/verify-gate.md) — running the tests and the gate, the pass condition, sorting the failures
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work (§ Use on the verifying side)

## Steps

### Step 0: provider check

This skill is for forge providers only. First resolve `provider_type`;
if it is not `github`, **do not proceed to the following steps; output an ABORT verdict and end**.

**Procedure**:

1. **Resolve `provider_type`** (priority: harness injection → manual fallback):

   ```bash
   PROVIDER_TYPE="${provider_type:-$(kaji config provider-type 2>/dev/null || true)}"
   ```

   `|| true` keeps the whole shell from failing when `kaji config provider-type` returns
   exit 2 because `[provider]` is missing in a manual run. It degrades to an empty string.

2. **Decide and output the verdict**:

   - `PROVIDER_TYPE` is `github` → proceed to Step 1
   - `PROVIDER_TYPE` is anything else (empty string / unknown value) → output the following ABORT verdict
     and end:

     ```text
     ---VERDICT---
     status: ABORT
     reason: |
       kaji-pr-verify could not resolve provider_type.
     evidence: |
       provider_type was not injected and `kaji config provider-type` failed
       (likely missing `[provider]` section in .kaji/config.toml).
     suggestion: |
       Add `[provider]` to .kaji/config.toml. See docs/cli-guides/github-mode.md.
     ---END_VERDICT---
     ```

> **Important**: The agent itself must **output the ABORT verdict to stdout, not rely on the shell's
> `exit`**. The workflow runner reads that verdict and ends the workflow with `on: ABORT: end`.

### Step 1: Get the context

1. **Identify the PR**: use `[pr_id]` and `[pr_ref]` from the context variables. If they are not there, run
   `kaji issue resolve-pr [issue_id]` and take both from its JSON. If the command fails, return `ABORT` with its stderr in
   `evidence`. Do not look for a PR in any other way.

2. **Resolve the worktree path**:
   Follow the procedure in [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get the absolute worktree path.
   If the worktree does not exist, return `ABORT` and point to `/kaji-issue-start [issue_id]`.

3. **Get the previous findings and the response report**:

   ```bash
   kaji pr view [pr_id] --comments
   kaji pr reviews [pr_id] --jq '.[] | {user: .user.login, state: .state, body: .body}'
   kaji pr review-comments [pr_id] --jq '.[] | {id: .id, in_reply_to_id: .in_reply_to_id, path: .path, line: .line, body: .body, user: .user.login}'
   ```

   If any of these commands fails, return `ABORT`; do not treat it as "no findings".

   Check the **Disposition table** of the latest "Response to review findings" comment (the overall summary) and the input named in its
   header (what `kaji-pr-fix` chose as its input: a review by Codex or a person, or the Remaining items of a `review` / `pr-verify`
   result. Do not choose the latest review again) ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2).
   If the Disposition table or the versions are missing, mark the affected rows `Unresolved / remains` following § 1.4. For inline findings,
   note `id` and `in_reply_to_id` (to map which finding belongs to which thread in Step 3.5).

4. **Check the fix diff**:

   Use the versions line of the Disposition table (pre-fix SHA → post-fix SHA) as the base (not the single previous commit).

   ```bash
   cd [worktree_dir] && git log --oneline -5
   cd [worktree_dir] && git diff <pre-fix SHA>..<post-fix SHA>
   ```

   If the SHAs are the same (all rows rebutted, no commit), there is no diff. If the post-fix SHA differs from HEAD, treat it as
   "report does not match reality" and mark the affected rows `Unresolved / remains`. When a recorded version cannot be
   referenced, follow § 1.4.

### Step 2: Confirm the fixes

#### 2.1 Decision per Disposition table row

Give each row (ID) of the Disposition table one result category of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 and the reason.
Child IDs: § 1.2.

- `Agree` rows: does the fix satisfy the intent of the finding?
- `Rebuttal` rows: never ignore one. Judge it from the three viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4

#### 2.2 New findings

Follow [_shared/rebuttal.md](../_shared/rebuttal.md) § 5. Only these are included in the verdict:

- A `Must Fix`-level regression from the fix (`Regression N`): `RETRY`
- A failure of the tests or the gate, whatever its cause: Step 3 sorts it

The following are not a reason for a send-back:

- A `Should Fix`-level issue in the places the fix changed: keep it in the report
- A discovery that relates neither to the previous findings nor to the fix: only report it, following
  [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side

### Step 3: Quality check

Three versions are compared here:

| Symbol | Version |
|--------|---------|
| T | The post-fix SHA of the Disposition table |
| H | The HEAD on which the tests and the gate ran (the full SHA recorded before the runs) |
| P | The head of the PR |

1. **Run the tests and the gate** following [_shared/verify-gate.md](../_shared/verify-gate.md) § 1. This is the last run before
   the merge. [_shared/verify-gate.md](../_shared/verify-gate.md) § 2 decides whether they pass.

   A missing baseline artifact means a workflow without a baseline step only when one of these holds. Do not decide it from
   the workflow that runs now: `/kaji-review-cycle` uses `dev.yaml` also for a PR that `docs` created.
   - The Issue has the label `type:docs`
   - The definition of the workflow that created the PR has no step with the skill `kaji-baseline-precheck`

2. **When the pass condition is not met**, sort each failure by [_shared/verify-gate.md](../_shared/verify-gate.md) § 3 and
   change the results of Step 2 accordingly.

3. **Compare with the head of the PR**. After all commands have finished, get P:

   ```bash
   kaji pr view [pr_id] --json headRefOid --jq .headRefOid
   ```

   If the command fails or prints nothing, return `ABORT`; do not treat the versions as equal.

   | Comparison | Decision |
   |------------|----------|
   | H ≠ P, whatever T is | `ABORT` |
   | H = P, T ≠ H | The affected rows are `Unresolved / remains` (Step 1-4) |
   | T = H = P | The versions are fine |

4. **Choose the status** by "Status selection criteria". For `ABORT`, also one that 1 to 3 already decided, do not resolve any
   thread: skip Step 3.5 and go to "For ABORT" in Step 4.

### Step 3.5: Resolve confirmed threads

Use the decisions as they are after Step 3: a finding whose test failed there is no longer `Fixed`. Do this for Approve and for
Changes Requested, whoever the reviewer is. Resolving closes a **whole thread**, so decide per thread:

1. Group the findings decided in Step 2, also those that Step 1 marked `Unresolved / remains`, by the **root comment ID** of their
   thread (`in_reply_to_id` of the comment, or its `id` when that is null). Findings outside inline comments, `Regression N`, and a
   new `Finding N` of Step 3 belong to no thread: leave them out.
2. Resolve a thread only when **every** finding in it is `Fixed` or `Rebuttal accepted / finding withdrawn`. Otherwise leave it open.
3. For each thread to resolve, run this **once**, as a separate command, and read its output and exit code:

   ```bash
   kaji pr resolve-thread [pr_id] --comment [root_comment_id]
   ```

   On success it prints one line of JSON, whose `result` is `resolved` or `already_resolved`. On failure the exit code is not 0
   and stderr gives the reason.
4. Write the result and the exit code of each thread in the table of Step 4. After a failure, do not retry, and do not change the
   status: write the root comment ID and the reason both in that table and in the completion report (Step 5).

### Step 4: Post the confirmation result and update the PR review state

Depending on the decision, update GitHub's formal review state. In every case, write the versions and all commands that
Step 3 ran.

#### For Approve and Changes Requested

Replace `<OPTION>` with `--approve` or `--request-changes`. For Approve, leave out "Remaining items".

```bash
kaji pr review [pr_id] <OPTION> --body-file - <<'EOF'
## PR review fix confirmation result

### Disposition table decisions

- Input: <URL of the response report> (input Remaining items: <URL>)
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Result | Reason |
|------|------|------|
| Finding 1 | `Fixed` | (why it is judged resolved) |
| Finding 2 | `Rebuttal accepted / finding withdrawn` | (decision on logic, technical, trade-off) |
| Finding 3 | `Unresolved / remains` | (why it is not resolved) |
| Finding 4 | `Rebuttal rejected / remains` | (the aspect not met and the reason) |
| Finding 5 | `Partially accepted` | (the part accepted and the smallest remaining fix) |
| Regression 1 | (included in the verdict) | (which Disposition table row's fix introduced it) |
| Finding 6 | (included in the verdict) | (failure of the tests or the gate whose cause cannot be confirmed, Step 3) |

### Remaining items

| ID | Summary | Basis | Origin |
|----|------|------|------|
| Finding 3 | (the smallest fix requested) | (path and version. For inline findings, carry over the root comment ID of the thread) | `Unresolved / remains` |
| Regression 1 | (the defect. Does not belong to a thread) | (Disposition table row, path, and version) | `Regression` |
| Finding 6 | (required outcome and the reason. Does not belong to a thread) | (failed command and its result, version) | `Initial` |

### Resolving review threads

| Root comment ID | Findings included and decisions | Result |
|---------------|--------------------|------|
| (ID) | (Finding 1: `Fixed`) | `resolved` / `already_resolved` (exit 0), or Failed (exit N): (reason) |
| (ID) | (Finding 3: `Unresolved / remains`) | Left unresolved: (remaining findings and decisions) |

### Observations outside the verdict (for reference)

| Discovery | Severity | Recommended action |
|----------|--------|----------|
| (a problem related neither to the previous findings nor to the fix) | High/Medium/Low | Separate Issue / next phase / future consideration |

### Quality check

- Tested HEAD: <full SHA>
- Head of the PR: <full SHA>

| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output. For a comparison, its `verdict` and `regressions`. For a failure, the row it went to) |
EOF
```

#### For ABORT

Only for an `ABORT` decided in Step 3. For an earlier `ABORT`, post nothing: the verdict has the reason.
Write "not obtained" for a version that Step 3 did not get.
Post an ordinary comment, because `/kaji-pr-fix` takes a posted Approve or Changes Requested as its input. If posting fails, the
status stays `ABORT`; add to the verdict that the comment was not posted.

```bash
kaji pr comment [pr_id] --body-file - <<'EOF'
## PR review fix confirmation result

ABORT: neither approved nor sent back. No thread was resolved.

- Reason: (the condition of "Status selection criteria" that applies)
- How to resume: (the same content as the `suggestion` of the verdict)
- Versions: pre-fix <SHA> → post-fix <SHA>

### Quality check

- Tested HEAD: <full SHA>
- Head of the PR: <full SHA>

| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output. Write "not run" for a command that did not run) |
EOF
```

### Step 5: Completion report

When a thread could not be resolved, print its root comment ID and the reason (exit code and the gist of stderr) before the
verdict. Threads deliberately left open are not included.

## Verdict output

After finishing, output the verdict in the following format.

```
---VERDICT---
status: PASS
reason: |
  The fixes were made properly
evidence: |
  Confirmed the fixes for all findings; no regression from the fix; the tests and the gate meet the pass condition on <SHA>,
  the head of the PR
suggestion: |
---END_VERDICT---
```

**Important**: Output the verdict **to stdout as is**.

### Status selection criteria

`ABORT` takes priority over `RETRY`: with an `ABORT` condition, sending the work back to pr-fix alone cannot move it forward.

| status | Condition |
|--------|------|
| PASS | Approve (every row is `Fixed` or `Rebuttal accepted / finding withdrawn`, there is no regression from the fix, the tests and the gate meet the pass condition, and the tested HEAD is the head of the PR) |
| RETRY | One or more rows in the Remaining items: `Unresolved / remains` / `Rebuttal rejected / remains` / the rest of `Partially accepted`, a `Regression N`, or a new `Finding N` of Step 3 |
| ABORT | The tested HEAD differs from the head of the PR, a missing required procedure, the required comparison is impossible, a failure that changing this branch does not fix, a finding that needs a human decision (including an undecided one-way door), the PR or the worktree is not found, fetching the reviews or the head of the PR failed, provider mismatch in Step 0, or another serious problem |

When the tested HEAD (H) differs from the head of the PR (P), write both versions and the post-fix SHA in the `evidence`, and how
to resume in the `suggestion`. Do not push or merge here.

| State | How to resume |
|-------|---------------|
| P is an ancestor of H (`git merge-base --is-ancestor <P> <H>` exits 0): the commits were not pushed | Push from the worktree, then `kaji run <workflow> [issue_id] --from pr-verify` |
| Anything else: the PR has a commit that the worktree does not have, and that commit has not been reviewed | A person checks that commit and brings what to keep into the worktree so that HEAD and the head of the PR are the same, then `kaji run <workflow> [issue_id] --from review-poll` |

If the original run stopped before `close` (`--before close`), add the same option.
