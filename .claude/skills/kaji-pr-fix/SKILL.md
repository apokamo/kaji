---
description: Fixes code, commits, and replies to reviews based on the review comments on a PR.
name: kaji-pr-fix
---

# PR Fix

Address the code review comments on a PR.
Do not accept findings blindly; examine their technical validity and choose between fixing and a rebuttal.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|-----------|-----------------|
| After review comments (Changes Requested, etc.) are posted on the PR | ✅ Required |
| Before PR creation (review inside the Issue workflow) | ❌ Use `/kaji-issue-fix-code` |
| Under `provider.type='github'` | ✅ Accepted (through the gh CLI) |

**Position in the workflow**: kaji-i-pr → [PR review] → (**pr-fix** → pr-verify) → close

## Arguments

```
$ARGUMENTS = <issue_id>
```

- Accepts an Issue number (the related PR is resolved automatically)

### Context variables

| Variable | Type | Description |
|------|-----|------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `provider_type` | str | `github` (currently the only provider). Used for the Step 0 guard |
| `git_remote` | str | git remote name (resolved from the `provider.<type>.git_remote` config; the fallback when unspecified is defined in `kaji_harness.config`). Used as the `git push` argument in Step 4 |

### Resolution rules

If the context variable `issue_id` exists, use it.
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

Via the harness, `pr_id` / `pr_ref` are injected into the prompt automatically (`_resolve_pr_context_safe` in `runner.py` looks up the PR from the branch through `GitHubProvider.resolve_pr_context()` and expands them). In a manual run, and when auto-resolve fails (branch not pushed / PR not created), get them in Step 1 from `kaji pr list --head` as a fallback. Build `pr_ref` in the form `gh:<pr_id>` (following `PRContext` in `kaji_harness.providers.models`).

## Load prerequisite knowledge

Depending on what is being changed, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) before starting work, and read only the
linked sections (coding conventions such as type hints, docstrings, and error handling; test conventions).

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a Rebuttal, handing over Remaining items (the source of truth for handling rebuttals)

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
       kaji-pr-fix could not resolve provider_type.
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

