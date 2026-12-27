---
description: Confirms that PR review fixes were made properly. New findings are limited to regressions from the fix and failures of the tests or the gate, both included in the verdict (for review convergence).
name: kaji-pr-verify
---

# PR Verify

> **Important**: Running this skill in a **different session** from the one that made the fixes is recommended.
> In the same session, bias from making the fixes can affect the confirmation.

Confirm the fixes after a PR review.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

**Important**: This skill checks only "whether the findings were fixed properly", the **regressions from the fix**, and whether
**the tests and the gate pass on the head of the PR**. Other new findings, related neither to the previous findings nor to the
fix, are not part of the verdict. This guarantees that the review cycle converges.
The version it passes is merged without another check.

The source of truth for judging rebuttals, the result categories, and handling regressions is [_shared/rebuttal.md](../_shared/rebuttal.md).
This skill **includes regressions from the fix in the verdict** (`RETRY`). A regression does not belong to an existing thread,
so it is not part of the population for thread grouping in Step 3.5.

## When to use

| Timing | Use this skill |
|-----------|-----------------|
| Fix confirmation after `/kaji-pr-fix` | ✅ Required |
| When a new review is needed | ❌ Review directly on the PR |
| Under `provider.type='github'` | ✅ Accepted (through the gh CLI) |

**Position in the workflow**: kaji-i-pr → [PR review] → (pr-fix → **pr-verify**) → close

## Arguments

```
$ARGUMENTS = <issue_id>
```

- Accepts an Issue number (the related PR is resolved automatically)

### Context variables

| Variable | Type | Description |
|------|-----|------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference |
| `provider_type` | str | `github` (currently the only provider). Used for the Step 0 guard |
| `pr_id` / `pr_ref` | str | The PR to verify (`42` / `gh:42`). Not there in a manual run, or when kaji could not decide the PR. See Step 1 |

### Resolution rules

If the context variable `issue_id` exists, use it.
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Load prerequisite knowledge

Depending on what is being changed, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) before starting work, and read only the
linked sections (coding conventions such as type hints, docstrings, and error handling; test conventions).

## Difference between verify and a new review

| Item | New review | verify |
|------|-------------|--------|
| Purpose | Full review | Fix confirmation only |
| New findings | Yes | **Only regressions from the fix and failures of the tests or the gate** (included in the verdict) |
| Scope | Whole code | Disposition table rows, the fix diff, and the tests and the gate on the head of the PR |
| When | Initial review | After pr-fix |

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

For each row of the Disposition table (ID; each child ID separately), judge with the 3 aspects of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4
(logic, technical, trade-off), and record a result category (`Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` /
`Rebuttal rejected / remains` / `Partially accepted`).

- `Agree` rows: does the fix satisfy the intent of the finding?
- `Rebuttal` rows: check the claimed condition, the evidence, the alternative, and the remaining risk. Do not ignore a rebuttal

#### 2.2 Check for regressions from the fix (included in the verdict)

A defect at the `Must Fix` level newly introduced by the fix diff is recorded as a **regression from the fix**, distinguished from the
original findings with a `Regression N` number, and **included in the verdict** (`RETRY`). A regression does not belong to an existing thread,
so it appears in the body as a row of the Remaining items and is not part of the population for thread grouping (Step 3.5). Items at the
`Should Fix` level in places changed by the fix stay in the report but are not a reason for a send-back.

#### 2.3 Unrelated new discoveries

Discoveries related neither to the previous findings nor to the fix are **not part of the verdict**; only report them following
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side.
A failure of the tests or the gate is not such a discovery, whatever its cause: Step 3 sorts it.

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

Following the decisions as they are after Step 3 (a finding whose test failed there is no longer `Fixed`), resolve the
review threads of confirmed inline findings with `kaji pr resolve-thread`. `resolveReviewThread` resolves the **whole thread**, not a single comment,
so the unit of decision is the finding and the unit of side effect is the thread:
group the per-finding decisions by thread before running it.

