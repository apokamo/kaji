# Series monitoring (`kaji watch`)

[日本語版](watch.ja.md)

`kaji watch` monitors Issues queued in a series without an LLM. Every poll it recomputes
the `state:*` label of each Issue from facts and fixes only the difference on GitHub.
When a run stops, it posts a report comment, sends an external notification, and opens
the `/kaji-watch-triage` skill in a new Herdr tab.

The feature is **opt-in**: it works only in repositories that declare `[watch]` in the
tracked `.kaji/config.toml`. Without the declaration every existing behaviour (including
`kaji-issue-close`) is unchanged.

Run and series facts come only from `kaji status` (`kaji_harness.runstate.query`, the
same path as [`kaji status --json`](run-status.md)); `kaji watch` does not read kaji's
internal run files.

## Configuration

```toml
[watch]                                         # the table itself is the opt-in (may be empty)
notify_command = ["scripts/notify-discord.sh"]  # optional argv; unset = no notification
```

- Only the tracked `.kaji/config.toml` is read. A `[watch]` table in `config.local.toml`
  neither enables nor disables monitoring (it is ignored with a one-line warning).
- `provider.type` must be `github`.
- The six contract labels (`state:planned` / `state:running` / `state:aborted` /
  `state:done` / `state:hold` / `state:needs-maintainer`) must exist on GitHub. kaji does
  not create them; sync them from `.github/labels.yml`.
- Periods and thresholds are fixed constants (`kaji_harness/watch/constants.py`): poll
  every 180 s, `pane_idle` after 2 non-`working` polls, `log_stall` after 90 minutes
  without progress, exit after 2 consecutive empty polls.

