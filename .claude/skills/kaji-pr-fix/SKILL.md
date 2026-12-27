---
description: Fixes code, commits, and replies to reviews based on the review comments on a PR.
name: kaji-pr-fix
---

# PR Fix

Address the code review comments on a PR.
Do not accept findings blindly; examine their technical validity and choose between fixing and a rebuttal.
For review findings before the PR is created, use `/kaji-issue-fix-code`.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

In a workflow, use the context variables. In a manual run, `issue_id` is the first argument of `$ARGUMENTS`, `issue_ref` is
`#<issue_id>`, and `git_remote` comes from the `provider.<type>` config (default `origin`).

## Load prerequisite knowledge

Depending on what is being changed, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) before starting work, and read only the
linked sections (coding conventions such as type hints, docstrings, and error handling; test conventions).

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a Rebuttal, handing over Remaining items (the source of truth for handling rebuttals)
- [_shared/fix-commit.md](../_shared/fix-commit.md) — changes that are already in the worktree, the pass condition of the gate, committing only the fix
- [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) — findings that need a human decision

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

1. **Identify the PR**: use `[pr_id]` from the context variables. If it is not there (a manual run, or kaji could not resolve
   the PR), get the branch name from the `> **Branch**:` line of the Issue body, and then:

   ```bash
   kaji pr list --head "[branch_name]" --json number --jq '.[0].number'
   ```

