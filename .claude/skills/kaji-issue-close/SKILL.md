---
description: Use when an Issue is finished. Merges the PR, removes the worktree, safely deletes the branches, and deletes the Issue's temporary work directory in one run.
name: kaji-issue-close
---

# Issue Close

Runs the cleanup after the work on an Issue is done.
Merges the PR, removes the worktree, deletes the branches, closes the Issue, and deletes the Issue's temporary work directory in one run.

`kaji close` does the work, including the transfer of unchecked post-workflow checks to a follow-up Issue, and stops
when something is not safe. The skill runs its commands and reports. Source of truth for what stops and what is skipped:
[`docs/cli-guides/issue-close.md`](../../../docs/cli-guides/issue-close.md).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| The PR is approved and can be merged (the source of truth for approval is in the table below) | ✅ Use |
| Waiting for PR review | ❌ Wait |
| Work in progress | ❌ Not needed |

The source of truth for approval depends on how the skill was started.

| How it was started | Source of truth for approval | What close checks |
|--------------------|------------------------------|-------------------|
| Through the harness, review-poll is PASS | review-poll's PASS and the structured evidence `review-poll-evidence.json` | `kaji close merge` compares the evidence with the current PR and merges only the approved SHA |
| Through the harness, review-poll is not PASS / no attempt | The workflow transition (PASS of `review` / `pr-verify`). With no attempt, the judgment of the person who resumed from close | Not judged again |
| Started by hand (no `[verdict_path]`) | The person who started it | Not judged again |

On a self-PR, GitHub does not accept an approving review of your own PR, so an empty `reviewDecision` and 0 `reviews`
are normal and do not mean the PR is unapproved. Do not fetch them, and use them neither as grounds for the merge nor as a
reason to ABORT.

**Position in the workflow**: implement → review-code → kaji-i-dev-final-check → kaji-i-pr → **close**

## Input

### Through the harness (context variables)

**Variables always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

**Variables this skill also uses:**

| Variable | Type | Description |
|----------|------|-------------|
| `verdict_path` | str | Absolute path of this step's `verdict.yaml`, injected only through the harness. Decides `[close_start]` below |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rules

If the context variable `issue_id` exists, use it.
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Through the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Prerequisites

- The PR has been created with `/kaji-i-pr`
- The merge commit method is used (keeps the branch history)

## Procedure

Run Steps 1–4 in order (`kaji close merge` → `kaji close cleanup` → `kaji close finish` → report).

### Rules for the commands