`start`, `once` (without `--dry-run`) and `run_watched execute` also need the Herdr workspace to
start in (Issue #705). Look up its `label` and add one line, usually to `.kaji/config.local.toml`:

```bash
herdr workspace list             # note the "label" of this project's workspace
```

```toml
[execution]
herdr_workspace = "kaji"         # the exact label
```

There is no default and no CLI option, and the inherited `HERDR_WORKSPACE_ID` and the focused
workspace are not used. `config.local.toml` is gitignored, so set it in the checkout that runs the
command. **Migration**: anyone who started series or monitoring before this setting existed adds the
line before the next start. Key specification:
[configuration reference](../reference/configuration.md#execution).

## Commands

```bash
kaji watch start                 # start the loop in the `kaji-watch` Herdr tab (idempotent)
kaji watch status [--json]       # read-only view of monitored Issues
kaji watch once [--dry-run]      # run one poll; --dry-run prints the plan and writes nothing
kaji watch record --event FILE --outcome OUTCOME [--comment-url URL] [--summary TEXT]
                 [--reason TEXT] [--until ISO8601] [--path ABS ...]
kaji watch retry --event FILE --reason TEXT   # retry an environment-caused failure once
kaji watch events [--json]       # events and triage records (read-only)
kaji watch recoveries [--issue N] [--json]    # automatic recoveries (read-only)
```

All subcommands accept `--workdir DIR`. There is no `stop`.

| Subcommand | Requires Herdr | Behaviour |
|---|---|---|
| `start` | yes | Exits 0 with `watch already running (pane <id>)` when the lock is held. Otherwise reuses a `kaji-watch` tab in the configured workspace (`[execution] herdr_workspace`) when its pane is back at a shell, or creates it with `herdr tab create --workspace <id> --label kaji-watch --no-focus`, and runs the internal loop `python -m kaji_harness.watch --herdr-workspace <id>` there. `start` itself writes no state; the setting is required even when the lock is held. See [Tab workspace](#tab-workspace). |
| `status` | no | Facts, current label, target, hold reason, triage tab and suppression per Issue. Writes nothing to GitHub or artifacts. |
| `once` | yes (not with `--dry-run`) | One poll under the lock (exit 2 `watch is running` when held); after taking the lock it records the configured workspace (`[execution] herdr_workspace`) in `origin.json`. `--dry-run` computes targets, diffs and events and prints JSON without writing anything (GitHub, state files, Herdr, notifications). Outside Herdr `--dry-run` reports `"herdr": "unavailable"` and omits `pane_idle` candidates. When a label update or the stop report cannot be confirmed on GitHub, `once` still prints the plan, then names the Issues on stderr and exits 3: the change may already be done. Run `once` again; it reads GitHub first and sends only what is missing. The loop does not stop, because its next poll does the same check. |
| `record` | no | Appends a triage outcome to `records.jsonl`. `--outcome handoff` also sends a `handoff` notification. Automatic recovery outcomes are counted against their limit under the `records.jsonl` lock and print the recorded line as JSON. |
| `retry` | yes | `aborted` events only. Resolves the event `workflow` (the YAML `name:`) to the single `.kaji/wf/**.yaml` whose top-level `name:` matches exactly (0 or several matches: exit 2, nothing recorded), records `retry-sent` under the limit, then opens the Herdr tab `kaji-retry-<issue>` in the event's recorded workspace (not the caller's; an event with no recorded workspace is exit 2 before anything is recorded) running `kaji recover <workflow.yaml> <issue> --retry-failed-step --run-id <run_id>` and sends a `retry` notification. The tab does not inherit the caller's `PATH` or venv, so the command does not start with a bare `kaji`: it starts with the running Python's absolute path and the source root of the running kaji (`<python> -P -c '<bootstrap>' <kaji source root> recover ...`), and the arguments from `recover` onward are as shown. If the running Python cannot be determined, it exits 2 before recording anything. Prints `{"record", "tab_id", "pane_id", "command"}`. The safety gates are decided by `kaji recover` ([failure recovery](failure-recovery.md)), which also passes on the profile name that the failed run recorded in `profile.json` with `--profile`. |
| `send-continue` | yes | Issue 661. `--event <event-file>`. Sends `continue` + Enter to the step pane only after claiming a slot in the attempt's shared `continue-ledger.json` (the event's `artifacts.attempt_dir`), the same ledger the runner uses for its provider-error resends (see [interactive terminal runner](interactive-terminal-runner.md#provider-error-stall-recovery-issue-661)). After the claim it checks the pane ownership recorded by the runner (`kaji_origin` / `kaji_run`) and that `agent_status` is `idle` or `done` (the runner's allowlist: never `blocked`, `working` or `unknown`); if either check fails it sends nothing, settles the claim as `failed` and exits 2. Prints `{"number", "result", "pane_id"}`; `result` other than `sent` (`failed` / `uncertain`) is exit 3. A refused claim (limit of 3 per attempt across senders, 120-second cooldown after the last send, a send in progress or of unknown outcome, or an unreadable ledger) sends nothing and exits 6. |
| `events` | no | Lists events and records. |
| `recoveries` | no | Lists automatic recovery records in record order (`--issue` filters). |

`OUTCOME` is one of `handoff`, `still-working` (only for `pane_idle` events),
`not-stalled` (only for `log_stall` events), `recovered`, and the automatic recovery
outcomes below (`retry-sent` is written only by `kaji watch retry`).

| Automatic outcome | Event kind | Required |
|---|---|---|
| `continue-sent` / `question-answered` | `pane_idle` | `--reason`; event `run_id` / `step` / `attempt` |
| `dialog-answered` | `pane_idle` | `--reason`; one or more `--path`, each absolute and (after `resolve()`) inside the main checkout or a `git worktree list` worktree |
| `wait` | `pane_idle` / `aborted` | `--reason`; event `run_id`; `--until` ISO 8601 with a time zone, in the future and within 7 days |

`--reason` / `--until` / `--path` with any other outcome is exit 2.

### Exit codes

| Code | Meaning |
|------|---------|
| 0 | Success (including the loop ending after two empty polls, and `start` when already running). |
| 2 | Argument error, no `.kaji/config.toml`, no `[watch]`, missing contract labels, non-github provider, `start` / `once` (without `--dry-run`) / `retry` outside Herdr (for `retry`, including a missing `HERDR_WORKSPACE_ID`), `start` / `once` (without `--dry-run`) when `[execution] herdr_workspace` is unset or does not resolve to exactly one workspace (see [Tab workspace](#tab-workspace)), `retry` of an event with no recorded workspace, lock held by `once`, invalid event file or outcome, outcome and event kind mismatch, missing or invalid `--reason` / `--until` / `--path`, `retry` workflow not resolvable. |
| 3 | Unexpected error (including a `retry` whose tab failed to start after recording; the record stays, and a `once` that could not confirm a label update or a stop report; run it again). |
| 5 | Automatic recovery limit reached. Nothing is appended (`retry` opens no tab); stderr has one line with the unit and the limit. |
| 6 | `send-continue` only: the shared continue ledger refused the claim. Nothing was sent (Issue 661). |

## Label contract

| Label | Meaning | Added by | Removed by |
|---|---|---|---|
| `state:planned` | queued in a series, no run yet | `/kaji-run-watched`, `kaji watch` | `kaji watch`, `kaji-issue-close` |
| `state:running` | a `kaji run` for the Issue is alive (or launching) | `kaji watch` | `kaji watch`, `kaji-issue-close` |
| `state:aborted` | the latest run since queueing failed or vanished, or it COMPLETEd while the Issue is still open | `kaji watch` | `kaji watch`, `kaji-issue-close` |
| `state:done` | closed as completed | `kaji-issue-close`, `kaji watch` | `kaji watch` (after reopening and a new run) |
| `state:hold` | on hold; do not hand to unattended workflows | people | people, `kaji-issue-close` |
| `state:needs-maintainer` | waiting for the maintainer | people, `kaji-issue-close` (follow-up) | people, `kaji-issue-close` |

- At most one `state:*` per Issue. `kaji watch` adds the target first and then removes the
  others; a crash in between leaves two labels for one poll.
- `kaji watch` never touches an Issue with `state:hold` / `state:needs-maintainer`, or with
  two or more `state:*` labels that it did not create itself (`status` shows `conflict`).
- An Issue counts runs from its anchor: the run of its member in the most recently updated
  series, or (outside series) the latest run when `kaji watch` first saw it as
  `state:planned`. Run IDs are compared, not GitHub timestamps.
- `wf:<name>` (people only, optional) names the default workflow for `/kaji-run-watched`;
  `<name>` is the workflow YAML `name:`.

## Events and triage

| Kind | Condition | Key |
|---|---|---|
| `aborted` | target is `state:aborted` because the latest run since the anchor ended `ABORT` / `ERROR` or vanished, and the key is not yet in the ledger | `<issue>:aborted:<run_id>` |
| `pane_idle` | the run is alive, has a pane (not headless) and the step pane, with its ownership confirmed, was not `working` for 2 polls | `<issue>:pane_idle:<run_id>:<step>:<attempt>:<episode>` |
| `log_stall` | the run is alive and its progress (`run_id`, step, attempt, termination) did not change for 90 minutes | `<issue>:log_stall:<run_id>:<step>:<attempt>:<recheck>` |

`kaji watch` confirms the ownership of the step pane on every poll: the pane's `kaji_origin` /
`kaji_run` tokens must equal `origin_pane` / `kaji_run` of `kaji status` (Issue #709). When it
cannot (the `pane` record cannot be read in the middle of the attempt, the query fails, the pane is
gone, or it belongs to another run), that poll neither adds to nor resets the idle count and raises no `pane_idle` (including `:r<n>` / `:w<n>`); detection
goes on from the next confirmed poll. An owned pane for which Herdr reports `unknown` still counts as not
`working`. `aborted` and `log_stall` do not depend on the ownership, but the `pane` of a `log_stall`
event file is null when it was not confirmed (`status_document` keeps the `kaji status` record as
is). `/kaji-watch-triage` checks the tokens again before it reads the pane or types into it, and
investigates from the logs only when they do not match.

Detection uses facts and the ledger, not label transitions, so a second failed run on an
Issue that is already `state:aborted` is still detected. Each event is persisted before any
label change and launched at most once (`detected` → `launching` → `launched`, or
`launch_failed` after 3 attempts; then start `/kaji-watch-triage <event-file>` by hand).
No triage tab is launched while a `watch-triage-<issue>` tab is open, or while the latest
record of the Issue is a `handoff` and its progress has not changed since. A later record
such as `recovered` therefore ends the suppression. The latest record is the last line for the
Issue in `records.jsonl`; the recorded times are not compared, because the clock can go back
(Issue #821). While the tab is open, `pane_idle` and `log_stall`
are not raised, but a new failed run is still recorded as an `aborted` event and reported;
its triage tab is launched after the open tab is closed. At most one triage tab is launched
per Issue per poll. Tab panes are resolved by joining `herdr tab list` with `herdr pane list`
(Herdr's tab rows carry no pane ID).

An event can wait before its launch: another triage tab is open, a `wait` is active, or an earlier
launch failed. Right before the launch, `kaji watch` checks whether the stop is already resolved
(Issue #737). It launches nothing and sets the event to `skipped`, a final state, when one of these
holds:

- the event itself has a record in `records.jsonl` (any outcome);
- the Issue is closed;
- the latest run is not the run of the event (a new failed run raises its own event);
- for `pane_idle` / `log_stall`, the run ended or vanished, or moved to another step or attempt;
- a `handoff` is active for the Issue and its progress equals the progress of the event, even when it
  was recorded on another event.

When the facts needed for this check cannot be read, the event keeps waiting and is checked again on
the next poll; it is neither launched nor `skipped`. A `skipped` event is not raised again and does
not keep the watch running. The log of the `kaji-watch` tab shows the reason.

### Tab workspace

Every tab kaji creates (`kaji-series-<id>`, `kaji-watch`, `watch-triage-<issue>`,
`kaji-retry-<issue>`) is created with `herdr tab create --workspace <id>`, never in the workspace
the Herdr UI happens to show (Issue #627).

The entry points that choose a new workspace (`start`, `once` without `--dry-run` and
`run_watched execute`) take it only from `[execution] herdr_workspace` (Issue #705). They resolve
the name once with `herdr workspace list`, before any write (Git, GitHub, `_watch/` including the
lock file, tabs), and need exactly one workspace whose `label` is identical, including case. They
exit 2 and name the setting file, the key, the cause and `herdr workspace list` when:

- the setting is missing or invalid
- no label matches, or two or more do (rename one of them in Herdr)
- `herdr workspace list` fails, or its response is invalid (including any element without a
  `label`, or with a missing or blank `workspace_id`)

The other operations do not need the setting and do not resolve a name: the internal loop and
triage use the workspace passed on and recorded below, `retry` uses the event's record, and
`run_watched plan`, `status`, `once --dry-run`, `record`, `events`, `recoveries` and `send-continue`
create no tab in a new place. `retry` and `send-continue` still require `HERDR_WORKSPACE_ID`, as before.

The origin (the workspace ID) is recorded per object under `<artifacts>/_watch/` and never changed
afterwards; read these files to see where something was started:

| Origin | Bound to | Fixed when |
|---|---|---|
| draft (`receipts.herdr_workspace_id` in `_watch/run-watched/<draft-id>.json`) | one `run_watched execute` draft | the first `execute`, before stage 1. Re-running the draft when the setting resolves to another workspace is exit 2 before any side effect; set `herdr_workspace` back to the label of the recorded workspace and re-run the same draft |
| member (`_watch/origins/<issue>.json`) | a series member | `execute`, before `state:planned` is added (a later draft containing the Issue overwrites it) |
| watch (`--herdr-workspace` of the internal loop; recorded in `_watch/origin.json`) | the running loop | `start` passes the configured workspace to the loop it launches; only the loop that takes the lock records it. A concurrent `start`, or a changed setting, never moves a running loop |
| event (`herdr_workspace_id` in the event file and `state.json`) | one event, its triage and its retry | detection: the member origin if any, else the loop's origin. An event file is never overwritten, so a re-detected event (for example after a stop between writing the event file and saving `state.json`) keeps the value in its file |
| legacy event (`_watch/event-origins/<event file>`) | an event written before #627 (no `herdr_workspace_id`) | the first triage launch, written once (member origin, else the loop's origin); `retry` only reads it |

Existing shell-only `kaji-watch` / `kaji-series-<id>` tabs are reused only when they are in the
origin workspace (a tab recorded in the draft receipt is not reused either when Herdr reports it in
another workspace); a `kaji-series-<id>` tab already running `run-series` counts as launched in
any workspace. If the recorded workspace has been closed, Herdr rejects `tab create` with
`workspace_not_found` and creates nothing: triage counts it as a failed launch (`launch_failed`
after 3 attempts), `retry` and `execute` exit 3. kaji never falls back to the focused workspace.
The `aborted` report is independent of the triage launch and still reaches the Issue.

## Automatic recovery

`/kaji-watch-triage` may undo exactly these five kinds of stop without the maintainer's approval
(Issue #545). Before each action it calls `kaji watch record` / `kaji watch retry` and acts
only on exit 0. Limits are counted from `records.jsonl` lines under its `flock`.

| Outcome | Stop | Action | Limit unit | Limit |
|---|---|---|---|---|
| `continue-sent` | transient provider error (`at capacity`, rate limit, `overloaded`, 5xx, connection) on a `pane_idle` | send `continue` with `kaji watch send-continue` and wait for `working` (exit 6: the runner or an earlier send is handling it; record `still-working`) | issue, run, step, attempt | 3 |
| `wait` | usage limit with a reset time on screen (otherwise `continue-sent`) | wait until the reset time | issue, run | 3 |
| `dialog-answered` | trust / import dialog for a path inside the main checkout or a worktree | allow | issue, run, step, attempt | 3 |
| `question-answered` | agent question of class 1 or 2 in `critical-decision-checklist.md` | answer (class 2 adds an Issue comment) | issue, run, step, attempt | 3 |
| `retry-sent` | environment-caused member failure (`aborted`) | `kaji watch retry` (one `kaji recover --retry-failed-step`) | issue, anchor | 1 |

Everything else, including class-3 questions, is reported and handed off as before. A
confirmation screen for a dangerous operation or a permission (for example a dangerous `rm`) is
neither a trust / import dialog nor an agent question: `/kaji-watch-triage` never approves it (nor
rejects it as a recovery), and reports and hands it off without stopping the run, so the
maintainer can answer in the pane or stop the run (Issue #656). Successful
`continue-sent` / `dialog-answered` / `question-answered` recoveries are not notified;
`retry` and `handoff` are. For a series member (event `anchor` `member:<run_id>`) the `retry`
summary adds that the remaining members stay stopped and the maintainer resumes the series with
`/kaji-run-watched` after the retry reaches close (not `run-series --resume`). `/kaji-run-watched` accepts those
members as a continuation of the stopped series (see [`/kaji-run-watched`](#kaji-run-watched)).

- **`wait`**: until the reset time, `kaji watch` raises no `pane_idle` / `log_stall` for the
  Issue's run and delays the triage launch of a new `aborted` event (it is still reported).
  After the reset time it raises `<key>:w<n>` with `waited_until` set; an `aborted` `:w<n>` is
  not reported or notified again. A `pane_idle` wait holds only while the same step pane
  (run, step, attempt, episode) is still running: a new run, a move to another step or attempt,
  or the pane returning to `working` before the reset time drops it. If the run ends, the Issue
  is closed or the pane is gone, the `pane_idle` `:w<n>` is not raised; when the run ended with
  `ERROR`, the `aborted` event is still detected and its triage launch waits for the reset time.
  A `still-working` record on a re-raised `pane_idle` `<key>:w<n>` keeps the usual snooze: the
  same episode is rechecked as `<key>:w<n>:r<m>` after the snooze. A `wait` recorded on any key
  of the series (`:r<m>` / `:w<n>:r<m>`) is re-raised once as the next `<key>:w<n>`.
- **`recovered` between polls**: a new `recovered` record for the same run, step and attempt
  counts as an observed `working` (the pane episode advances once per record), so a second
  stop of the same attempt is raised again after 2 idle polls and is still bounded by the
  per-attempt limit.
- Event files carry the optional `anchor` (`member:<run_id>` / `baseline:<run_id>` / `none`,
  the `retry-sent` unit) and `waited_until`.

## Aborted reports

For each `aborted` event the Issue gets one comment whose first line is
`<!-- kaji-watch: aborted key=<key> -->` (an existing marker comment is reused), then one
`aborted` notification.

State lives under `<artifacts>/_watch/` (`state.json`, `events/`, `records.jsonl`,
`labels.jsonl`, `lock`, and the workspace records `origin.json`, `origins/<issue>.json`,
`event-origins/`). These are internal formats; the event file carries
`schema_version: 1` because `/kaji-watch-triage` reads it.

## JSON

`kaji watch status --json` carries `schema_version: 1`; `kaji watch events --json` carries
`schema_version: 3`; the notification payload carries `schema_version: 2`;
`kaji watch recoveries --json` carries `schema_version: 1`. All are versioned with the rules of
[run status § Schema compatibility](run-status.md#schema-compatibility).

`kaji watch recoveries --json`:

```jsonc
{
  "schema_version": 1,
  "recoveries": [
    {"recorded_at": "...", "issue": 101, "event_key": "101:pane_idle:261115113853:implement:1:0",
     "outcome": "continue-sent", "unit": [101, "261115113853", "implement", 1],
     "count": 2, "limit": 3,      // count = position within the same unit (2/3)
     "reason": "Selected model is at capacity", "until": null, "paths": null, "judge": "host:pid"}
  ]
}
```

### Schema history

- **v3 (Issue #737)** — `events --json` only: `events[].launch_status` gains `skipped` (the launch was
  cancelled because the stop was already resolved). Other fields and meanings are unchanged, and the
  notification payload stays at v2. Migration: a consumer that checks `schema_version == 2` must also
  accept 3; one that branches on `launch_status` must handle `skipped` as a final state without a
  triage tab.
- **v2 (Issue #545)** — notification payload: `kind` gains `retry`. `events --json`:
  `records[].outcome` gains `continue-sent` / `wait` / `dialog-answered` /
  `question-answered` / `retry-sent`, and `records[]` gains the optional `reason` / `until` /
  `paths` / `unit` / `workflow_path`. Other fields and meanings are unchanged. Migration: a
  `notify_command` script that checks `schema_version == 1` must also accept 2; one that
  branches on `kind` must handle `retry` or treat unknown kinds generically. The example
  script below does not read `schema_version` and keeps working.
- **v1 (Issue #543)** — initial version.

The notification payload is written to the standard input of `notify_command`:

```jsonc
{
  "schema_version": 2,
  "kind": "aborted",            // aborted | handoff | watch_exit | retry
  "repo": "owner/name",         // or null
  "issue": 101,                 // null for watch_exit
  "summary": "run 261115113853 ended ERROR at step implement",
  "comment_url": "https://github.com/owner/name/issues/101#issuecomment-1",  // or null
  "pane_id": "p_9",             // or null
  "event_key": "101:aborted:261115113853",  // or null
  "generated_at": "2026-11-15T03:00:00+00:00"
}
```

The command runs with a 30 s timeout in the repository root, with no extra arguments
(keep secrets in the environment). Failures are logged with `argv[0]` and the exit code
only and are not retried.

```bash
#!/usr/bin/env bash
set -euo pipefail
payload=$(cat)
[ -n "${DISCORD_WEBHOOK_URL:-}" ] || exit 0
jq -n --arg c "$(jq -r '"[\(.kind)] #\(.issue // "-") \(.summary) \(.comment_url // "")"' <<<"$payload")" '{content: $c}' \
  | curl -fsS -H 'Content-Type: application/json' -d @- "$DISCORD_WEBHOOK_URL" >/dev/null
```

## `/kaji-run-watched`

`/kaji-run-watched` is the entry point that turns an explicit request ("run #101, #102 with dev in
sequence") into a launched, watched series. The skill only makes judgements (workflow choice,
order); everything deterministic is done by `kaji_harness.scripts.run_watched`:

```bash
python -m kaji_harness.scripts.run_watched plan --issues 101,102 [--workflow dev[:<profile>] | --member 101=dev --member 102=dev:thorough] [--chosen-by-skill] [--order-ambiguous]
python -m kaji_harness.scripts.run_watched execute --draft <draft-id>
```

- `plan` reads the Issues, `kaji status` facts (`any_run_alive` / `launching`), worktrees and
  open PRs, classifies them, and saves a draft under `<artifacts>/_watch/run-watched/<draft-id>.json`.
  It never writes to GitHub. The workflow comes from the argument (stem, file name or path),
  then the Issue's `wf:*` label; otherwise the Issue is listed in `needs_selection`.
  A `:<profile>` suffix on `--workflow` / `--member` (split at the last `:`) chooses that Issue's
  profile (Issue #638): it is written as the member's `profile` in the series YAML, and each member in
  the output carries `profile` (the specified name or null), `effective_profile` (resolved now,
  including the config) and `profile_origin` (`specified` / `config`). A `wf:*` label chooses only the
  workflow. A malformed suffix or an undefined profile exits 2 without saving a draft.
  Excluded Issues carry a reason (`closed`, `state_label`, `state_conflict`,
  `workflow_mismatch`, `wf_unresolvable`, `wf_ambiguous`, `run_alive_or_unknown`,
  `worktree_or_pr`). `approval_required` is true with `--chosen-by-skill`,
  `--order-ambiguous`, any exclusion or any continuation member (below). No member → exit 2.
- Continuation of a stopped series (Issue #639): a `state:planned` Issue is accepted, not excluded
  with `state_label`, when its current series (the series containing it with the largest
  `(updated_at, id)` in `<artifacts>/_series/*/state.json`) is `stopped`, its member there is still
  `pending`, and no `running` series contains it. Every other `state:planned` Issue is excluded as
  before, and other `state:*` labels and `state_conflict` still apply. If any series state cannot be
  read (read errors, an unknown `status`, an `updated_at` without a timezone), every continuation is
  given up and `continuation_error` gives the reason. The output adds `continuations`
  (`{"<issue>": "<series_id>"}`, also for continuations later excluded or listed in
  `needs_selection`), `continuation_error` (null when every state was read) and `continues` on each
  member (the stopped series ID or null). The workflow is not inherited. The profile is: a
  `:<profile>` suffix on `--member` / `--workflow` (`specified`) > the member's `profile` in the
  stopped series' YAML (`.kaji/series/<series_id>.yaml`, used only when its `id` and fingerprint
  match the series `state.json`; `profile_origin: previous_series`) > the config (`config`), whether
  the workflow came from the argument or the `wf:*` label. The inherited profile is written to the
  new series YAML. An inherited profile that is not defined, or a previous YAML that is missing,
  invalid or different from the one the series started with when no profile was specified, exits 2
  without a draft; specify the profile with `--member <issue>=<workflow>:<profile>`. The stopped
  series' `state.json` and YAML are only read, and the continuation keeps its `state:planned`
  label (stage 5 does not edit it).
- `execute` runs, in order: preconditions (`[watch]`, github provider, Herdr, the workspace
  resolved from `[execution] herdr_workspace`, labels; the resolved workspace must match the
  draft's recorded origin; a
  checkout of the default branch (the main checkout or a linked worktree; a feature branch or a
  detached HEAD exits 2), no staged change other than the series YAML, `HEAD` equal to
  the fetched remote) → series YAML (`.kaji/series/rw-<first>-<last>-<YYMMDDHHMM>.yaml`, never
  overwriting a file with different content) → `kaji validate-series` and
  `kaji run-series --dry-run` → commit of the YAML only and `git push <remote> <sha>:refs/heads/<default>`
  (no force) → the member origins and `state:planned` on each member → the `kaji-series-<id>`
  Herdr tab in the resolved workspace running `kaji run-series <yaml>` → `kaji watch start`
  (see [Tab workspace](#tab-workspace)). The validation commands and the tab command use the
  same Python and kaji source as `execute` itself, not the `kaji` on `PATH` (the tab command starts
  with that Python's absolute path; if it cannot be determined, `execute` exits 2 before stage 1).
  Issue state (open/closed and the `state:*`
  and `wf:*` labels saved by `plan`) is re-checked before each side effect; any change other
  than our own `state:planned` stops with exit 2. A continuation member is also re-checked to
  still continue the same stopped series (exit 2 if the series was resumed or its state became
  unreadable).
- Every stage is decided by comparing external state, with receipts saved to the draft before
  (intent) and after (result) each side effect. Re-running `execute` with the same draft after
  a crash skips finished stages: no empty commit, double push, double label, double tab or
  double launch. A commit made just before a crash is recognised by its parent, the single
  added YAML, its blob and its exact message; any other commit ahead of the remote is refused.
- Exit codes: 0 success (prints `series_id`, `yaml`, `commit`, `series_pane`, `watch`); 2
  precondition failure or external change (fix it and re-run the same draft); 3 the remote
  moved past our parent or the push failed (no rebase or force push; resolve by hand, e.g.
  `git reset --soft <parent>`), or an unexpected error.

## `kaji-issue-close`

`kaji-issue-close` adds the labels with [`kaji close finish`](issue-close.md): `state:needs-maintainer`
to the follow-up Issue it created or reused, and `state:done` to the Issue after closing it (every other
`state:*` is removed). Whether `[watch]` is declared is read from the main checkout after it was updated;
without it, no label is changed. If `state:needs-maintainer` cannot be added, the Issue stays open: run the
same `finish` again. If only `state:done` failed, the Issue is already closed: run the printed
`<next_kaji> close mark-done <issue>`. It prints `watch labels: skipped (no [watch])` and exits 0 without
`[watch]`, exits 2 when a label is missing, and exits 3 when a GitHub read or write failed. `python -m kaji_harness.scripts.watch_labels mark-done <issue>`
still works, and reads the settings of the current directory.
