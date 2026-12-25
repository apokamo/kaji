# Interactive Terminal Runner

Language: English | [日本語](interactive-terminal-runner.ja.md)

A runner that executes `kaji run` agent steps through normal `claude`, `codex`,
or Antigravity (`agy`) interactive CLIs inside **Herdr panes**, instead of the headless CLI
path (Issues 224, 230, 396, and 515). When an agent publishes
`verdict.yaml` in the attempt directory (with `kaji verdict publish`), kaji reads the verdict through the
artifact-primary path ([ADR 005](../adr/005-artifact-primary-verdict.md)) and
advances to the next step.

Herdr is the only interactive terminal backend. The tmux backend was removed in Issue 515 after its
deprecation in 0.23.0 (see [Migrating from tmux](#migrating-from-tmux)). Kaji uses Herdr's
release-matched CLI and explicit pane IDs, starts inside a Herdr pane, and adds agent panes beside
its origin pane. This lets you see `kaji run` output and the agent side by side even in displayless
environments (WSL2 / SSH to a host where Herdr runs). Only WSL2 has been verified on real hardware.
Over SSH, Kaji, Herdr and the agent all run on the remote host, so it takes the same path as a local
run, but it has not been verified on real hardware (Issue 466). Pane placement is: first pane to the right of
the origin pane, later panes split vertically within the right column. Kaji keeps at most **two**
managed agent panes in the right column (Issue 238).

Each agent is launched through a kaji-owned Python PTY recorder, so `terminal.log` holds the raw
PTY bytes the agent wrote, including alternate-screen output (Issue 515). See
[Terminal log (`terminal.log`)](#terminal-log-terminallog).

For the technical selection rationale, see [ADR 007](../adr/007-interactive-terminal-runner.md).
For runner dispatch placement, see [ARCHITECTURE](../ARCHITECTURE.md) section
Runner backend dispatch.

## When to use it

- You want to advance a workflow in a shape closer to normal console use rather
  than the metered headless path.
- You want to see `kaji run` output and the agent in the same screen even in a
  displayless environment (WSL2 / SSH to a host where Herdr runs).
- You want each step to continue Claude / Codex sessions through `--resume` /
  `codex resume`.
- You want to run a single Antigravity step through `agy -i` while keeping
  kaji's artifact completion contract. Antigravity does not support `resume:`.
- You want to keep the agent's final state visible in the pane after the verdict
  (`close_on_verdict = false`). Even when panes remain, the right column is kept
  to the latest two panes, so its width does not shrink on every step. When a later
  `resume:` step starts, the pane that still has the resume source session open is
  closed first (Issue 532), and the conversation continues in the resume step's pane.

When `agent_runner` is unset, the existing `headless` runner is used. Existing
workflows and CI behavior do not change.

## Migrating from tmux

The tmux backend was **removed** (Issue 515, parent Issue 466; deprecated in 0.23.0, Issue 475).
Herdr is the only interactive terminal backend; the headless runner stays.

### What changed

- `interactive_terminal_backend = "tmux"` in `.kaji/config.toml` or `.kaji/config.local.toml`
  (after the per-key merge) fails config loading with `ConfigLoadError` and names the file that
  defines the value. This happens for every `kaji run`, **including headless runs**.
  `--agent-runner headless` / `--interactive-terminal-backend herdr` **cannot override it**; you
  must edit the file.
- `--interactive-terminal-backend tmux` is rejected as a usage error (exit 2) with migration
  guidance. Other unknown values fail with argparse's `invalid choice`.
- With `agent_runner = "interactive_terminal"` and no backend set, the default is now `herdr`, so
  `kaji run` must run inside a Herdr pane. Running outside Herdr raises `HerdrSessionRequiredError`;
  there is no fallback to headless and no terminal auto-detection.

### Am I affected?

Search both config files and your scripts:

```bash
grep -nE 'interactive_terminal_backend|agent_runner' .kaji/config.toml .kaji/config.local.toml
grep -rnE -- '--interactive-terminal-backend|--agent-runner' <your-scripts>
```

These searches are a heuristic (quoting or dynamically built arguments may hide matches). A
representative `kaji run` confirms the result: an affected config fails at config loading and names
the file to edit.

### How to migrate

- **Herdr**: install Herdr (see [Prerequisites](#prerequisites)), set
  `interactive_terminal_backend = "herdr"` (or remove the key), and start `kaji run` inside a Herdr
  pane.
- **Headless**: set `agent_runner = "headless"` (or remove `agent_runner`) and remove
  `interactive_terminal_backend = "tmux"`. No terminal multiplexer is needed.
- In both cases, remove or change `"tmux"` in **both** the tracked `.kaji/config.toml` **and** the
  gitignored `.kaji/config.local.toml`, and drop `--interactive-terminal-backend tmux` from scripts.
  The error names the file that currently defines the value; fixing only that file can reveal the
  same value in the other file on the next run.

Past tmux run artifacts stay readable for diagnosis: a historical `TmuxSessionRequiredError` in
`run.log` is still classified as a user precondition error, and an old tmux `pane-metadata.json`
(`pane_id: "%N"`) is still read for the orphan pane ID.

## tmux backend deprecation

The tmux backend was deprecated in 0.23.0 and has since been removed. See
[Migrating from tmux](#migrating-from-tmux).

## Prerequisites

- Herdr **>= 0.8.2** must be on PATH and its client/server protocol must be compatible. When
  `HERDR_BIN_PATH` points to an executable, kaji prefers that release-matched CLI over PATH lookup.
- Run `kaji run` inside Herdr. `HERDR_ENV=1` and `HERDR_PANE_ID` are required; an outside caller
  raises `HerdrSessionRequiredError` and never controls the UI-focused session. Preflight also runs
  `herdr status` and requires `pane current --current` to match `HERDR_PANE_ID` exactly. This
  failure is treated as a known user precondition error and never opens an incident Issue (the
  triage comment and run artifacts are kept; [failure-recovery.md](./failure-recovery.md) §
  Incident recording exemption).
- When `pane current --current` answers `pane_not_found`, the error names the `HERDR_PANE_ID` value,
  the likely cause (a stale ID inherited from a long-lived process such as Codex's shared app-server
  daemon), and the workarounds, and no pane is created. When the ID matches, kaji also compares the
  pane's `shell_pid` (`pane process-info`) with its own `/proc` ancestry and only logs a warning when
  it does not run under that pane; when the check cannot be made, it is skipped.
- The selected `claude`, `codex`, or `agy` CLI must be on PATH.
- Kaji invokes the installed CLI with argv lists, parses JSON response IDs, and never predicts a
  pane ID. A raw socket client, plugin, and Herdr agent integration are not required.
- Created panes carry `kaji_origin`, `kaji_run`, and `kaji_step` metadata tokens. Cleanup re-reads
  the exact pane and requires current origin/run ownership before closing it.
- Before launching the agent, the wrapper unsets `NO_COLOR` and sets
  `COLORTERM=truecolor`. Even if the parent shell has `NO_COLOR=1`, the agent
  inside the interactive terminal runner can use truecolor output.
- The PTY recorder uses only the Python standard library (`pty`, `termios`, ...) and runs with kaji's
  own interpreter in isolated mode (`-I`). It is Unix-only; Linux (including WSL2) is verified, and
  real-machine verification on macOS is deferred.

## Configuration

`[execution]` belongs in the **repository config**, not workflow YAML. See the
[Configuration Reference](../reference/configuration.md#discovery-rule) for the
`.kaji/config.toml` discovery rule.

Tracked defaults live in `.kaji/config.toml`. For a personal environment-only
switch, write the gitignored `.kaji/config.local.toml`.

```toml
# .kaji/config.toml or .kaji/config.local.toml
[execution]
default_timeout = 2400
agent_runner = "interactive_terminal"            # "headless" (default) | "interactive_terminal"
interactive_terminal_backend = "herdr"           # "herdr" only (default); "tmux" is an error
interactive_terminal_close_on_verdict = true     # default true
```

If `agent_runner` or `interactive_terminal_backend` is not an allowed value, config loading fails
fast with `ConfigLoadError`. The exhaustive specification for `[execution]` keys (type /
default / validation) is the
[Configuration Reference](../reference/configuration.md#execution).

### Antigravity execution policy

The runner passes workflow `execution_policy` to the wrapper as its ninth
argument. The Antigravity case maps it as follows:

| policy | `agy -i` flag | permission behavior |
|--------|---------------|---------------------|
| `auto` | `--dangerously-skip-permissions` | tool requests are auto-approved |
| `sandbox` | `--sandbox` | containment is enabled; TUI approval remains active |
| `interactive` | none | AGY defaults and TUI approval |

Sandbox and permission are separate AGY controls. The `sandbox` mapping never
adds the permission bypass flag.

### Codex skill invocation

The runner passes a tenth wrapper argument, `skill_invocation`. For Codex it is
the `$<skill> — run this skill.` line (the same line `build_prompt` puts at the top
of `prompt.txt`); for Claude and Antigravity it is an empty string. When it is
non-empty, the wrapper prepends it, followed by a blank line, to the initial
message it hands to the agent, because Codex resolves a `$<skill>` mention only
in the user's input and not inside `prompt.txt`. An empty value keeps the
original initial message unchanged.

### Overlay

`[execution]` in `.kaji/config.local.toml` overrides the same key in
`.kaji/config.toml` **key by key** (see the
[Configuration Reference](../reference/configuration.md#overlay-merge-rule)).
Even if the tracked config has `agent_runner = "headless"`, writing one key in
the overlay switches only your personal environment while keeping
`default_timeout` from the tracked config.

```toml
# .kaji/config.local.toml (gitignored, personal environment)
[execution]
agent_runner = "interactive_terminal"
```

## CLI options (`kaji run`)

```bash
--agent-runner <headless|interactive-terminal>
--interactive-terminal-backend <herdr>
--interactive-terminal-close-on-verdict
--no-interactive-terminal-close-on-verdict
```

- `--agent-runner interactive-terminal`: use the interactive terminal runner for
  this run only (normalized to config value `interactive_terminal`; the public
  CLI value is hyphen-separated only).
- `--agent-runner headless`: use headless for this run only, even if config uses
  interactive terminal.
- `--interactive-terminal-backend`: accepts only `herdr`. It does not implicitly enable the
  interactive runner. `tmux` is rejected with migration guidance.
- `--interactive-terminal-close-on-verdict` / `--no-...`: override
  close-on-verdict for this run only. If neither is specified, the config value
  is retained.

### Fixed precedence

1. `kaji run` CLI option
2. `.kaji/config.local.toml` `[execution]`
3. `.kaji/config.toml` `[execution]`
4. Built-in default (`agent_runner = "headless"`, `interactive_terminal_backend = "herdr"`,
   `interactive_terminal_close_on_verdict = true`)

A `"tmux"` value in either config file fails config loading before CLI options are applied.

### Examples

```bash
# Run inside a Herdr pane (HERDR_ENV / HERDR_PANE_ID missing fails fast)

# Use repository config where interactive_terminal is the default
kaji run .kaji/wf/official/dev.yaml 224

# Use interactive terminal for this run and keep panes open
kaji run .kaji/wf/official/dev.yaml 224 \
  --agent-runner interactive-terminal \
  --no-interactive-terminal-close-on-verdict

# Use headless for this run only (Herdr not required)
kaji run .kaji/wf/official/dev.yaml 224 --agent-runner headless
```

## Launcher-console progress (Issue 235)

With the interactive terminal runner, agent work appears in the pane, so the
launcher console (the original pane that ran `kaji run`) can otherwise feel
silent. Since Issue 235, the harness writes timestamped `[kaji]` progress to the
launcher console through stdlib `logging`.

```text
[2026-06-07T12:34:57] [kaji] workflow start: dev issue #224
[2026-06-07T12:34:57] [kaji] step start: design attempt-001 dispatch=agent agent=claude model=opus
[2026-06-07T12:35:02] [kaji] pane launched: step=design agent=claude pane=w1-3 timeout=1800s verdict=/.../steps/design/attempt-001/verdict.yaml
[2026-06-07T12:42:10] [kaji] verdict detected: design source=artifact status=PASS
[2026-06-07T12:42:10] [kaji] step end: design status=PASS duration=433000ms next=review-design
[2026-06-07T12:42:10] [kaji] workflow end: status=COMPLETE duration=...ms
```

- `INFO` and below go to stdout; `WARNING` and above go to stderr.
- `--log-level {DEBUG,INFO,WARNING,ERROR}` (default `INFO`) controls the display threshold.
- `--quiet` suppresses agent/exec stdout streaming (pane or exec relay), but it
  does not affect `[kaji]` progress; the two are independent. Use
  `--log-level WARNING` if you only want to suppress harness progress.
- Deterministic exec steps such as `review-poll` do not open panes. During
  polling, they flush a `[review-poll]` heartbeat every `POLL_INTERVAL_SEC`
  (10s) to the launcher console, including elapsed seconds, PR number,
  abbreviated head, observed state, and timeout remaining. This lets you
  distinguish waiting, stopping, and errors without opening `run.log`.

```bash
# Show only warnings/errors from harness progress
kaji run .kaji/wf/official/dev.yaml 224 --log-level WARNING
```

## Behavior

1. Preflight validates `HERDR_ENV=1` and `HERDR_PANE_ID` before resolving the binary, then validates
   Herdr >= 0.8.2 and an exact `pane current --current` match (`pane_not_found` gets a stale-ID
   diagnostic; an existing pane that kaji does not run under only gets a warning). It also checks that the packaged
   wrapper, kaji's Python interpreter, and the recorder module exist before any pane is created.
2. Kaji reads token-owned panes and origin layout. It opens the first pane to the right, later panes
   downward, and keeps at most two. Prune re-reads current origin/run tokens before closing. A stale
   candidate with a missing run token/layout or changed ownership is skipped; kaji logs a warning and
   records its ID in `kaji_agent_panes_skipped` instead of blocking every later step.
   Before that, a `resume:` step (Claude or Codex) handles panes that still have its provider session
   open (Issue 532). Panes carry a `kaji_session` token (set at the first marker when the session is
   known, or after a Codex fresh verdict when the pane stays open and its origin/run are still kaji's;
   any pane with a known session that stays open gets the token re-reported after the same check).
   Same-origin holders are closed with the same ownership-checked close and recorded in
   `kaji_session_panes_closed`. A holder from another origin, the origin pane itself, or a holder that
   cannot be closed fails the step before any pane is created. Holders that may survive without the
   token (token report and close both failed, ownership changed, or a timeout close failed), for any
   agent and whether or not the session was known at launch, are
   recorded in the issue-scoped `herdr-untracked-sessions.json` next to `session-state.json`; the
   resume step checks it too. Kaji never sends keys to the lock screen.
3. Split uses explicit cwd and `--no-focus`. Kaji marks the response-derived pane, atomically publishes
   a private (`0700`) `herdr-launcher.sh` in the attempt directory, and sends only the short
   `<launcher path>` child command once. The shell remains the pane's shell process for liveness
   checks, while the inherited PATH and long argv stay in the launcher. Correctness therefore
   does not depend on a fresh shell's unobservable input mode. The launcher atomically publishes a
   private start marker before it execs the recorder; kaji waits for it within a fixed bound and does
   not count pre-marker shell-only observations as agent exit. Launcher creation, pane-run, or start
   confirmation failure cleans up the owned pane and fails loud. Ownership marker failure leaves the
   unowned pane untouched.
4. The launcher runs `HERDR_AGENT=<claude|codex|agy> <python> -I <recorder> <terminal.log> --
   <wrapper> <10 args>`. `HERDR_AGENT` is set on the recorder process only (kaji's `antigravity` maps
   to Herdr's `agy` manifest), so Herdr's agent detection (idle / working / blocked / done) behaves
   as with a direct launch. The recorder removes `HERDR_AGENT` from the child environment, so it does
   not leak into nested kaji runs.
5. The wrapper first runs `cd <workdir>` (trusted project worktree; not `/tmp` or
   the attempt directory), then launches normal `claude` / `codex` / `agy`
   (Codex also receives `--cd <workdir>`). The wrapper does not embed the full prompt. It only tells
   the agent to read `prompt.txt` and publish the verdict with `kaji verdict publish`; the agent does
   not write `verdict.yaml` itself. The command validates the fields against the attempt's
   `verdict-contract.json` (env `KAJI_VERDICT_CONTRACT`) and publishes the finished file atomically
   (temporary file + `os.link`), so a partially written file never triggers completion (Issue #568).
6. `verdict.yaml` is the only completion trigger. Foreground process observations only detect a
   command that returned to its shell early; output/status text and the recorder's exit code never
   complete a step. Missing or malformed optional process fields are treated as unknown and never
   count as a confirmed shell return.
7. Verdict cleanup obeys `interactive_terminal_close_on_verdict`; failure cleanup remains
   ownership-checked. A close failure is a warning recorded as `close_error` and never replaces the
   verdict, the original failure/timeout, or its resolved session. Early-exit and timeout metadata
   also include the structured `terminal_diagnostic`, built from the recorder's `terminal.log`.
8. An operator Ctrl-C in the kaji pane (`KeyboardInterrupt`) leaves the agent pane open, records its
   ownership in `pane-metadata.json`, and re-raises. If metadata persistence fails, the original
   interrupt still wins. Close the orphan manually with `herdr pane close <pane_id>` after
   inspection. A Ctrl-C typed inside the agent pane is a separate path: the recorder forwards it as
   `\x03` to the agent's PTY, so the agent receives SIGINT as with a direct launch.
9. A Claude agent left at the provider-error resend prompt is resent `continue` a bounded number of
   times and, if it does not resume, the step ends early with a transient `CLIExecutionError`
   instead of waiting for the timeout (Issue 661, next section).

### Provider-error stall recovery (Issue 661)

Claude Code can stop after a provider error (for example `API Error: Connection lost
mid-response`) and wait at `❯ Resend your message to try again` with its process still alive. None of
the other exit conditions (verdict, pane gone, shell return, timeout) covers that state, so
without this check the runner waited until the step timeout.

**Detection.** During the verdict wait, kaji watches the size of `terminal.log` on every poll. Only
after it has not grown for 120 seconds (`_PROVIDER_STALL_SECONDS`) does kaji check, and it acts only
when **all** of these hold (anything else means do nothing; the worst case is the old timeout):

- the step's agent is `claude` (the resend screen of Codex / Antigravity is not confirmed);
- the foreground liveness is `active`;
- the recorder state is `recording` (`incomplete` / `unknown` / `complete` may not match the screen);
- the end of `terminal.log` (last 64 KiB) is the resend screen: the input-box line
  `❯ Resend your message to try again` with only allowed footer lines after it
  (`(shift+tab …`, `Checking for updates…`, `? for shortcuts`; any number of them, since the stopped
  screen keeps redrawing its footer), and a line starting with `API Error` within the 6 lines before
  it. A plain sentence containing `try again`, a quoted error screen, or a
  resend screen followed by any new reply does not match;
- `herdr pane get` succeeds, the pane's `kaji_origin` / `kaji_run` tokens match, and
  `agent_status` is `idle` or `done` (`blocked`, `working`, `unknown`, a missing value or a failed
  query never allow input; approval and permission screens are never answered).

After a check, the next one waits at least another 120 seconds.

**Resend and give up.** Every `continue` goes through the attempt's shared send ledger
`continue-ledger.json` (below). When the ledger allows a send, kaji types `continue` with
`herdr pane send-text <pane> continue` and then `herdr pane send-keys <pane> Enter`. If the agent
resumes, the output grows and the stall check no longer holds; the step still completes only by
its verdict. When the sends are used up (3 per attempt, counting every sender) or blocked by a send
of unknown outcome, and 120 seconds have passed since the last send settled, kaji gives up on the
next check where the output is still stalled and the screen is still the resend screen. The early
exit runs the same cleanup as a timeout (session resolution, ownership-checked close, untracked
holder record, `pane-metadata.json` with `terminal_diagnostic`) and raises
`CLIExecutionError` with `Agent stayed stopped at a provider error after continue resends before
writing verdict.yaml; … transient provider error detected (pattern: 'try again')`. Failure triage
classifies it as `dispatch_failure` with `recoverability_hint = candidate`.

**Timing and its limit.** With no output at all after the error, kaji resends at about 120, 240 and
360 seconds and ends the step at about 480 seconds (plus the 2-second poll). Any output resets the
120-second window. If the screen keeps redrawing more often than every 120 seconds (for example
`Checking for updates…`), no check happens and the step still ends at its timeout, as before this
change.

**Shared send ledger (`continue-ledger.json`).** The runner and `/kaji-watch-triage` (through
`kaji watch send-continue`) both send `continue` to the same pane. Before sending, each sender
claims one record under an exclusive `flock` (`continue-ledger.json.lock`); the record is written
as `pending` before the Herdr calls and then settled as `sent`, `failed` (send-text certainly did
not run) or `uncertain` (send-text timed out, or Enter failed after the text was typed). Rules:

- at most 3 claims per attempt, whoever sends; a claim is never refunded;
- no claim within 120 seconds after the previous send settled (cooldown), or while another claim is
  `pending` within its 60-second lease;
- a `pending` record past its lease counts as `uncertain` (the sender died); a late settle is
  refused;
- after any `uncertain` record nobody sends again (to avoid stacking `continue` in the input box);
- a broken ledger allows neither sending nor giving up.

The runner also stores the pane's ownership tokens (`owner`) in the ledger at launch, so
`kaji watch send-continue` can check ownership before it sends. `kaji status` reads the same record
to show the [`pane`](run-status.md#runstatus) of a running step (Issue #709).

**Records.** `continue-ledger.json` keeps each send (`sender` `runner` / `watch-triage`,
`claimed_at`, `result`, `settled_at`). `pane-metadata.json` gets `provider_stall`
(next section). The kaji console logs one warning line per resend and one when the step ends
early. `run.log` records the early exit as the step's `CLIExecutionError`.

### Terminal log (`terminal.log`)

- **Format**: the raw bytes the child (wrapper → agent) wrote to its PTY, appended unchanged. This
  includes ANSI escapes, alternate-screen content (after `\e[?1049h`), and output after `\e[3J`. It
  is the same shape as the former tmux `pipe-pane` log. The wrapper banner is recorded too.
- **Writes**: each chunk is appended unbuffered (`O_APPEND`) before it is mirrored to the pane, so
  chunks already read survive a forced close of the recorder or pane. The log is opened before the
  agent starts; an agent exec failure is written to the log through the PTY (exit code 127).
- **No size limit or rotation.** With `close_on_verdict = false`, the log keeps growing while the
  agent stays alive after the step.
- **Sensitive data**: a raw PTY recording contains everything the agent printed to the screen. The
  file follows the process umask, as before. Treat attempt directories accordingly.
- **Recorder state** (`terminal.log.state`, internal): the recorder writes `recording` before the
  agent starts, `complete` after the child's EOF, and `incomplete <ERRNO>` (e.g. `ENOSPC`) when a
  log write fails; it then stops recording and keeps relaying the pane. If it cannot overwrite the
  state, it deletes the file so the harness reports `unknown`. Residual risk: if both the overwrite
  and the delete fail, `recording` remains even though a write loss was detected.
  - **Stopped before EOF**: the recorder writes no state when it is stopped from outside (the SIGHUP
    sent when kaji closes the pane for close-on-verdict, a max-two prune, or a timeout, and also
    SIGTERM / SIGKILL). The state stays `recording`, so a pane that kaji closed normally shows
    `recording`; `complete` appears only when the child reached EOF (for example, the agent exited
    by itself). Output still in the kernel buffer at close time, not yet read by the recorder, may be
    missing from the log. This loss is not detected.
  - **What `recording` tells you**: the recorder did not see the child's EOF (it is still running or
    was stopped before EOF), and it had detected no write loss up to that point
    (`transcript_truncated = false`). It does not tell you whether the recorder is still running or
    who stopped it and why (kaji close-on-verdict / timeout, a later step's prune, a manual close,
    SIGTERM, ...). The pane and the recorder have separate lifetimes: if the recorder is stopped by
    SIGTERM, the pane (its shell) can remain, so an existing pane is no proof that recording
    continues. Only checking that the recorder process itself is alive proves that.

### Pane metadata (diagnostics)

`pane-metadata.json` in the attempt directory records ownership, placement diagnostics
(`layout_target_pane`, `split_target_pane`, `split_direction`, `kaji_agent_panes_before`,
`kaji_agent_panes_pruned`, `kaji_agent_panes_skipped`), and transcript metadata:

| Key | Meaning |
|-----|---------|
| `kaji_session_panes_closed` | Panes closed because they still had the resume session open. Empty for fresh steps |
| `session_marker` | Only when the session is known and the session token was re-reported after the verdict: `{"status": "marked" \| "absent" \| "ownership_changed" \| "failed", "error": ...}` |
| `untracked_session_recorded` | Whether this attempt added a possibly untracked holder to `herdr-untracked-sessions.json` |
| `untracked_record_error` | Only when that record could not be written |
| `transcript_kind` | `"raw_pty_recording"` |
| `transcript_available` | `terminal.log` exists as a regular file when the metadata is written |
| `transcript_recorder_state` | `"recording"` / `"complete"` / `"incomplete"` / `"unknown"` (state file missing, unreadable, or invalid). The value when the metadata is written. `recording` means either still recording or stopped from outside before EOF (see Recorder state). A later prune or manual close does not rewrite this attempt's metadata |
| `transcript_truncated` | `false` for `recording` / `complete` (no known loss), `true` for `incomplete`, `null` for `unknown`. Omitted when no log exists |
| `transcript_error` | Only for `incomplete`: the errno name (e.g. `ENOSPC`); never transcript content |
| `transcript_revision` | Always `null` (the recorder has no revision concept). Omitted when no log exists |
| `transcript_bytes` | Size of `terminal.log` in bytes at metadata time. Omitted when no log exists |
| `provider_stall` | Issue 661, written on the verdict, shell-return, provider-stall and timeout paths: `{"resends": <continue sent by the runner>, "outcome": "none" \| "recovered_or_pending" \| "gave_up" \| "blocked_uncertain"}`. `gave_up` is the early exit; `blocked_uncertain` means a send of unknown outcome stopped further sends |

When the recorder state is `incomplete` or `unknown`, the abnormal-exit error detail adds
`; transcript may be incomplete (recorder state: <state>)`.

`pane-metadata.json` is a snapshot taken when it is written. For example, an attempt that passed
with `close_on_verdict = false` and left its pane open looks the same whether a later step pruned
the pane or a user closed it by hand: `close_on_verdict = false`, no `close_error`, step result
PASS, and state `recording`. If a later attempt's `kaji_agent_panes_pruned` lists that pane ID, the
pane was pruned. Without such evidence, treat who stopped the recorder, and why, as unknown.

### Launch kaji from Codex or Claude Code

Use repository skill `kaji-herdr-kaji-launch` from an agent already running inside Herdr. Claude and
Codex share the canonical instructions through `.claude/skills/kaji-herdr-kaji-launch` and the
`.agents/skills/kaji-herdr-kaji-launch` symlink. The skill loads the release-matched `herdr --skill`,
confirms with `herdr pane get "$HERDR_PANE_ID"` that the caller pane exists (on failure it stops
without any pane operation and reports the stale-ID cause and workarounds), splits from the explicit
caller pane, preserves cwd/focus, and runs kaji as an ordinary interactive
command. It never uses Claude Code `-p` / print mode or Herdr `agent start`, and leaves the kaji pane
open. Plugins remain an optional human launcher UX, not a core dependency.

### Session continuation

- **Claude**: fresh runs generate a UUID and pass it as `--session-id`; the same
  UUID is stored in session state. Resume steps pass the stored id to `--resume`.
- **Codex**: after a fresh run, the runner extracts `codex resume <uuid>` from
  `terminal.log`. If unavailable, it scans `CODEX_HOME/sessions/**/*.jsonl`, then
  `~/.codex/sessions/**/*.jsonl`, in descending mtime and adopts the UUID from a
  rollout file that contains the attempt's `prompt.txt` / `verdict.yaml` path.
  Resume steps launch `codex resume <uuid>`. There is no collection grace period: the verdict path
  reads `terminal.log` once and then falls back to the session store.
- **Antigravity**: no public session ID is collected. The result always carries
  `session_id=None`, and workflow `resume:` is rejected before launch.

#### Abnormal exit paths (timeout / pane-dead) (Issue #403)

An attempt that ends without a verdict still records a session ID in
`result.json` when one can be **verifiably** tied to that attempt (for diagnosis
and manual resume decisions; nothing is auto-resumed). The rules differ from the
verdict-detection path. Herdr's confirmed return to the shell uses the `pane-dead` row because the
launched agent process has ended even though the container pane remains available until
ownership-checked cleanup.

| Agent | Resume input | Path | Resolution |
|---|---|---|---|
| codex | none / present | timeout / pane-dead | Adopted only when exactly one session-store rollout matches. Zero / multiple / unreadable resolves to `null` (never falls back to the parent id) |
| claude | none | timeout | The runner-minted `--session-id` UUID |
| claude | none | pane-dead | `null` (a dead pane includes launch failure, so the UUID may name a session that never existed) |
| claude | present | timeout / pane-dead | The resume input id (`--resume` continues the same session) |
| antigravity | — | all | `null` |

- The codex scan is limited to `CODEX_HOME/sessions/**/*.jsonl` entries modified
  **at or after the `prompt.txt` mtime**, counting those whose body contains the
  attempt marker (the absolute `prompt.txt` / `verdict.yaml` paths). On a `resume:`
  step the parent rollout also contains the marker but stopped being updated
  before the attempt started, so it is excluded.
- Abnormal exit paths do not read `terminal.log` for the session ID (on timeout the Codex resume
  line has not been printed yet, and the transcript can be very large) and add no grace wait.
- Deciding whether a disappeared Codex pane was interrupted is separate from this table: it takes the
  UUID from the resume hint in `terminal.log` to find the rollout, and does not change the session ID
  in `result.json`. See
  [How an interruption is decided](./failure-recovery.md#how-an-interruption-is-decided-issue-770).
- The **verdict-detection path keeps its existing rule** (first match in
  descending mtime). Codex `resume` creates a new rollout that inherits history,
  so the same marker can legitimately match more than once; forcing uniqueness
  there would regress existing `resume:` steps with `MissingResumeSessionError`.

### Effort note (Codex)

Codex `reasoning.effort = minimal` conflicts with the current tool configuration
(`image_gen` / `web_search`), so the practical minimum is `low`. The runner /
wrapper pass effort through; choosing the minimum value is the responsibility of
workflow steps and manual verification.

## Manual verification procedure (real Herdr + real Claude / Codex / Antigravity)

> Automated tests cover the recorder on a real PTY and the launcher → recorder → wrapper chain with
> fake agents at Large (`large_local`), and the Herdr backend with a fake `herdr` CLI at Medium.
> Live connectivity with real Herdr and real `claude` / `codex` / `agy` is **intentionally not
> automated** because it needs a Herdr pane, agent authentication, and may incur API charges.
> Verify it manually as follows.

Run verification **inside a project worktree** and **inside a Herdr pane**. Do
not use `/tmp` or an attempt directory as cwd.

Verification models / effort (low-cost choices):

- Claude: `haiku` / `low`
- Codex: `gpt-5.4-mini` / `low`
- Antigravity: an available model / `low`

Procedure:

1. Start Herdr and open a pane (locally, under WSL2, or on a host reached over SSH).
2. Set `[execution] agent_runner = "interactive_terminal"` in
   `.kaji/config.local.toml` (or pass `kaji run ... --agent-runner interactive-terminal`).
3. Start a minimal workflow with `kaji run`, and confirm a pane opens on the
   right side of the origin pane and launches normal `claude`.
4. Confirm kaji advances to the next step after the agent publishes `verdict.yaml`
   (**Claude fresh**).
5. Confirm the resume step starts with the same session id (`--resume <uuid>`)
   (**Claude resume**).
6. Repeat for Codex: fresh publishes `verdict.yaml` (**Codex fresh**), then resume
   starts with `codex resume` (**Codex resume**).
7. Confirm panes close after verdict with `interactive_terminal_close_on_verdict = true`, and remain
   with `false` (`--no-interactive-terminal-close-on-verdict`).
8. Confirm `terminal.log` in the attempt directory contains the conversation (including
   alternate-screen output) and `pane-metadata.json` shows `transcript_kind = "raw_pty_recording"`.
9. With `--no-interactive-terminal-close-on-verdict`, run **three or more agent
   steps** consecutively and confirm kaji-managed panes in the right column stay
   at **at most two**. Also confirm manually created unrelated panes are not closed by mistake.

Record the Herdr and agent versions with the result.

## Troubleshooting

| Symptom | Cause / action |
|---------|----------------|
| `config error (...): execution.interactive_terminal_backend = 'tmux' is no longer supported` | The tmux backend was removed. Edit the named file (and check the other config file); see [Migrating from tmux](#migrating-from-tmux). CLI options cannot override it |
| `argument --interactive-terminal-backend: the tmux backend was removed` (exit 2) | Use `herdr`, or `--agent-runner headless` |
| Immediate exit with `CLI 'herdr' not found` | Install Herdr >= 0.8.2 or use the headless runner |
| Immediate exit with `must run inside Herdr` (`HerdrSessionRequiredError`) | Start kaji inside a Herdr pane, or set `agent_runner = "headless"`; external focused-session control is intentionally refused |
| `HERDR_PANE_ID is not set` | Restart the command in a normal Herdr pane so caller identity is explicit |
| ``Herdr could not find the caller pane HERDR_PANE_ID='<id>' (pane_not_found from `herdr pane current`)`` | `HERDR_PANE_ID` names a pane that no longer exists. It is usually stale, inherited from a long-lived process such as Codex's shared app-server daemon. No pane was created. Run kaji from a shell in a Herdr pane, use Codex started with `codex --no-daemon`, or pass `--agent-runner headless` |
| Warning `Herdr caller pane HERDR_PANE_ID='<id>' exists, but this kaji process does not run under that pane's shell` | The pane exists but is not the one kaji runs in (same stale-ID causes). The run continues and the agent pane opens next to that pane; managed-pane pruning also uses it as the origin. Stop the run if this is not intended and use the workarounds above |
| `transcript may be incomplete (recorder state: ...)` | The recorder could not write part of `terminal.log` (`incomplete`, see `transcript_error`, e.g. disk full) or its state could not be confirmed (`unknown`). The agent run itself is unaffected |
| Step times out | The agent did not publish `verdict.yaml`. Check whether `kaji verdict publish` ran and its exit code (1: invalid fields, fix and rerun; 2: contract missing/already published; 3: I/O error) |
| `Herdr pane returned to its shell before writing verdict.yaml` | Agent launch failed or the agent exited early. The error carries a normalized summary of the failure line from the end of `terminal.log` (`last error line: ...`, or `last output line: ...` when no error-shaped line is found; the wrapper banner is skipped). Read the full tail in `terminal_diagnostic.clean_tail` of `pane-metadata.json` or in `terminal.log` |
| `Herdr agent pane disappeared after the agent was interrupted, before writing verdict.yaml` | The agent pane disappeared after the agent was interrupted (the shell in the agent pane exited, or the pane was closed). The last turn in the Codex rollout, or the end of `terminal.log` when no rollout can be used, shows the interruption, and no failure appears after it ([conditions](./failure-recovery.md#how-an-interruption-is-decided-issue-770)). The cause is `agent_pane_interrupted` and no incident is recorded. To redo the step, `kaji recover --retry-failed-step` restarts it. To stop a step by hand, press Ctrl-C in the pane running kaji; that keeps the pane and `pane-metadata.json` |
| `Herdr agent pane disappeared before writing verdict.yaml (pane_not_found confirmed by pane get)` | The agent pane disappeared before the verdict, and an interruption could not be confirmed ([conditions](./failure-recovery.md#how-an-interruption-is-decided-issue-770)). Check `terminal_diagnostic` in `pane-metadata.json` and the tail of `terminal.log` (when `terminal.log` cannot be read, `terminal_diagnostic_error` holds the errno name instead of `terminal_diagnostic`). Recorded as a `dispatch_failure` incident |
| No color | The wrapper unsets `NO_COLOR` and sets `COLORTERM=truecolor`; also check terminal color support and agent-side settings |
| `Herdr pane <id> may still have provider session <S> open ...` (resume step fails before a pane is created) | A pane kaji cannot close safely (another kaji origin, changed ownership, or a failed close) still has the resume session open. Inspect it, close it with `herdr pane close <id>`, and rerun the step. When the message names `herdr-untracked-sessions.json`, the record is removed automatically on the next check once the pane is gone; do not edit the file by hand. A malformed record fails loud: fix or delete it after checking that no listed pane is alive |
| Codex resume does not work | No resume line in `terminal.log`, and session-store fallback did not match markers. Check `CODEX_HOME` |
| CLI stops at trust / permission confirmation | cwd is outside the project (`/tmp`, etc.). Pin workdir to the project worktree |