- Start every Bash call in the main checkout (the checkout of the default branch), through the environment's setting
  (such as the tool's cwd argument). Do not put `cd` before a command: a command that needs `cd` shows that the next Bash
  call cannot start after the worktree is removed, and `kaji close` stops on it
- `[close_start]` is `--current-verdict-path '[verdict_path]'` when the prompt has `[verdict_path]`, and `--manual` when
  it does not. Never use `--manual` in a run through the harness, and never to get past a failed approval check
- `kaji close merge` / `cleanup` / `finish` print one line of JSON to stdout: `results`, `reason`, and `resume`
  (how to continue). Record every key of `results` as the variable of the same name; Step 4 uses them
- Any non-zero exit code is **ABORT**. Do not go on to the next command and do not do the rest by hand.
  Print the ABORT verdict of "Verdict output" below, with the exit code and `reason` (or stderr when stdout is empty)
  in the evidence and `resume` in the suggestion, as they are
- When there is no `resume`, write the suggestion yourself. Exit 2 with an empty stdout changed nothing: fix the cause and
  run the same command again; for `kaji close merge` through the harness, start again with
  `kaji run <workflow> [issue_id] --from review-poll`, never `--from close` (a new run does not see the approval of this
  run)

### Starting again after an ABORT

If the previous verdict or the person gives a `resume` text, start from the stage it names, not from Step 1.
Once the PR is merged, never run `kaji close merge` again. `kaji close finish` keeps a transfer that is already done.

## Steps

### Step 1: Merge the PR

```bash
kaji close merge [issue_id] [close_start]
```

Checks the approval by the table at the top, merges the PR, and confirms that it is merged. Record `pr` as `[pr_number]`.

### Step 2: Remove the worktree and the branches, and update main

```bash
kaji close cleanup [issue_id] --pr [pr_number]
```

A branch that could not be deleted does not stop the command; the reason is in `results`. Record `next_kaji` as
`[next_kaji]`. It runs `kaji` as it was before main was updated, so the rest works even if the update changed `kaji`.
Use it for every `kaji` command from here on, including the one that publishes the verdict.

### Step 3: Transfer the checks, close the Issue, and clean up

```bash
KAJI='[next_kaji]'
"$KAJI" close finish [issue_id] --pr [pr_number] [close_start]
```

Moves the unchecked post-workflow checks to a follow-up Issue (created, or reused when it already exists), closes the
Issue, adds `state:done` (only in repos that declare `[watch]`), and deletes `<main checkout>/tmp/kaji/[issue_id]/` except
the directory of the running attempt. Deleting that directory never stops the command: `tmp_cleanup_result` says what was
deleted, kept, or skipped.

When it stops during the transfer, the Issue is still open. Do not create, edit, or label the follow-up Issue or edit the
parent Issue yourself: report `reason` and `resume`, with `follow_up_result` in the evidence when `results` has it, and
leave the correction to the person.

If only adding `state:done` failed, the Issue is already closed, and `resume` names the one command to run again.

### Step 4: Completion report

Using the recorded results, do both **a report to stdout** and **a comment on the Issue timeline**.

#### 4a. Post the Issue comment

Build the comment content from the recorded results and post it.
This comment is posted only on PASS (close complete), so always add `--verdict-step close --verdict-status PASS`
(`kaji issue comment` adds the verdict marker on line 1;
[shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md) § verdict marker contract).
On ABORT, do not post a comment; print the verdict to stdout and end:

```bash
KAJI='[next_kaji]'
"$KAJI" issue comment [issue_id] --commit \
  --verdict-step close --verdict-status PASS \
  --body-file - <<'COMMENT_EOF'
## Issue close complete

| Item | State |
|------|-------|
| PR | [pr_merge_result] |
| worktree | [worktree_result] |
| Local branch | [local_branch_result] |
| Remote branch | [remote_branch_result] |
| main | [pull_result] |
| follow-up Issue | [follow_up_result] |
| Issue | [close_result] |
| watch labels | [watch_labels_result] |
| Temporary directory | [tmp_cleanup_result] |

(At the end, add the same verdict block as the one returned under "Verdict output" below, enclosed in `---VERDICT---` / `---END_VERDICT---`)
COMMENT_EOF

```

> Replace placeholders such as `[pr_merge_result]` with the actual results. Do not hardcode them.

#### 4b. stdout report

Report in this format:

```
## Issue close complete

| Item | State |
|------|-------|
| Issue | [issue_ref] |
| PR | [pr_merge_result] |
| worktree | [worktree_result] |
| Local branch | [local_branch_result] |
| Remote branch | [remote_branch_result] |
| main | [pull_result] |
| follow-up Issue | [follow_up_result] |
| Issue state | [close_result] |
| watch labels | [watch_labels_result] |
| Temporary directory | [tmp_cleanup_result] |
```

## Verdict output

After the run, print the verdict in this format:

```
---VERDICT---
status: PASS
reason: |
  Close complete
evidence: |
  PR merged, worktree removed, main updated, Issue closed. follow-up Issue: [follow_up_result]. watch labels: [watch_labels_result]. Temporary directory: [tmp_cleanup_result]
suggestion: |
---END_VERDICT---
```

On ABORT, do not post an Issue comment; print a verdict of this form to stdout. The values are those of the command that
stopped (this example is a failure to add `state:done` in Step 3):

```
---VERDICT---
status: ABORT
reason: |
  Adding state:done failed. The Issue is already closed
evidence: |
  kaji close finish: exit 1
  reason: [reason]
  watch_labels_result: failed (rerun needed)
  mark-done exit code: [mark_done_exit_code]
  PR merged, worktree removed, main updated, Issue closed
suggestion: |
  [resume]
---END_VERDICT---
```

**Important**: print the verdict **to stdout as is**. Separately from the Issue comment and the Issue body update, leave the final verdict block on stdout.
Through the harness, publish it with the prompt's `kaji verdict publish` command, with `kaji` replaced by `'[next_kaji]'`
once Step 2 has printed it.

### Status criteria

| status | Condition |
|--------|-----------|
| PASS | `kaji close finish` exited 0 and the completion comment was posted |
| ABORT | Any `kaji close` command exited non-zero |

Results that `kaji close` reports with exit 0, such as a skipped branch or temporary directory, do not affect the status.
