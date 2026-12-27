---
description: PR creation skill shared by all workflows. Handles only worktree resolution, confirming the version that goes into the PR, push, and kaji pr create.
name: kaji-i-pr
---

# I PR

PR creation skill shared by all workflows.
It has no workflow-specific completion judgment and limits its responsibility to creating the PR itself.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After `kaji-issue-review-code` or `kaji-issue-verify-code` PASS (`dev`) | ✅ Required |
| After `kaji-i-doc-final-check` completes | ✅ Required |
| After `kaji-issue-small-change-review` PASS (custom `dev-small`) | ✅ Required |
| Under `provider.type='github'` | ✅ Accepted (via the gh CLI) |

## What this skill does not do

- Running the quality checks (the `commit` gate) and deciding whether the Completion criteria are met → responsibility of `kaji-issue-review-code` / `kaji-issue-verify-code` (`dev`), `kaji-i-doc-final-check` (`docs`), `kaji-issue-small-change-review` (`dev-small`)
- Merging the PR and deleting the branch → responsibility of `kaji-issue-close`

## Input

### Via the harness (context variables)

**Variables that are always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |
| `provider_type` | str | `github` (currently the only provider). Used for the guard in Step 0 |
| `git_remote` | str | git remote name (resolved from the `provider.<type>.git_remote` config. The fallback when unset is defined in `kaji_harness.config`). Used in Step 4 |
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

`pr_id` / `pr_ref` / `pr_url` are determined in Step 4 of this skill from the output of `kaji pr create`. They are not injected into the prompt automatically at present.

## Background reading

1. [docs/dev/workflow_overview.md](../../../docs/dev/workflow_overview.md)
2. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
3. The `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) (the repository's commit message and merge rules; read only the linked sections)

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

- **`true`** → Step 1.6, then Step 4. Skip Step 2 and Step 3
- **`false`** → Step 2, Step 3, and Step 4. Skip Step 1.6

### Step 1.6: Confirm and push the passed version (only when `true`)

```bash
kaji issue prepare-pr [issue_id] --commit --worktree [worktree_dir]
```

The command compares the worktree and the Completion criteria with what `review-code` / `verify-code` passed. When they
are the same, it checks the boxes of the criteria, writes the path of the design document in the NOTE of the Issue body,
and pushes the passed commit. It prints one JSON line with `result`, `head`, and `branch`
(details: [docs/cli-guides/github-mode.md § 2](../../../docs/cli-guides/github-mode.md#2-kaji-issue--kaji-pr-behavior)).

| Command result | What to do |
|----------------|------------|
| `updated` / `unchanged` with exit 0 | Go to Step 4 with `head` and `branch` of the result |
| `not_updated` with exit 3 | `RETRY`. There is no PR yet, so the same step can run again |
| Anything else: `blocked`, `unconfirmed`, `not_pushed`, no JSON, or a `result` that does not match the exit code | `ABORT`. Put stderr in the evidence, and its `Next:` line in the `suggestion` |

From here on, do not commit, run `git absorb`, run `git push`, or edit the Issue body to get past a stop: a change after
the PASS has not been reviewed.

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

Only when `pr_requires_code_review` is `false` (Step 1.6 has already pushed the passed version when it is `true`):

```bash
cd [worktree_dir] && git push -u [git_remote] HEAD
```

Then run this block as one command, so that nothing comes between the check of the remote and the creation. Set:

- `base_branch` to the context variable `default_branch`; leave it empty in a manual run, and the block reads the config
- `passed_head` and `passed_branch` to `head` and `branch` of Step 1.6; leave both empty when the route is `false`

```bash
base_branch=""
passed_head=""
passed_branch=""
abort_reason=""
if [ -z "$base_branch" ]; then
    # Stop on a failure: with an empty --base, gh would choose the base branch by itself.
    base_branch=$(kaji config default-branch --workdir [worktree_dir])
    base_rc=$?
    if [ "$base_rc" -ne 0 ]; then
        abort_reason="kaji config default-branch exited with rc=$base_rc, so the base branch is not known. No PR was created"
    fi
fi
head_args=()
if [ -z "$abort_reason" ] && [ -n "$passed_head" ]; then
    # --head keeps gh from pushing the local branch, which may have moved.
    head_args=(--head "$passed_branch")
    # Compare the whole line: ls-remote also lists a ref that only ends with this name.
    remote_line=$(git -C [worktree_dir] ls-remote [git_remote] "refs/heads/$passed_branch")
    remote_rc=$?
    if [ "$remote_rc" -ne 0 ]; then
        abort_reason="git ls-remote exited with rc=$remote_rc, so the remote branch is not confirmed at the passed $passed_head. No PR was created"
    elif [ "$remote_line" != "$(printf '%s\t%s' "$passed_head" "refs/heads/$passed_branch")" ]; then
        abort_reason="the remote has '$remote_line', not refs/heads/$passed_branch at the passed $passed_head. No PR was created"
    fi
