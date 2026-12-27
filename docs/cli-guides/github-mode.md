# GitHub Mode CLI Guide

Language: English | [日本語](github-mode.ja.md)

Setup / operation / prerequisite guide for running `kaji` with
`provider.type = "github"`. It collects GitHub-mode-specific prerequisites,
configuration, naming rules, and troubleshooting in one file.

## When to use it

- You operate a repository on GitHub (`github.com/<owner>/<name>`) as kaji's primary forge.

> **Auto-close keyword warning**: GitHub interprets `Closes #<N>`, `Fixes #<N>`,
> `Resolves #<N>`, and similar phrases as auto-close keywords, via **two distinct
> paths**: a keyword in a **PR description** links the PR to the issue and closes it
> on merge; a keyword in a **commit message** closes the issue once that commit
> reaches the default branch (official docs:
> [Closing issues using keywords](https://docs.github.com/en/issues/tracking-your-work-with-issues/linking-a-pull-request-to-an-issue#linking-a-pull-request-to-an-issue-using-a-keyword)).
>
> This repository (apokamo/kaji) disables the repository setting
> **Auto-close issues with merged linked pull requests**
> (Settings → General → Features → Issues). That setting suppresses **only the
> linked-PR path**; it is not documented to cover the commit-message path. On that
> premise, `/kaji-i-pr` emits exactly one live `Closes <issue_ref>` line in the PR
> description (the only automatable way to link a PR to an issue), while closing
> keywords remain forbidden in commit bodies (including merge commit messages) and
> elsewhere in the PR description. Issues are closed explicitly via `/kaji-issue-close`.
>
> If you run kaji against your own repository **without** disabling that setting,
> keep the avoidance convention for PR descriptions as well. See
> [docs/dev/shared_skill_rules.md section auto close keyword avoidance](../dev/shared_skill_rules.md)
> for the full convention and grep procedure.

## 1. Prerequisites

### 1.1 Required tools

| Tool | Role | Notes |
|------|------|-------|
| `gh` | GitHub CLI (launched behind `kaji pr` and `kaji issue`) | Must be on PATH, version >= 2.50.0 |
| `git` | Normal operation | SSH push to `git@github.com` is assumed |

When `gh` is not installed, `kaji issue` /
`kaji pr` under `provider.type='github'` exit with an error starting with
`'gh' CLI not found in PATH. ...` (the following guidance differs by entry
point; for example, the passthrough path says
`Install GitHub CLI to use 'kaji issue' / 'kaji pr'.`).

`GitHubProvider` (used by `kaji issue` / `kaji run` under
`provider.type='github'`) additionally requires `gh >= 2.50.0`: it reads the
`stateReason` JSON field, which `gh` only supports from v2.50.0 onward. On an
older `gh`, the provider stops before invoking any business `gh` command and
raises an actionable error naming the detected version, the required version,
and the install URL (see § 3.5). `gh` version whose output cannot be parsed
is passed through unchecked (fail-open), so custom builds are not rejected
outright.

### 1.2 Authentication

Authenticate interactively with `gh auth login`:

```bash
gh auth login
gh auth status            # -> "Logged in to github.com as <user>"
```

For CI / unattended scripts, pass a PAT through the `GH_TOKEN` environment
variable. The PAT must have the **`repo`** scope, including issue / PR read and
write access.

### 1.3 `.kaji/config.toml`

Minimal `provider.type = "github"` configuration:

```toml
# .kaji/config.toml (tracked)
[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"
# worktree_prefix = "kaji"          # Optional. See the configuration reference for defaults and effective behavior.
# design_dir = "designs/issues"     # Optional. Design document directory (unset = "draft/design"). See the configuration reference.

[execution]
default_timeout = 1800
# agent_runner = "headless"          # Optional. "headless" (default) | "interactive_terminal"
# interactive_terminal_backend = "herdr"  # Optional. "herdr" only (default); "tmux" is an error
# interactive_terminal_close_on_verdict = true   # Optional

[provider]
type = "github"

[provider.github]
repo = "<owner>/<name>"             # Example: "apokamo/kaji"
default_branch = "main"             # default "main"
git_remote = "origin"               # Optional. default "origin"
```

`agent_runner = "interactive_terminal"` is a runner backend that launches normal
`claude` / `codex` sessions inside Herdr panes. See the
[Interactive Terminal Runner guide](./interactive-terminal-runner.md) for setup,
CLI options, and manual verification.

The exhaustive specification for each key's type / default / validation is the
[Configuration Reference](../reference/configuration.md). GitHub mode essentials:

- `[provider.github].repo` must be in **`owner/name`** form. Do not add an
  `https://` prefix or `.git` suffix. The value is passed to
  `gh --repo <owner>/<name>` / `gh api repos/<owner>/<name>/...`.
- For `worktree_prefix`, `agent_runner`, and `git_remote` defaults and effective
  behavior, see the section / key specification in the
  [Configuration Reference](../reference/configuration.md).

### 1.4 Coupling with `.github/labels.yml`

kaji treats `.github/labels.yml` at the GitHub project root as the source of
truth for labels (see [GitHub label operation](../dev/labels.md) for add/remove
procedures). `kaji_harness/providers/_mappings.py` maps `type:*` labels to
branch prefixes. When `.github/labels.yml` changes, the GitHub Actions
`labels-sync` workflow (`.github/workflows/labels-sync.yml`) synchronizes labels
on GitHub.

## 2. `kaji issue` / `kaji pr` behavior

Under `provider.type = "github"`, `kaji issue` / `kaji pr` operate with the skill
compatibility contract.

- `kaji pr create`, `view`, `list`, `comment`, `review`, `merge`,
  `review-comments`, `reviews`, `reply-to-comment`, `resolve-thread`, and
  `review-poll` work with the same invocation style on GitHub.
- `kaji pr review-comments <pr>` and `kaji pr reviews <pr>` fetch every page
  (`gh api --paginate --slurp`) and merge the pages into one array, so PRs with
  more than 30 reviews / inline comments are returned in full. If any page fails
  to load, the command exits non-zero and prints nothing.
  - `--json <fields>` reduces each item of that array to the given top-level
    fields inside kaji (no `jq` needed). Field names are identifiers (`id`) or
    double-quoted strings (`'"user.login"'`, a top-level key name).
  - `--jq <expr>` is applied to the whole merged array (after `--json`, if both
    are given) with the external `jq` command, so `jq` must be installed when you
    pass `--jq`. Without `jq`, the command exits 3 and prints nothing. The output
    keeps the `gh --jq` format: strings unquoted, `null` as an empty line, other
    values as one-line JSON.
- `kaji pr resolve-thread <pr> --comment <comment_id>` resolves the review
  thread that contains the inline review comment `<comment_id>` (the REST `id`
  from `kaji pr review-comments`, the same ID `reply-to-comment --to` takes; the
  thread root or any reply). kaji looks up the thread with GraphQL
  `reviewThreads` (following every page of threads and of each thread's
  comments) and calls `resolveReviewThread`. The repository comes from
  `[provider.github] repo`; `--repo` is not accepted.
  - **stdout** (success only): one JSON line such as
    `{"comment_id": "4432690863", "thread_id": "PRRT_...", "result": "resolved"}`.
    `result` is `resolved` (resolved now) or `already_resolved`.
  - **Idempotent**: an already-resolved thread succeeds with
    `already_resolved` and no mutation is sent.
  - **Exit codes**: 0 = resolved or already resolved; 2 = `<pr>` / `--comment`
    is not ASCII decimal, or the comment is not in any review thread of the PR
    (`Error: review comment <id> was not found in any review thread of PR #<pr> (<repo>).`);
    3 = `gh` missing, repository not detected, `gh api graphql` failed (gh's
    stderr followed by `Error: GitHub GraphQL request failed (<phase>).`), an
    unexpected GraphQL response, `viewerCanResolve` is false, or the mutation
    did not resolve the thread.
  - There is no unresolve command. To reopen a thread, use the GitHub UI or the
    `unresolveReviewThread` mutation.
- `kaji pr merge` silently strips `--squash` / `--rebase` on the kaji side and
  always invokes `gh pr merge --merge`, enforcing the `--no-ff`-only merge rule.
- `kaji pr review <pr> --approve` / `--request-changes` detects self-PRs
  (PR author == authenticated user). For self-PRs, it posts an issue comment
  marker (`<!-- kaji-review: state=APPROVED -->` /
  `<!-- kaji-review: state=CHANGES_REQUESTED -->`) through the Issue Comments
  API and returns rc=0, because GitHub rejects author APPROVE / REQUEST_CHANGES
  events with 422 (`Can not approve your own pull request` /
  `Can not request changes on your own pull request`). For non-self PRs, it
  delegates to normal `gh pr review --approve` / `--request-changes`. `--comment`
  or no flag does not route to `_github_pr_review`; it continues to passthrough
  to `gh pr review`.
  - **Body-required contract for `--request-changes` (same for self and non-self)**:
    GitHub REST API `event=REQUEST_CHANGES` requires a body parameter, so kaji
    fails fast with `EXIT_INVALID_INPUT` (rc=2) before subprocess invocation when
    `--body` / `--body-file` is missing or blank-only. `--approve` keeps the
    existing behavior and allows an empty body because GitHub treats body as optional.
  - **Observation path asymmetry for marker comments**: marker comments posted by
    the self-PR fallback are written through the Issue Comments API
    (`/repos/<repo>/issues/<N>/comments`). They are visible through
    `kaji pr view <pr> --comments`, but not through `kaji pr reviews <pr>`
    (`/pulls/<N>/reviews`). The downstream `kaji-pr-fix` skill reads them with
    `kaji pr view --json comments`, so this is fine on the observation path.
- `kaji issue comment <id> --verdict-step <step> --verdict-status <STATUS>` adds
  a verdict marker to judgment comments (see section 2.1).
- `kaji issue start <id>` runs the deterministic `kaji-issue-start` entry
  (`kaji_harness.scripts.issue_start`, the same entry the workflow `start` step runs via
  `exec_script`). From the main checkout it fetches `<git_remote> <default_branch>`, checks that
  `FETCH_HEAD` matches the remote-tracking ref, creates the worktree with `--no-track` (or verifies
  and reuses the matching one), links `.venv` / `.kaji/config.local.toml`, adds the Issue NOTE and
  posts the `step=start status=PASS` report once, then prints the verdict. Expected failures print
  an `ABORT` verdict and exit 0; a second positional argument (the removed `prefix`) is a usage
  error (exit 2) with no side effects. Re-running after a partial stop is safe (Issue #569).
- `kaji issue edit <id>` refuses an empty body, so that a failed step in a script does not clear the
  Issue (Issue #719). If the body from `--body` / `-b` or `--body-file` / `-F` (including `-` for the
  standard input) is empty or whitespace only, kaji does not call `gh`, writes the reason to stderr and
  exits 2. Nothing else in the same command, such as `--title` or `--add-label`, is updated either.
  - **What to do**: fetch the current body again and redo the edit.
  - **To clear a body on purpose**: use `gh issue edit <id> --body ""` directly. `kaji issue edit` has no
    option for it.
  - **Other exit codes from kaji**: 2 = the `--body-file` cannot be read; 3 = `gh` is missing or cannot be
    started, or kaji cannot write to the temporary directory of the OS (only for a named pipe together with
    `--attach`). In all these cases the Issue is not updated.
  - A body that is not empty, and an edit without a body, work as in `gh issue edit`. kaji does not detect a
    body that is cut off or wrong.
- `kaji issue set-pr-note <id> --pr <pr>` writes the line `> **PR**: gh:<number>` into the kaji NOTE at
  the top of the Issue body and changes nothing else, including blank lines and line endings.
  Use it when `kaji issue create-pr` could not write the line (section 2.1.2), or to name the PR that the workflow uses
  (section 2.1.3) (Issue #713).
  - **Arguments**: `<pr>` is `715`, `gh:715`, `#715`, or a pull request URL. `--commit` is accepted and
    does nothing.
  - **Where the line goes**: after the Branch line (at the end of the NOTE without one). An existing PR
    line with another number is replaced. If the body does not start with a kaji NOTE, a NOTE with only
    the PR line is put above the body.
  - **stdout**: one JSON line such as `{"issue": "713", "pr": "gh:715", "result": "added"}`. The reason
    of a failure goes to stderr.

    | `result` | Meaning | Exit code |
    |---|---|---|
    | `added` / `updated` | The line was added / replaced, and the body on GitHub is the expected one | 0 |
    | `unchanged` | The line already has this number. Nothing was sent | 0 |
    | `not_updated` | The body is as before (for example, reading or editing failed, or the NOTE has two or more PR lines) | 3 |
    | `unconfirmed` | An update was tried, but the body could not be confirmed. Check the Issue and its edit history | 3 |

  - Invalid arguments or configuration exit 2 without JSON and without an update. Any other ending without
    JSON does not tell whether the body was updated.
  - An edit by someone else between the read and the update can be overwritten.
- `kaji issue resolve-pr <id>` prints the open PR that the steps after the PR creation use (see section 2.1.3).

### 2.2 Sequential Issue series

Use a tracked `.kaji/series/<id>.yaml` when several Issues must run in an explicit order. Validate
and preview before starting:

```bash
kaji validate-series .kaji/series/<id>.yaml
kaji run-series .kaji/series/<id>.yaml --dry-run
kaji run-series .kaji/series/<id>.yaml
```

Each member runs through the existing `kaji run` command, launched with the same Python and the same
`kaji_harness` source as the running `run-series` (not the `kaji` found on `PATH`; if the running
Python cannot be determined, `run-series` exits 3 before writing any state). The next member starts only when the child
exits zero and `gh issue view` reports `closed` with state reason `completed`. Resume an interrupted
or stopped series with `--resume`; a changed definition fingerprint or a live orphan child is
rejected. Runtime state and the advisory lock live under `<artifacts_dir>/_series/<id>/`.

On `--resume`, a `failed` or `interrupted` member is handled as follows (#540):

| Member's Issue | Behavior |
|----------------|----------|
| closed as `completed` (fixed outside the series) | The member becomes `completed` (`gate=closed_completed`) and the series continues |
| closed as `not_planned` / `duplicate` | The series stops (exit 1): `member <issue> is already closed before its resumed run: mismatch:closed/<reason>` |
| open | kaji checks the same safety gates as `kaji recover --retry-failed-step` ([Failure Triage / Recovery](failure-recovery.md)) on the member's latest run. If they pass, the member restarts from that run's failed step (`kaji run ... --from <step> --recovery-root ... --recovery-parent ... --recovery-trigger series_resume`). If a gate refuses, nothing starts and the series stops (exit 1) with `stop_reason` `member <issue> resume refused by safety gate: gates=<name>[,<name>...]` (machine-readable: `gates=(?P<gates>[a-z_]+(?:,[a-z_]+)*)$`); stderr also has the `retry-gate:` lines |

A member stopped with Ctrl-C has the triage cause `user_interrupted`, so its resume stops at that
gate; retry it manually or start a new series. A failed member with no run at all stops with
`no_target_run` (kaji does not restart it from the first step). Before every member start the
series writes a launcher record so that `kaji status` sees the Issue as alive before the child's
own records exist. If that record, the launch lock, or the pre-launch `recovery.json` entry cannot
be written, the series stops with exit 3 without starting the member and without changing its
status. `--dry-run` and `validate-series` output and exit codes are unchanged.

`validate-series` and `--dry-run` fully preflight every member workflow in the current plan: YAML
schema, workflow references, and skill metadata. A normal run repeats the same preflight at startup
instead of trusting an earlier dry-run. If any member is invalid, no member process, series state, or
lock is created. Dry-run reads and validates workflows but does not mutate Issues, artifacts, state,
locks, or member executions. It does not access provider APIs, except that `--dry-run --resume` reads
(read-only) the Issue state of members it would resume, because a member whose Issue is already closed
is not resumed and does not inherit its parent run's profile (Issue #612).

`/kaji-series-create <issues...> --id <id>` generates the YAML, runs validation and dry-run, and stops.
Use `--workflow <issue>=<path>` for a non-standard workflow variant. The skill reads Issue metadata
but does not edit Issues or start the series.

### 2.1 Verdict markers on `kaji issue comment`

When `kaji issue comment` receives `--verdict-step <step> --verdict-status <STATUS>`,
the CLI deterministically prepends an HTML comment marker on **line 1** of the
comment body before posting it:
`<!-- kaji-verdict: step=<step> status=<STATUS> -->` (invisible in GitHub UI).
This keeps the cross-skill contract (such as the BACK re-entry detection, section 2.1.1)
in the CLI layer rather than prose in SKILL.md (ADR 008 decision 3).

- **Both flags are required together**: one without the other exits 2 (stderr
  error). Calls without both flags leave the body unchanged and use normal `gh`
  passthrough.
- **Vocabulary validation (fail-loud)**: `--verdict-step` must match
  `^[a-z][a-z0-9_-]*$`, and `--verdict-status` must be `PASS`, `RETRY`, `ABORT`,
  `BACK`, or `BACK_<UPPER>` (`BACK_[A-Z0-9_]+`). Invalid values exit 2 without
  launching `gh`.
- `--commit` is accepted and silently ignored on GitHub.
- Example: `kaji issue comment 261 --verdict-step review-code --verdict-status BACK --body-file - <<'EOF' ... EOF`

### 2.1.1 Reading past verdicts: `kaji issue read-verdicts`

`kaji issue read-verdicts <issue_id> --for <step_id>` prints the past verdicts that a workflow step reads when it
starts, selected from the verdict markers of the Issue comments. It is read-only (Issue #720).

- **`--for`** is the step that reads, not the step that wrote the verdict: `review-ready`, `design`, `implement`,
  `doc-update`, `final-check`, `fix-ready`, `fix-design`, `fix-code`, `change`, `fix-change`, `review-change`,
  `verify-change` or `review`. What each one reads:
  [shared_skill_rules.md](../dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer).
- **stdout**: one JSON line, only on success.

  | `--for` | JSON |
  |---|---|
  | `review-ready` | `{"for": "review-ready", "state": "rereview"}` (`rereview` / `normal`) |
  | `design` / `implement` / `doc-update` | `{"for": "implement", "state": "open", "open_count": 1, "latest_open": {...}, "latest_open_after_pass": true}`. `state` is `none` (no send-back), `open` or `closed` (all consumed); unless it is `open`, `open_count` is `0` and `latest_open` is `null`. `latest_open_after_pass` is `true` when `latest_open` was posted after the last `PASS` of the `--for` step, or when that step has no `PASS`; it is `false` when `latest_open` is `null` |
  | `final-check` | `{"for": "final-check", "back_count": 1}` |
  | `review` | `{"for": "review", "passed": {..., "head": "<40-character SHA>"}, "reason": null}`: the verdict with which the code review passed a version, and that version. Without one, `{"for": "review", "passed": null, "reason": "latest verdict for step 'review-code' is RETRY, not PASS"}`, also with exit code 0; it never goes back to an older `PASS` |
  | the others | `{"for": "fix-code", "inputs": [{...}]}`. `verify-change` has two entries (`fix-change` `PASS`, then the review-side `RETRY`). Only `change` can have an empty list |

  A comment is `{"step", "status", "created_at", "body"}`; `body` is the whole comment, including the marker line.
- **Exit codes**: every failure leaves stdout empty and writes the reason to stderr.

  | Exit code | Meaning |
  |---|---|
  | 0 | Success. "No send-back", "first run" and "no passed version" are reported only here |
  | 2 | Invalid argument or configuration (including an unknown `--for`) |
  | 3 | The comments could not be fetched, or the response is broken (for example a page or comment that is not of the expected form). A partly valid response is not used |
  | 4 | A required verdict does not exist. For `fix-ready`, also when the latest verdict is not `RETRY` |
  | 5 | `fix-ready` only: the latest `review-ready` marker is invalid |

- Unlike `kaji issue resolve-verdict`, it never reads `verdict.yaml` artifacts, and `KAJI_VERDICT_PATH` has no effect.
- The dev workflow of kaji has no `final-check` step, so its skills do not use `--for implement`. The rule stays for
  workflows of your own that have such a step.

### 2.1.2 Creating the PR from the passed version: `kaji issue criteria` / `kaji issue create-pr`

These commands connect the code review to the PR (Issue #800, #815). `/kaji-issue-review-code` uses the first, and
`/kaji-i-pr` the second.

`kaji issue criteria <issue_id>` prints the completion criteria without the post-workflow checks, as one JSON line:
`{"issue": "12", "digest": "<64 hex digits>", "text": "- [ ] ..."}`. The digest changes with any change of the text, but not
with the state of a checkbox or the kind of line endings. It is read-only. When the criteria cannot be read, stdout is
empty and the exit code is 3 (2 for an invalid argument).

```
kaji issue create-pr <issue_id> --worktree <path> --title <text> --body-file <path|->
                     [--base <branch>] [--no-code-review]
```

| Argument | Meaning |
|---|---|
| `--worktree` | The worktree to push from. Required, so that the main checkout is never pushed by mistake |
| `--title` / `--body-file` | The title and the body of the PR. `-` is the standard input |
| `--base` | The base branch. Default: `[provider.github] default_branch` |
| `--no-code-review` | For a workflow without `review-code` (docs, dev-small). Steps 2, 3 and 6 are skipped, and HEAD of the worktree is pushed. Without this option such an Issue always reports `blocked`. `/kaji-i-pr` decides this from the workflow (`pr_requires_code_review`) |

The command does the following in this order, and stops at the first step that does not succeed:

1. **Checks the PR body**: exactly one line is only `Closes #<issue_id>`, and nothing else in it closes an Issue
   ([the rule](../dev/shared_skill_rules.md#auto-close-keyword-avoidance))
2. **Confirms, without writing anything**: the latest verdict of `review-code` / `verify-code` is a `PASS` with a recorded
   version (`head`); that version is the HEAD of the worktree; there are no uncommitted changes; the criteria in the Issue
   body have the digest that `review-code` recorded (`criteria`); the version contains the design document
   `<design_dir>/issue-<id>-*.md`
3. **Updates the Issue body**: checks the completion criteria except the post-workflow checks, and writes the line
   `> **Design**: ...` with the paths of the design documents in the NOTE. Nothing else in the body changes
4. **Pushes exactly that version** to the branch in the NOTE, without force, and confirms the remote with `git ls-remote`
5. **Creates the PR**
6. **Confirms that the created PR is at the passed version**
7. **Writes the PR line** `> **PR**: gh:<number>` in the NOTE

- **stdout**: one JSON line. The reason of a failure (`Error:`) and what to do next (`Next:`) go to stderr. A value that is
  not known is `null`.

  ```json
  {"issue": "12", "result": "created", "done": ["criteria", "push", "pr", "pr_line"], "head": "<sha>", "branch": "feat/12", "pr": "gh:42", "url": "https://github.com/o/r/pull/42"}
  ```

- **`done`** lists what is finished: `criteria` (step 3; also when the body was already up to date), `push` (`git push`
  succeeded), `pr` (the PR exists and its URL is known), `pr_line` (step 7).
- **`result`**: the names from `created` on mean that the PR exists.

  | `result` | Meaning | Exit code |
  |---|---|---|
  | `created` | Everything is finished | 0 |
  | `invalid_pr_body` | Step 1 failed. Nothing was written. Correct the body and run the command again | 3 |
  | `blocked` | Step 2 failed. Nothing was written or pushed. After a new commit or a change of the criteria, resume with `kaji run <workflow> <issue_id> --from review-code` | 3 |
  | `issue_not_updated` | Step 3 failed, and the body is as before. Run the same command again | 3 |
  | `issue_unconfirmed` | Step 3 was tried, but the body could not be confirmed. Check the Issue by hand | 3 |
  | `not_pushed` | The push or the setting of the upstream failed, or the remote is at another version or cannot be read. No PR was created. `Next:` tells where to resume for each cause | 3 |
  | `create_failed` | `gh pr create` failed, timed out, or did not print the URL of a PR. **The PR may exist**: see below | 3 |
  | `created_version_unconfirmed` | The created PR is at another version, or its version cannot be read. Close it, then resume from `review-code` | 3 |
  | `created_issue_not_updated` | The PR exists, but the PR line is not written. Write it with `kaji issue set-pr-note <issue_id> --pr gh:<number>` | 3 |
  | `created_issue_unconfirmed` | The PR exists, but the body could not be confirmed. Check the Issue and its edit history, then resume from `review-poll` | 3 |

- An invalid argument or configuration exits 2 without JSON. Nothing was written.
- Until the PR exists, running the same command again is safe.

**When it is not known whether the PR was created** (`create_failed`, or any other ending without readable JSON, for example
because the process was killed): do not run the command again before you looked.

```bash
kaji pr list --head <branch> --state open --json number,url,baseRefName,headRefOid,isCrossRepository
kaji issue read-verdicts <issue_id> --for review   # the passed version is passed.head
```

Leave out the PRs of forks (`isCrossRepository`). With `--no-code-review`, the version is not compared.

| Found | What to do |
|---|---|
| No open PR | Check that the Issue body is not damaged, fix the cause, then resume with `kaji run <workflow> <issue_id> --from pr` |
| One PR, at the passed version | It can be an older PR: check its base branch, title and body. If they are wrong, close it and resume with `--from pr`. If they are right, check the Issue body and its edit history, write a missing PR line with `kaji issue set-pr-note`, then resume with `--from review-poll` |
| One PR, at another version, or the passed version cannot be read | Close the PR, then resume with `--from review-code` |
| The list cannot be read, or there are two or more PRs | Find out which row applies before you resume |

### 2.1.3 Which PR a workflow uses: `kaji issue resolve-pr`

Every step after the PR creation uses the same PR (Issue #816): the `pr_id` / `pr_ref` that the harness passes to a step,
`review-poll`, `/kaji-review`, `/kaji-pr-fix`, `/kaji-pr-verify`, and `kaji close merge`.

- **Repository**: `[provider.github] repo`. The PR and its reviews are read from there, even when the git remote points at a
  fork.
- **Number**: decided from the NOTE at the top of the Issue body and the PRs of the branch in the NOTE.

  | PR line in the NOTE | PRs of the branch | Result |
  |---|---|---|
  | An open PR | Any | The PR in the NOTE |
  | A merged PR | No open PR | The PR in the NOTE (merged) |
  | None, or a PR that was closed without a merge | One open PR and no merged one | That open PR |
  | None, or a PR that was closed without a merge | One merged PR and no open one | That merged PR |
  | A PR of another branch or of a fork, or a number that cannot be read | Any | Stops |
  | Anything else | | Stops |

- PRs from forks are not PRs of the branch. A PR that only mentions the Issue number is never chosen.
- Only `kaji close merge` accepts a merged PR. The other steps need an open PR and stop with `ABORT` without one.
- Steps before the PR is created run without `pr_id` / `pr_ref`. When the branch has an open PR but the harness cannot decide
  or read it, it prints a warning and does not pass them; the step then decides again with the same rule.

`kaji issue resolve-pr <issue_id>` shows the result of this rule for the steps that need an open PR. It is read-only. The
skills run it when `pr_id` was not passed.

- **stdout**: one JSON line,
  `{"issue": "12", "pr_id": "42", "pr_ref": "gh:42", "url": "https://github.com/owner/name/pull/42"}`. Empty when it stops.
- **Exit codes**: 0 = decided; 2 = invalid argument or configuration; 3 = not decided, or reading from GitHub failed. The
  reason goes to stderr.
- **When it stops**: see [3.3](#33-cannot-decide-which-pull-request-to-use-).

## 3. Troubleshooting

### 3.1 `'gh' CLI not found in PATH`

You ran `kaji issue` or `kaji pr` under
`provider.type='github'`, but `gh` is not installed. Install it with your OS
package manager.

### 3.2 `gh auth status` says `not logged in`

Run `gh auth login`, or export `GH_TOKEN`. The env path is recommended in CI.

### 3.3 `cannot decide which pull request to use ...`

The PR of the Issue is not clear, so kaji stopped instead of choosing one
([the rule](#213-which-pr-a-workflow-uses-kaji-issue-resolve-pr)). The message lists the PRs of the branch and their states.

- **One of them is the right one**: name it with `kaji issue set-pr-note <issue_id> --pr <pr_number>`, then resume the workflow
  from the step that stopped, for example `kaji run <workflow> <issue_id> --from review-poll`. Closing the PRs that are not
  needed also works when one open PR and no merged one remains.
- **`PR #<n> in the NOTE is not from branch ...`** or **`cannot read PR #<n> in the NOTE`**: the number in the NOTE is wrong,
  or GitHub could not be reached. Correct the number in the same way, or run the step again.
- **`PR #<n> of branch ... is not open`**: the PR is already merged. Continue with `/kaji-issue-close`, or open a new PR and
  name it.
- **`the NOTE of the Issue body has ...`**: the Worktree, Branch or PR line of the NOTE is missing, repeated or unreadable.
  Correct the NOTE in the Issue body.

### 3.4 Commit / PR description `Fix #<N>` auto-closes an unrelated GitHub issue

GitHub closing keywords (`Closes`, `Fix(es|ed)`, `Resolves`, etc. + `#<N>`) close the
referenced issue automatically: from a **PR description** on merge (suppressed when
the repository setting **Auto-close issues with merged linked pull requests** is
disabled), or from a **commit message** once the commit reaches the default branch
(a separate path that the setting is not documented to cover)
([official docs](https://docs.github.com/en/issues/tracking-your-work-with-issues/linking-a-pull-request-to-an-issue#linking-a-pull-request-to-an-issue-using-a-keyword)).
apokamo/kaji disables that setting, and the only live closing keyword kaji emits is
the single `Closes <issue_ref>` line generated by `/kaji-i-pr`. Any other match — in a
commit body, or elsewhere in the PR description — is a hazard: rewrite it as a
placeholder. See the grep procedure and placeholder convention in
[docs/dev/shared_skill_rules.md section auto close keyword avoidance](../dev/shared_skill_rules.md).

If an issue was closed unintentionally, reopen it with
`gh issue reopen <N> --repo <owner>/<repo>` and check whether the repository
setting is still disabled.

### 3.5 `gh <version> is too old for provider.type='github' ...`

Symptom: `kaji issue` / `kaji run` under `provider.type='github'` exits with
`GitHubProviderError: gh <detected> is too old for provider.type='github'
(kaji requires gh >= 2.50.0). ...` before any `gh` mutation runs.

Cause: `GitHubProvider` requires `gh >= 2.50.0` for the `stateReason` JSON
field (§ 1.1). An older `gh` on PATH fails this preflight check.

Fix: upgrade GitHub CLI following the
[official installation instructions](https://github.com/cli/cli#installation),
then re-run `gh --version` to confirm `>= 2.50.0`.

### 3.6 `'gh ...' did not finish within 60 seconds and was stopped`

Cause: `gh` did not return. kaji stops it after 60 seconds, so that a workflow
step or `kaji watch` does not wait forever. The limit cannot be configured.

| Call | Limit | After a timeout |
|---|---|---|
| Reads | 60 seconds (`kaji doctor`: 30) | Tried once more. Not when the caller already repeats the read (`review-poll`, the `kaji watch` loop, the check after a merge) or in `kaji doctor` |
| Writes | 60 seconds | Never sent again |
| `kaji issue` / `kaji pr` commands that pass the output of `gh` through (`view`, `comment`, `checks`, ...) | 60 seconds inside a workflow step. No limit when you run them yourself | Not tried again. Exit code 3 |

Fix:

- When the message says that **the change may already be done**, look at the Issue
  or PR on GitHub first, and run the command again only if the change is missing.
  Otherwise a comment, for example, can be posted twice.
- For other messages, run the command again. If it keeps happening, check the
  network and `gh auth status`.
- To wait longer than 60 seconds inside a step (`kaji pr checks --watch`), call
  `gh` directly.

## 4. References

- Design: `draft/design/issue-34-github-pr-context-auto-injection-kaji-sy.md`
