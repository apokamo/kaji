# Closing an Issue (`kaji close`)

[日本語版](issue-close.ja.md)

`kaji close` does the fixed parts of closing an Issue: it merges the PR, removes the worktree and the branches,
updates main, closes the Issue, and deletes the Issue's temporary directory. The `/kaji-issue-close` skill runs it.
The skill itself only moves unchecked post-workflow checks to a follow-up Issue and reports the result.

This page is the source of truth for what stops a close and what is skipped.

## Order

```bash
kaji close merge <issue_id> (--current-verdict-path <path> | --manual)
kaji close cleanup <issue_id> --pr <n>
# transfer of the post-workflow checks, done by the skill with <next_kaji>
<next_kaji> close mark-follow-up <follow_up_id>
<next_kaji> close finish <issue_id> --pr <n> (--current-verdict-path <path> | --manual) --follow-up (none | <id>)
```

| Command | What it does |
|---------|--------------|
| `merge` | Finds the PR, checks the approval, merges it with a merge commit, and confirms that GitHub shows it as merged |
| `cleanup` | Removes the worktree, deletes the local and remote branches, prepares `<next_kaji>`, and updates main |
| `finish` | Compares the reported transfer with the Issue body, closes the Issue, adds `state:done`, and deletes `tmp/kaji/<issue_id>/` |
| `mark-follow-up` | Adds `state:needs-maintainer` to the follow-up Issue |
| `mark-done` | Adds only `state:done` again, after it failed in `finish` |

Start `merge` and `cleanup` in the checkout of the default branch.

`<next_kaji>` is the absolute path that `cleanup` prints. It is a script that runs a copy of `kaji` and its settings,
taken before main was updated. In a repository where `kaji` runs from the checkout itself, the update can replace the
running code, or even break it; the copy still finishes the close. It is kept in
`<artifacts_dir>/<issue_id>/close-kaji/`, readable only by its owner, and is not deleted. `finish`, `mark-follow-up`,
and `mark-done` run only through it.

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
| `reason` / `resume` | Why it stopped, and how to continue. `null` when it is done |
| `next_kaji` | Only from a finished `cleanup` |
| `mark_done_exit_code` | Only when adding `state:done` failed: 2 or 3, as below |

| Exit code | Meaning |
|-----------|---------|
| 0 | Done, including results that were skipped |
| 1 | Stopped. Read `reason` and `resume` |
| 2 | Wrong arguments, environment, or settings. Nothing was changed, and there is no JSON |

`mark-follow-up` and `mark-done` print one line of text. They exit 0 (done, or skipped without `[watch]`),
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
| `finish` | `--follow-up none`, but unchecked post-workflow checks are left; or `--follow-up <id>`, but the body does not have exactly one marker, for that ID |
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

## Continuing after a stop

There is no state file. Each command looks at GitHub and Git again, so a command can be repeated. Follow `resume`:

- Stopped before the merge, through the harness: fix the cause and get a new approval with
  `kaji run <workflow> <issue_id> --from review-poll`. Do not use `--from close`: a new run does not see the approval of
  the stopped run, so nothing would be compared. Do not switch to `--manual` to get past the check
- Stopped before the merge, started by hand: fix the cause and run the same command again
- Stopped after the merge: continue from `cleanup` or `finish`. Do not run `merge` again
- The transfer failed (between `cleanup` and `finish`): finish it with the same `<next_kaji>`, then run `finish`. If the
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