**Grouping procedure**:

1. List the existing findings verified this time that correspond to inline review comments.
   Findings that are not inline (comments in the PR conversation, review bodies) have no thread and are out of scope.
2. Group each finding by the **root comment ID** of the thread its comment belongs to
   (if the `in_reply_to_id` noted in Step 1-3 is null, its `id`; otherwise `in_reply_to_id`).
3. If **all** findings in the group are `Fixed` or `Rebuttal accepted / finding withdrawn`,
   the thread is a resolve target.
4. If even one `Unresolved / remains` / `Rebuttal rejected / remains` / `Partially accepted` remains in the group, do not run
   resolve on that thread and **leave it open** (so as not to close findings that are not closed).

- A `regression from the fix` (`Regression N`) does not belong to a thread, so it is not part of the grouping population. Neither is a new `Finding N` from Step 3. The grouping population is only the existing findings.
- Do not distinguish by reviewer (Codex bot / `/kaji-review` / human).
- Whether the overall decision is Approve or Changes Requested, resolve the threads that are resolve targets (grouping is per thread).

**Examples**:

| Case | Existing findings and decisions | Run resolve |
|-------|---------------|----------------|
| Mixed in the same thread | Finding A at the root of thread T = `Fixed`, finding B in a reply in T = `Unresolved / remains` | None (T stays open. In the table: "Left unresolved: B `Unresolved / remains`") |
| All closed in the same thread | A in T = `Fixed`, B = `Rebuttal accepted / finding withdrawn` | Once with the root comment ID of T |
| Mixed across threads | A in thread T1 = `Fixed`, B in thread T2 = `Unresolved / remains` | Only once with the root comment ID of T1. T2 stays open |
| Partially accepted / Rebuttal rejected | A in T = `Partially accepted` (or `Rebuttal rejected / remains`) | None (T stays open) |
| Regression from the fix | A in T = `Fixed`, 1 regression from the fix (does not belong to a thread) | Once with the root comment ID of T (the regression is not part of the population; put it in the Remaining items of the body) |

**Resolving the temporary directory**: only when there is at least one thread to resolve, before running, resolve the stderr location
`[skill_tmp_dir]` **once only** with the procedure in [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md), and reuse it in each
thread's block (do not resolve it when there are 0). If resolving fails (non-zero exit / empty stdout), do not run resolve-thread; record each
thread to resolve as "Failed: could not resolve the temporary directory" in the Step 4 table and the Step 5 completion report (the verdict
does not change).

**Run**: for each thread to resolve, run **once only** with the root comment ID.
Shell state is lost between Bash calls, so create the stderr location inside this block (do not pass variables across blocks).

```bash
err_file=$(mktemp "[skill_tmp_dir]/resolve-thread-stderr.XXXXXX") \
  || { echo "[root_comment_id]: failed (could not create the stderr location)"; exit 1; }
if out=$(kaji pr resolve-thread [pr_id] --comment [root_comment_id] 2>"$err_file"); then
  echo "[root_comment_id]: $(printf '%s\n' "$out" | jq -r .result) (rc=0)"   # resolved / already_resolved
else
  rc=$?
  echo "[root_comment_id]: failed (rc=$rc): $(head -n 3 "$err_file" | tr '\n' ' ')"
fi
rm -f "$err_file"
```

- On success (rc=0), print `result` from the CLI's one-line JSON (`resolved` = resolved this time / `already_resolved` = already resolved, nothing written).
- On failure (rc≠0; 2 = the comment is not in a thread of the PR, 3 = insufficient permission, API failure, etc.), print the CLI exit code and
  the first 3 lines of stderr (joined with spaces into one line): the verdict does not change.
  Note the root comment ID and the gist of stderr, and record them in the Step 4 table and the Step 5 completion report. Do not retry or loop.
- With `failed (could not create the stderr location)`, the CLI was not started. Record it the same as a failure; the verdict does not change.

