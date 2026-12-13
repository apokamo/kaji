---
description: Use when an Issue is finished. Merges the PR, removes the worktree, safely deletes the branches, and deletes the Issue's temporary work directory in one run.
name: kaji-issue-close
---

# Issue Close

Runs the cleanup after the work on an Issue is done.
Merges the PR, removes the worktree, deletes the branches, closes the Issue, and deletes the Issue's temporary work directory in one run.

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
| Through the harness, review-poll is PASS | review-poll's PASS and the structured evidence `review-poll-evidence.json` | Verified in Step 2.5 (`MODE=verify`) |
| Through the harness, review-poll is not PASS / no attempt | The workflow transition (PASS of `review` / `pr-verify`). With no attempt, the judgment of the person who resumed from close | Not judged again (`MODE=skip` in Step 2.5.1) |
| Started by hand (no `[verdict_path]`) | The person who started it | Not judged again |

On a self-PR, GitHub does not accept an approving review of your own PR, so an empty `reviewDecision` and 0 `reviews`
are normal and do not mean the PR is unapproved.

**Position in the workflow**: implement → review-code → kaji-i-dev-final-check → kaji-i-pr → **close**

## Input

### Through the harness (context variables)

**Variables always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

**Variables also injected when the provider is resolved:**

| Variable | Type | Description |
|----------|------|-------------|
| `provider_type` | str | `github` (the only provider today) |
| `default_branch` | str | Base branch name (`main` etc.). Used to decide branch deletion and as the argument of `git pull` |
| `branch_name` | str | Feature branch name (`feat/<id>` etc.) |
| `worktree_dir` | str | Absolute path of the worktree |
| `verdict_path` | str | Absolute path of this step's `verdict.yaml`, injected only through the harness. Used to decide whether Step 2.5 (verifying the review-poll approval evidence) applies |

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

Run Steps 1–6 in order (`kaji pr merge` / remove the worktree / delete the branches /
`git pull` / `kaji issue close` / delete `tmp/kaji/[issue_id]/` / report).

## Common: transfer of Post-workflow checks

Run this procedure just before closing the parent Issue, whatever the provider is.
This procedure runs after the worktree is removed in Step 4 (in Step 5.4), so each bash block first `cd`s to the
main checkout with `MAIN_REPO='[main_repo]'` at its top (replace it with the value recorded in Step 2).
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
`[skill_tmp_dir]` once with [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) (put the line
`MAIN_REPO='[main_repo]'; cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO" >&2; exit 1; }` before that file's block,
then a newline, then that file's block, and run the whole in one Bash call; see Step 5.4), and put every temporary file of § 2–§ 4 under it.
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
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
PARENT_BODY=$(kaji issue view [issue_id] --json body -q '.body') || {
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
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]"
    exit 1
    ;;
esac
FOLLOW_UP_STATE=$(kaji issue view "$FOLLOW_UP_ID" --json state -q '.state')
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
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]"
    exit 1
    ;;
