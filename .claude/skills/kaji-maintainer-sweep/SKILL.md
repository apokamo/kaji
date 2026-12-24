---
name: kaji-maintainer-sweep
description: Sweep the open follow-up Issues (post-workflow checks transferred by kaji-issue-close) and the open incident Issues in one run, show one judgement table, and after the maintainer's explicit approval write the evidence comments, checkbox updates, closes, and labels in a fixed order. Start it only on an explicit maintainer request such as "/kaji-maintainer-sweep". A deterministic script (maintainer_sweep collect / table / apply) does the collection, timing decisions, validation, and every write; the skill only reads and judges.
---

# Maintainer Sweep

Look over the open follow-up Issues and `kaji:incident` Issues with one start and one approval.
The skill judges; the deterministic script `python -m kaji_harness.scripts.maintainer_sweep` collects,
decides the check timing, validates the judgements, renders the plan, and performs the approved writes
(with reconciliation and resume). The design source of truth is Issue #546.

Arguments: none. If arguments are passed, ignore them and say so in the report.

Write the comment bodies and the report in the output language
([_shared/output-language.md](../_shared/output-language.md)).

## Prerequisites

- `.kaji/config.toml` has `provider.type = "github"` (otherwise `collect` stops with exit 2).
- `gh` is authenticated for the repo.
- Run it from a checkout of the repo (any worktree). The sweep folder is
  `<artifacts_dir>/_watch/maintainer-sweep/<sweep-id>/` (outside git).

## Absolute rules

1. **Before approval, write nothing to GitHub and nothing to tracked files.** Only the sweep folder
   (`judgements.json`, `comments/<n>.md`) may be written. Do not commit.
2. **Read-only checks only.** Never print secret values (check that a secret exists only by an exit
   code). Never run an operation that writes to an external service or costs money. Never use `sudo`.
3. **Do not investigate incidents and do not start `/kaji-incident-cycle`.** Only propose a disposition.
4. **Do not read Issues whose time has not come** (`timing: not_yet` in `collected.json`).
5. **Do not build the table or the op list by hand.** Every write is done by `apply`; never add a write
   of your own (no direct `kaji issue comment|edit|close` and no other forge CLI write).
6. **Never create or use a way to write without approval.** `apply` always needs
   `--approved-plan-sha` of the plan the maintainer approved.
7. **No verdict marker in the comments.** End each comment body with the author (model ID) and the
   operations that will be performed. `apply` appends its own hidden marker line
   (`<!-- kaji-maintainer-sweep: ... -->`); do not write it yourself.

## Steps

```bash
MS="python -m kaji_harness.scripts.maintainer_sweep"
```

### Step 1: collect

```bash
$MS collect
```

Prints `sweep: <sweep-id>`, `dir: <sweep folder>`, and one line per collected Issue. Exit 3 means the list
could not be fetched completely: report it and stop (never judge on a partial list).

### Step 2: timing

Read `<dir>/collected.json`. For each follow-up, `timing.status` is:

- `due`: the time has come. Go to Step 3.
- `not_yet`: do not read it. Its judgement is `{"check": "<one line>", "action": "none"}`.
- `unknown` (a free-text line, an unreadable line, a duplicated section, or a `close:` target that does
  not exist) / `unspecified` (no timing section, e.g. an older follow-up): read only the body and the
  comments needed for the decision and write `timing_override` with `status` (`due` / `not_yet`) and a
  non-empty `reason` (the grounds).

### Step 3: read-only checks

For each follow-up whose time has come and each incident:

```bash
kaji issue view <n> --comments
```

Then use repository files and read-only commands. For a follow-up:

- Write the result in `check`. When the means or the scope differs from the wording of the item
  (for example "checked with the CLI instead of the interactive UI"), always write it in `alternative`
  (the table marks it with ⚠).
- An item that cannot be confirmed by reading alone (it needs a real Herdr / Codex run or a consuming
  repo): do not ask the maintainer during the sweep. Put it in `human_tasks` as
  `{"items": [<n>], "who": "<who>", "what": "<what to run>"}`. When a later sweep finds the maintainer's
  evidence comment on the follow-up, it may be checked then.

