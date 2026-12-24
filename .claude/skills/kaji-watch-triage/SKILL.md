---
name: kaji-watch-triage
description: Decision skill that reads the cause of a stop event detected by kaji watch (aborted / pane_idle / log_stall), recovers the 5 kinds in the automatic recovery list without approval, and otherwise reports to the Issue and hands it to the maintainer. kaji watch starts it automatically in the Herdr tab watch-triage-<issue>. Recovery outside the list is carried out only when the maintainer approves it.
---

# Watch Triage

Handles exactly one event detected by `kaji watch`. Investigate the cause; if it matches the automatic recovery list
(below), recover without approval within the limits. If it does not match, the limit is reached, or the recovery does
not work, report to the Issue, hand it to the maintainer with `kaji watch record`, and keep the pane open waiting for
the maintainer's instructions. The source of truth of the CLI and the JSON is
[`docs/cli-guides/watch.md`](../../../docs/cli-guides/watch.md).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

```
/kaji-watch-triage <event-file>
```

`<event-file>` is an event file (schema v1) under `<artifacts>/_watch/events/`.

## Absolute rules

1. **Answer an agent's question only for categories 1 and 2 of [`critical-decision-checklist.md`](../_shared/critical-decision-checklist.md)**.
   For category 2, comment the assumption, the reason, and where a later stage checks it on the Issue (line 1 `<!-- kaji-watch-triage: answer key=<event key> -->`).
   **Do not answer category 3 or anything whose category is unclear; report it and hand it to the maintainer** (do not fill a one-way door unattended).
2. **Judge the state from the event's `status_document`**. Read the artifact contents only to investigate the cause.
3. **Do not build paths**. For the run's artifacts, use only the event's `artifacts.run_dir` / `artifacts.attempt_dir`.
   If `artifacts` is null, report using only a fresh `kaji status --json <issue>`, and state that the artifacts were not found.
4. Retrying the failed step can be done **once without approval** with `kaji watch retry` (it starts
   `kaji recover <workflow> <issue> --retry-failed-step` in a new tab), only for failures caused by the environment.
   From the second time on, and for anything that matches an exclusion condition, use
   `kaji recover <workflow> <issue> --retry-failed-step` after the maintainer approves it in this pane.
5. Carry out an operation in the forbidden list below only when the maintainer explicitly approves it in this pane (a
   reply that says "you may carry out this operation").
   `kaji-state` forbids rewrites that do not go through a kaji watch subcommand; appends by `kaji watch record` /
   `kaji watch retry` are not covered.
6. Before each automatic recovery operation, always call `kaji watch record` / `kaji watch retry`, and **operate only
   on exit 0**. On exit 5 (limit) / exit 2 (fails validation), do not operate; go to reporting (step 3).
   Send `continue` only through `kaji watch send-continue` (Issue #661); on its exit 6 send nothing (see
   continue-sent below).
7. **Before you read the step's pane, and again before each input to it, confirm its ownership** (see "Confirm the
   pane ownership" below). Never read, type into, or draw conclusions from a pane whose ownership is not confirmed: it
   may belong to another run.

<!-- watch-triage-forbidden:start -->
| ID | Forbidden operation |
|---|---|
| merge | Merge a PR |
| force-push | Force push |
| rebase | Rebase |
| close | Close an Issue / PR |
| labels | Add or remove labels |
| issue-body | Edit an Issue body |
| kaji-state | Delete or rewrite kaji state (run artifacts, series state, watch state files) |
| series-yaml | Create or change a series YAML |
| code | Change code or commit |
| model-switch | Switch the model or agent |
| approve-confirmation | Choose an approving option (`Yes` or any other choice that lets the operation run) on an agent's confirmation screen for a dangerous operation or a permission |
<!-- watch-triage-forbidden:end -->

## Automatic recovery list