esac
FOLLOW_UP_BODY=$(kaji issue view "$FOLLOW_UP_ID" --json body -q '.body') || {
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
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
PARENT_TITLE=$(kaji issue view [issue_id] --json title -q '.title')
FOLLOW_UP_TITLE="[follow-up] $PARENT_TITLE ([issue_ref])"
kaji issue list --state open --limit 1000 --json number,title > "[skill_tmp_dir]/kaji-open-issues.json"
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
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
PARENT_TITLE=$(kaji issue view [issue_id] --json title -q '.title')
[ -n "$PARENT_TITLE" ] || {
  echo "ABORT: parent Issue title is empty"
  exit 1
}
FOLLOW_UP_TITLE="[follow-up] $PARENT_TITLE ([issue_ref])"
CREATE_OUTPUT=$(kaji issue create \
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
kaji issue edit "$FOLLOW_UP_ID" --commit \
  --body-file "[skill_tmp_dir]/kaji-follow-up-body.md" || {
    echo "ABORT: follow-up Issue persistence failed"
    exit 1
  }
```

### 3.5. `state:needs-maintainer` on the follow-up Issue (only in repos that declare `[watch]`)

Right after getting the follow-up Issue ID in § 2 / § 3 (whether created or reused), add the label with a
deterministic script. In a repo that does not declare `[watch]`, the script prints `watch labels: skipped (no [watch])`
and exits 0 without doing anything (the skill does not read TOML. Source of truth: `docs/cli-guides/watch.md`).

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
python -m kaji_harness.scripts.watch_labels mark-follow-up '[follow_up_issue_id]' || {
  echo "ABORT: watch_labels mark-follow-up failed; parent Issue remains open"
  exit 1
}
```

On exit 2 (a contract label is missing) / 3 (a write to GitHub failed), `ABORT` and do not close the parent Issue.

### 4. Append the marker to the parent body

Only when the parent body had no valid marker, append 1 marker with the Issue ID obtained by creation or the existing-Issue
search to the end of the parent body. If Step 2 confirmed a valid marker, skip the append
and keep the existing one.

Replace `[follow_up_issue_id]` at the top of the block with the actual value of the context variable recorded in § 2 / § 3
(`FOLLOW_UP_ID` of an earlier Bash call is gone).

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
FOLLOW_UP_ID='[follow_up_issue_id]'
case $FOLLOW_UP_ID in
  '' | *[!0123456789]*)
    echo "ABORT: follow-up Issue ID is empty or not numeric: [$FOLLOW_UP_ID]; parent Issue remains open"
    exit 1
    ;;
esac
FOLLOW_UP_MARKER="<!-- kaji-follow-up-issue: $FOLLOW_UP_ID -->"

CURRENT_BODY=$(kaji issue view [issue_id] --json body -q '.body') || {
  echo "ABORT: parent Issue body fetch failed; parent Issue remains open"
  exit 1
}
{
  printf '%s\n\n' "$CURRENT_BODY"
  printf '%s\n' "$FOLLOW_UP_MARKER"
} > "[skill_tmp_dir]/kaji-parent-body-with-follow-up.md"

kaji issue edit [issue_id] --commit \
  --body-file "[skill_tmp_dir]/kaji-parent-body-with-follow-up.md" || {
    echo "ABORT: parent follow-up marker update failed; parent Issue remains open"
    exit 1
  }

# Check after the append: exactly 1 marker in the whole body, and it is the same marker with a valid ID
UPDATED_BODY=$(kaji issue view [issue_id] --json body -q '.body') || {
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

### When provider=github

### Step 1: Get the worktree information

Get the worktree information from the Issue body:

```bash
kaji issue view [issue_id] --json body -q '.body'
```

Extract:
- `> **Worktree**: \`../kaji-[prefix]-[issue_id]\`` → worktree path
- `> **Branch**: \`[prefix]/[issue_id]\`` → branch name

### Step 2: Find the main repository path

The main checkout is the checkout in `git worktree list --porcelain` that has `branch refs/heads/[default_branch]`
(exactly 1; the same method as Step 5.6). Do not use the first line of `git worktree list`: in a bare layout it is
`.bare` (not a checkout).

> **Note**: `git rev-parse --show-toplevel` returns the root of the current worktree, so
> running it inside a worktree does not give the main repo.

The Bash tool starts a new shell for each call, so decide, verify, record, and `cd` to the main checkout in
the single block below. Prerequisites: Git 2.36 or later (`git worktree list -z`) and Bash (`read -d ''`, arrays, process substitution).
Replace `[default_branch]` with the actual value, as is, as one line, on its line inside the quoted here-document (do not
escape `'` or anything else), and run it in one Bash call. If the value contains even one ASCII control character (0x00–0x1F, 0x7F; including NUL, LF, and CR) or `:`
(including the case of only a trailing LF), put a single `:` instead of the whole value (the same substitution rule as Step 5.6 and
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md). A valid ref name contains neither control characters nor `:`,
and `:` does not pass `git check-ref-format`, so this block ABORTs). The here-document terminator `KAJI:DEFAULT_BRANCH:EOF` contains
`:`, which Git does not allow in ref names, so it never equals any valid branch name nor the value line after replacement (a value without `:`, or
the single character `:`), and the terminator line is never run as a command (if you change the terminator, also include a
character not allowed in ref names).

- Make this decision on the bytes of the value before it enters the shell (the shell cannot hold NUL, and what is left after dropping NUL can
  be a valid name; e.g. `ma`+NUL+`in` → `main`). When you get the value by hand from `kaji config default-branch`, check the output while it is still
  in the pipe with the following, and put `:` if either holds (checking after receiving it with `$(...)` does not work, because NUL is already lost).
  Values from other sources, such as the value the harness passes, are judged by the same criterion (whether the bytes contain a control character or `:`)
  - `kaji config default-branch | LC_ALL=C tr -cd '\000-\011\013-\037\177:' | wc -c` is not 0 (a control character other than LF, or `:`)
  - `kaji config default-branch | wc -l` is not 1 (there is an LF other than the trailing LF the CLI adds)

The value placed on the line is verified without conversion. `$(...)` drops all trailing newlines, so receive the value with a sentinel and remove only the one newline the here-document added (a value with a trailing newline does not turn into `main` or the like; it ABORTs at `git check-ref-format`). The list is fetched only once with `-z` (NUL-separated), and git's
exit status is received in the last record of the same stream (`kaji-list-exit`).

```bash
# kaji-close-main-repo
NL='
'
# Put the default branch name as is, as one line, on the value line of the next here-document (do not escape it. If the value contains
# a control character (including NUL, LF, and CR) or :, put : instead of the whole value. Decide on the bytes before the value enters the shell).
# The here-document terminator KAJI:DEFAULT_BRANCH:EOF contains :, so it never equals the value line after replacement
# The here-document adds one newline after the value line, and $(...) drops all trailing newlines. Receive it with
# the sentinel "." and remove only the sentinel and the one newline the here-document added (the value is verified without conversion)
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
git check-ref-format "refs/heads/$DEFAULT_BRANCH" \
  || { printf 'ABORT: invalid default branch name: %s\n' "$DEFAULT_BRANCH"; exit 1; }
# $(...) drops trailing newlines, so get the value with the sentinel "." and remove only the sentinel and the one trailing newline of the output
phys() { # get the physical path of $IN into PHYS
  PHYS=$(CDPATH= cd -P -- "$IN" && pwd -P && printf .) || return 1
  PHYS=${PHYS%.}; PHYS=${PHYS%"$NL"}
}
git_path() { # get the value of git -C "$IN" rev-parse --path-format=absolute "$OPT" into GP
  GP=$(git -C "$IN" rev-parse --path-format=absolute "$OPT" && printf .) || return 1
  GP=${GP%.}; GP=${GP%"$NL"}
}
safe_path() { # $IN is an absolute path and contains no newline or '
  case $IN in *"$NL"* | *"'"*) return 1 ;; /*) return 0 ;; *) return 1 ;; esac
}
# Fetch the list only once. Receive git's exit status as the last NUL-separated record in the same stream.
# prunable comes after branch, so number each worktree and record it
WTS=(); PRUNE=(); MAIN_IDX=(); N=-1; LIST_EXIT=""
while IFS= read -r -d '' rec; do
  case $rec in
    'worktree '*) N=$((N + 1)); WTS[N]=${rec#worktree } ;;
    "branch refs/heads/$DEFAULT_BRANCH") [ "$N" -ge 0 ] && MAIN_IDX+=("$N") ;;
    prunable | 'prunable '*) [ "$N" -ge 0 ] && PRUNE[N]=1 ;;
    'kaji-list-exit '*) LIST_EXIT=${rec#kaji-list-exit } ;;
  esac
done < <(git worktree list --porcelain -z; printf 'kaji-list-exit %s\0' "$?")
[ "$LIST_EXIT" = 0 ] \
  || { printf 'ABORT: git worktree list failed (exit %s)\n' "${LIST_EXIT:-unknown}"; exit 1; }
[ "${#MAIN_IDX[@]}" -eq 1 ] \
  || { printf 'ABORT: expected exactly one checkout of %s, found %s\n' "$DEFAULT_BRANCH" "${#MAIN_IDX[@]}"; exit 1; }
I=${MAIN_IDX[0]}
[ -z "${PRUNE[I]}" ] \
  || { echo "ABORT: the main checkout registration is prunable (stale)"; exit 1; }
CANDIDATE=${WTS[I]}
IN=$CANDIDATE; safe_path \
  || { echo "ABORT: main checkout path contains a newline or single quote, or is not absolute"; exit 1; }
phys || { echo "ABORT: cannot resolve main checkout"; exit 1; }
MAIN_REPO=$PHYS
IN=$MAIN_REPO; safe_path && [ "$MAIN_REPO" -ef "$CANDIDATE" ] \
  || { echo "ABORT: resolved main checkout path contains a newline or single quote, or does not match"; exit 1; }
# The chosen checkout is the top of a worktree of the same repository as the starting directory, with the default branch checked out
IN=.; OPT=--git-common-dir; git_path && START_COMMON=$GP \
  || { echo "ABORT: cannot determine the repository of the working directory"; exit 1; }
IN=$MAIN_REPO; git_path && [ "$GP" -ef "$START_COMMON" ] \
  || { echo "ABORT: main checkout does not belong to the repository of the working directory"; exit 1; }
OPT=--show-toplevel; git_path && [ "$GP" -ef "$MAIN_REPO" ] \
  || { echo "ABORT: main checkout is not the top of a working tree"; exit 1; }
[ "$(git -C "$MAIN_REPO" symbolic-ref -q HEAD)" = "refs/heads/$DEFAULT_BRANCH" ] \
  || { echo "ABORT: main checkout does not have the default branch checked out"; exit 1; }
printf 'MAIN_REPO=%s\n' "$MAIN_REPO"
cd -- "$MAIN_REPO"
```

If this block ends non-zero (the default branch name is invalid or unreplaced, 0 or several checkouts of `[default_branch]`,
`git worktree list` failed, the registration is prunable, the path before or after resolution contains a newline or `'`, the chosen
checkout belongs to a different repository than the starting directory, is not the top of a worktree, or does not have the default branch checked out), **ABORT** and
do not go on to Step 2.5 or later (nothing has been merged yet, so there is no side effect).

> **Record the result**: record the printed `MAIN_REPO=` value as `[main_repo]`. Later blocks do not
> refer to the shell variable `$MAIN_REPO`. In a block that uses `[main_repo]`, embed the actual value once inside the single quotes of
> `MAIN_REPO='[main_repo]'` on line 1 (the block above rejects paths containing `'` and newlines,
> so the value passes as data even if it contains spaces, `"`, `$`, and the like).

### Step 2.1: Check the starting directory

So that later Bash calls can still start after the feature worktree is removed in Step 4, check before the merge
that the starting point (working directory) of a separate Bash call is `[main_repo]`.
Run this in a Bash call separate from Step 2, with `[main_repo]` replaced by the output of Step 2:

```bash
# kaji-close-start-dir
MAIN_REPO='[main_repo]'
# $(...) drops trailing newlines, so get the value with the sentinel "."
START_DIR=$(pwd -P && printf .) || { echo "ABORT: cannot determine the working directory"; exit 1; }
START_DIR=${START_DIR%.}; START_DIR=${START_DIR%'
'}
[ "$START_DIR" = "$MAIN_REPO" ] \
  || { printf 'ABORT: Bash calls do not start in the main checkout: %s (expected %s)\n' "$START_DIR" "$MAIN_REPO"; exit 1; }
printf 'START_DIR=%s\n' "$START_DIR"
```

If this block ABORTs, set `[main_repo]` as the working directory through the environment's setting (such as the tool's cwd argument)
and run this block again. If it still ABORTs, **ABORT** the whole kaji-issue-close before the merge (Step 3)
and write in the suggestion "start kaji-issue-close again with the main checkout as the working directory".
Run every later Bash call from the same starting point (`[main_repo]`).

