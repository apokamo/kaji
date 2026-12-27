---
description: PR creation skill shared by all workflows. Writes the title and body of the PR, and runs the command that confirms the version, pushes it, and creates the PR.
name: kaji-i-pr
---

# I PR

Creates the PR in every workflow: `dev`, `docs`, and the custom `dev-small`. It does not run the quality checks or judge
the Completion criteria (the review or final check before it does), and it does not merge (`/kaji-issue-close` does).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

### Via the harness (context variables)

**Variables that are always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |
| `provider_type` | str | `github` (currently the only provider). Used for the guard in Step 0 |
| `default_branch` | str | default branch name (resolved from the `provider.<type>.default_branch` config). The base branch of the PR in Step 4 |
| `pr_requires_code_review` | str | `true` when the running workflow has a `kaji-issue-review-code` step. Decides the route in Step 1.5 |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id> [dev-small]
```

Give `dev-small` when the Issue went through the custom `dev-small` workflow (Step 1.5).

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise, use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Background reading

The `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) (the repository's commit message rules; the title of the PR follows them too). Read only the linked sections.

## Prerequisites

- `/kaji-issue-start` has been run
- `git absorb` is installed (optional)

## Shared rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work

## Procedure

### Step 0: provider check

This skill is for forge providers only. First resolve `provider_type`, and
if it is not `github`, **do not go on to the following steps; output an ABORT verdict and stop**.

**Steps**:

1. **Resolve `provider_type`** (priority: harness injection → manual fallback):

   ```bash
   PROVIDER_TYPE="${provider_type:-$(kaji config provider-type 2>/dev/null || true)}"
   ```

   `|| true` keeps the whole shell from failing when, in a manual run without `[provider]`,
   `kaji config provider-type` returns exit 2. The value falls back to an empty string.

2. **Decide and output the verdict**:

   - `PROVIDER_TYPE` is `github` → go to Step 1
   - `PROVIDER_TYPE` is anything else (empty string / unknown value) → output the following ABORT verdict
     and stop:

     ```text
     ---VERDICT---
     status: ABORT
     reason: |
       kaji-i-pr could not resolve provider_type.
     evidence: |
       provider_type was not injected and `kaji config provider-type` failed
       (likely missing `[provider]` section in .kaji/config.toml).
     suggestion: |
       Add `[provider]` to .kaji/config.toml. See docs/cli-guides/github-mode.md.
     ---END_VERDICT---
     ```

> **Important**: **Do not leave the ABORT verdict to the shell's `exit`; the agent itself must
> print it to stdout**. The workflow runner reads that verdict and ends the workflow with
> `on: ABORT: end`.

### Step 1: Get the worktree information

Follow [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get the absolute path of the worktree.
Use this path in the following steps.

Also extract `> **Branch**: \`[prefix]/[issue_id]\`` from the Issue body to get the prefix.

### Step 1.5: Decide the route

Use the context variable `pr_requires_code_review`. In a manual run it does not exist, so take the first row that applies:

| Manual run | Value |
|------------|-------|
| The Issue has the label `type:docs` | `false` |
| `dev-small` is given in `$ARGUMENTS` | `false` |
| Anything else | `true` |

Do not decide it from the comments of the Issue: they can contain a PASS of another route.

- **`true`** → Step 4. Skip Step 2 and Step 3
- **`false`** → Step 2, Step 3, and Step 4

### Step 2: Check for uncommitted changes (only when `false`)

```bash
cd [worktree_dir] && git status
```

If there are uncommitted changes, commit them first.
The workflow-specific decision about which docs to include belongs to `kaji-i-doc-final-check` / `kaji-issue-small-change-review` (dev-small).

### Step 3: Tidy the commit history (only when `false`)

```bash
cd [worktree_dir] && git absorb --and-rebase
```

If there is nothing to fix up, nothing happens (this is normal).
If `git absorb` is not installed, skip this step.

### Step 4: Push and create the PR

When the route is `true`, do not commit, run `git absorb`, run `git push`, or edit the Issue body to get past a stop: a
change after the PASS has not been reviewed. On every route, leave the Issue body to the commands: replacing it by hand is
how Issue bodies were lost before.

The rule for text that closes an Issue, and how to check it, is in
[Auto-close keyword avoidance](../../../docs/dev/shared_skill_rules.md#auto-close-keyword-avoidance). It assumes a
repository setting that cannot be read through the API.

#### Before the push

1. Check the bodies of the commits that go into the PR, as
   [Before push](../../../docs/dev/shared_skill_rules.md#push--post-push-verification) says
2. Keep the list of open Issues, to compare after the push:

   ```bash
   kaji issue list --state open --limit 1000 --json number --jq 'map(.number)'
   ```

#### Create the PR

Write the title and the body, and run:

```bash
cd [worktree_dir] && kaji issue create-pr [issue_id] --worktree [worktree_dir] --base [default_branch] \
  --title "[prefix]: Title ([issue_ref])" --body-file - <<'BODY'
## Summary

(Summary of the Issue in 1-2 sentences)

Closes [issue_ref]

## Changes

- (main changes)

## Documentation

- (documentation updates: permanent documents added / existing docs updated / none)

## Test Plan

- (the commands that were run and their results, from the record of the check, such as the review comment)
BODY
```

- When the route is `false`, add `--no-code-review`
- In a manual run there is no `default_branch`: leave out `--base`, and the command reads the config
- Keep the line `Closes [issue_ref]` as it is, and write nothing else that closes an Issue

The command confirms that the version and the Completion criteria are the ones that the review passed (route `true`), pushes,
creates the PR, and writes its number in the Issue body. It prints one JSON line with `result`, `done`, `head`, `pr`, and
`url` (details:
[docs/cli-guides/github-mode.md § 2.1.2](../../../docs/cli-guides/github-mode.md#212-creating-the-pr-from-the-passed-version-kaji-issue-criteria--kaji-issue-create-pr)).

Decide the step status from `result` and the exit code. For every row except `created`, put stderr in the evidence and its
`Next:` line in the `suggestion`:

| Command result | Exit code | Step status |
|----------------|-----------|-------------|
| `created` | 0 | `PASS` |
| `invalid_pr_body` | 3 | None yet. Correct the body and run the command again |
| `blocked` | 3 | `ABORT` |
| `issue_not_updated` | 3 | `RETRY`. There is no PR yet, so the same step can run again |
| `issue_unconfirmed` | 3 | `ABORT` |
| `not_pushed` | 3 | `ABORT` |
| `create_failed` | 3 | `ABORT`. The PR may exist: see below |
| `created_version_unconfirmed` | 3 | `ABORT` |
| `created_issue_not_updated` | 3 | `PASS`. The PR exists, so running the step again would stop. The command in `Next:` can run later |
| `created_issue_unconfirmed` | 3 | `ABORT` |
| No JSON, with exit code 2 | 2 | `ABORT`. An argument or the config is wrong, and nothing was written. In the `suggestion`: fix what stderr shows, then run this step again (in a manual run, with the same `dev-small` argument if it was given) |
| Anything else: no JSON, unreadable JSON, or a `result` that does not match the exit code | | `ABORT`. It is not known how far the command went: see below |

#### When it is not known whether the PR was created

For `create_failed` and the last row of the table, only read. Do not run `create-pr` again, and do not change the PR or the
Issue body:

```bash
kaji pr list --head [branch] --state open --json number,url,baseRefName,headRefOid,isCrossRepository
```

`[branch]` is the Branch in the NOTE of the Issue body. Leave out the PRs of forks (`isCrossRepository` is `true`). When the
route is `true`, the passed version is `passed.head` of `kaji issue read-verdicts [issue_id] --for review`. Put what you
found in the evidence, and the guidance of the row that applies in the `suggestion`:

| Found | Guidance |
|-------|----------|
| No open PR | Check with `kaji issue view [issue_id]` that the Issue body is not damaged, fix the cause that stderr shows, then resume with `kaji run <workflow> [issue_id] --from pr` |
| One PR, at the passed version (route `false`: any version) | The URL and the base branch of the PR. It can be an older PR: check its base branch, title, and body. If they are wrong, close it and resume with `--from pr`. If they are right, check the Issue body with `kaji issue view [issue_id]` and its edit history on GitHub, write the PR line with `kaji issue set-pr-note <id> --pr gh:<n>` when it is missing, then resume with `kaji run <workflow> [issue_id] --from review-poll` |
| One PR, at another version, or the passed version cannot be read | The URL and both SHAs (or why one cannot be read). Close that PR, then resume with `kaji run <workflow> [issue_id] --from review-code` |
| The list cannot be read, or there are two or more PRs | The URLs that were read, and the command above. A person decides which row applies before resuming |

#### After the push

Compare the open Issues with the list from before the push, and handle an Issue that was closed unintentionally, as
[After push](../../../docs/dev/shared_skill_rules.md#push--post-push-verification) says. Skip this check only when the
command stopped before it tried to push: `invalid_pr_body`, `blocked`, `issue_not_updated`, `issue_unconfirmed`, or no JSON
with exit code 2. Do it in every other case, also when the PR was not created or the result could not be read.

## Verdict output

```text
---VERDICT---
status: PASS
reason: |
  Created the PR
evidence: |
  (the JSON line of `kaji issue create-pr`; stderr when it is not empty)
  Commit tidy-up: (git absorb run / skipped / not allowed when the route is `true`)
  Check after the push: (no unintended close / what was found / skipped because nothing was pushed)
suggestion: |
---END_VERDICT---
```

| status | Condition |
|--------|-----------|
| PASS | The `PASS` rows of Step 4 |
| RETRY | The `RETRY` row of Step 4: no PR exists yet, and running the step again can succeed |
| ABORT | The `ABORT` rows of Step 4 / provider mismatch in Step 0 |