fi

# Capture stderr separately from stdout instead of discarding it (so failures are not swallowed).
# Do not use the ``2>&1 | tail -1`` form: the pipeline exit status becomes tail's 0.
pr_output=""
pr_create_rc=0
if [ -z "$abort_reason" ]; then
pr_output=$(cd [worktree_dir] && kaji pr create --base "$base_branch" "${head_args[@]}" --title "[prefix]: Title ([issue_ref])" --body "$(cat <<'EOF'
## Summary

(Summary of the Issue in 1-2 sentences)

Closes [issue_ref]

## Changes

- (main changes)

## Documentation

- (documentation updates: permanent documents added / existing docs updated / none)

## Test Plan

- [x] Existing tests pass
- [ ] New tests added (if applicable)
- [ ] Manual verification: (if needed)
EOF
)")
pr_create_rc=$?
fi

# Take the last line only on success (so the stdout of a failure is not mistaken for a URL).
pr_url=""
if [ "$pr_create_rc" -eq 0 ]; then
    pr_url=$(printf '%s\n' "$pr_output" | tail -n1)
fi

# On a failure or a format mismatch, put the diagnosis in abort_reason and branch.
# pr_id / pr_ref are determined only when abort_reason is empty (never create broken values).
if [ -n "$abort_reason" ]; then
    :  # stopped before the creation
elif [ "$pr_create_rc" -ne 0 ]; then
    abort_reason="kaji pr create exited with rc=$pr_create_rc"
elif ! printf '%s' "$pr_url" | grep -Eq '^https://github\.com/[^/]+/[^/]+/pull/[1-9][0-9]*$'; then
    abort_reason="kaji pr create last line is not a PR URL: '$pr_url'"
elif [ -n "$passed_head" ]; then
    # GitHub cannot create a PR on the condition of a SHA, so check the version of the created PR too.
    created_head=$(kaji pr view "${pr_url##*/}" --json headRefOid -q .headRefOid)
    view_rc=$?
    if [ "$view_rc" -ne 0 ]; then
        abort_reason="$pr_url was created, but kaji pr view exited with rc=$view_rc, so its version is not confirmed as the passed $passed_head"
    elif [ "$created_head" != "$passed_head" ]; then
        abort_reason="$pr_url was created at '$created_head', not at the passed $passed_head"
    fi
fi

if [ -n "$abort_reason" ]; then
    # On failure: print the diagnosis to stderr and do not go to Step 5 / Step 6.
    # Print the ABORT verdict from "Handling a failure" below to stdout as is and stop.
    printf 'ERROR: %s\n' "$abort_reason" >&2
    printf '%s\n' "$pr_output" >&2
    # Do not go any further (determining pr_id / Step 5 / Step 6).
else
    # Determine pr_id / pr_ref only on success.
    pr_id="${pr_url##*/}"   # "42"
    pr_ref="gh:${pr_id}"
fi
```

> **Handling a failure**: if `abort_reason` is non-empty (= the base branch is not known, the remote is not confirmed at the passed version, `pr_create_rc` is
> non-zero, `pr_url` does not match the `https://github.com/.../pull/<N>` format, or the created PR is not confirmed at the passed version),
> **do not go on to the following steps (Step 5: add the PR number to the Issue body, Step 6: completion report)**.
> `pr_id` / `pr_ref` are not determined, and overwriting the Issue body with undetermined values
> would leave a broken `**PR**:` line.
>
> In that case, **print the following ABORT verdict to stdout as is** and stop:
>
> ```text
> ---VERDICT---
> status: ABORT
> reason: |
>   kaji pr create failed or returned an unexpected output.
> evidence: |
>   abort_reason="$abort_reason"
>   pr_create_rc=$pr_create_rc
>   (full output captured in pr_output / stderr above)
> suggestion: |
>   Re-run after addressing the underlying error (auth / rate limit /
>   pre-existing PR for the branch). Check the forge CLI auth status
>   (`gh auth status`) and `kaji pr list --head <branch>`.
> ---END_VERDICT---
> ```
>
> When the base branch is not known (only in a manual run), write in the `suggestion`: fix the config error that stderr
> shows, then run `/kaji-i-pr [issue_id]` again, with the same `dev-small` argument if it was given.
>
> When the version is the reason, write both SHAs (or the exit code of the failed read) in the evidence, and in the `suggestion`:
>
> - The remote could not be read: fix the cause of the error, then resume with `kaji run <workflow> [issue_id] --from pr`
> - The remote is not at the passed version: find out which commits were pushed, then resume with
>   `kaji run <workflow> [issue_id] --from review-code`
> - The created PR is not at the passed version, or its version could not be read: also give the URL of the PR. Close that
>   PR, then resume with `kaji run <workflow> [issue_id] --from review-code`