3. **Get the review comments**:

   ```bash
   kaji pr view [pr_id] --comments
   kaji pr reviews [pr_id] --jq '.[] | {id: .id, user: .user.login, state: .state, submitted_at: .submitted_at, body: .body}'
   kaji pr review-comments [pr_id] --jq '.[] | {id: .id, pull_request_review_id: .pull_request_review_id, in_reply_to_id: .in_reply_to_id, path: .path, line: .line, body: .body, user: .user.login}'
   ```

   **Note**: This fetch is for checking the state of the PR; it is not the list of reply targets (it also includes comments of
   old reviews, other reviews, replies, and closed findings). The reply targets in Step 5.1 are only the inline comment IDs
   tied to rows of the input below (Remaining items, or the mapping of an external review).

   `kaji pr reviews` / `kaji pr review-comments` fetch all pages and combine them into one array before applying `--jq`
   (the GitHub API default is 30 items per page; reviews and inline comments on page 2 and later are not missed).
   If fetching fails on a page partway through, they exit non-zero and output no partial result.

   **Input (Remaining items)**: following [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, take the single latest
   Changes Requested on the PR as input. If the result comment of `kaji-pr-verify` is the latest, take only its Remaining items as input
   (do not read earlier reports). A `Regression N` that does not belong to a thread appears in the body as a row of the Remaining
   items. Note the HEAD at the start of the fix as the pre-fix SHA.
   Note the inline comment IDs in the basis of the rows of the Remaining items (the IDs written by `/kaji-review`, and the IDs that
   `kaji-pr-verify` carried over to rows that are not closed) as the reply targets of those rows.

   **Mapping an external review that has no Remaining items**: if the latest Changes Requested is from something other than
   `/kaji-review` (a person or an external bot) and has no Remaining items, tie the target review and its inline comments together by
   review ID before numbering. Do not tie them by reviewer name or post time (if the same reviewer posts Changes Requested several
   times, you cannot tell which review a finding belongs to).

   1. Fetch all pages of the PR's reviews and inline comments with `kaji pr reviews` / `kaji pr review-comments`.
      If the fetch fails (exits non-zero), ABORT so as not to choose from a partial result. If the fetch succeeds, proceed with the
      mapping regardless of the count
   2. Among those with `state == "CHANGES_REQUESTED"`, take the `id` of the review with the latest `submitted_at` (by `id` if the
      times are equal) as `REVIEW_ID`
   3. Among the inline comments, treat only those with `pull_request_review_id == REVIEW_ID` and `in_reply_to_id == null`
      (thread root comments) as the inline findings of that review. Comments belonging to other reviews and
      replies are not numbered
   4. Number the findings in the body of that review from the top, followed by the inline comments from 3. in ascending `id` order,
      as `Finding 1`, `Finding 2` ..., and use that as the input Remaining items (if one finding appears both in the body and inline,
      put it in one row and write both in the basis)

   ```bash
   # rebuttal: pr-fix-external-review
   # kaji pr reviews / review-comments combine all pages into one array before applying --jq.
   # If fetching fails on a page partway through they exit non-zero, so ABORT instead of choosing from a partial result
   abort_mapping() {
     printf '%s\n' '---VERDICT---' 'status: ABORT' 'reason: |' \
       '  Cannot identify the Changes Requested review and inline comments to map.' \
       'evidence: |' \
       '  kaji pr reviews / review-comments failed, or there was no review with state CHANGES_REQUESTED' \
       'suggestion: |' \
       '  Check the review state of the PR and the kaji connection, then rerun /kaji-pr-fix [issue_id]' \
       '---END_VERDICT---'
     exit 1
   }
   REVIEW_ID=$(kaji pr reviews [pr_id] --jq '[.[] | select(.state == "CHANGES_REQUESTED")] | if length == 0 then "NONE" else (sort_by(.submitted_at, .id) | last | .id | tostring) end') || REVIEW_ID=""
   # Empty (fetch failed), NONE (no Changes Requested), or not a number: ABORT so as not to pick up findings of another review
   case "$REVIEW_ID" in
     ''|NONE|*[!0-9]*) abort_mapping ;;
   esac
   REVIEW_BODY=$(kaji pr reviews [pr_id] --jq ".[] | select(.id == ${REVIEW_ID}) | {id: .id, user: .user.login, submitted_at: .submitted_at, body: .body}") || abort_mapping
   ROOT_COMMENTS=$(kaji pr review-comments [pr_id] --jq "[.[] | select(.pull_request_review_id == ${REVIEW_ID} and .in_reply_to_id == null)] | sort_by(.id) | .[] | {id: .id, path: .path, line: .line, body: .body}") || abort_mapping
   # Reply targets (Step 5.1) are only the IDs of the root comments that belong to this review
   REPLY_IDS=$(printf '%s\n' "$ROOT_COMMENTS" | jq -s -r 'map(.id | tostring) | join(" ")') || abort_mapping
   printf '%s\n' "$REVIEW_BODY"
   [ -z "$ROOT_COMMENTS" ] || printf '%s\n' "$ROOT_COMMENTS"
   printf 'REPLY_IDS=%s\n' "$REPLY_IDS"
   ```

   Put this mapping (`REVIEW_ID`, `Finding N` ↔ body item / inline comment ID) before the Disposition table as the "Input mapping",
   and do all later checks with these IDs. `REPLY_IDS` are the reply targets in Step 5.1.

4. **Understand the current state**:
   Check the code around the place each finding points to.

### Step 2: Decide how to respond

For each row of the Remaining items, **one at a time**, decide `Agree` or `Rebuttal`, and build the Disposition table following
[_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, splitting into child IDs: § 1.1 / § 1.2
- Conditions under which a Rebuttal is allowed: § 2 (do not rebut outside those conditions)
- What to write in a `Rebuttal` row: § 3
- Findings that need a human decision (including an undecided one-way door) are not rebutted; return `ABORT`

### Step 3: Make the fixes

1. **Fix the code**:
   Fix the code only for `Agree` rows. Do not fix `Rebuttal` rows.

2. **Quality check (required before committing)**:

   Run the `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md)
   in `[worktree_dir]`.
   If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).

   **Do not commit until everything passes**.

### Step 4: Commit & push

```bash
cd [worktree_dir] && git add . && git commit -m "fix: address PR review feedback for [issue_ref]"
cd [worktree_dir] && git push [git_remote]
```

If every row is `Rebuttal` and there is no diff, do not create a commit (write the same SHA as the pre-fix and post-fix versions in the Disposition table).

### Step 5: Reply to the review on the PR

#### 5.1 Thread replies to inline comments

The reply targets are only the inline comment IDs tied to the input of Disposition table rows
([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2).

- When the input is Remaining items (the Changes Requested of `/kaji-review`, or the result of `kaji-pr-verify`): the inline comment ID in the basis of that row
- When the input is the mapping of an external review: among the `REPLY_IDS` of Step 1.3 (root comments belonging to the latest Changes Requested),
  the ID mapped to that row

Do not reply to comments that are only visible in the general fetch of Step 1.3 (`kaji pr review-comments`) (old reviews, other reviews, replies,
closed findings). Do not reply to IDs that have no row in the Disposition table either.

```bash
kaji pr reply-to-comment [pr_id] --to [comment_id] --body "(summary of the Disposition table row)"
```

Write the comment IDs you replied to in the evidence of the Disposition table. `kaji-pr-verify` groups threads by these IDs, and on `RETRY`
carries the same IDs over to the basis of rows that are not closed (they become the reply targets of the next `kaji-pr-fix`).

- **`Agree` rows**: briefly explain the fix and add the commit hash
- **`Rebuttal` rows**: reply with a summary of the reason and evidence from the Disposition table
- **`Regression N` that does not belong to a thread**: no thread reply; answer it in the Disposition table of the overall summary in 5.2

#### 5.2 Post the overall summary

Post the overall summary as a top-level PR comment:

```bash
kaji pr comment [pr_id] --body-file - <<'EOF'
## Response to review findings

### Disposition table

- Input: <comment URL of the Remaining items used as input (Changes Requested or the pr-verify result comment)>
- Input mapping (only for an external review without Remaining items): `Finding 1` = body item 1 / `Finding 2` = inline comment <ID> …
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Disposition | Reason | Evidence |
|------|------|------|------|
| Finding 1: (summary) | Agree | (why fix it) | (path:line, commit SHA, comment ID of the thread replied to) |
| Finding 2: (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

### Quality check

- `commit` gate (resolved commands): PASS

### Next step

Please confirm the fixes with `/kaji-pr-verify [issue_id]`.
EOF
```

### Step 6: Completion report

Report in the following format.

```
## PR review response complete

| Item | Value |
|------|-----|
| PR | [pr_ref] |
| Issue | [issue_ref] |
| Agree | N |
| Rebuttal | M |

### Next step

Confirm the fixes with `/kaji-pr-verify [issue_id]`.
```

## Verdict output

After finishing, output the verdict in the following format.

```
---VERDICT---
status: PASS
reason: |
  Fixes complete
evidence: |
  Put every row of the Remaining items in the Disposition table, the commit gate passed
suggestion: |
---END_VERDICT---
```

**Important**: Output the verdict **to stdout as is**.

### Status selection criteria

| status | Condition |
|--------|------|
| PASS | Fixes complete |
| ABORT | Cannot fix / provider mismatch in Step 0 |