For an incident, choose a `proposal`:

- `incident-cycle`: the cause is unknown or it keeps recurring. `action` must be `none`; the table shows
  `/kaji-incident-cycle <n>` for the maintainer to start.
- `close-with-basis`: for example no recurrence after the fix, or a transient upstream failure. With
  `action: close`, write `labels` so that after approval exactly one of `mitigated` / `resolved` and exactly
  one of `cause:internal` / `cause:upstream` / `cause:environment` remain (remove the old label of the
  axis you change; never add or keep `investigating` or `cause:transient`). Follow
  [docs/dev/incident-labels.md](../../../docs/dev/incident-labels.md).
- `merge`: another incident has the same cause. With `action: close`, write `merge_into` (and no
  `labels`); the comment names the target and the grounds, and the Issue is closed as not planned.

### Step 4: judgements and comments

Write `<dir>/judgements.json`, one entry for **every** collected Issue (keyed by the Issue number):

| kind | required | optional |
|---|---|---|
| follow-up | `check`, `action` (`close` / `check-only` / `progress-comment` / `none`) | `alternative`, `items` (1-based item numbers to check), `timing_override`, `human_tasks`, `excluded` |
| incident | `check`, `proposal` (`incident-cycle` / `close-with-basis` / `merge`), `action` (`close` / `none`) | `labels` (`{"add": [...], "remove": [...]}`), `merge_into`, `excluded` |

- `close` needs `items` equal to all unchecked items; `check-only` needs a non-empty subset of them.
- For every Issue that gets an op, write `<dir>/comments/<n>.md`: the evidence (date and time, what was
  run or read, the observed result, any alternative means) or the grounds of the incident disposition,
  ending with the author (model ID) and the operations.

### Step 5: table and approval

```bash
$MS table --sweep <sweep-id>
```

Exit 2 lists every violation on stderr: fix `judgements.json` / the comments and run it again.
Show the maintainer the whole output: the table, the human tasks, the `/kaji-incident-cycle` proposals, the
Issues whose time has not come, the op list, every comment body, and the `plan-sha256` line.

- If the maintainer asks for a change or to leave a row out (`"excluded": true`), edit the files and run
  `table` again, then show the new plan.
- Approval is valid only for the last plan shown and its `plan-sha256`. If anything changes after the
  approval, show the plan again and get a new approval.

### Step 6: apply

```bash
$MS table --sweep <sweep-id> --ops-output
$MS apply --sweep <sweep-id> --approved-plan-sha <the approved plan-sha256>
```

| exit | meaning | what to do |
|---|---|---|
| 0 | done | report |
| 2 | the plan changed after approval, a comment file is missing, or a precondition is not met | show the plan again with `table` and get a new approval; nothing was written |
| 3 | a GitHub GET or write failed | report the done and remaining seqs (stderr); after the cause is removed, rerun the same `apply` (only ops without a result are done) |
| 4 | someone else changed an Issue: before our first comment, `updated_at` differs from `collect`; after it, the title, body, labels, or state differ, our comment was edited, or the Issue timeline shows another change or comment (`updated_at` is not used there, because our own comment also moves it). Title, body, status / cause labels, state, our comment, and later comments are also checked right before every later write, including on a resume | do not overwrite; start a new sweep from `collect` to review the current state |

Never resume with `collect`: a closed Issue is no longer in the open list.

### Step 7: report

Report: the Issues written, where it stopped and the remaining ops if any (stdout / stderr of
`apply`), the number of Issues whose time has not come, the `/kaji-incident-cycle <n>` proposals, and the
human tasks. Read the comment URLs from `<dir>/applied.jsonl`: records with `op: "comment"` and
`phase: "result"` store the URL in `evidence.url`, both for newly posted comments and comments
reconciled on resume. Include those URLs in the report; `apply` does not print them to stdout.
