---
description: Confirms that PR review fixes were made properly. New findings are limited to regressions from the fix (for review convergence).
name: kaji-pr-verify
---

# PR Verify

> **Important**: Running this skill in a **different session** from the one that made the fixes is recommended.
> In the same session, bias from making the fixes can affect the confirmation.

Confirm the fixes after a PR review.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

**Important**: This skill checks only "whether the findings were fixed properly" and the **regressions from the fix**.
New findings related neither to the previous findings nor to the fix are not part of the verdict. This guarantees that the review
cycle converges.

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
| `default_branch` | str | Default branch name (`main`, etc.). Used to resolve the temporary directory in Step 3.5 (`_shared/skill-tmp-resolve.md`). Not injected in a manual start, so Step 3.5 gets it from `kaji config default-branch` |

### Resolution rules

If the context variable `issue_id` exists, use it.
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

Via the harness, `pr_id` / `pr_ref` are injected into the prompt automatically (`_resolve_pr_context_safe` in `runner.py` looks up the PR from the branch through `GitHubProvider.resolve_pr_context()` and expands them). In a manual run, and when auto-resolve fails (branch not pushed / PR not created), get them in Step 1 from `kaji pr list --head` as a fallback. Build `pr_ref` in the form `gh:<pr_id>` (following `PRContext` in `kaji_harness.providers.models`).

## Load prerequisite knowledge

Depending on what is being changed, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) before starting work, and read only the
linked sections (coding conventions such as type hints, docstrings, and error handling; test conventions).

## Difference between verify and a new review

| Item | New review | verify |
|------|-------------|--------|
| Purpose | Full review | Fix confirmation only |
| New findings | Yes | **Only regressions from the fix** (included in the verdict) |
| Scope | Whole code | Disposition table rows and the fix diff |
| When | Initial review | After pr-fix |

## Common rules

- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, judging rebuttals, result categories, handling regressions from the fix (source of truth)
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

1. **Identify the PR**:
   When injected by the harness, `pr_id` / `pr_ref` are already expanded in the prompt (`{{pr_id}}` / `{{pr_ref}}`). Only in a manual run, or when auto-resolve failed, get the branch name from the `> **Branch**:` line of the Issue body as a fallback, then:

   ```bash
   PR_JSON=$(kaji pr list --head "[branch_name]" --json number,title --jq '.[0]')
   pr_id=$(echo "$PR_JSON" | jq -r '.number')
   pr_ref="gh:${pr_id}"
   ```

2. **Resolve the worktree path**:
   Follow the procedure in [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get the absolute worktree path.

3. **Get the previous findings and the response report**:

   ```bash
   kaji pr view [pr_id] --comments
   kaji pr reviews [pr_id] --jq '.[] | {user: .user.login, state: .state, body: .body}'
   kaji pr review-comments [pr_id] --jq '.[] | {id: .id, in_reply_to_id: .in_reply_to_id, path: .path, line: .line, body: .body, user: .user.login}'
   ```

   Check the **Disposition table** of the latest "Response to review findings" comment (the overall summary) and the input named in its
   header (the latest Changes Requested on the PR, or the Remaining items of the latest pr-verify result) ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2).
   If the Disposition table or the versions are missing, mark the affected rows `Unresolved / remains` following § 1.4. For inline findings,
   note `id` and `in_reply_to_id` (to map which finding belongs to which thread in Step 3.5).

4. **Check the fix diff**:

   Use the versions line of the Disposition table (pre-fix SHA → post-fix SHA) as the base (not the single previous commit).

   ```bash
   cd [worktree_dir] && git log --oneline -5
   cd [worktree_dir] && git diff <pre-fix SHA>..<post-fix SHA>
   ```

   If the SHAs are the same (all rows rebutted, no commit), there is no diff. If the post-fix SHA differs from HEAD, treat it as
   "report does not match reality" and mark the affected rows `Unresolved / remains`.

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

### Step 3: Quality check

Run the `commit` procedure (the pre-commit gate) resolved with
[_shared/project-procedures.md](../_shared/project-procedures.md) in `[worktree_dir]`.
If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).

### Step 3.5: Resolve confirmed threads

