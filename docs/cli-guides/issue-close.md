# Closing an Issue (`kaji close`)

[日本語版](issue-close.ja.md)

`kaji close` does the fixed parts of closing an Issue: it merges the PR, removes the worktree and the branches,
updates main, moves unchecked post-workflow checks to a follow-up Issue, closes the Issue, and deletes the Issue's
temporary directory. The `/kaji-issue-close` skill runs it and reports the result.

This page is the source of truth for what stops a close and what is skipped.

## Order

```bash
kaji close merge <issue_id> (--current-verdict-path <path> | --manual)
kaji close cleanup <issue_id> --pr <n>
<next_kaji> close finish <issue_id> --pr <n> (--current-verdict-path <path> | --manual)
```

| Command | What it does |
|---------|--------------|
| `merge` | Finds the PR, checks the approval, merges it with a merge commit, and confirms that GitHub shows it as merged |
| `cleanup` | Removes the worktree, deletes the local and remote branches, prepares `<next_kaji>`, and updates main |
| `finish` | [Transfers the post-workflow checks](#transfer-of-the-post-workflow-checks), closes the Issue, adds `state:done`, and deletes `tmp/kaji/<issue_id>/` |
| `mark-done` | Adds only `state:done` again, after it failed in `finish` |

Start `merge` and `cleanup` in the checkout of the default branch.

`<next_kaji>` is the absolute path that `cleanup` prints. It is a script that runs a copy of `kaji` and its settings,
taken before main was updated. In a repository where `kaji` runs from the checkout itself, the update can replace the
running code, or even break it; the copy still finishes the close. It is kept in
`<artifacts_dir>/<issue_id>/close-kaji/`, readable only by its owner, and is not deleted. `finish` and `mark-done`
run only through it.

### How the close was started

| Option | When | Approval |
|--------|------|----------|
| `--current-verdict-path <path>` | Through `kaji run`. The value is the step's `verdict_path` | If `review-poll` returned PASS in that run (or in the run it recovers), `merge` validates [its evidence](../ARCHITECTURE.md) and merges only the approved commit. Otherwise the workflow's own review is the approval |
| `--manual` | A person started it | That person approves. Nothing is compared |

One of them is required. Inside a `kaji run` step, `--manual` and the path of another step are rejected with exit 2.

## Output and exit codes

`merge`, `cleanup`, and `finish` print one line of JSON to standard output, and each result as it happens to standard error.

```json
{"issue": "721", "pr": 730, "phase": "merge", "outcome": "done", "results": {"pr_merge_result": "merged"}, "reason": null, "resume": null}
```

| Key | Content |
|-----|---------|
| `outcome` | `done` or `stopped` |
| `results` | What was finished, skipped, or failed. A part that was not reached has no key |
| `results.follow_up_result` | Only from `finish`: `none`, `created: <id>`, or `reused: <id>`. It is there even when `finish` stops after that point |
| `reason` / `resume` | Why it stopped, and how to continue. `null` when it is done |
| `next_kaji` | Only from a finished `cleanup` |
| `mark_done_exit_code` | Only when adding `state:done` failed: 2 or 3, as below |

| Exit code | Meaning |
|-----------|---------|
| 0 | Done, including results that were skipped |
| 1 | Stopped. Read `reason` and `resume` |
| 2 | Wrong arguments, environment, or settings. Nothing was changed, and there is no JSON |

`mark-done` prints one line of text. It exits 0 (done, or skipped without `[watch]`),
2 (a contract label is missing, or the settings cannot be read), or 3 (reading or writing GitHub failed).

## What stops a close

| Where | Condition |
|-------|-----------|
| `merge`, `cleanup` | There is not exactly one usable [checkout of the default branch](#the-checkout-of-the-default-branch), or the command did not start in it |
| All three | The NOTE at the top of the Issue body does not have exactly one worktree and one branch in the standard form for this Issue |
| `merge` | The PR cannot be decided (see [Which PR](#which-pr)) |
| `merge`, after a PASS of `review-poll` | The evidence is missing or invalid, or the PR's number, URL, or head differs from it, or the PR is not open. The verdict cannot be read, or a `review-poll` verdict is in an Issue comment |
| `merge`, through the harness | It cannot be decided whether `review-poll` ran: the run's directory or a run it recovers is missing, `recovery-chain.json` is broken or does not lead back to the recorded root run, or the directory of `review-poll` or its latest attempt is broken |
| `merge` | GitHub rejects the merge, or does not show the PR as merged after 5 checks (for example, a merge queue) |
| `cleanup`, `finish` | The PR is not merged, or is not from the branch in the NOTE |
| `cleanup` | Another open PR uses the same branch |
| `cleanup` | The worktree has changes, belongs to another repository, does not have the branch in the NOTE checked out, or is missing while still registered |
| `cleanup` | The copy of `kaji` cannot be made or does not start, or would be inside `tmp/kaji/<issue_id>/` |
| `cleanup` | `git pull` fails |
| `finish` | The post-workflow checks cannot be transferred (see [below](#transfer-of-the-post-workflow-checks)). The Issue stays open |
| `finish` | Closing the Issue or adding `state:done` fails. The temporary directory is then kept |

No later part runs after a stop.

### What is skipped or reported without stopping

| Result | Condition |
|--------|-----------|
| `local_branch_result: skipped (…)` | The branch is not merged into the current default branch of the remote, or that cannot be confirmed. The remote-tracking branch is not used, because it can be out of date |
| `remote_branch_result: delete failed (manual action needed)` | The remote refused the deletion or could not be reached |
| `watch_labels_result: skipped` | The updated `.kaji/config.toml` does not declare `[watch]` |
| `tmp_cleanup_result: skipped (…)` | The default branch checkout is not unique; a level of `tmp/kaji/<issue_id>` is a symlink or not a directory; `KAJI_TMP_DIR` cannot be resolved, is the Issue's directory or above it, or is not set in a run through the harness; or the directory cannot be listed |
| `tmp_cleanup_result: partially failed (manual action needed: …)` | Some paths could not be deleted |

The directory of the running attempt (`KAJI_TMP_DIR`) and the directories above it are always kept.

## Transfer of the post-workflow checks

`finish` moves the unchecked items (`- [ ]`) that are left below a subheading (`###` or deeper) of `## Completion criteria`
to a follow-up Issue, before it closes the parent. What the follow-up and the markers are:
[Transfer to a follow-up Issue](../dev/workflow_completion_criteria.md#transfer-to-a-follow-up-issue).

It decides from the parent Issue, from top to bottom. Code blocks (also indented ones) and HTML comments are not read,
and the English and Japanese names of a heading (`## 完了条件`, `### ワークフロー完了後の確認項目`, `#### 確認できる時期`) mean the same.

| State of the parent Issue | What `finish` does |
|---------------------------|--------------------|
| No heading `## Completion criteria` | Closes when the whole body has no `- [ ]`. Otherwise stops |
| `### Post-workflow checks` or `#### When it can be checked` appears twice or more in the completion criteria | Stops |
| A `- [ ]` is below `#### When it can be checked` | Stops: it can be a check or a timing |
| No `- [ ]` below a subheading of the completion criteria | Closes without a follow-up. Markers are not looked at |
| One marker line | Uses that Issue if it is usable. Otherwise stops |
| Two or more marker lines | Stops |
| No marker, and one open Issue has the exact title | Uses it if it is usable. Otherwise stops |
| No marker, and two or more open Issues have the exact title | Stops |
| No marker, and no open Issue has the title | Creates one |

- **Usable** means that the Issue is open, its title is `[follow-up] <parent title> (#<parent>)`, and its body has exactly
  one line `<!-- kaji-follow-up-parent: #<parent> -->`. Its body is never changed
- An item below a subheading with another name is transferred too, and `follow_up_result` ends with
  `(includes items under "<subheading>")`. Items directly below `## Completion criteria`, before any subheading, are normal
  completion criteria and are not looked at
- The follow-up is written in Japanese when `[output] language` is `ja`, and in English otherwise
- After that, `finish` adds `state:needs-maintainer` to the follow-up (only with `[watch]`), and one marker line to the end
  of the parent body. Nothing else in the parent body changes

`finish` also stops, with the parent Issue open, when:

- the search, the creation, the label, or the marker fails
- the follow-up body it made cannot be read back by `/kaji-maintainer-sweep` (nothing is created)
- a `- [ ]` is shown as code because the code block of a list item is closed outside that item (nothing is created).
  Indent the closing fence to the text of the item
- the parent body was edited between the first reading and the marker. It is not overwritten. If a follow-up was already
  created, it keeps the earlier content: correct it by hand when the edit changed the checks or their timing

Run the same `finish` again after correcting the cause. It finds a follow-up that was already created by the marker or the
title, so it does not create a second one.

## Continuing after a stop

There is no state file. Each command looks at GitHub and Git again, so a command can be repeated. Follow `resume`:

- Stopped before the merge, through the harness: fix the cause and get a new approval with
  `kaji run <workflow> <issue_id> --from review-poll`. Do not use `--from close`: a new run does not see the approval of
  the stopped run, so nothing would be compared. Do not switch to `--manual` to get past the check
- Stopped before the merge, started by hand: fix the cause and run the same command again
- Stopped after the merge: continue from `cleanup` or `finish`. Do not run `merge` again
- Stopped during the transfer in `finish`: correct the Issue named in `resume`, then run the same `finish` again. If the
  script no longer exists, `cleanup` prints a new one
- Only `state:done` failed: the Issue is already closed. Run the printed `<next_kaji> close mark-done <issue_id>`

A close that started through the harness can be continued by hand with the same `<next_kaji>` and `--manual`.

## Which PR

The PR in the NOTE is used when it is open, or when it is merged and the branch has no open PR. If the NOTE has no PR, or
that PR was closed without a merge, the branch must have exactly one open PR and no merged one, or exactly one merged PR
and no open one. PRs from forks are ignored. In every other case `merge` stops: name the right PR with
`kaji issue set-pr-note <issue_id> --pr <n>`.

## The checkout of the default branch

`merge`, `cleanup`, and `kaji issue tmp-dir` choose it with the same rules. Git 2.36 or later is required.

- `provider.github.default_branch` is a valid branch name
- `git worktree list` shows exactly one checkout of it, and its registration is not stale (`prunable`)
- Its path, before and after resolving symlinks, is absolute and has no newline or single quote
- It is the top of a working tree of the same repository, with that branch checked out

## `kaji issue tmp-dir`

```bash
kaji issue tmp-dir <issue_id>
```

Prints the directory for a skill's temporary files. With `KAJI_TMP_DIR` it prints that directory's physical path.
Without it, it creates a new `tmp/kaji/<issue_id>/manual-XXXXXX/` in the default branch checkout. On failure it exits
non-zero, prints nothing to standard output, and does not fall back to another place.