### Step 2.5: Verify the review-poll approval evidence

In a run where review-poll returned PASS, verify before the merge "which full SHA of which PR was approved" against
the structured evidence. **Whether the Issue has a verdict marker is not used for the decision at any stage of this Step**
(review-poll does not post Issue comments).

#### 2.5.1 Decide whether it applies

Run the following only when the prompt has `[verdict_path]`. A manual start without `[verdict_path]` is
out of scope for the verification (a person is the approver): record `[review_poll_mode]` = `manual` and go on to Step 3.

```bash
RESOLVED=$(kaji issue resolve-verdict [issue_id] --step review-poll --current-verdict-path [verdict_path])
RESOLVE_EXIT=$?
```

| Result | Handling |
|--------|----------|
| exit 0 and `.source == "artifact"` and `.status == "PASS"` | **Verify**. Go to 2.5.2 |
| exit 0 with `.source == "artifact"` and `.status` other than PASS | Not verified (`MODE=skip`). Approval is the PASS of the workflow's `review` / `pr-verify`; close does not judge approval again. Go to Step 3 |
| exit 4 (no review-poll attempt in the current run or in the recovery source) | Not verified (`MODE=skip`). close does not judge approval again. Go to Step 3 |
| exit 0 without the `source` key (resolved from a marker) | Contradiction. **ABORT** |
| Any other non-zero (5 / 7 etc.) | **ABORT** (fail-closed) |

Branch on the exit code and classify only the exit 0 output with `jq` (`marker` contradicts the assumption that review-poll
does not post a marker, so ABORT; `skip` goes to Step 3; only `verify` is verified).

```bash
REVIEW_POLL_VERDICT_PATH=""
case "$RESOLVE_EXIT" in
  0)
    MODE=$(printf '%s' "$RESOLVED" | jq -r '
      if has("source") | not then "marker"
      elif .source == "artifact" and .status == "PASS" then "verify"
      else "skip" end') || { echo "ABORT: cannot classify resolve-verdict output"; exit 1; }
    REVIEW_POLL_VERDICT_PATH=$(printf '%s' "$RESOLVED" | jq -r '.verdict_path // empty')
    ;;
  4) MODE=skip ;;   # no review-poll attempt (a person's decision to resume etc. is within existing operation)
  *) echo "ABORT: kaji issue resolve-verdict failed (exit $RESOLVE_EXIT)"; exit 1 ;;
esac
echo "MODE=$MODE"
```

> **Record the result**: record the printed `MODE=` value (`verify` / `skip` / `marker`) as `[review_poll_mode]`.
> The Bash tool starts a new shell for each call, so the route in Step 3 is chosen by this recorded value, not by the
> shell variable `$MODE`. `marker` ABORTs in the next block.

Branch on `MODE` (made explicit with a bash `case`):

```bash
case "$MODE" in
  marker) echo "ABORT: review-poll verdict resolved from an Issue marker (unexpected)"; exit 1 ;;
  skip)   : ;;   # not verified. Skip 2.5.2–2.5.5 and go to Step 3
  verify) : ;;   # run 2.5.2 and later
  *)      echo "ABORT: unexpected resolve-verdict classification: $MODE"; exit 1 ;;
esac
```

Run 2.5.2–2.5.5 below **only when `MODE=verify`**. With `skip`, do nothing and go to Step 3.

**With `MODE=skip`, close does not judge approval again**. That the workflow reached this step (the transition by the PASS of
`review` / `pr-verify`; with exit 4, the judgment of the person who resumed from close) is the source of truth for approval. Do not fetch GitHub's `reviewDecision` / `reviews` or the `kaji-review` marker,
and use them neither as grounds for the merge nor as a reason to ABORT. On a self-PR it is normal that they are empty or 0.

#### 2.5.2 Locate the evidence (`MODE=verify` only)

```bash
EVIDENCE="$(dirname "$REVIEW_POLL_VERDICT_PATH")/review-poll-evidence.json"
test -f "$EVIDENCE" || { echo "ABORT: review-poll evidence not found: $EVIDENCE"; exit 1; }
```

If the file does not exist, treat it as an old-format artifact and **ABORT**. Do not build evidence from the current state of the PR (do not fabricate it).
The suggestion is "check again with `kaji run <workflow> [issue_id] --from review-poll`".

#### 2.5.3 Fully verify the evidence (`MODE=verify` only)

