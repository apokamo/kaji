---
description: Use when an Issue is finished. Merges the PR, removes the worktree, safely deletes the branches, and deletes the Issue's temporary work directory in one run.
name: kaji-issue-close
---

# Issue Close

Runs the cleanup after the work on an Issue is done.
Merges the PR, removes the worktree, deletes the branches, closes the Issue, and deletes the Issue's temporary work directory in one run.

`kaji close` does the fixed parts and stops when something is not safe. The skill runs its commands, moves the
unchecked post-workflow checks to a follow-up Issue, and reports. Source of truth for what stops and what is skipped:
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

Run Steps 1–5 in order (`kaji close merge` → `kaji close cleanup` → transfer → `kaji close finish` → report).

### Rules for the commands

- Start every Bash call in the main checkout (the checkout of the default branch), through the environment's setting
  (such as the tool's cwd argument). Do not put `cd` before a command: a command that needs `cd` shows that the next Bash
  call cannot start after the worktree is removed, and `kaji close` stops on it
- `[close_start]` is `--current-verdict-path '[verdict_path]'` when the prompt has `[verdict_path]`, and `--manual` when
  it does not. Never use `--manual` in a run through the harness, and never to get past a failed approval check
- `kaji close merge` / `cleanup` / `finish` print one line of JSON to stdout: `results`, `reason`, and `resume`
  (how to continue). Record every key of `results` as the variable of the same name; Step 5 uses them
- Any non-zero exit code is **ABORT**. Do not go on to the next command and do not do the rest by hand.
  Print the ABORT verdict of "Verdict output" below, with the exit code and `reason` (or stderr when stdout is empty)
  in the evidence and `resume` in the suggestion, as they are
- When there is no `resume`, write the suggestion yourself. Exit 2 with an empty stdout changed nothing: fix the cause and
  run the same command again; for `kaji close merge` through the harness, start again with
  `kaji run <workflow> [issue_id] --from review-poll`, never `--from close` (a new run does not see the approval of this
  run). For a failure in Step 3, use the text given there

### Starting again after an ABORT

If the previous verdict or the person gives a `resume` text, start from the stage it names, not from Step 1.
Once the PR is merged, never run `kaji close merge` again. When it starts from `finish`, do Step 3 first:
it keeps a transfer that is already done.

## Common: transfer of Post-workflow checks

Run this procedure just before closing the parent Issue, whatever the provider is.
This procedure runs in Step 3, after main was updated, so the installed `kaji` may already be another version.
Run every `kaji` command here with `[next_kaji]` from Step 2: replace it once inside the single quotes of
`KAJI='[next_kaji]'` at the top of each block. It runs in its own directory, so give files as absolute paths.
The source of truth is
[`docs/dev/workflow_completion_criteria.md`](../../../docs/dev/workflow_completion_criteria.md)
§ Transfer to a follow-up Issue. The source of truth for the check timing formats is
[`workflow_completion_criteria.md` § Check timing formats](../../../docs/dev/workflow_completion_criteria.md#check-timing-formats).
The body template is [`templates/follow-up-issue.md`](templates/follow-up-issue.md).

Read headings by the reading rules of [_shared/output-language.md](../_shared/output-language.md) § 3:
the English names below and the names in the `ja` column of § 5 (the headings of Issues written before the
skills were translated) are the same heading.

### 1. Extract unchecked items

Target only the trailing subsection `### Post-workflow checks` inside `## Completion criteria` of the parent body,
and extract the `- [ ]` items from it up to the next `## ` heading or the end of the body.

Exclude from the check items the lines from the subheading `#### When it can be checked` inside that subsection
to the next heading (or the end of the body). Take the lines of that block that start with `- ` as `TIMING_LINES`
and use them for `[check_timing]` in § 3.

| State | Action |
|-------|--------|
| No section | Continue the close procedure without a follow-up |
| `- None` (in any language), or 0 unchecked items | Continue the close procedure without a follow-up |
| 1 or more unchecked items | Run the search, creation, and marker append below |
| Duplicated headings (including a duplicated `#### When it can be checked`), or the checklist cannot be parsed | `ABORT` to avoid losing items |

`kaji-i-dev-final-check` / `kaji-i-doc-final-check` do not update this subsection,
so a `[ ]` left here moves to the follow-up as unchecked. Do not move `[x]` items.

If there is 1 or more unchecked item, before the search in § 2 resolve the place for temporary files
`[skill_tmp_dir]` once, following [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) but with this command
instead of that file's block, and put every temporary file of § 2–§ 4 under it.

```bash
KAJI='[next_kaji]'
"$KAJI" issue tmp-dir [issue_id]
```

If the resolution fails (non-zero exit code, or empty output), `ABORT` and do not close the parent Issue.

### 2. Check the parent marker and existing Issues

The follow-up title is fixed to this exact form.

```text
[follow-up] [parent_title] ([issue_ref])
```

First check whether the parent body has this marker.

```text
<!-- kaji-follow-up-issue: [follow_up_issue_id] -->
```

A marker is **only a line that is the marker and nothing else** (the same for `<!-- kaji-follow-up-issue: <digits> -->`
in the parent body and `<!-- kaji-follow-up-parent: [issue_ref] -->` in the follow-up body). A line that contains the same text
as part of the line (a table, inline code, or explanatory text, including examples with a numeric ID), a line whose ID is not
numeric, and a line that contains a CR in the middle are not counted as markers.
Before comparing, remove exactly one CR at the end of each line (so CRLF bodies are accepted). Source of truth:
the section on moving items to a follow-up Issue in [`workflow_completion_criteria.md`](../../../docs/dev/workflow_completion_criteria.md).

Detect the marker in the parent body with the block below. Output `follow_up_issue_id=<ID>` means 1 marker,
`follow_up_marker=none` means no marker, and `ABORT` means several markers or a failure to fetch the body.

```bash
KAJI='[next_kaji]'
PARENT_BODY=$("$KAJI" issue view [issue_id] --json body -q '.body') || {
  echo "ABORT: parent Issue body fetch failed; parent Issue remains open"
  exit 1
}
# Remove only the CR at the end of a line (a CR in the middle stays, and that line is not a marker)
CR=$(printf '\r')
MARKER_IDS=$(printf '%s\n' "$PARENT_BODY" | sed "s/${CR}\$//" \
  | sed -n -E 's/^<!-- kaji-follow-up-issue: ([0-9]+) -->$/\1/p')
MARKER_ID_COUNT=$(printf '%s' "$MARKER_IDS" | grep -c . || true)
case $MARKER_ID_COUNT in
  0) echo "follow_up_marker=none" ;;
  1) echo "follow_up_issue_id=$MARKER_IDS" ;;
  *)
    echo "ABORT: multiple follow-up markers in parent body (markers=$MARKER_ID_COUNT); parent Issue remains open"
    exit 1
    ;;
esac
```

The follow-up Issue ID is used across Bash calls. The Bash tool runs each call in a separate shell
process, so shell variables set in an earlier call (such as `FOLLOW_UP_ID`) do not remain in the next call.
Once you have the ID, record it in the context variable `follow_up_issue_id`, and replace `[follow_up_issue_id]`
at the top of later blocks with its actual value before running them. Each block `ABORT`s before any side effect
if the ID is empty or not numeric (including an unreplaced placeholder).

- If there is 1 marker: record its value in the context variable `follow_up_issue_id`, check it with `kaji issue view`,
  and reuse it only when all 3 of these hold
  1. `state` is `open`
  2. the title is in the exact form
  3. the body has exactly 1 line that is only `<!-- kaji-follow-up-parent: [issue_ref] -->` (check it with the
     second block below; `ABORT` if it does not hold)
- If there are several markers, or the referenced Issue does not exist: `ABORT`
- If the referenced Issue is closed: `ABORT`. Unchecked items remain on the parent while the
  tracking Issue is closed; reusing a closed follow-up would lose the tracking.
  Falling back to a search for an open Issue with the same title still leaves the mismatch with the marker,
  so do not recover automatically. A person chooses one of (a) updating completed items to `[x]` in the parent body,
  (b) reopening the follow-up Issue, or (c) deleting the marker line from the parent so it is created again,
  and then runs the skill again
- If there is no marker: search open Issues for the exact title

```bash
KAJI='[next_kaji]'
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]"
    exit 1
    ;;
esac
FOLLOW_UP_STATE=$("$KAJI" issue view "$FOLLOW_UP_ID" --json state -q '.state')
# Lowercase before comparing so the result does not depend on letter case
case "$(printf '%s' "$FOLLOW_UP_STATE" | tr '[:upper:]' '[:lower:]')" in
  open) : ;;
  *)
    echo "ABORT: marked follow-up Issue $FOLLOW_UP_ID is not open (state=$FOLLOW_UP_STATE)"
    exit 1
    ;;
esac
```

```bash
KAJI='[next_kaji]'
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]"
    exit 1
    ;;
esac
FOLLOW_UP_BODY=$("$KAJI" issue view "$FOLLOW_UP_ID" --json body -q '.body') || {
  echo "ABORT: follow-up Issue body fetch failed: $FOLLOW_UP_ID"
  exit 1
}
PARENT_REF_MARKER='<!-- kaji-follow-up-parent: [issue_ref] -->'
# Remove only the CR at the end of each line, and count only lines that are the whole marker
CR=$(printf '\r')
PARENT_REF_COUNT=$(printf '%s\n' "$FOLLOW_UP_BODY" | sed "s/${CR}\$//" \
  | grep -cxF "$PARENT_REF_MARKER" || true)
if [ "$PARENT_REF_COUNT" != 1 ]; then
  echo "ABORT: follow-up Issue $FOLLOW_UP_ID does not have exactly one parent marker line (count=$PARENT_REF_COUNT)"
  exit 1
fi
```

```bash
KAJI='[next_kaji]'
PARENT_TITLE=$("$KAJI" issue view [issue_id] --json title -q '.title')
FOLLOW_UP_TITLE="[follow-up] $PARENT_TITLE ([issue_ref])"
"$KAJI" issue list --state open --limit 1000 --json number,title > "[skill_tmp_dir]/kaji-open-issues.json"
jq -r --arg title "$FOLLOW_UP_TITLE" \
  '.[] | select(.title == $title) | .number' \
  "[skill_tmp_dir]/kaji-open-issues.json" > "[skill_tmp_dir]/kaji-follow-up-candidates.txt"
```

| Exact matches | Action |
|---------------|--------|
| 0 | Create a new one |
| 1 | Record the candidate's `.number` in the context variable `follow_up_issue_id` and reuse the existing open Issue |
| 2 or more | The target cannot be decided uniquely, so `ABORT` |

If only the marker append fails after the Issue is created, a rerun reuses the created Issue through the
exact-title search. This prevents duplicate Issues.

### 3. Create the follow-up Issue

Only when there is no exact-match candidate, read `templates/follow-up-issue.md`, replace the items below with
actual values, and make `[skill_tmp_dir]/kaji-follow-up-body.md`. The whole template file is the follow-up body as it is
(line 1 is `<!-- kaji-follow-up-parent: [parent_issue_ref] -->`). Write its headings and fixed text in the output
language (headings: the "Follow-up Issue body" table in § 5 of [_shared/output-language.md](../_shared/output-language.md));
apart from that, do not replace, add, or delete anything other than the placeholders.
Do not add headings, explanations, or code fences to the body.

- `[parent_issue_ref]` / `[parent_issue_title]`
- `[unchecked_items]`: only the extracted unchecked items
- `[check_timing]`: decided from `TIMING_LINES` of § 1 by the table below
- `[reference_docs]`: the `docs/...` references in the parent body. If there are none, the source of truth
  `docs/dev/workflow_completion_criteria.md`

How to decide `[check_timing]` (the source of truth for the formats is the table in
[`workflow_completion_criteria.md` § Check timing formats](../../../docs/dev/workflow_completion_criteria.md#check-timing-formats);
do not copy the table here). The five formats and the fixed parts of the replacement lines below are
machine-matched tokens: write them exactly as shown, whatever the output language is
([_shared/output-language.md](../_shared/output-language.md) § 4):

| State of `TIMING_LINES` | `[check_timing]` |
|-------------------------|------------------|
| Every line matches a format of the source of truth | Copy each line as it is (with the note at the end of the line) |
| Some lines do not match a format of the source of truth | Copy matching lines as they are, and replace each non-matching line with `- その他: 親の記載「<元の行の本文>」は標準の書き方ではない`, with the text of the original line inside 「」 |
| No `#### When it can be checked`, or 0 lines starting with `- ` | `- その他: 親 Issue [issue_ref] に確認できる時期の記載がない。` followed by the note "decide from the unchecked items" written in the output language |

- "Matches a format of the source of truth" means it equals the format in the source-of-truth table with its parameter parts
  (`YYYY-MM-DD` / `#<n>` / `vX.Y.Z` / `<自由記述>`) replaced by values. A note in full-width parentheses at the end of the line is optional
- Never use `- 即時` as the default value. A parent with no timing does not mean there is nothing to wait for; with `即時`,
  an item waiting for a release is wrongly judged as due by the periodic check. With `その他:`, the decision falls to a person
- Do not have the AI guess the timing from the parent's text and create a new machine-judged line such as `release:` / `close:` / `日付:`.
  If you write a guess, write it as free text after `その他:`
- When reusing an existing follow-up (§ 2), do not change its body and do not add timing

The shell variables of § 2 do not remain in this block, so build the title again inside the block.
Record the value of the printed `follow_up_issue_id=<ID>` in the context variable `follow_up_issue_id` and use it in § 4.

```bash
KAJI='[next_kaji]'
PARENT_TITLE=$("$KAJI" issue view [issue_id] --json title -q '.title')
[ -n "$PARENT_TITLE" ] || {
  echo "ABORT: parent Issue title is empty"
  exit 1
}
FOLLOW_UP_TITLE="[follow-up] $PARENT_TITLE ([issue_ref])"
CREATE_OUTPUT=$("$KAJI" issue create \
  --title "$FOLLOW_UP_TITLE" \
  --body-file "[skill_tmp_dir]/kaji-follow-up-body.md") || {
    echo "ABORT: follow-up Issue creation failed"
    exit 1
  }
CREATE_OUTPUT=$(printf '%s' "$CREATE_OUTPUT" | tr -d '[:space:]')
FOLLOW_UP_ID=${CREATE_OUTPUT##*/}
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    # The created Issue is reused on a rerun through the exact-title search of § 2
    echo "ABORT: cannot parse follow-up Issue ID from create output: [$CREATE_OUTPUT]"
    exit 1
    ;;
esac
echo "follow_up_issue_id=$FOLLOW_UP_ID"

# The github provider ignores --commit (kept for CLI compatibility).
"$KAJI" issue edit "$FOLLOW_UP_ID" --commit \
  --body-file "[skill_tmp_dir]/kaji-follow-up-body.md" || {
    echo "ABORT: follow-up Issue persistence failed"
    exit 1
  }
```

### 3.5. `state:needs-maintainer` on the follow-up Issue (only in repos that declare `[watch]`)

Right after getting the follow-up Issue ID in § 2 / § 3 (whether created or reused), add the label with
`kaji close mark-follow-up`. In a repo that does not declare `[watch]`, it prints `watch labels: skipped (no [watch])`
and exits 0 without doing anything (the skill does not read TOML. Source of truth: `docs/cli-guides/watch.md`).

```bash
KAJI='[next_kaji]'
"$KAJI" close mark-follow-up '[follow_up_issue_id]' || {
  echo "ABORT: mark-follow-up failed; parent Issue remains open"
  exit 1
}
```

On exit 2 (a contract label is missing) / 3 (a write to GitHub failed), `ABORT` and do not close the parent Issue.

### 4. Append the marker to the parent body

Only when the parent body had no valid marker, append 1 marker with the Issue ID obtained by creation or the existing-Issue
search to the end of the parent body. If § 2 confirmed a valid marker, skip the append
and keep the existing one.

Replace `[follow_up_issue_id]` at the top of the block with the actual value of the context variable recorded in § 2 / § 3
(`FOLLOW_UP_ID` of an earlier Bash call is gone).

```bash
KAJI='[next_kaji]'
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]; parent Issue remains open"
    exit 1
    ;;
esac
FOLLOW_UP_MARKER="<!-- kaji-follow-up-issue: $FOLLOW_UP_ID -->"

CURRENT_BODY=$("$KAJI" issue view [issue_id] --json body -q '.body') || {
  echo "ABORT: parent Issue body fetch failed; parent Issue remains open"
  exit 1
}
{
  printf '%s\n\n' "$CURRENT_BODY"
  printf '%s\n' "$FOLLOW_UP_MARKER"
} > "[skill_tmp_dir]/kaji-parent-body-with-follow-up.md"

"$KAJI" issue edit [issue_id] --commit \
  --body-file "[skill_tmp_dir]/kaji-parent-body-with-follow-up.md" || {
    echo "ABORT: parent follow-up marker update failed; parent Issue remains open"
    exit 1
  }

# Check after the append: exactly 1 marker in the whole body, and it is the same marker with a valid ID
UPDATED_BODY=$("$KAJI" issue view [issue_id] --json body -q '.body') || {
  echo "ABORT: parent Issue body re-fetch failed; parent Issue remains open"
  exit 1
}
# Remove only the CR at the end of each line, and count only lines that are the whole marker (explanatory lines and lines with a CR in the middle are not counted)
CR=$(printf '\r')
NORMALIZED_BODY=$(printf '%s\n' "$UPDATED_BODY" | sed "s/${CR}\$//")
MARKER_COUNT=$(printf '%s\n' "$NORMALIZED_BODY" | grep -cxE '<!-- kaji-follow-up-issue: [0-9]+ -->' || true)
MATCH_COUNT=$(printf '%s\n' "$NORMALIZED_BODY" | grep -cxF "$FOLLOW_UP_MARKER" || true)
if [ "$MARKER_COUNT" != 1 ] || [ "$MATCH_COUNT" != 1 ]; then
  echo "ABORT: parent follow-up marker check failed (markers=$MARKER_COUNT, matched=$MATCH_COUNT); parent Issue remains open"
  exit 1
fi
```

If any of the ID check, creation or reuse, marker append, or the check after the append (exactly 1 identical marker
with a valid ID exists) fails, `ABORT` and do not close the parent Issue.

> **Record the result**: `follow_up_result` = "none" / "created: [follow_up_issue_id]" /
> "reused: [follow_up_issue_id]". Include it in the completion report.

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

### Step 3: Transfer the Post-workflow checks

Run "Common: transfer of Post-workflow checks". Set `[follow_up]` to the ID recorded in `[follow_up_issue_id]`, or to
`none` when there was nothing to transfer.

Its commands print no `resume`. If any part of the transfer fails, use this text as `[resume]`, with the values filled in,
and put `follow_up_issue_id` (or "none yet") in the evidence together with the results of Steps 1 and 2:

> PR #[pr_number] is merged, the worktree is removed, and main is updated. The parent Issue is still open. Do not run
> `kaji close merge` again. Fix the cause, then continue `/kaji-issue-close [issue_id]` by hand from Step 3 (the transfer),
> with `[pr_number]` = [pr_number] and `[next_kaji]` = [next_kaji]. After the transfer, run Step 4:
> `'[next_kaji]' close finish [issue_id] --pr [pr_number] --manual --follow-up <ID or none>`, and then Step 5.
> If that script no longer exists, first run `kaji close cleanup [issue_id] --pr [pr_number]` in the main checkout, and use
> the `next_kaji` that it prints.

### Step 4: Close the Issue and clean up

```bash
KAJI='[next_kaji]'
"$KAJI" close finish [issue_id] --pr [pr_number] [close_start] --follow-up [follow_up]
```

Compares `[follow_up]` with the parent body, closes the Issue, adds `state:done` (only in repos that declare `[watch]`),
and deletes `<main checkout>/tmp/kaji/[issue_id]/` except the directory of the running attempt. Deleting that directory
never stops the command: `tmp_cleanup_result` says what was deleted, kept, or skipped.

If only adding `state:done` failed, the Issue is already closed, and `resume` names the one command to run again.

### Step 5: Completion report

Using the recorded results, do both **a report to stdout** and **a comment on the Issue timeline**.

#### 5a. Post the Issue comment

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

#### 5b. stdout report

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
  Checked whether the post-workflow checks need to be transferred, and finished creating or reusing the needed follow-up Issue and appending the parent marker. PR merged, worktree removed, main updated, Issue closed. watch labels: [watch_labels_result]. Temporary directory: [tmp_cleanup_result]
suggestion: |
---END_VERDICT---
```

On ABORT, do not post an Issue comment; print a verdict of this form to stdout. The values are those of the command that
stopped (this example is a failure to add `state:done` in Step 4; for a failure in Step 3, `[resume]` is the text given
there):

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
| ABORT | Any `kaji close` command exited non-zero, or the transfer failed (including when the marker's target is closed) |

Results that `kaji close` reports with exit 0, such as a skipped branch or temporary directory, do not affect the status.