### Step 4: Post the confirmation result and update the PR review state

Depending on the decision, update GitHub's formal review state. In every case, write the versions and all commands that
Step 3 ran.

#### For Approve

```bash
kaji pr review [pr_id] --approve --body-file - <<'EOF'
## PR review fix confirmation result

### Disposition table decisions

- Input: <URL of the response report> (input Remaining items: <URL>)
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Result | Reason |
|------|------|------|
| Finding 1 | `Fixed` | (why it is judged resolved) |
| Finding 2 | `Rebuttal accepted / finding withdrawn` | (decision on logic, technical, trade-off) |

### Resolving review threads

| Root comment ID | Findings included and decisions | Result |
|---------------|--------------------|------|
| (ID) | (Finding 1: `Fixed`) | resolved / already_resolved / Failed: (reason) / Left unresolved: (remaining findings and decisions) |

### Observations outside the verdict (for reference)

> **Note**: The following are discoveries related neither to the previous findings nor to the fix; they do not affect this decision.

| Discovery | Severity | Recommended action |
|----------|--------|----------|
| (summary of the problem) | High/Medium/Low | Separate Issue / next phase / future consideration |

### Quality check

- Tested HEAD: <full SHA>
- Head of the PR: <full SHA>

| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output. For a comparison, its `verdict` and `regressions`) |
EOF
```

#### For Changes Requested

```bash
kaji pr review [pr_id] --request-changes --body-file - <<'EOF'
## PR review fix confirmation result

### Disposition table decisions

- Input: <URL of the response report> (input Remaining items: <URL>)
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Result | Reason |
|------|------|------|
| Finding 1 | `Fixed` | (why it is judged resolved) |
| Finding 2 | `Unresolved / remains` | (why it is not resolved) |
| Finding 3 | `Rebuttal rejected / remains` | (the aspect not met and the reason) |
| Finding 4 | `Partially accepted` | (the part accepted and the smallest remaining fix) |
| Regression 1 | (included in the verdict) | (which Disposition table row's fix introduced it) |
| Finding 5 | (included in the verdict) | (failure of the tests or the gate whose cause cannot be confirmed, Step 3) |

### Remaining items

| ID | Summary | Basis | Origin |
|----|------|------|------|
| Finding 2 | (the smallest fix requested) | (path and version. For inline findings, carry over the inline comment ID of the input Remaining items) | `Unresolved / remains` |
| Regression 1 | (the defect. Does not belong to a thread) | (Disposition table row, path, and version) | `Regression` |
| Finding 5 | (required outcome and the reason. Does not belong to a thread) | (failed command and its result, version) | `Initial` |

### Resolving review threads

| Root comment ID | Findings included and decisions | Result |
|---------------|--------------------|------|
| (ID) | (Finding 1: `Fixed`) | resolved / already_resolved / Failed: (reason) |
| (ID) | (Finding 2: `Unresolved / remains`) | Left unresolved: (remaining findings and decisions) |

### Quality check

- Tested HEAD: <full SHA>
- Head of the PR: <full SHA>

| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output, and for a failure, the row it went to) |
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

Report in the following format.

```
## PR review fix confirmation complete

| Item | Value |
|------|-----|
| PR | [pr_ref] |
| Issue | [issue_ref] |
| Decision | Approve / Changes Requested / ABORT |

### Threads that could not be resolved

| Root comment ID | Reason |
|---------------|------|
| (ID) | (reason resolve-thread failed; gist of stderr) |

(Write "None" if there were no failures. Threads deliberately left open are not included here)

### Next step

- Approve: merge the PR and clean up with `/kaji-issue-close [issue_id]`
- Changes Requested: fix again with `/kaji-pr-fix [issue_id]`
- ABORT: the `suggestion` of the verdict
```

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

Whether threads were resolved does not affect the status. The status is decided only by the result of the fix confirmation
(threads that could not be resolved stay in the Step 4 confirmation comment and the Step 5 completion report, and the workflow proceeds).