Verify the invariants I1–I9 (source of truth: the "review-poll approval evidence" section of `docs/ARCHITECTURE.md`;
the producer is `kaji_harness/review_poll_evidence.py`) with a single jq program.
Only `schema_version: 2` and `3` (evidence approved with `codex-review-state:v1`, Issue #473 / #557) are accepted;
any other version violates I1 (Issue #478). The producer writes only v3; v2 is accepted to close the evidence of
attempts made before the upgrade. v3 has `checks.security_null_checks`, and only when security_review is `completed` on the head
with `has_any_findings: null`, I6 requires that the extra checks review-poll counted at decision time (unresolved head bot threads and
Issue comments other than the trusted bot's summary) are both 0. v2 rejects this null as before.
close does not fetch the extra checks again (it only verifies what the evidence records).
The output is the single word `OK` if everything holds, or a comma-separated list of the violated invariant IDs.
Anything other than `OK` (including a jq error or broken JSON) is **ABORT**; report the violated IDs.

```bash
VERIFIED=$(jq -r '
  def whole: sub("\\.[0-9]+Z$"; "Z");
  def ists: type == "string"
    and test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]+)?Z$")
    and (whole as $w | ($w | fromdateiso8601 | todateiso8601) == $w);
  def ts: (whole | fromdateiso8601) * 1000000
    + ((capture("\\.(?<f>[0-9]+)Z$") // {f: "0"}) | .f + "000000" | .[0:6] | tonumber);
  def sec: (. / 1000000 | floor) * 1000000;
  def keys_eq($k): type == "object" and ((keys | sort) == ($k | sort));
  def posint: type == "number" and . == floor and . > 0;
  def str1: type == "string" and length > 0;
  def sha40: type == "string" and test("^[0-9a-f]{40}$");
  def chk($id; f): if (try f catch false) == true then empty else $id end;
  . as $e
  | def top_keys: keys_eq(["schema_version","kind","result","provider","repository","pull_request","reviewed_head","approval","checks","fetched_at","decided_at"])
      and .kind == "kaji.review-poll.approval" and .result == "PASS" and .provider == "github";
    def common_sections:
      (.repository | keys_eq(["owner","name"]))
      and (.pull_request | keys_eq(["number","url"]))
      and (.reviewed_head | keys_eq(["sha","committed_at"]))
      and (.approval.bot | keys_eq(["id","login"]))
      and (.approval.reaction | keys_eq(["id","content","created_at","api_path"]));
    def common_checks: [
      chk("I2";
        (.repository.owner | str1) and (.repository.name | str1)
        and (.pull_request.number | posint)
        and (.pull_request.url | type == "string"
             and startswith("https://github.com/")
             and endswith("/pull/\($e.pull_request.number)"))),
      chk("I3";
        (.reviewed_head.sha | sha40)
        and (.reviewed_head.committed_at | ists) and (.reviewed_head.committed_at | ts | . > 0)),
      chk("I4";
        .approval.bot.id == 199175422
        and (.approval.bot.login | type == "string" and startswith("chatgpt-codex-connector"))),
      chk("I5";
        (.approval.reaction.id | posint) and .approval.reaction.content == "+1"
        and (.approval.reaction.created_at | ists) and (.approval.reaction.created_at | ts | . > 0)
        and .approval.reaction.api_path
            == "repos/\($e.repository.owner)/\($e.repository.name)/issues/\($e.pull_request.number)/reactions"),
      chk("I9";
        (.fetched_at | ists) and (.decided_at | ists)
        and (.approval.reaction.created_at | ts) <= (.fetched_at | ts)
        and (.fetched_at | ts) <= (.decided_at | ts))
    ];
    def head_checks:
      [.checks.head_sha_at_start, .checks.head_sha_before_decision, .checks.head_sha_after_decision]
        | all(. == $e.reviewed_head.sha);
    def entry_ok: keys_eq(["commit_sha","status","has_any_findings"])
      and (.commit_sha == null or (.commit_sha | sha40))
      and (.status == null or (.status | str1))
      and (.has_any_findings == null or (.has_any_findings | type == "boolean"));
    def nonneg_int: type == "number" and . == floor and . >= 0;
    def state_sections:
      (.approval | keys_eq(["bot","reaction","review_state"]))
      and (.approval.review_state | keys_eq(["comment_id","url","comment_updated_at","state_version","code_review","security_review"]))
      and (.approval.review_state.code_review | entry_ok)
      and (.approval.review_state.security_review | entry_ok);
    def checks_keys_v2: ["head_sha_at_start","head_sha_before_decision","head_sha_after_decision","current_head_bot_reviews"];
    def null_checks_ok: . == null
      or (keys_eq(["unresolved_head_bot_threads","bot_non_summary_issue_comments"])
          and (.unresolved_head_bot_threads | nonneg_int)
          and (.bot_non_summary_issue_comments | nonneg_int));
    def state_base:
      (.approval.review_state.comment_id | posint)
      and (.approval.review_state.url | type == "string"
           and endswith("#issuecomment-\($e.approval.review_state.comment_id)"))
      and .approval.review_state.state_version == "v1"
      and (.approval.review_state.comment_updated_at | ists) and (.approval.review_state.comment_updated_at | ts | . > 0)
      and (.approval.review_state.code_review
           | .commit_sha == $e.reviewed_head.sha and .status == "completed" and .has_any_findings == false);
    def security_v2:
      .approval.review_state.security_review
      | .status == null
        or (.commit_sha != null and .commit_sha != $e.reviewed_head.sha)
        or (.status == "completed" and .has_any_findings == false
            and .commit_sha == $e.reviewed_head.sha);
    def security_v3:
      .checks.security_null_checks as $n
      | .approval.review_state.security_review
      | if .commit_sha == $e.reviewed_head.sha and .status == "completed" and .has_any_findings == null
        then $n == {"unresolved_head_bot_threads": 0, "bot_non_summary_issue_comments": 0}
        else $n == null
          and (.status == null
               or (.commit_sha != null and .commit_sha != $e.reviewed_head.sha
                   and ((.status == "completed" and .has_any_findings == null) | not))
               or (.status == "completed" and .has_any_findings == false
                   and .commit_sha == $e.reviewed_head.sha))
        end;
    def state_checks: [
      chk("I7";
        (.approval.reaction.created_at | ts) >= ((.approval.review_state.comment_updated_at | ts | sec) + 1000000)
        and (.approval.reaction.created_at | ts) >= (.reviewed_head.committed_at | ts)),
      chk("I8"; head_checks and .checks.current_head_bot_reviews == 0)
    ];
    (try .schema_version catch null) as $v
  | if $v == 2 then [
      chk("I1"; top_keys and .schema_version == 2),
      chk("I1.sections";
        common_sections and state_sections and (.checks | keys_eq(checks_keys_v2))),
      common_checks[],
      chk("I6"; state_base and security_v2),
      state_checks[]
    ]
    elif $v == 3 then [
      chk("I1"; top_keys and .schema_version == 3),
      chk("I1.sections";
        common_sections and state_sections
        and (.checks | keys_eq(checks_keys_v2 + ["security_null_checks"]))
        and (.checks.security_null_checks | null_checks_ok)),
      common_checks[],
      chk("I6"; state_base and security_v3),
      state_checks[]
    ]
    else ["I1"] end
  | if length == 0 then "OK" else join(",") end
' "$EVIDENCE") || { echo "ABORT: review-poll evidence is unreadable or not valid JSON"; exit 1; }
[ "$VERIFIED" = "OK" ] || { echo "ABORT: review-poll evidence violates invariant(s): $VERIFIED"; exit 1; }
```

`ts` returns epoch microseconds that keep the fractional seconds (`fromdateiso8601` does not accept fractional seconds, so the whole seconds and the fraction are converted separately and combined).
`sec` is `floor(seconds)` and corresponds to the producer's `next_second_after`. floor is used only for
the comparison against `review_state.comment_updated_at` (the reaction in I7); the other time comparisons (`committed_at` in I7, and I9) compare down to fractional seconds.
I7 requires "the reaction's second is strictly after the update second of the summary comment that holds the state".
`ists` verifies not only the format but also that the calendar date and time exist (invalid if `fromdateiso8601 | todateiso8601` does not round-trip to the original seconds part; rejects `2026-02-30` etc.).

#### 2.5.4 Compare with the current PR (`MODE=verify` only)

```bash
PR_NOW=$(kaji pr view [branch_name] --json number,headRefOid,url,state) \
  || { echo "ABORT: kaji pr view failed"; exit 1; }
jq -e -n --argjson pr "$PR_NOW" --slurpfile ev "$EVIDENCE" '
  $ev[0] as $e
  | $pr.number == $e.pull_request.number
    and $pr.url == $e.pull_request.url
    and $pr.headRefOid == $e.reviewed_head.sha
    and $pr.state == "OPEN"' >/dev/null \
  || { echo "ABORT: current PR does not match the approved evidence (number/url/head/state)"; exit 1; }
REVIEWED_SHA=$(jq -r '.reviewed_head.sha' "$EVIDENCE")
[[ "$REVIEWED_SHA" =~ ^[0-9a-f]{40}$ ]] \
  || { echo "ABORT: reviewed SHA is missing or invalid: '$REVIEWED_SHA'"; exit 1; }
echo "REVIEWED_SHA=$REVIEWED_SHA"
```

The `url` match also checks owner / repo / number. If they differ, **ABORT**.

> **Record the result**: record the 40 characters of the printed `REVIEWED_SHA=` as `[reviewed_sha]`. Step 3 uses this recorded value;
> later blocks do not refer to this block's shell variable `$REVIEWED_SHA` (the value is gone in another Bash call).

#### 2.5.5 Stop conditions

If any of 2.5.1–2.5.4 stops, do not fill in the approval evidence by guessing or rebuild it from the current state of the PR.
If `[review_poll_mode]` is `verify`, Step 3 always merges with `--match-head-commit [reviewed_sha]`.
`[reviewed_sha]` is used in Step 3 as a context variable; shell variables are not referred to across Steps.
If the verified SHA is empty or not 40 hexadecimal characters (including an unreplaced placeholder), do not go on to a merge without the check; **ABORT**.

### Step 3: Merge the PR

Choose the route by `[review_poll_mode]` recorded in Step 2.5 (not by whether a shell variable exists):

| `[review_poll_mode]` | Command to run |
|----------------------|----------------|
| `verify` | Merge with the check (below; uses `[reviewed_sha]`) |
| `skip` (`review` / `pr-verify` route) / `manual` (manual start without `[verdict_path]`) | Merge without the check |
| Not recorded / any other value | Do not merge; **ABORT** |

For `verify`, replace `[reviewed_sha]` with the 40 characters recorded in 2.5.4 and run the next block in one Bash call:

```bash
REVIEWED_SHA='[reviewed_sha]'
[[ "$REVIEWED_SHA" =~ ^[0-9a-f]{40}$ ]] \
  || { echo "ABORT: reviewed SHA is missing or invalid: '$REVIEWED_SHA'"; exit 1; }
kaji pr merge [branch_name] --match-head-commit "$REVIEWED_SHA"
```

If the SHA is empty, not 40 hexadecimal characters, or `[reviewed_sha]` is unreplaced, this block ends non-zero without merging.
In that case **ABORT** (do not switch to a merge without the check).
If the head moves after the check, GitHub rejects the merge. If it is rejected, **ABORT** (do not retry the merge).

For `skip` / `manual`:

```bash
kaji pr merge [branch_name]
```

This creates a merge commit and keeps the branch history. The branch is deleted in Step 4.5, after the worktree is removed.

> **Record the result**: `pr_merge_result` = "merged". This value is used in Step 6.

### Step 4: Remove the worktree

Replace `[main_repo]` with the value recorded in Step 2, and `[default_branch]` (the line inside the here-document; as in Step 2, do not
escape it, and receive it the same way as Step 2 with the terminator and verification without conversion) / `[prefix]` / `[issue_id]` with actual values, and run it in one Bash call.
The substitution rule for `[default_branch]` is the same as Step 2 and Step 5.6: if the value contains even one ASCII control character (0x00–0x1F, 0x7F;
including NUL, LF, and CR) or `:` (including the case of only a trailing LF), put a single `:` instead of the whole value, so the terminator line is never run as a command
and the block ABORTs at `git check-ref-format`. Make this decision on the bytes of the value before it enters the shell (by hand, with the same two
`kaji config default-branch` pipe checks as Step 2; checking after receiving it with `$(...)` does not work, because NUL is already lost). Right before removal,
check again that the starting point is the main checkout, that there is exactly 1 checkout of the default branch and it is not prunable, that its physical path
matches the recorded value without losing characters, and that the main checkout and the feature worktree to remove belong to the same repository,
then remove it with `git -C`:

```bash
MAIN_REPO='[main_repo]'
NL='
'
# Put the default branch name as is, as one line, on the value line of the next here-document (do not escape it. If the value contains
# a control character (including NUL, LF, and CR) or :, put : instead of the whole value. Decide on the bytes before the value enters the shell).
# The here-document terminator KAJI:DEFAULT_BRANCH:EOF contains :, so it never equals the value line after replacement
# The here-document adds one newline after the value line, and $(...) drops all trailing newlines. Receive it with
# the sentinel "." and remove only the sentinel and the one newline the here-document added (the value is verified without conversion)
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
FEAT="$MAIN_REPO/../kaji-[prefix]-[issue_id]"
# $(...) drops trailing newlines, so get the value with the sentinel "." and remove only the sentinel and the one trailing newline of the output
phys() { # get the physical path of $IN into PHYS
  PHYS=$(CDPATH= cd -P -- "$IN" && pwd -P && printf .) || return 1
  PHYS=${PHYS%.}; PHYS=${PHYS%"$NL"}
}
git_path() { # get the value of git -C "$IN" rev-parse --path-format=absolute "$OPT" into GP
  GP=$(git -C "$IN" rev-parse --path-format=absolute "$OPT" && printf .) || return 1
  GP=${GP%.}; GP=${GP%"$NL"}
}
safe_path() { # $IN is an absolute path and contains no newline or '
  case $IN in *"$NL"* | *"'"*) return 1 ;; /*) return 0 ;; *) return 1 ;; esac
}
IN=$MAIN_REPO; safe_path \
  || { printf 'ABORT: main checkout is not recorded, not absolute, or contains a newline: %s\n' "$MAIN_REPO"; exit 1; }
git check-ref-format "refs/heads/$DEFAULT_BRANCH" \
  || { printf 'ABORT: invalid default branch name: %s\n' "$DEFAULT_BRANCH"; exit 1; }
# Check before removal that the starting point is the main checkout, so the next call can still start after removal
IN=.; phys || { echo "ABORT: cannot determine the working directory"; exit 1; }
[ "$PHYS" = "$MAIN_REPO" ] \
  || { printf 'ABORT: this call did not start in the main checkout: %s\n' "$PHYS"; exit 1; }
WTS=(); PRUNE=(); MAIN_IDX=(); N=-1; LIST_EXIT=""
while IFS= read -r -d '' rec; do
  case $rec in
    'worktree '*) N=$((N + 1)); WTS[N]=${rec#worktree } ;;
    "branch refs/heads/$DEFAULT_BRANCH") [ "$N" -ge 0 ] && MAIN_IDX+=("$N") ;;
    prunable | 'prunable '*) [ "$N" -ge 0 ] && PRUNE[N]=1 ;;
    'kaji-list-exit '*) LIST_EXIT=${rec#kaji-list-exit } ;;
  esac
done < <(git -C "$MAIN_REPO" worktree list --porcelain -z; printf 'kaji-list-exit %s\0' "$?")
[ "$LIST_EXIT" = 0 ] \
  || { printf 'ABORT: git worktree list failed (exit %s)\n' "${LIST_EXIT:-unknown}"; exit 1; }
[ "${#MAIN_IDX[@]}" -eq 1 ] \
  || { printf 'ABORT: expected exactly one checkout of %s, found %s\n' "$DEFAULT_BRANCH" "${#MAIN_IDX[@]}"; exit 1; }
I=${MAIN_IDX[0]}
[ -z "${PRUNE[I]}" ] \
  || { echo "ABORT: the main checkout registration is prunable (stale)"; exit 1; }
IN=${WTS[I]}; safe_path \
  || { echo "ABORT: current main checkout path contains a newline or single quote, or is not absolute"; exit 1; }
phys || { echo "ABORT: cannot resolve main checkout"; exit 1; }
IN=$PHYS; safe_path && [ "$PHYS" = "$MAIN_REPO" ] \
  || { printf 'ABORT: recorded main checkout does not match the current one: %s != %s\n' "$MAIN_REPO" "$PHYS"; exit 1; }
[ "$(git -C "$MAIN_REPO" symbolic-ref -q HEAD)" = "refs/heads/$DEFAULT_BRANCH" ] \
  || { echo "ABORT: main checkout does not have the default branch checked out"; exit 1; }
# The main checkout and the removal target are worktrees of the same repository (reject an old registered path now used by another repo)
IN=$MAIN_REPO; OPT=--git-common-dir; git_path && MAIN_COMMON=$GP \
  || { echo "ABORT: cannot determine the repository of the main checkout"; exit 1; }
IN=$FEAT; OPT=--show-toplevel; git_path && [ "$GP" -ef "$FEAT" ] \
  && OPT=--git-common-dir && git_path && [ "$GP" -ef "$MAIN_COMMON" ] \
  || { echo "ABORT: feature worktree is not a working tree of the main checkout's repository"; exit 1; }
git -C "$MAIN_REPO" worktree remove "$MAIN_REPO/../kaji-[prefix]-[issue_id]"
```

> `[main_repo]` is the value recorded in Step 2. If it is not recorded, unreplaced, a relative path, or contains a newline; the default branch name is invalid; the starting point
> is not `[main_repo]`; fetching the list fails; there are 0 or several checkouts or it is prunable; the recorded value does not match the current checkout
> (including paths that contain a newline or `'`); the default branch is not checked out; or the feature worktree belongs to a different repository than the main checkout,
> this block ends non-zero without removing anything.
> In that case **ABORT**, and write in the evidence "the PR is merged, the worktree is not removed" and the reason for stopping. The suggestion is
> "bring the checkouts of the default branch back to 1 with `git worktree list --porcelain`, run the block of Step 2
> again, and resume from Step 4 with the value obtained as `[main_repo]` (do not run the merge of Step 3 again)".

> **Record the result**: `worktree_result` = "removed". This value is used in Step 6.

### Step 4.5: Delete branches

After the worktree is removed, delete the local and remote branches.
Update `[git_remote]/[default_branch]` with `git fetch [git_remote]`, then decide whether the branch is merged with `merge-base --is-ancestor`, and delete it safely.
Local and remote deletion run independently; a failure of one does not block the other.
If a branch no longer exists, skip it.

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
# 1. fetch to update [git_remote]/[default_branch]
git fetch [git_remote]

# 2. Delete the local branch: check it exists → check it is merged → safe -D
if git show-ref --verify --quiet refs/heads/[branch_name]; then
    if git merge-base --is-ancestor [branch_name] [git_remote]/[default_branch]; then
        git branch -D [branch_name]
    else
        echo "WARNING: branch not merged into [git_remote]/[default_branch], skipping local delete"
    fi
fi

# 3. Delete the remote branch (does not depend on whether the local deletion succeeded)
git ls-remote --exit-code --heads [git_remote] [branch_name] >/dev/null 2>&1
LS_EXIT=$?
if [ "$LS_EXIT" -eq 0 ]; then
    if ! git push [git_remote] --delete [branch_name]; then
        echo "ERROR: git push [git_remote] --delete failed"
        exit 1
    fi
elif [ "$LS_EXIT" -eq 2 ]; then
    echo "INFO: remote branch already deleted"
else
    echo "ERROR: git ls-remote failed (exit $LS_EXIT)"
    exit 1
fi

# 4. Clean up stale remote-tracking refs
git fetch --prune [git_remote]
```

> **Record the result**:
> - `local_branch_result` = "deleted" / "confirmed absent" / "skipped (not merged)"
> - `remote_branch_result` = "deleted" / "confirmed absent" / "delete failed (manual action needed)"
>
> These values are used in Step 6.

### Step 5: Update main

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
git pull [git_remote] [default_branch]
```

> **Record the result**: `pull_result` = "updated". This value is used in Step 6.

### Step 5.4: Transfer the Post-workflow checks

Run "Common: transfer of Post-workflow checks". Each block first `cd`s to `[main_repo]`.
For the block of [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md), put the line
`MAIN_REPO='[main_repo]'; cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO" >&2; exit 1; }` before it,
then a newline, then that file's block, and run the whole in one Bash call
(do not use the worktree removed in Step 4 as the working directory). End on a failed `cd` with this `|| { …; exit 1; }`, not with `&&`
(that file's block consists of several statements, so `&&` would make only the first statement conditional, and even if `cd` failed the
resolution would go on and return success). Print the `ABORT` message to standard error and keep standard output empty (standard output receives the resolved path).
On failure (non-zero exit code, or empty output), `ABORT` and do not go on to Step 5.5.

### Step 5.5: Close the Issue

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
kaji issue close [issue_id] --reason completed
```

> **Record the result**: `close_result` = "closed" / "close failed (manual action needed)". This value is used in Step 6.
>
> **Important**: if `kaji issue close` fails, make the verdict **ABORT**. Leaving the Issue unclosed is not acceptable.

### Step 5.5.1: Add `state:done` (only in repos that declare `[watch]`)

Only when the Issue was closed in Step 5.5, add `state:done` with a deterministic script and remove all other
`state:*` (`planned` / `running` / `aborted` / `hold` / `needs-maintainer`).
In a repo that does not declare `[watch]`, it prints `watch labels: skipped (no [watch])` and exits 0 without doing anything.

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
python -m kaji_harness.scripts.watch_labels mark-done [issue_id]
```

On exit 2 / 3, `ABORT`. As the contract of Step 6a says, do not post an Issue comment; write the following in the ABORT
verdict block printed to stdout (the ABORT example under "Verdict output" below). The Issue is already closed, so redoing only
`mark-done` is enough.

- `evidence`: `watch_labels_result: failed (rerun needed)` and `mark-done exit code: <2 or 3>`
- `suggestion`: that rerunning `python -m kaji_harness.scripts.watch_labels mark-done [issue_id]` redoes only `mark-done`

> **Record the result**: `watch_labels_result` = "skipped" / "mark-done done" / "failed (rerun needed)". On failure, also record
> the exit code of `mark-done`. On the PASS route (skipped / mark-done done) it is used in the "watch labels" row of the tables in Step 6a / 6b;
> on the ABORT route (failed (rerun needed)) it is used in the ABORT verdict block.

### Step 5.6: Delete the Issue's temporary work directory

Only when the Issue was closed in Step 5.5, delete that Issue's temporary work directory
`<main checkout>/tmp/kaji/[issue_id]/` (the parent of `KAJI_TMP_DIR` that the runner makes for each attempt.
Source of truth: [`docs/ARCHITECTURE.md`](../../../docs/ARCHITECTURE.md) § attempt-specific temporary work directory).
If the skill ABORTed by Step 5.5, do not run this (keep it for investigation).

- The base is the checkout in `git worktree list --porcelain -z` that has `branch refs/heads/[default_branch]`
  (exactly 1). The top of the block (right after the marker line) `cd`s to `MAIN_REPO='[main_repo]'` to set the
  cwd at start, but the inner cleanup finds the base for deletion on its own with the same selection conditions as Step 2 (to keep it self-contained in POSIX sh,
  `[main_repo]` is not used as the base). The selection (the `kaji-select-main` region) is the same text as
  [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md), and it verifies the default branch name with
  `git check-ref-format "refs/heads/[default_branch]"` before selecting, whatever `CLOSE_VIA_HARNESS` is.
  Prerequisites: Git 2.36 or later (`git worktree list -z`) and `tr`
- Through the harness, keep the running close step's own `$KAJI_TMP_DIR` and the parent dirs from the Issue dir down to it,
  and delete everything else. On a manual start (`KAJI_TMP_DIR` not set), delete the whole Issue dir
- If the safety conditions do not hold, delete nothing: `issue_id` is not numeric; the default branch name is invalid or unreplaced;
  `git worktree list` failed; the checkout of the default branch cannot be narrowed to 1; its registration is prunable;
  the checkout path (before or after resolution) contains a newline or `'` or is not absolute; the checkout belongs to a different repository than the cwd,
  is not the top of a worktree, or does not have the default branch checked out;
  any of `tmp` / `tmp/kaji` / `tmp/kaji/[issue_id]` is a symlink or not a dir;
  `KAJI_TMP_DIR` is set but cannot be resolved, or points to the Issue dir itself or one of its ancestors; through the harness but
  `KAJI_TMP_DIR` is not set; a dir to walk cannot be listed before deletion starts (no read permission etc.)
- If a dir to walk cannot be listed after part has been deleted, report that dir as a partial deletion failure
- A failed or skipped deletion does **not ABORT** the whole close. Record the result and go on to Step 6

Replace `[main_repo]` at the top of the block (the value recorded in Step 2) and `[default_branch]` / `[issue_id]` / `[close_via_harness]` with actual values before running it. `[close_via_harness]` is
`1` if the prompt has `[verdict_path]` (the same decision as Step 2.5.1), and `0` on a manual start without it.
Put the actual value of `[default_branch]` as is, as one line, on its line inside the quoted here-document (**do not escape**
`'` or anything else; same as Step 2). If the value contains even one ASCII control character (0x00–0x1F, 0x7F; including NUL, LF, and CR) or `:`
(including the case of only a trailing LF), put a single `:` instead of the whole value (a valid ref name contains neither control characters nor `:`,
and `:` does not pass `git check-ref-format`, so the cleanup is skipped. The terminator `KAJI:DEFAULT_BRANCH:EOF` contains `:`, so it
never equals the value line after replacement).

- Make this decision on the bytes of the value before it enters the shell (the shell cannot hold NUL, and what is left after dropping NUL can
  be a valid name; e.g. `ma`+NUL+`in` → `main`). When you get the value by hand from `kaji config default-branch`, check the output while it is still
  in the pipe with the following, and put `:` if either holds (checking after receiving it with `$(...)` does not work, because NUL is already lost).
  Values from other sources, such as the value the harness passes, are judged by the same criterion (whether the bytes contain a control character or `:`)
  - `kaji config default-branch | LC_ALL=C tr -cd '\000-\011\013-\037\177:' | wc -c` is not 0 (a control character other than LF, or `:`)
  - `kaji config default-branch | wc -l` is not 1 (there is an LF other than the trailing LF the CLI adds)

The block first moves to `[main_repo]` and then runs the cleanup (do not use the worktree removed in Step 4 as the cwd.
Only if it cannot move, **ABORT**, as the exception to "does not ABORT" below). The body runs in POSIX sh (works with both GNU and BSD; does not use `realpath` / `readlink -f`).

```sh
# kaji-issue-tmp-cleanup
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
NL='
'
# Put the default branch name as is, as one line, on the value line of the next here-document (do not escape it. If the value contains
# a control character (including NUL, LF, and CR) or :, put : instead of the whole value. Decide on the bytes before the value enters the shell).
# The here-document terminator KAJI:DEFAULT_BRANCH:EOF contains :, so it never equals the value line after replacement
DEFAULT_BRANCH=$(cat <<'KAJI:DEFAULT_BRANCH:EOF' && printf .
[default_branch]
KAJI:DEFAULT_BRANCH:EOF
)
DEFAULT_BRANCH=${DEFAULT_BRANCH%.}; DEFAULT_BRANCH=${DEFAULT_BRANCH%"$NL"}
ISSUE_ID='[issue_id]' \
DEFAULT_BRANCH=$DEFAULT_BRANCH \
CLOSE_VIA_HARNESS='[close_via_harness]' \
sh -s <<'KAJI_TMP_CLEANUP_EOF'
# >>> kaji-select-main (identical text in kaji-issue-close Step 5.6 and _shared/skill-tmp-resolve.md)
# Select exactly one checkout of the default branch. The selection conditions are the same as kaji-issue-close Step 2.
# On success, put the physical path in KAJI_MAIN and return 0; on failure, put the reason in KAJI_REASON and return 1
km_nl='
'
kaji_list_pass() { # KM_LF = what an LF in a path is mapped to ('\001' or '\002')
  # Map the NUL-separated list to one record per line. Receive git's exit status in the last record kaji-list-exit
  { git worktree list --porcelain -z 2>/dev/null; printf 'kaji-list-exit %s\000' "$?"; } \
    | LC_ALL=C tr '\000\n' "\\n$KM_LF" \
    | {
      kl_exit=''; kl_count=0; kl_pruned=0; kl_cand=''; kl_wt=''; kl_seen=0; kl_main=0; kl_prune=0
      while IFS= read -r kl_rec || [ -n "$kl_rec" ]; do
        case $kl_rec in
          'worktree '* | 'kaji-list-exit '*)
            # Count the previous worktree (prunable comes after branch)
            if [ "$kl_main" = 1 ]; then
              kl_count=$((kl_count + 1)); kl_cand=$kl_wt
              if [ "$kl_prune" = 1 ]; then kl_pruned=1; fi
            fi
            kl_main=0; kl_prune=0
            case $kl_rec in
              'worktree '*) kl_seen=1; kl_wt=${kl_rec#worktree } ;;
              *) kl_exit=${kl_rec#kaji-list-exit } ;;
            esac ;;
          "branch refs/heads/$DEFAULT_BRANCH") if [ "$kl_seen" = 1 ]; then kl_main=1; fi ;;
          prunable | 'prunable '*) kl_prune=1 ;;
        esac
      done
      printf '%s\n%s\n%s\n%s.' "$kl_exit" "$kl_count" "$kl_pruned" "$kl_cand"
    }
}
kaji_phys() { # get the physical path of km_in into KAJI_PHYS (a sentinel keeps $(...) from dropping trailing newlines)
  KAJI_PHYS=$(CDPATH= cd -P -- "$km_in" 2>/dev/null && pwd -P && printf .) || return 1
  KAJI_PHYS=${KAJI_PHYS%.}; KAJI_PHYS=${KAJI_PHYS%"$km_nl"}
}
kaji_git_dir() { # get the physical path of git -C "$km_in" rev-parse --path-format=absolute "$km_opt" into KAJI_PHYS
  km_gp=$(git -C "$km_in" rev-parse --path-format=absolute "$km_opt" 2>/dev/null && printf .) || return 1
  km_gp=${km_gp%.}; km_gp=${km_gp%"$km_nl"}
  km_in=$km_gp; kaji_phys
}
kaji_select_main() {
  KAJI_MAIN=''; KAJI_REASON=''
  if ! git check-ref-format "refs/heads/$DEFAULT_BRANCH" >/dev/null 2>&1; then
    KAJI_REASON="invalid default branch name: $DEFAULT_BRANCH"; return 1
  fi
  # Read the list twice, changing only what an LF in a path maps to (\001 the first time, \002 the second). Bytes already there
  # are the same in both, so if the results differ by even one byte, the candidate path contains a newline (or the list changed meanwhile)
  km_a=$(KM_LF='\001'; kaji_list_pass) || km_a=''
  km_b=$(KM_LF='\002'; kaji_list_pass) || km_b=''
  case $km_a in
    *.) ;;
    *) KAJI_REASON='cannot read the result of git worktree list'; return 1 ;;
  esac
  km_r=${km_a%.}
  km_exit=${km_r%%"$km_nl"*}; km_r=${km_r#*"$km_nl"}
  km_count=${km_r%%"$km_nl"*}; km_r=${km_r#*"$km_nl"}
  km_pruned=${km_r%%"$km_nl"*}; km_cand=${km_r#*"$km_nl"}
  if [ "$km_exit" != 0 ]; then
    KAJI_REASON="git worktree list failed (exit ${km_exit:-unknown})"; return 1
  fi
  case $km_count in
    1) ;;
    0) KAJI_REASON="no checkout of $DEFAULT_BRANCH found"; return 1 ;;
    *) KAJI_REASON="several checkouts of $DEFAULT_BRANCH"; return 1 ;;
  esac
  if [ "$km_pruned" != 0 ]; then
    KAJI_REASON='the main checkout registration is prunable (stale)'; return 1
  fi
  if [ "$km_a" != "$km_b" ]; then
    KAJI_REASON='main checkout path contains a newline (or the list changed while being read)'; return 1
  fi
  case $km_cand in
    *"'"* | *"$km_nl"*) KAJI_REASON="main checkout path contains '"; return 1 ;;
    /*) ;;
    *) KAJI_REASON='main checkout path is not absolute'; return 1 ;;
  esac
  # cd -P resolves the candidate itself, so the resolved path points to the same dir as the candidate
  km_in=$km_cand; kaji_phys || { KAJI_REASON='cannot resolve main checkout'; return 1; }
  km_main=$KAJI_PHYS
  case $km_main in
    *"'"* | *"$km_nl"*) KAJI_REASON="resolved main checkout path contains a newline or '"; return 1 ;;
    /*) ;;
    *) KAJI_REASON='resolved main checkout path is not absolute'; return 1 ;;
  esac
  # The chosen checkout is the top of a worktree of the same repository as the working dir, with the default branch checked out
  km_in=.; km_opt=--git-common-dir; kaji_git_dir || { KAJI_REASON='cannot determine the repository of the working dir'; return 1; }
  km_start=$KAJI_PHYS
  km_in=$km_main; km_opt=--git-common-dir
  if ! kaji_git_dir || [ "$KAJI_PHYS" != "$km_start" ]; then
    KAJI_REASON='main checkout belongs to a different repository than the working dir'; return 1
  fi
  km_in=$km_main; km_opt=--show-toplevel
  if ! kaji_git_dir || [ "$KAJI_PHYS" != "$km_main" ]; then
    KAJI_REASON='main checkout is not the top of a worktree'; return 1
  fi
  if [ "$(git -C "$km_main" symbolic-ref -q HEAD 2>/dev/null)" != "refs/heads/$DEFAULT_BRANCH" ]; then
    KAJI_REASON='main checkout does not have the default branch checked out'; return 1
  fi
  KAJI_MAIN=$km_main
}
# <<< kaji-select-main
cleanup() {
  case $ISSUE_ID in
    '' | *[!0123456789]*) RESULT="skipped (issue_id is not numeric: $ISSUE_ID)"; return ;;
  esac
  case $CLOSE_VIA_HARNESS in
    0 | 1) ;;
    *) RESULT="skipped (CLOSE_VIA_HARNESS is not 0 / 1)"; return ;;
  esac
  # Verify the default branch name and narrow its checkout to exactly 1 (same selection conditions as Step 2).
  # Trust only the physical path of the default branch checkout as the base, and require each level below to be a real dir
  if ! kaji_select_main; then RESULT="skipped ($KAJI_REASON)"; return; fi
  BASE=$KAJI_MAIN
  TARGET=$BASE/tmp/kaji/$ISSUE_ID
  if [ ! -e "$TARGET" ] && [ ! -L "$TARGET" ]; then RESULT="nothing to delete"; return; fi
  for p in "$BASE/tmp" "$BASE/tmp/kaji" "$TARGET"; do
    if [ -L "$p" ] || [ ! -d "$p" ]; then
      RESULT="skipped (symlink or not a dir: $p)"; return
    fi
  done
  TARGET_REAL=$(CDPATH= cd -P -- "$TARGET" 2>/dev/null && pwd -P)
  if [ "$TARGET_REAL" != "$TARGET" ]; then
    RESULT="skipped (physical path does not match: $TARGET)"; return
  fi
  KEEP=""
  if [ -n "${KAJI_TMP_DIR+set}" ]; then
    KEEP=$( [ -n "$KAJI_TMP_DIR" ] && CDPATH= cd -P -- "$KAJI_TMP_DIR" 2>/dev/null && pwd -P) || {
      RESULT="skipped (cannot resolve KAJI_TMP_DIR: $KAJI_TMP_DIR)"; return
    }
    case $TARGET/ in
      "${KEEP%/}"/*) RESULT="skipped (KAJI_TMP_DIR is the Issue dir itself or an ancestor: $KEEP)"; return ;;
    esac
    case $KEEP in
      "$TARGET"/*) ;;
      *) KEEP="" ;;   # outside the Issue dir, so it has no effect
    esac
  elif [ "$CLOSE_VIA_HARNESS" = 1 ]; then
    RESULT="skipped (KAJI_TMP_DIR is not set although run through the harness)"; return
  fi
  # Walk the ancestors of KEEP one level at a time from the Issue dir, and at each level remove the children other than the next ancestor
  FAILED=""
  REMOVED=""
  DIR=$TARGET
  while :; do
    NEXT=""
    if [ -n "$KEEP" ]; then
      REST=${KEEP#"$DIR"/}
      NEXT=$DIR/${REST%%/*}
    fi
    # In an unreadable dir the glob does not expand and the children are invisible, so first check that it can be listed
    if ! ls -A -- "$DIR" >/dev/null 2>&1; then
      if [ -z "$REMOVED" ]; then RESULT="skipped (cannot list: $DIR)"; return; fi
      FAILED="$FAILED${FAILED:+, }$DIR"
      break
    fi
    for child in "$DIR"/* "$DIR"/.[!.]* "$DIR"/..?*; do
      if [ ! -e "$child" ] && [ ! -L "$child" ]; then continue; fi
      [ "$child" = "$NEXT" ] && continue
      REMOVED=1
      rm -rf -- "$child" || FAILED="$FAILED${FAILED:+, }$child"
    done
    if [ -z "$NEXT" ] || [ "$NEXT" = "$KEEP" ]; then break; fi
    DIR=$NEXT
  done
  if [ -z "$KEEP" ] && [ -z "$FAILED" ]; then
    rmdir -- "$TARGET" || FAILED=$TARGET
  fi
  if [ -n "$FAILED" ]; then
    RESULT="partially failed (manual action needed: $FAILED)"
  elif [ -n "$KEEP" ]; then
    RESULT="deleted (kept the running attempt dir: $KEEP)"
  else
    RESULT="deleted"
  fi
}
NL='
'
RESULT=""
cleanup
printf 'TMP_CLEANUP_RESULT=%s\n' "$RESULT"
exit 0
KAJI_TMP_CLEANUP_EOF
```

> **Record the result**: `tmp_cleanup_result` = the printed value of `TMP_CLEANUP_RESULT=`. This value is used in Step 6.
>
> | Value | Meaning |
> |-------|---------|
> | `deleted` | Deleted the whole Issue dir (manual start, or `KAJI_TMP_DIR` is outside the Issue dir) |
> | `deleted (kept the running attempt dir: <path>)` | Deleted everything except the running attempt dir and its parent dirs |
> | `nothing to delete` | `tmp/kaji/[issue_id]` does not exist |
> | `skipped (<reason>)` | The safety conditions did not hold; nothing was deleted |
> | `partially failed (manual action needed: <path>)` | Some deletions failed, or a dir could not be listed after part was deleted. Check the listed path by hand |
>
> The verdict does not change for any value (the block always exits 0).

### Step 6: Completion report

Using the results of Steps 3–5.6, do both **a report to stdout** and **a comment on the Issue timeline**.

#### 6a. Post the Issue comment

Build the comment content dynamically from the result variables recorded in each step and post it.
This comment is posted only on PASS (close complete), so always add `--verdict-step close --verdict-status PASS`
(`kaji issue comment` adds the verdict marker on line 1;
[shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md) § verdict marker contract).
On ABORT, do not post a comment; print the verdict to stdout and end:

```bash
MAIN_REPO='[main_repo]'
cd -- "$MAIN_REPO" || { echo "ABORT: cannot enter main checkout: $MAIN_REPO"; exit 1; }
kaji issue comment [issue_id] --commit \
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

#### 6b. stdout report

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

If `mark-done` of `watch_labels` fails with exit 2 / 3 (Step 5.5.1), do not post an Issue comment;
print an ABORT verdict of this form to stdout (replace `[mark_done_exit_code]` with the actual exit code):

```
---VERDICT---
status: ABORT
reason: |
  Adding state:done (watch_labels mark-done) failed. The Issue is already closed
evidence: |
  watch_labels_result: failed (rerun needed)
  mark-done exit code: [mark_done_exit_code]
  PR merged, worktree removed, main updated, Issue closed
suggestion: |
  Rerun python -m kaji_harness.scripts.watch_labels mark-done [issue_id] to redo only mark-done
---END_VERDICT---
```

**Important**: print the verdict **to stdout as is**. Separately from the Issue comment and the Issue body update, leave the final verdict block on stdout.

### Status criteria

| status | Condition |
|--------|-----------|
| PASS | Close complete |
| ABORT | Missing review-poll approval evidence, an invariant violation, a mismatch with the current PR, a missing or invalid verified SHA, `[review_poll_mode]` not recorded, the merge rejected by `--match-head-commit`; failure to create or reuse the follow-up or to append the parent marker (including when the marker's target is closed); close failure (including a failed `kaji issue close`); exit 2 / 3 of `watch_labels` (`mark-follow-up` / `mark-done`); or failure to identify the main checkout (0 or several checkouts of `[default_branch]`, `git worktree list` failed (including when fetching the list ends non-zero), a path containing a newline or `'`, `[main_repo]` not recorded, invalid, or not matching the current checkout, the starting point not being `[main_repo]` in Step 2.1 / Step 4, or a block after Step 4 cannot `cd` to `[main_repo]`) |

The result of deleting the temporary directory in Step 5.6 (including skipped and partial deletion failure) does not affect the status.