> **Important**: Always include `Closes [issue_ref]` in the PR body. This creates the official link in GitHub's Development sidebar. There is no public API to link an existing PR to an Issue manually; a closing keyword is the only way to automate the link.
>
> **Prerequisite (depends on a repository setting)**: this live closing keyword assumes that the repository setting
> **Auto-close issues with merged linked pull requests** (Settings → General →
> Features → Issues) is **disabled**. In this repository
> (apokamo/kaji) it is disabled, so merging a PR does not close the Issue automatically;
> the Issue is closed explicitly by `/kaji-issue-close`. This setting cannot be read
> through REST / GraphQL and **cannot be verified by API**, so do not enable it. When reusing the skill in another repository,
> the same setting must also be disabled.
> Source of truth for the rule: [`docs/dev/shared_skill_rules.md`](../../../docs/dev/shared_skill_rules.md) § avoiding auto close keywords
>
> Note that the setting suppresses **only auto-close through linked PRs**. Closing through a commit
> message (a separate path that closes when the commit reaches the default branch) is not guaranteed
> to be covered, so **the rule to avoid closing keywords in commit bodies / merge commit messages
> stays in force**. `Closes` + `#` + number may be written only in this one line of the
> PR description.

> **Merge rule**: kaji's merge rule is `--no-ff` only (squash merge prohibited). Merging itself is the responsibility of `/kaji-issue-close`, but the PR title and commits must follow Conventional Commits (see the commit message rules of the `commit` procedure).

### Step 5: Add the PR number to the Issue body

After creating the PR, add the PR number to the metadata (NOTE block) of the Issue body:

```bash
kaji issue set-pr-note [issue_id] --commit --pr "[pr_ref]"
```

The command changes only the PR line of the NOTE and prints one JSON line with `result`
(details: [docs/cli-guides/github-mode.md § 2](../../../docs/cli-guides/github-mode.md#2-kaji-issue--kaji-pr-behavior)).
**Whatever the result is, do not build, edit, or restore the Issue body yourself.** Replacing the whole
body by hand is how Issue bodies were lost before.

Decide the step status from both `result` on stdout and the exit code. Never conclude "not updated"
from the exit code alone:

| Command result | Step status | What to report |
|----------------|-------------|----------------|
| `added` / `updated` / `unchanged` with exit 0 | `PASS` | The `result` in the `Issue body` row of Step 6 |
| `not_updated` with exit 3 | `PASS` | The PR was created and the Issue body was not updated (it is as before). Add the error from stderr and the command above, to run later |
| Anything else: `unconfirmed`, no JSON or unreadable JSON (for example exit 1), or a `result` that does not match the exit code | `ABORT` | The PR was created but the state of the Issue body is unknown. Add the exit code and stderr, how to check (`kaji issue view [issue_id]` and the "edited" history of the body on GitHub), and that the workflow resumes with `kaji run <workflow> [issue_id] --from review-poll` after the check |

- `not_updated` is not `RETRY`: the PR already exists, so running the step again would stop at `kaji pr create`.
- An unknown state is `ABORT`: going on to `/kaji-issue-close` with a damaged body would lose the post-workflow checks.

### Step 6: Completion report

Report in the following format:

```
## PR created

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| PR | [pr_ref] |
| URL | [pr_url] |
| Version | [head] (the version that the review passed), or the pushed HEAD when `pr_requires_code_review` is `false` |
| Commit tidy-up | git absorb run / skipped / not allowed (Step 1.6) |
| Issue body | Result of Step 1.6; PR line added / updated / unchanged, "not updated (as before)", or "state unknown" (Step 5) |

### Next step

When the PR is ready to merge, run `/kaji-issue-close [issue_id]`.
```

If Step 5 did not update the body or left its state unknown, add what the table of Step 5 asks for.

## Out of scope

- Judging rules specific to dev / docs-only
- Judging docs promotion or whether including docs is appropriate
- Running the merge (responsibility of `/kaji-issue-close`)

## Verdict output

```text
---VERDICT---
status: PASS
reason: |
  Completed creating the PR
evidence: |
  push and kaji pr create succeeded
  Issue body: (result of Step 5)
suggestion: |
---END_VERDICT---
```

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | PR created successfully, and Step 5 ended in one of its `PASS` rows |
| RETRY | A failure that a retry can resolve before the PR exists, such as `not_updated` in Step 1.6 |
| ABORT | A failure that prevents continuing / provider mismatch in Step 0 / Step 1.6 stopped / the version of the remote or of the PR is not confirmed as the passed one / the state of the Issue body is unknown in Step 5 |