2. **Resolve the worktree path**:
   Follow the procedure in [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get the absolute worktree path.

3. **Find the step that sent the PR back**. The PR alone does not tell it, because `review-poll` writes nothing there.
   In a workflow, read it from the run log `<run_dir>/run.log`, where `[verdict_path]` is
   `<run_dir>/steps/<step_id>/attempt-NNN/verdict.yaml`: it is the last step that ended before this step started.

   ```bash
   jq -sc --arg step "[step_id]" '
     (map(.event == "step_start") | rindex(true)) as $i
     | if $i == null or .[$i].step_id != $step then "other"
       else .[:$i] as $before | ($before | map(select(.event == "step_end")) | last) as $end
         | if $end == null then "none"
           else {step: $end.step_id, status: $end.verdict.status, evidence: $end.verdict.evidence, ended: $end.ts,
                 started: ($before | map(select(.event == "step_start" and .step_id == $end.step_id)) | last | .ts)}
           end
       end' "<run_dir>/run.log"
   ```

   | Situation | Sent back by |
   |-----------|--------------|
   | The result has `step` | That step |
   | `none`: this run started from this step (resumed) | Run the same command on the previous run of the same Issue (the directory just before `<run_dir>` in name order). If the result has `step`, that step; if it is `none`, go back one more run. `ABORT` if the result is `other` (that run ended in another step), there is no earlier run, its `run.log` cannot be read, or the PR has a result of `review` or `pr-verify` posted after its `ended` |
   | The `run.log` of this run cannot be read, or gives `other` | `ABORT` |
   | There is no `verdict_path` | Nobody: this is a manual run |

4. **Choose the input**: one review or result, by the step that sent the PR back.

   | Sent back by | Input |
   |--------------|-------|
   | `review-poll` | The Codex review of the current head of the PR (`headRefOid`). `ABORT` if the short SHA after `on head` in `evidence` is not the beginning of the current head |
   | `review`, `pr-verify` | The Remaining items of the one Changes Requested that the step posted between `started` and `ended` |
   | A step with another name (a workflow of your own) | If `evidence` starts with `codex-review-state:`, the same as `review-poll`. Otherwise the one Changes Requested posted between `started` and `ended`: its Remaining items, or the mapping in 5 if it has none |
   | A manual run | The latest Changes Requested, which can be a result of `kaji-pr-verify`: its Remaining items, or the mapping in 5 if it has none. If there is no Changes Requested, the Codex review of the current head; `ABORT` if a `kaji-review` or `kaji-pr-verify` report posted after its `submitted_at` is an Approve, because its findings are closed |

   ```bash
   kaji pr view [pr_id] --json headRefOid,comments --jq '{head: .headRefOid, results: [.comments[] | select(.body | startswith("<!-- kaji-review: state=")) | {url, createdAt, body}]}'
   kaji pr reviews [pr_id] --jq '[.[] | select((.user.id == 199175422 and .commit_id == "<head>") or .state == "CHANGES_REQUESTED" or .state == "APPROVED") | {id, html_url, user: .user.login, state, commit_id, submitted_at, body}] | sort_by(.submitted_at, .id)'
   ```

   - A Changes Requested is a PR comment that starts with `<!-- kaji-review: state=CHANGES_REQUESTED -->`, or a review whose
     state is `CHANGES_REQUESTED`. An Approve is the same with `APPROVED`. An Approve by a person does not close the findings of Codex.
   - Choose the Codex review by the user ID `199175422` and by `commit_id`, not by its state (it arrives as `COMMENTED`).
     If the head has several, use the only one that has a finding in its body or its root comments (the command in 5).
   - The latest in a manual run is the one with the newest `submitted_at` (review) or `createdAt` (comment). At the same time,
     take the review with the largest `id`, or the comment with the largest ID at the end of its URL.
   - Do not use anything else instead: a review of an earlier version, findings of another person, or a `COMMENTED` review of
     a person or another bot.
   - `ABORT` if there is no candidate, if these rules do not leave exactly one (for example, a comment and a review at the
     same time), or if a fetch fails. A failed fetch is not the same as no candidate.
   - `ABORT` if a result of `review` or `pr-verify` has no Remaining items, or if a comment has none (it has no review ID to map).

5. **Map a review that has no Remaining items** to `Finding N`:

   ```bash
   kaji pr review-comments [pr_id] --jq '[.[] | select(.pull_request_review_id == <review id> and .in_reply_to_id == null) | {id, path, line, body}] | sort_by(.id)'
   ```

   - The inline findings are the root comments of that review: `pull_request_review_id` is its `id`, and `in_reply_to_id` is null.
     Do not tie them by reviewer name or post time.
   - Number the findings in the body from the top, and then the root comments in ascending `id` order, as `Finding 1`,
     `Finding 2` …. If the body and a root comment give the same finding, put it in one row and write both in the basis.
   - Write this mapping (the review ID, and `Finding N` ↔ body item or comment ID) before the Disposition table as the "Input mapping".

6. **Understand the current state**: check the code around the place each finding points to, and note the HEAD as the pre-fix SHA.

### Step 2: Decide how to respond

For each row of the input, **one at a time**, decide `Agree` or `Rebuttal`, and build the Disposition table following
[_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, splitting into child IDs: § 1.1 / § 1.2
- Rebut only when § 2 allows it
- What to write in a `Rebuttal` row: § 3
- Findings that need a human decision (including an undecided one-way door) are not rebutted; return `ABORT`

### Step 3: Make the fixes

1. **Check the changes that are already there**, before you change any file, following
   [_shared/fix-commit.md § 1](../_shared/fix-commit.md#1-check-the-changes-that-are-already-there).

2. **Fix the code**:
   Fix the code only for `Agree` rows. Do not fix `Rebuttal` rows.

3. **Quality check (required before committing)**:

   Run the `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md)
   in `[worktree_dir]`. Do not commit until it meets [_shared/fix-commit.md § 2](../_shared/fix-commit.md#2-pass-condition-of-the-gate).
   If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).

### Step 4: Commit & push

Commit following [_shared/fix-commit.md § 3](../_shared/fix-commit.md#3-commit-only-the-files-of-the-fix), with the message
`fix: address PR review feedback for [issue_ref]`. Add the commit on top; do not rewrite the history. Then push:

```bash
cd [worktree_dir] && git push [git_remote]
```

If every row is `Rebuttal` and there is no diff, do not create a commit (write the same SHA as the pre-fix and post-fix versions in the Disposition table).

### Step 5: Reply to the review on the PR

#### 5.1 Thread replies to inline comments

The reply targets are only the root comment IDs tied to the rows of the Disposition table: for Remaining items, the ID in
the basis of that row; for the mapping, the ID mapped to that row. Do not reply to any other comment.

```bash
kaji pr reply-to-comment [pr_id] --to [comment_id] --body "(summary of the Disposition table row)"
```

Write the comment IDs you replied to in the evidence of the Disposition table. `kaji-pr-verify` groups threads by these IDs.

- **`Agree` rows**: briefly explain the fix and add the commit hash
- **`Rebuttal` rows**: reply with a summary of the reason and evidence from the Disposition table
- **`Regression N` that does not belong to a thread**: no thread reply; answer it in the Disposition table of the overall summary in 5.2

#### 5.2 Post the overall summary

Post the overall summary as a top-level PR comment:

```bash
kaji pr comment [pr_id] --body-file - <<'EOF'
## Response to review findings

### Disposition table

- Input: <URL of the comment or review used as input> (sent back by: <step, or manual run>, reviewed version: <SHA>)
- Input mapping (only for a review without Remaining items): review <ID>, `Finding 1` = body item 1 / `Finding 2` = inline comment <ID> …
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
| ABORT | The provider is not `github` (Step 0) |
| ABORT | The input cannot be identified, or a fetch failed (Step 1) |
| ABORT | A finding needs a human decision (Step 2) |
| ABORT | A file to fix has a change that is not of this fix (Step 3) |
| ABORT | The `test` / `commit` procedure is missing (Step 3) |
| ABORT | Cannot fix, including when the gate cannot pass |

In `suggestion`, write:

- When the input cannot be identified: the candidates found, and that rerunning from `review-poll` gets the review of the current head again.
- When a human must decide: the items to decide, the competing options and sources, and the conditions for resuming
  ([_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) § Choosing the verdict).