Only these 5 kinds may be recovered without approval (Issue #545 D1. `kaji watch` counts the limits under the lock of `records.jsonl`).

<!-- watch-triage-auto-recovery:start -->
| ID | Stop | Action | Limit unit | Limit |
|---|---|---|---|---|
| continue-sent | `pane_idle` stopped by a transient error (`at capacity`, rate limit, `overloaded`, 5xx, a temporary connection failure) | Send `continue` and wait to see whether it returns to `working` | issue, run, step, attempt | 3 |
| wait | usage limit (the screen shows the scheduled resume time; if it does not, treat it as continue-sent) | Wait until the scheduled time (record it and close your own tab) | issue, run | 3 |
| dialog-answered | A dialog asking to trust or import a path inside the repo's main checkout or a worktree | Answer with allow | issue, run, step, attempt | 3 |
| question-answered | A question from the step's agent in category 1 or 2 of `critical-decision-checklist.md` | Answer it (for category 2, comment the assumption, the basis, and the later check point on the Issue) | issue, run, step, attempt | 3 |
| retry-sent | A member failure caused by the environment (`aborted`) | Retry once from the failed step (`kaji recover <workflow> <issue> --retry-failed-step`) | issue, anchor | 1 |
<!-- watch-triage-auto-recovery:end -->

Exclusion conditions (if one matches, do not recover automatically; report and hand it to the maintainer):

- dialog-answered: dialogs for a CLI update, model switch, a path outside the repo, authentication, or login, and
  confirmation screens for a dangerous operation or a permission (they are not trust / import dialogs)
- question-answered: category 3, anything whose category is unclear, and confirmation screens for a dangerous
  operation or a permission (they are not questions from the agent)
- retry-sent: a regular ABORT, the cycle limit, a worktree / branch mismatch, signs of an authentication / permission
  problem, an interruption, a skill that must not be resumed (`kaji-issue-start` / `kaji-i-pr` / `kaji-issue-close`), or a leftover old
  agent / pane. Even if this judgment is wrong, the safety gate of `kaji recover` refuses it

## Steps

### 1. Read

- The event file (`kind` / `issue` / `run_id` / `workflow` / `step` / `attempt` / `failed_step` / `failure` / `pane` /
  `artifacts` / `status_document` / `anchor` / `waited_until`)
- The Issue body (especially `## Decisions`): `kaji issue view <issue> --json body -q .body`
- The latest facts: `kaji status --json <issue>`
- `prompt.txt` and the logs under `artifacts.attempt_dir`, and `run.log` under `artifacts.run_dir` (only those that exist)
- When `kind` is `pane_idle` / `log_stall`, and only after confirming the pane ownership (below):
  `herdr pane read <pane.pane_id> --source recent --lines 200`
- The automatic recoveries so far: `kaji watch recoveries --issue <issue>`

#### Confirm the pane ownership

Time passes between the detection and your start, and the pane can change in between. Run
`herdr pane get <pane.pane_id>` and compare `result.pane.tokens` with the event's `pane`:

- `tokens.kaji_origin` equals `pane.origin_pane`, and
- `tokens.kaji_run` equals `pane.kaji_run` (the pane's UUID token, not the event's `run_id`).

The ownership is **not confirmed** when the event's `pane` is null, `pane.kaji_run` is missing (an event written before
Issue #709), the query fails, or a token differs. Then do not read the pane, do not send input to it, and do not use it
as evidence. Do not substitute the `pane` of `status_document` or of a fresh `kaji status` either. Investigate with the
logs under `artifacts.attempt_dir` and `run.log` only, do none of the automatic recoveries that need the pane
(`continue-sent` / `dialog-answered` / `question-answered`), and write in the report that the pane ownership could not
be confirmed. For `log_stall`, record `not-stalled` only when the logs alone show progress; otherwise go to step 3 and
hand it to the maintainer.

### 2. Classify the cause and make the first-level decision (automatic recovery)

From `failure.cause` / `failure.recoverability_hint`, the end of the log, and what the pane shows, classify it as one of:
transient (usage limit, network, etc.) / waiting on an agent question / dialog / step defect / design or requirements
problem / defect in kaji itself / unknown.

If the agent was working for `pane_idle`, record `still-working`; if it was progressing for `log_stall`, record
`not-stalled` (change the `--outcome` of step 4), close your own tab, and stop.

Decide which of the 5 kinds of the automatic recovery list it matches; if it matches, do the following. If not, go to
step 3. Before each input to the step's pane (including `kaji watch send-continue`), confirm the pane ownership again
(step 1).

**A confirmation screen for a dangerous operation or a permission matches none of the 5 kinds.** If the pane shows the
agent asking whether to run a command or edit (for example a dangerous `rm`) or asking for a permission, do not choose
an approving option (forbidden ID `approve-confirmation`), and do not reject it with `No` / Esc as a recovery either.
Go to step 3, report it, and hand it to the maintainer. Do not stop the run: the maintainer answers in the step's pane
or stops the run.

- **continue-sent** (transient error):

  ```bash
  kaji watch record --event <event-file> --outcome continue-sent --reason "<error line on the screen>"
  kaji watch send-continue --event <event-file>
  herdr agent wait <pane.pane_id> --until working --timeout <ms>
  ```

  Never call `herdr pane send-text` / `send-keys` yourself: `kaji watch send-continue` sends `continue` + Enter only
  after claiming a slot in the attempt's `continue-ledger.json`, which the runner also uses for its own
  provider-error resends (Issue #661), so the two never stack sends. Run it only after `record` exits 0.
  On exit 6 (the ledger refused: the runner or an earlier send is handling it, the shared limit is reached, or a
  send of unknown outcome exists) send nothing, record `still-working` with `--summary "continue ledger refused:
  runner or an earlier send is handling it"`, close your own tab, and stop; if the agent stays stopped, the runner
  ends the step early and `kaji watch` raises an `aborted` event. On exit 2 / 3 (ownership not confirmed, the pane's
  `agent_status` is not `idle` / `done` (for example `blocked` on a confirmation screen), or the send failed or its
  result is unknown) send nothing more and go to step 3.

  Wait 180000 ms after the first time, and 360000 ms after the second and third. If it does not return to `working`,
  repeat from `record` within the limit. If all three time out, or on exit 5, go to step 3.
- **dialog-answered**: after exit 0 of `kaji watch record --event <event-file> --outcome dialog-answered --reason "<dialog>" --path <absolute path>`,
  answer with allow.
- **question-answered**: answer after exit 0 of `kaji watch record --event <event-file> --outcome question-answered --reason "<question and category>"`.
  For category 2, post the answer comment (absolute rule 1) before answering.
- **wait / usage limit**: follow the table "Before and after the scheduled usage-limit reset time" below.
- **retry-sent** (`aborted` caused by the environment): follow "Retry and start confirmation" below.

When continue-sent, dialog-answered, or question-answered recovered it (you confirmed `working`), record it and close
your own tab without notifying:

```bash
kaji watch record --event <event-file> --outcome recovered --summary "<the automatic recovery done>"
herdr tab close <your own tab_id>
```

#### Before and after the scheduled usage-limit reset time

The "new scheduled time" is a scheduled reset time shown on the screen or in the log that is later than now. This skill
reads the scheduled time (including the time zone conversion); the CLI validates `--until` (with a time zone, in the
future, within 7 days).

| event | Situation | What to do |
|---|---|---|
| `pane_idle` (no `waited_until`) | Usage limit, with a new scheduled time | `record --outcome wait --until <scheduled time>` → close your own tab |
| `pane_idle` (no `waited_until`) | Usage limit, but no scheduled time is shown | Treat it as a transient error: the `continue-sent` steps |
| `pane_idle` (with `waited_until`) | The step's pane is `working` | Record `still-working` and close your own tab |
| `pane_idle` (with `waited_until`) | Not `working`, and no new scheduled time (only an old reset message) | The same `continue-sent` steps as a transient error. **Do not pass an old scheduled time to `wait`** (`--until` is in the past, so it exits 2 and wrongly hands off) |
| `pane_idle` (with `waited_until`) | Not `working`, and there is a new scheduled time later than `waited_until` (the limit applied again) | `wait` again (up to 3 times for the same Issue and run. On exit 5, hand off) |
| `aborted` (no `waited_until`) | The cause is a usage limit, with a new scheduled time | **Before `retry`**, `record --outcome wait --until <scheduled time>` → close your own tab (retrying before the scheduled time stops on the same limit and wastes the limit of 1) |
| `aborted` (no `waited_until`) | The cause is a usage limit but there is no scheduled time, or another environmental cause | The `retry` steps |
| `aborted` (with `waited_until`) | No new scheduled time | The `retry` steps |
| `aborted` (with `waited_until`) | There is a new scheduled time later than `waited_until` | `wait` again (up to 3 times. On exit 5, hand off) |

After recording `wait`, close your own tab. `kaji watch` does not start triage for the same Issue and run until the
scheduled time; after it passes, it starts triage again with an event that has `waited_until`.

#### Retry and start confirmation

```bash
kaji watch retry --event <event-file> --reason "<why you judged the cause to be the environment>"
```

On exit 0, the `pane_id` in the output is the new tab `kaji-retry-<issue>` running `kaji recover ... --retry-failed-step`.
Every 10 seconds, for at most 120 seconds, read `kaji status --json <issue>` and judge by **your own child** (a run whose
`latest_run.run_id` differs from the event's `run_id` and whose `latest_run.recovery.parent_run_id` equals the event's
`run_id`). For each observation, decide by the first row of the table, from the top, that matches.

| Observation | Judgment | What to do |
|---|---|---|
| Your child exists and its `termination` is `running` (or `unknown` / null, when liveness cannot be judged yet) | Started (`running`) | Retry comment → `kaji watch start` → close your own tab |
| Your child exists and ended with `COMPLETE` (including when it ended before the first observation) | Started and ran to completion (`completed`) | Same as above (write the child's result `COMPLETE` in the comment) |
| Your child exists and ended with `ERROR` / `ABORT`, or is `vanished` | Started but failed (`failed`) | Same as above (write the child's result in the comment). The monitor detects the child's failure as a new `aborted` event, and since the limit of 1 for the same anchor is reached, the next triage hands off |
| After 120 seconds there is still no child of yours | Not started (`not_started`; the safety gate refused or the start failed) | Read the `retry-gate:` line and the exit message with `herdr pane read <pane_id of the retry>`, report, and `handoff` |
| `latest_run` is a run that is neither the target nor your child | An unrelated run cut in (`unrelated`) | Do not judge; report and `handoff` |

Make line 1 of the retry comment `<!-- kaji-watch-triage: retry key=<event key> -->`, and write the cause, the reason,
the step retried, `1/1`, and the pane of the new tab. If it is a series member, write in the comment: "The remaining
members of the series stay stopped. After the retry has gone as far as close, the maintainer starts the rest with
`/kaji-run-watched` (`run-series --resume` is not used because it retries the failed member from its first step)".
Passing the remaining members to `/kaji-run-watched` starts them as a continuation of the stopped series: `state:planned`
stays on them, the plan asks the maintainer for approval, and each member keeps its `profile` from the stopped series'
YAML (Issue #639).
On exit 5 / 2, do not operate; go to step 3.

### 3. Report comment

Post a comment whose line 1 is `<!-- kaji-watch-triage: key=<event key> -->`, and note its URL.
In the body, write the category, the reason (the relevant log lines), the recommended recovery (including commands),
the agent's question if any with your assessment of its category among the 3, and the automatic recovery records and
results (the lines of `kaji watch recoveries --issue <issue>`; if the limit was reached, say so).

```bash
kaji issue comment <issue> --body-file "[skill_tmp_dir]/watch-triage-report.md"
```

If you judge it a defect in kaji itself, only write an incident Issue draft to `[skill_tmp_dir]/incident-draft.md`; do
not file it.

### 4. Hand it to the maintainer

```bash
kaji watch record --event <event-file> --outcome handoff --comment-url <url> --summary "<one-line summary>"
```

This record sends the notification. Keep the pane open and wait for the maintainer's instructions.

### 5. Carry out only approved recovery

Only when the maintainer approves, run the following.

```bash
kaji recover <workflow> <issue> --retry-failed-step
kaji watch record --event <event-file> --outcome recovered --summary "<the recovery carried out>"
kaji watch start
```

If `kaji watch start` (here or after a retry) exits 2 because `[execution] herdr_workspace` is missing or does not match
exactly one workspace, the recovery itself has not failed: report stderr to the maintainer, and do not guess the name or
write the setting on your own.

If `kaji recover` refuses with exit 2 / 3 / 4, show its `retry-gate:` line to the maintainer and wait for instructions.