Following the decisions of Step 2, resolve the review threads of confirmed inline findings with
`kaji pr resolve-thread`. `resolveReviewThread` resolves the **whole thread**, not a single comment,
so the unit of decision is the finding and the unit of side effect is the thread:
group the per-finding decisions by thread before running it.

**Grouping procedure**:

1. List the existing findings verified this time that correspond to inline review comments.
   Findings that are not inline (comments in the PR conversation, review bodies) have no thread and are out of scope.
2. Group each finding by the **root comment ID** of the thread its comment belongs to
   (if the `in_reply_to_id` noted in Step 1-3 is null, its `id`; otherwise `in_reply_to_id`).
3. If **all** findings in the group are `Fixed` or `Rebuttal accepted / finding withdrawn` (Step 2.1),
   the thread is a resolve target.
4. If even one `Unresolved / remains` / `Rebuttal rejected / remains` / `Partially accepted` remains in the group, do not run
   resolve on that thread and **leave it open** (so as not to close findings that are not closed).

- A `regression from the fix` (`Regression N`) does not belong to a thread, so it is not part of the grouping population. The grouping population is only the existing findings.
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

Decide the `[default_branch]` passed to the resolve procedure as follows.

- The context variable `default_branch` is injected (via the harness): use that value.
- It is not injected (manual `/kaji-pr-verify <issue_id>`): before the resolve procedure, run the following command once in the worktree, and use
  the single line of its stdout (`provider.github.default_branch` determined by `.kaji/config.toml` and the overlay; `main` if unset) as
  `[default_branch]`. Do not assume and substitute `main` (in a repo whose default branch is not `main`, the checkout of the
  default branch cannot be identified and resolving fails).

```bash
cd [worktree_dir] && kaji config default-branch
```

If this command exits non-zero or its stdout is empty, treat it the same as a failure to resolve the temporary directory
(do not run resolve-thread, record "Failed: could not resolve the temporary directory", and do not change the verdict).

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

Depending on the decision, update GitHub's formal review state.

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

- `commit` gate (resolved commands): PASS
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

### Remaining items

| ID | Summary | Basis | Origin |
|----|------|------|------|
| Finding 2 | (the smallest fix requested) | (path and version. For inline findings, carry over the inline comment ID of the input Remaining items) | `Unresolved / remains` |
| Regression 1 | (the defect. Does not belong to a thread) | (Disposition table row, path, and version) | `Regression` |

### Resolving review threads

| Root comment ID | Findings included and decisions | Result |
|---------------|--------------------|------|
| (ID) | (Finding 1: `Fixed`) | resolved / already_resolved / Failed: (reason) |
| (ID) | (Finding 2: `Unresolved / remains`) | Left unresolved: (remaining findings and decisions) |

### Quality check

- `commit` gate (resolved commands): PASS / FAIL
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
| Decision | Approve / Changes Requested |

### Threads that could not be resolved

| Root comment ID | Reason |
|---------------|------|
| (ID) | (reason resolve-thread failed; gist of stderr) |

(Write "None" if there were no failures. Threads deliberately left open are not included here)

### Next step

- Approve: merge the PR and clean up with `/kaji-issue-close [issue_id]`
- Changes Requested: fix again with `/kaji-pr-fix [issue_id]`
```

## Verdict output

After finishing, output the verdict in the following format.

```
---VERDICT---
status: PASS
reason: |
  The fixes were made properly
evidence: |
  Confirmed the fixes for all findings, the commit gate passed
suggestion: |
---END_VERDICT---
```

**Important**: Output the verdict **to stdout as is**.

### Status selection criteria

| status | Condition |
|--------|------|
| PASS | Approve (every row is `Fixed` or `Rebuttal accepted / finding withdrawn`, and there is no regression from the fix) |
| RETRY | 1 or more remaining `Unresolved / remains` / `Rebuttal rejected / remains` / `Partially accepted`, or 1 or more regressions from the fix |
| ABORT | A serious problem / provider mismatch in Step 0 |

Whether threads were resolved does not affect the status. The status is decided only by the result of the fix confirmation
(threads that could not be resolved stay in the Step 4 confirmation comment and the Step 5 completion report, and the workflow proceeds).
