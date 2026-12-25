# Workflow guide

[日本語版](workflow_guide.ja.md)

Criteria for choosing a workflow, and pointers to each workflow.
For an overview of the workflows as a whole, see [workflow_overview.md](workflow_overview.md).

## Workflows for normal operation

Workflow YAML files fall into 2 groups by ownership. The source of truth for the contract is
[workflow-authoring.md](workflow-authoring.md) § File layout.

### official (provided, updated, and tested by kaji)

| File | provider | Purpose |
|----------|----------|------|
| `.kaji/wf/official/dev.yaml` | github | Standard dev workflow (design → implementation → review → PR → review-poll → close) |
| `.kaji/wf/official/docs.yaml` | github | docs-only workflow |
| `.kaji/wf/official/incident.yaml` | github | Failure triage layer 2 (started by hand, investigation only; § Layer 2: investigation and proposals). Not part of normal operation |

### custom (specific to this repository, managed by the user)

Not covered by kaji's pytest regression tests. Only the L1/L2/L3 static validation of `make validate-workflows` applies.

| File | provider | Purpose |
|----------|----------|------|
| `.kaji/wf/custom/dev/dev-small.yaml` | github | Lightweight dev workflow for small fixes whose design decisions are already made (on trial; § dev-small) |
| `.kaji/wf/custom/operations/starter-sync.yaml` | github | Managed starter sync (`update-starter` → `review-starter-update` → `release-starter`). Not part of normal operation (started by hand) |

- The `name:` of each YAML matches the file name without `.yaml`.

### Profiles (who runs each step)

Agent steps declare a `tier` (`create-strong` / `create-standard` / `check-strong` / `check-standard` /
`routine`), and the profiles in `.kaji/config.toml` map tiers to agent / model / effort (Issue #612,
[configuration.md § `[profiles]`](../reference/configuration.md)). The former value-only variants are profiles now:

| Profile | Replaces | Use |
|---------|----------|-----|
| `default` | (standard) | Create with Claude, check with Codex |
| `claude-only` | – | Without Codex |
| `codex-only` | `docs-thorough-codex` | Without Claude |
| `thorough` | `dev-thorough` | Code changes you want to proceed with carefully |
| `thorough-swapped` | `dev-thorough-codex` | Thorough, create with Codex and check with Claude |
| `swapped` | `docs-codex` | Create with Codex, check with Claude |

Select one with `kaji run <workflow> <issue> --profile <name>` or `[execution] profile = "<name>"` in
`.kaji/config.local.toml`. In a series, write `profile:` on a member to choose it per Issue (Issue #638; see
§ Sequential series of multiple Issues). `kaji validate --show-resolved` prints the resolved agent / model / effort
of every step.

## Workflow selection table

| Kind of work | workflow |
|----------|----------|
| Feature additions, bug fixes, refactoring | `official/dev.yaml` |
| Code changes you want to proceed with carefully | `official/dev.yaml` with `--profile thorough` (§ Profiles) |
| Small fixes whose design decisions are already made (explicit choice) | `custom/dev/dev-small.yaml` (custom variant on trial; § dev-small applicability conditions) |
| Improving skill files | `official/dev.yaml` |
| Documentation fixes only | `official/docs.yaml` |
| Only converging the review of an existing PR | `official/dev.yaml --from review-poll [--before close]` |

For cases where the choice is unclear, see the decision table in [workflow_overview.md](workflow_overview.md).

## Final policy check before a workflow starts (`/kaji-issue-policy-check`; Issue #768)

An optional skill that a human starts explicitly in a Herdr pane. The author's session goes back and forth, at most
3 rounds, with a new reviewer session in the next pane, writes what was agreed into the Issue, and reports
"Ready to run", "Fix first", or "Reconsider". It does not start the workflow. The reviewer can be the same kind of agent
as the author; only the session has to be independent.

```text
/kaji-issue-create → (/kaji-grill-me or /show-and-grill) → (/kaji-issue-policy-check) → workflow (from review-ready)
```

- **Use it** for an Issue whose policy has real alternatives, that contains a change that is hard to reverse, or that
  spans several steps or skills.
- **Do not use it** for a typo or link fix, for a small fix with only one possible policy, or for an Issue whose work has
  started.

| Step | What it does |
|------|--------------|
| `/kaji-grill-me`, `/show-and-grill` (optional) | Asks the human in order to decide the policy |
| `/kaji-issue-policy-check` (optional) | Questions whether the decided policy is right |
| `/kaji-issue-review-ready` (required) | Checks that the body is written well enough to start |

Procedure: [kaji-issue-policy-check](../../.claude/skills/kaji-issue-policy-check/SKILL.md). It is not shipped in the
kaji package.

## Sequential series of multiple Issues

To advance multiple Issues in a fixed order, one at a time after the previous one completes, use the higher-level
series runner without changing the single-Issue workflow. Put the definition in `.kaji/series/<id>.yaml`.

```yaml
id: maintenance-2026-07
strategy: sequential
members:
  - issue: 310
    workflow: .kaji/wf/official/dev.yaml
  - issue: 311
    workflow: .kaji/wf/official/docs.yaml
  - issue: 312
    workflow: .kaji/wf/official/dev.yaml
    profile: thorough   # optional (Issue #638)
on_failure: stop
```

```bash
kaji validate-series .kaji/series/maintenance-2026-07.yaml
kaji run-series .kaji/series/maintenance-2026-07.yaml --dry-run
kaji run-series .kaji/series/maintenance-2026-07.yaml
kaji run-series .kaji/series/maintenance-2026-07.yaml --resume
```

`parent_issue` is optional traceability information and does not change the execution semantics. Members are started
in YAML order, and the runner moves on to the next one only when the child `kaji run` exits 0 and the GitHub Issue is
`closed/completed`. A failure, a mismatched close reason, or a rollback of the external state stops the series without
starting the following members.

A member's optional `profile` chooses the profile of that member's child `kaji run` (Issue #638). At start, the
series decides every member's profile name in the order member `profile` > `[execution] profile` of
`config.local.toml` > that of `config.toml` > `default`, records it in its state, and always passes it to the child
with `--profile` (nothing is passed when no profile is defined). Changing `config.local.toml` after the start does
not change the members that have not started yet. `--resume` uses the name the original run recorded
(`profile.json`) for a failed / interrupted member, and otherwise the name recorded at start. `validate-series` and
`--dry-run` print each member's profile and where it came from (`member` / `recorded` / `inherited` /
`current: <source>`).

`--resume` resumes a failed / interrupted member from the failed step, not from the first step
(Issue #540). Before resuming, it passes the same safety gates as `kaji recover --retry-failed-step`; if they refuse,
it stops without starting the member and leaves `gates=<name>` in `stop_reason`. A member that became
`closed/completed` outside the series counts as complete, and the runner moves on to the next one. To check the state, use `kaji status --series <id>`
([Run Status](../cli-guides/run-status.ja.md)).

`validate-series` and `--dry-run` read every member workflow that the current plan references and fully validate
L1 (parse/schema) / L2 (step and cycle reference consistency) / L3 (skill metadata).
A normal run also re-runs the same validation at start and does not trust a past successful dry-run. If even one
member is invalid, it stops without creating a member subprocess, series state, or lock. `--dry-run` has no side
effects on the provider API, Issues, artifacts, state, locks, or member workflow execution.

Use `/kaji-series-create` to create a definition. The skill uniquely selects the standard `dev.yaml` / `docs.yaml` from the
Issue's single `type:` label and the `description` of each workflow, and adopts another workflow only when there is a
per-member `--workflow` override. A profile such as `thorough` is not a workflow: it is written as the member's
`profile` from `--workflow <issue>=<path>:<profile>`. After generating, it runs validation and the dry-run,
and does not start the real run.

### Starting with monitoring (`/kaji-run-watched`, `/kaji-watch-triage`; Issue #543)

In a repo that declares `[watch]`, when the maintainer asks in a Herdr pane to "run #101, #102 in series with dev",
`/kaji-run-watched` uses a deterministic script (`run_watched plan` / `execute`) to generate and validate the series YAML,
commit / push it to main, add `state:planned`, start `kaji run-series` in the `kaji-series-<id>` tab, and run
`kaji watch start`. When `kaji watch` detects a stop (`aborted` / `pane_idle` / `log_stall`), `/kaji-watch-triage` starts in
the `watch-triage-<issue>` tab. The 5 defined kinds of stop (transient errors, usage limits, dialogs inside the repo,
questions of classes 1 and 2, and failures caused by the environment; Issue #545) are recovered without approval, within
limits; anything else is reported to the Issue with its cause and handed to the maintainer. Recovery outside the list is
done only after the maintainer approves it. Details: [docs/cli-guides/watch.md](../cli-guides/watch.md)

### Sweeping follow-ups and incidents (`/kaji-maintainer-sweep`; Issue #546)

The maintainer starts `/kaji-maintainer-sweep` by hand, outside a workflow. A deterministic script
(`python -m kaji_harness.scripts.maintainer_sweep collect` / `table` / `apply`) collects every open follow-up Issue
(the `<!-- kaji-follow-up-parent: ... -->` marker) and every open incident Issue (`[incident].kind_label`), decides
`## When it can be checked` ([workflow_completion_criteria.md § Check timing formats](./workflow_completion_criteria.md#check-timing-formats)),
and validates the judgements. The skill reads only the follow-ups whose time has come and judges them by reading
(it never investigates incidents; it proposes `/kaji-incident-cycle`, a close with grounds, or a consolidation).
The maintainer sees one table with the op list and every comment body, and approves it once. Only then `apply`
writes in a fixed order (evidence comment → item checks → close → `state:done` in a `[watch]` repo; for incidents,
grounds comment → label change → close, or target comment → close as not planned), checks `updated_at` and the
body hash right before writing, and records each op so that a stopped run resumes only the remaining ops.
There is no way to write without approval. Checks that need a real run are listed as human tasks; the next sweep
reads the maintainer's evidence comment.

### Onboarding an existing repository (`/kaji-onboard`, `INSTALL.md`; Issue #672)

For repositories that adopt kaji, not for kaji's own development. A developer asks an AI agent to follow the root
[INSTALL.md](../../INSTALL.md): a read-only survey, `uv tool install kaji`, `kaji init`, `kaji doctor`, a procedure
gate, commit and push, the first Issue, and the first `kaji run`, with the developer's approval before every external
change. Only when the repository's `test` / `commit` procedures cannot be read from `AGENTS.md` (or `CLAUDE.md`), the
agent recommends `/kaji-onboard`, a bundled skill started by hand outside a workflow. It classifies the four categories
of [project-procedures.md](../../.claude/skills/_shared/project-procedures.md), proposes the smallest `AGENTS.md`
lines with sources and diffs, writes only approved changes, and never commits. If `test` or `commit` stays unresolved,
INSTALL.md stops before the commit, the Issue, and the first run. Details:
[adopting-kaji.md § Adopting kaji with an AI agent](../guides/adopting-kaji.md#adopting-kaji-with-an-ai-agent)

## provider × workflow mapping table

The provider type that each builtin workflow requires. When `kaji run` starts, it is matched against
`config.provider.type`, and a mismatch fails fast with exit 2.

| Workflow | Ownership | `requires_provider` | Last step | Notes |
|----------|----------|---------------------|-----------|------|
| `official/dev.yaml` | official | `github` | `kaji-issue-close` | Forge required. Includes review-poll → close |
| `official/docs.yaml` | official | `github` | `kaji-issue-close` | Forge required. docs-only |
| `official/incident.yaml` | official | `github` | `report` | Failure triage layer 2, not normal operation (started by hand). Investigation → review → fix → verification → final proposal. Ends in a "proposal" and has no close step (§ Layer 2: investigation and proposals) |
| `custom/dev/dev-small.yaml` | custom | `github` | `kaji-issue-close` | Forge required. For small fixes whose design decisions are already made (on trial). Not covered by kaji's pytest regression tests |
| `custom/operations/starter-sync.yaml` | custom | `github` | `release-starter` | Managed starter sync, not normal operation (started by hand). Ends in publish and has no close step. Not covered by kaji's pytest regression tests |

Adding `requires_provider` to custom workflows is recommended (see [workflow-authoring.md](workflow-authoring.md)
§ `requires_provider`).

## Post-PR-review phase (starting midway)

The official `dev` / `docs` and the custom `dev-small` include the review axis (the `review-poll` step +
the PR review cycle: `entry: review-poll` / `loop: [pr-fix, pr-verify]` /
`max_iterations: 3` / `on_exhaust: ABORT`; in `dev-small` the cycle is named `small-pr-review`). When you want to run only
the PR review convergence, do not add a dedicated workflow; start `official/dev.yaml` midway with `--from review-poll`.
The sequence of steps from review onward is the same in all of these, so canonically you can just use
`official/dev.yaml`.

| Purpose | Command | close runs |
|------|---------|-----------|
| Only the review → fix → verify loop (stops before close) | `kaji run .kaji/wf/official/dev.yaml <id> --from review-poll --before close` | ❌ (manual `/kaji-issue-close`) |
| Fully automatic from review to close | `kaji run .kaji/wf/official/dev.yaml <id> --from review-poll` | ✅ (automatic) |
| Stop at PR creation (do not enter review) | `kaji run .kaji/wf/official/dev.yaml <id> --before review-poll` | ❌ |
| `/kaji-review-cycle <id>` | Slash command wrapper that runs the review → fix → verify loop with one command (internally starts `dev.yaml --from review-poll --before close`). After it ends, it prints guidance to run `/kaji-issue-close` | ❌ (manual) |

> **review-poll prerequisites**: `official/dev.yaml` / `official/docs.yaml` and the custom dev-small are designed on the assumption of a GitHub environment where the auto-review of `chatgpt-codex-connector[bot]` (id `199175422`) runs. `requires_provider: github` is fixed. When the auto-review does not run because of insufficient credits or similar, `review-poll` returns `BACK_FALLBACK` after `NO_REACTION_TIMEOUT_SEC` (60s) and falls back to the existing `kaji-review` skill (active review by a codex agent). review-poll returns `PASS` only for the combination of completion for the current head shown by the bot's review summary comment (`completed` with no findings in `codex-review-state:v1`) and a subsequent `+1`; a `+1` alone is not an approval. A `security_review` that the bot has returned since 2026-11 with `completed` and `has_any_findings: null` is accepted as having no findings only when it is for the head and there is neither an unresolved head bot thread nor an Issue comment other than the bot's summary (Issue #557); any other null becomes `BACK_FALLBACK`. When a state exists but cannot be parsed, it returns `BACK_FALLBACK` without waiting. If the `code_review` / `security_review` for the current head (full SHA match) is `failed` (the bot could not complete the review), it returns `BACK_FALLBACK` without waiting even if `eyes` remains (`RETRY` for `completed` with findings takes precedence; Issue #572). A summary with no state does not lead to PASS / RETRY; it becomes `BACK_FALLBACK` (60s) or `ABORT` (1800s after `eyes` is observed) through the existing timeouts. On `PASS`, it saves structured evidence `review-poll-evidence.json` holding the PR number, the 40-character head SHA, and the IDs of the approval signals in the step attempt, and `kaji-issue-close` checks it against the current PR and then merges with `--match-head-commit`. For details, see [`.claude/skills/kaji-review-poll/SKILL.md`](../../.claude/skills/kaji-review-poll/SKILL.md) and [`.claude/skills/kaji-issue-close/SKILL.md`](../../.claude/skills/kaji-issue-close/SKILL.md).

## Starting midway, stopping midway, single-step runs (`--from` / `--before` / `--step` / `--reset-cycle`)

Starting midway, stopping midway, and single-step runs are done with `kaji run` flags, without adding dedicated workflow YAML files.

```bash
# Normal operation (GitHub)
kaji run .kaji/wf/official/dev.yaml 247              # standard dev
kaji run .kaji/wf/official/dev.yaml 247 --profile thorough   # thorough version
kaji run .kaji/wf/custom/dev/dev-small.yaml 247        # small fix with design decisions already made (on trial; § dev-small)
kaji run .kaji/wf/official/docs.yaml 247             # docs-only

# Starting midway, stopping midway, single-step runs
kaji run .kaji/wf/official/dev.yaml 247 --from review-poll               # from PR review to close (equivalent to the old review-close)
kaji run .kaji/wf/official/dev.yaml 247 --from review-poll --before close # PR review loop only, stops before close (equivalent to the old kaji-review-cycle)
kaji run .kaji/wf/official/dev.yaml 247 --step review-code               # single-step run
kaji run .kaji/wf/official/dev.yaml 247 --before review-poll             # stop at PR creation
```

For the semantics of `--from` / `--step` / `--before`, see
[workflow-authoring.md § Run commands](workflow-authoring.md).

### Recovering from cycle exhaust (`on_exhaust: ABORT`) (Issue #189)

When a cycle reaches `max_iterations`, for example because the AI reviewer returns RETRY 3 times in a row,
the run stops with `on_exhaust: ABORT`. Because `cycle_counts` is persisted in `session-state.json`,
re-running with only `--from` makes the same cycle exhaust again immediately
(the problem was that there was no way to recover without editing `session-state.json` by hand).

After fixing the Issue body or the design document, combine `--from <step in the cycle>` with `--reset-cycle`
to reset only that cycle's iteration count to `0` and resume:

```bash
# After the ready-review cycle exhausts, fix the Issue body and then resume
kaji run .kaji/wf/official/dev.yaml 184 --from review-ready --reset-cycle
```

`--reset-cycle` requires `--from` as its companion (specifying it alone is an error). If the `--from`
step does not belong to a cycle (a linear step), that is also treated as misuse and is an error. For the detailed semantics, see
[workflow-authoring.md § `--reset-cycle` semantics](workflow-authoring.md).

## Failure triage and auto recovery (Issue #288)

When `kaji run` ends with `ERROR`, or with an `ABORT` that is subject to triage, **failure triage** runs: it
classifies the cause mechanically based on the run artifacts and pins down the evidence. Failure handling has 2 layers.

| Layer | Target | Time scale | Behavior |
|----|------|-------------|------|
| attempt retry | Transient CLI failure within 1 step dispatch | Tens of seconds to a few minutes | `execute_cli()` retries in-process up to 3 times |
| run recovery | `ERROR` / triage-target `ABORT` termination of the workflow process | Fixed 10-minute wait + new `kaji run` | The handler in this section. **Only once per recovery chain** |

### What triage leaves behind

- Issue comment: a machine-generated triage report (cause, evidence, next action; no LLM is used)
- `runs/<run_id>/recovery.json`: the decision result (`decision` / `classification` / `resume_command`, etc.)
- `run.log`: `failure_event` / `recovery_decision` / `recovery_scheduled` / `recovery_attempt_start` / `recovery_attempt_end`
- stderr: a few summary lines right after the existing `Error:` / `Workflow aborted:` output

Triage is enabled by default (`[execution] failure_triage = true`). It only leaves evidence and performs no destructive
operations. Disable it with `--no-failure-triage`.

### Layer 1: incident detection and aggregation (Issue #304)

**Right after** the triage comment is posted, layer 1 runs: it matches the same failure by an "identity signature"
and aggregates it into an incident issue (pure code only, no LLM, fail-open). Whereas triage leaves "the evidence of
one failure", layer 1 is the layer that "bundles recurrences of the same fault into one issue and counts them automatically".

- **Identity signature** = `(failure_cause, exception_type, normalized error fingerprint)`. Occurrence-specific values
  such as run_id / timestamps / absolute paths / issue references / variable tails (after `Last N chars:`) are removed
  by normalization, and identifying numbers such as HTTP status / exit code / errno are kept by an allowlist. The
  fingerprint hash is generated from the text **after redaction** (so secrets do not leak through the marker).
- **Matching and filing** (GitHub provider):
  It searches all issues with the kind-key label (`[incident] kind_label`; default `kaji:incident`), strictly parses the identity marker, and looks for an equal signature.
  - open match → append an occurrence comment (count +1)
  - closed match with the transient label (`transient_label`; default `kaji:incident:cause:transient`) → append an occurrence without reopening
  - closed match without the transient label → file a new incident and link it to the previous issue
  - no match → file a new issue with the kind key + initial status label (`initial_status_label`; default `kaji:incident:investigating`) and post the first occurrence comment
- **The recurrence count** is not held as a mutable counter; it is derived from the **number of unique `run_id`s**
  among the occurrence markers in all comments of the issue. Even if comments from the same run are posted twice in the
  crash window (remote post succeeded → interrupted before saving locally), the count is not corrupted
  (at-least-once + dedupe at read time).
- **Immediate close for transient**: when a child run of `--auto-recover` reaches `COMPLETE` (self-recovery) and the
  incident was filed by this run, it adds the transient label (`transient_label`) and closes the incident immediately.
- **fail-open**: failures in filing or matching never change the triage comment generation, the recovery decision, or
  the exit code. Even on failure, a local record remains in `<artifacts_dir>/incidents/occurrences.jsonl`, and it is
  recovered naturally by backfill on the next failure with the same signature.
- **Disabling**: layer 1 is an internal step of failure triage, and `--no-failure-triage`
  (`[execution] failure_triage = false`) disables it together with triage. "Record every failure without exception" is
  the contract for failures where triage is enabled.
- **Not recorded** (Issue #322 / #403 / #405 / #579): failures classified as `user_precondition_error` /
  `user_interrupted` / `agent_pane_interrupted` / `agent_declared_abort` / `cycle_exhausted` are not recorded as
  incidents (no new filing, no occurrence comment, no append to `incidents/occurrences.jsonl`).
  The triage comment, run artifacts, and console error output stay as before, and the fact and reason of the
  suppression can be audited through the `incident_suppressed` event in `run.log`. The 5 cases are: "an interactive
  terminal runner was started from outside a Herdr session" (`HerdrSessionRequiredError`; `TmuxSessionRequiredError`
  left in the artifacts of past tmux runs is classified the same way), "the user interrupted the run with Ctrl-C"
  (`failure_event.kind = "interrupted"`), "the agent returned a proper ABORT verdict"
  (`failure_event.kind = "agent_abort"`), "a cycle reached `max_iterations`"
  (`failure_event.kind = "cycle_exhausted"`), and "the Herdr agent pane disappeared after the agent was interrupted"
  (`failure_event.exception_type = "AgentPaneInterruptedError"`; manual resume is not refused).
  The first 2 and the last 1 are terminations with known causes that need no investigation; `agent_declared_abort` /
  `cycle_exhausted` are normal terminations by contract, and because they carry no exception, their identity signature
  degenerates to a per-cause constant (without the exclusion, unrelated safe stops would be wrongly aggregated into 1 incident).
  Herdr not installed, an insufficient Herdr version, and other `CLINotFoundError`s are still recorded as incidents as before.
- For the meaning of the 2 label axes and the intended transitions, see [incident-labels.md](./incident-labels.md).

### Layer 2: investigation and proposals (Issue #305)

Layer 2 takes the incident issue filed by layer 1 as input and runs a review convergence cycle of
**root-cause investigation → review → fix → verification → final proposal**. Whereas layer 1 is pure code only (no
LLM), layer 2 provides the added value of an LLM (readable summary, pointing out semantic similarity, consolidation
proposals). It is **started by hand with a human gate**; there is no automatic start or automatic promotion
(because the "conditions for moving to automation" of EPIC #303 are not yet resolved).

- **Starting**: `/kaji-incident-cycle <incident_issue_id>` (slash wrapper) or
  `kaji run .kaji/wf/official/incident.yaml <incident_issue_id>`. `requires_provider: github`.
- **workflow**: `.kaji/wf/official/incident.yaml`. The step layout is investigate (investigation and proposal role, opus) →
  review (execution-based reviewer role; Codex, using a different model from the proposal role. Because Codex
  cannot start subagents, it runs on route B of `kaji-incident-review` (main-session self-review)) → cycle `incident-review`
  (`loop: [fix, verify]` / `max_iterations: 3` / `on_exhaust: ABORT`) → report (final proposal).
- **The investigation conclusion and the review verdict are separate axes** (#303 decision D): the investigation
  conclusion has 6 values: `internal-bug` / `upstream` / `environment` / `transient` / `duplicate` / `INCONCLUSIVE`.
  The review verdict (`PASS` / `RETRY` / `ABORT`) judges only the quality of the investigation. When the evidence is
  insufficient, it does not force a conclusion but returns `INCONCLUSIVE` (rejected hypotheses + missing evidence), and
  if the write-up is sufficient the review verdict can be PASS.
- **The acceptance criterion is proof** (#303 decision A): a definite conclusion requires an actual reproduction or a
  citation of the actual fault log. The reviewer role is given the duty to try refutation + independent verification of
  primary sources (re-reading logs, re-running reproductions, independent searches), and write-type `gh` operations,
  push, and issue operations are forbidden at the instruction level (mechanical enforcement is out of scope).
- **Every termination is a "proposal"**: **humans carry out** label transitions, closing, turning into a bug issue,
  and consolidation. For the disposition menu from conclusion → recommended labels and follow-up actions, see
  [incident-labels.md](./incident-labels.md) § Investigation flow and disposition decisions (layer 2).
- **Recovering from cycle exhaust**: when the review cycle ABORTs on reaching `max_iterations` (3), a human checks the
  artifact and then resumes with `kaji run .kaji/wf/official/incident.yaml <id> --from review --reset-cycle`.
- Skills: `kaji-incident-investigate` / `kaji-incident-review` / `kaji-incident-fix` / `kaji-incident-verify` /
  `kaji-incident-report` / `kaji-incident-cycle`, and the execution-based reviewer agent `kaji-incident-reviewer`.

### Auto recovery (opt-in)

Auto recovery is disabled by default (`[execution] auto_recover = false`). When enabled with `--auto-recover`, it
starts a **child run only once, after a fixed 10-minute wait**, and only when `decision: resume`.

```bash
kaji run .kaji/wf/official/dev.yaml 288                 # triage only (default)
kaji run .kaji/wf/official/dev.yaml 288 --auto-recover  # if recoverable, auto-resume only once after 10 minutes
```

- **The budget is 1 per recovery chain**. Even if the child run created by auto recovery fails again,
  "it is a different run_id, so once more" does not hold (decided mechanically by whether `recovery-chain.json` exists).
  An independent run started by hand becomes the root of a new chain, and the budget is restored.
- **Why the 10-minute wait**: resuming immediately after attempt retry has already given up, backoff included, tends to
  hit the same API / agent fault and consume the only budget. The triage comment is posted **before** the wait starts,
  and `resume_scheduled_at` leaves the scheduled resume time on the Issue.
- **With concurrent runs, the newer run always wins**. Right before starting the child, it rescans `runs/`, and if
  there is a run dir newer than its own run, it cancels the start and updates to `decision: cancelled_newer_run_detected`
  (the race of a few hundred ms in which a manual run cuts in between the recheck and the start is a known, accepted
  risk. The child side also treats the state of the same Issue as append-only, so nothing is destroyed).
- If interrupted (SIGINT) during the wait, it stops with `decision: cancelled_interrupted`.

### Cases without auto recovery

In the following cases it does not resume; it leaves the next action in the triage comment and stops.

- A proper `ABORT` verdict (a safe stop by the agent, a request for manual confirmation) → `comment_only`
- cycle exhaust → `not_resumable`. `--reset-cycle` is **not added automatically** (automatically releasing a safety
  valve would effectively bypass the limit on retries, so it is only presented as a candidate next action for a human)
- Defects in config / workflow definition / workdir / resume session → `not_resumable`
- Missing worktree / branch mismatch / provider resolution failure / signs of auth, secret, or permission problems /
  side-effect skills (`kaji-issue-start` / `kaji-i-pr` / `kaji-issue-close`; steps that run these are covered regardless of the
  step ID, and always become `not_resumable`, taking precedence over the cause classification and the `auto_recover`
  setting) → `not_resumable`
  (if it stopped at `start`, re-run `kaji issue start <issue_id>` in the main checkout. It verifies and reuses the
  worktree at the expected path / branch and does not duplicate the same start report as the NOTE. After it completes,
  resume by hand from the following step. Issue #569)
- A chain that has already been auto-resumed → `exhausted`
- A deterministic contradiction between the artifacts and runner events → `bug_issue_created` (files an Issue with `type:bug`)
- It also does not auto-resume when posting the triage comment fails (because the handler could not complete the required operations)

When a `resume:` step fails, it does not take over the faulty session but **rolls back to the step that created the
session** and resumes from there (`discarded_resume_session: true`).

### Manual triage from failure artifacts (`kaji recover`)

```bash
kaji recover .kaji/wf/official/dev.yaml 288                      # re-run triage on the latest run
kaji recover .kaji/wf/official/dev.yaml 288 --run-id 260710120000
```

If the target run has no `workflow_end` (status `ERROR` / `ABORT`), it stops with exit 2 to avoid wrongly interfering
with a run in progress. Once triage completes, it exits 0 regardless of the decision.

For details of the CLI specification, see [Failure Triage / Recovery CLI](../cli-guides/failure-recovery.ja.md).

## runner backend (headless / interactive-terminal)

Whether an agent step is started as a headless CLI or as an interactive CLI in a Herdr pane is chosen
**not in the workflow YAML but by `[execution].agent_runner` in the repository config**.
The workflow YAML does not fix the runner backend.

- Normal operation: choose with `[execution].agent_runner` in the repository config. In the config TOML, use the
  underscore form `agent_runner = "interactive_terminal"`.
- Temporary override: `kaji run ... --agent-runner interactive-terminal` overrides it for that run only.
  The CLI override uses the hyphen form (`headless` / `interactive-terminal`).
- `claude -p` is an implementation detail of the headless runner and is not part of the workflow selection criteria.

```bash
# config TOML (normal operation / permanent setting)
#   [execution]
#   agent_runner = "interactive_terminal"   # underscore

# CLI override (temporary override for this run only)
kaji run .kaji/wf/official/dev.yaml 247 --agent-runner interactive-terminal   # hyphen
kaji run .kaji/wf/official/dev.yaml 247 --agent-runner headless
```

For details, see the [Interactive Terminal Runner guide](../cli-guides/interactive-terminal-runner.md).

## dev (official)

The workflow for Issues that involve code changes. Design → design review → deterministic baseline → implementation → code review →
final check → PR → review-poll → close. To proceed carefully, run it with the `thorough` profile
(§ Profiles; formerly the custom `dev-thorough.yaml`).
For the `BACK` family that the final check (`kaji-i-dev-final-check` / `kaji-i-doc-final-check`) uses to send back to an earlier
phase, from the 2nd time on the reason is limited to the 3 in [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md) § 6 (unmet completion criteria, findings from the previous round that are not closed, regressions caused by the latest fix). The final-check's own `RETRY` is not counted.
For the assignment of each step, see [§ Model assignment rules](#model-assignment-rules).

`official/dev.yaml` (with any profile)
runs the shared
`kaji-baseline-precheck` script step once, right after the design is approved. For the artifact and the known-failure policy, see
[baseline-check.md](baseline-check.md).

Right before the `implement → review-code` hand-off, the session that did the work runs a **pre-handoff review** (comparison of the design document's items with the implementation and tests). The design document is judged by `review-design`. For details, see [development_workflow.md § Pre-Handoff Review](development_workflow.md#pre-handoff-review).

Details: [development_workflow.md](development_workflow.md)

## dev-small (custom, on trial)

`custom/dev/dev-small.yaml` is a lightweight dev workflow that advances small fixes, whose expected behavior and fix
scope are settled in the Issue and that leave no major design decisions, in 2 phases: "policy check, implementation,
and verification" and "independent review and final check".
The person starting it chooses it explicitly (it is not subject to automatic selection in series or automatic switching).
It is a trial specific to this repository, not covered by kaji's pytest regression tests, and not published in the starter.

```text
review-ready → start → prepare → baseline (script step) → change → review-change → pr → review-poll → close
                                            fix loop: review-change ─RETRY→ fix-change → verify-change ─RETRY→ fix-change
```

| step | skill | Role |
|------|-------|------|
| `prepare` | `kaji-worktree-prepare` | Runs the repository's `worktree` procedure before the agentless baseline ([project-procedures.md § Worktree preparation](../../.claude/skills/_shared/project-procedures.md#worktree-preparation)). Not defined → records `worktree: not defined` and PASS; a failing command or a dirty worktree after it → ABORT |
| `change` / `fix-change` | `kaji-issue-small-change-execute` | Short policy → baseline scope evaluation → implementation, tests, docs → diff check → required verification before commit → commit → report |
| `review-change` / `verify-change` | `kaji-issue-small-change-review` | In a context separate from the implementation session, checks the actual diff against the acceptance conditions, runs quality verification itself, updates completion criteria to `[x]`, checks PR prerequisites, and decides |

- It has no separate phases for a design document, design review, Pre-Handoff Review, or final-check. The source of
  truth for requirements is the Issue body and the decisions made by humans; no design document is required. The policy
  is recorded in the report before the change, but this is not a phase that waits for approval.
- Readiness, worktree, baseline, independent review, PR review, and close are kept. On the normal success path, agents
  are started 7 times (9 times for `official/dev.yaml`). The difference in the number of starts is not to be taken as a token reduction rate.
- The only condition for independent review is "do not review in the same context as the session that implemented",
  and the review steps are started in separate sessions without `resume:`. A different agent / model is not a condition.
- Scope mixing and the auto-close rules have no separate step; they are viewpoints of `review-change`.
- The baseline is measured once right after start and prepare ([baseline-check.md](baseline-check.md)). `change` passes the
  target paths fixed before editing, and `review-change` passes the paths of the actual diff, to `--evaluate --scope`,
  and the existing stop criteria apply.
  Both the pre-commit side (`change` / `fix-change`) and the review side (`review-change` / `verify-change`) run quality verification:
  for `clean`, `make check`; for `known_failures`, all non-pytest gates PASS and `--compare` gives `verdict: ok` and `regressions: []`.
- The completion criteria checkboxes are set to `[x]` only for confirmed items, when `review-change` / `verify-change` PASS.
  `### Post-workflow checks` is left as the target of the follow-up transfer by `kaji-issue-close`.
- PR creation, PR review, and close use the same `kaji-i-pr` / `kaji-review-poll` (fallback `kaji-review`) / `kaji-pr-fix` / `kaji-pr-verify` /
  `kaji-issue-close` as the standard dev. Only when there is a dev-small review PASS marker does `kaji-review` evaluate against the
  Issue's decisions and completion criteria instead of a design document.

### dev-small applicability conditions

The choice is made not by the number of lines or files in the diff but by the size of the design decisions that remain. A change that meets all of the following is a candidate.

- The expected behavior, the target, and the acceptance conditions are clear in the Issue
- No major design decisions remain (it does not involve decisions on public compatibility, permission boundaries, data migration, resume handling, state persistence, merge conditions, and so on)
- The scope of impact can be explained
- It can be checked with existing verification or a local regression test
- It can be reverted with a normal revert
- Among the completion criteria, excluding `### Post-workflow checks`, there is no item that dev-small cannot satisfy

An "item that dev-small cannot satisfy" means a completion criterion whose evidence of fulfillment, or whose definition
of the fulfilled scope, presupposes artifacts of a phase that dev-small does not have
(design document, design review result, Pre-Handoff Review report, final-check report).
This covers items from earlier versions of the kaji-issue-create template (`issue-feat.md`) such as "create the design document" and "write tests (cover S/M/L following the design document's test strategy)",
and items whose scope is defined by the design document, such as "update affected documents (see the design document's 'affected documents' section)".
Items that can be checked against the actual diff or by dev-small's own verification, such as "`make check` passes", "add tests for ...", or "sync specific docs", do not count.
Items that are hard to judge are decided in favor of ABORT.

| Category | Concrete examples |
|------|--------|
| dev-small candidate | Local bug fixes with a clear cause and expected behavior (e.g. a wrong error message for a specific input), test fixes (e.g. fixing an assertion that is flaky because it depends on the environment), mechanical changes with limited meaning (e.g. replacing setting values or constants, an already-decided rename) |
| Standard dev | Feature development whose requirements and structure are decided after investigation, compatibility decisions on the public CLI or persisted schemas, permission boundaries, data migration, and changes involving design decisions such as resume handling, state persistence, or merge conditions |
| docs workflow | docs-only changes (do not change the type just to make the work lighter) |

### Starting, stopping before review, resuming

```bash
# Start (the person starting it chooses explicitly)
kaji run .kaji/wf/custom/dev/dev-small.yaml 431

# Stop before the independent review → a human checks the diff → resume normally from the independent review and final check
kaji run .kaji/wf/custom/dev/dev-small.yaml 431 --before review-change
kaji run .kaji/wf/custom/dev/dev-small.yaml 431 --from review-change
```

- Stopping with `--before review-change` does not mean the Issue is complete or the review is approved. Resume with `--from review-change`.
- Skipping `review-change` with `--from pr` on the grounds of a human review, and automatically importing the results of a human review, are out of scope
  (because `review-change` also handles quality verification, checking completion criteria, and checking PR prerequisites).
- If commits are added while stopped, `review-change` reviews the whole of HEAD, then points out the mismatch with the
  reported SHA and returns RETRY, and `fix-change` checks, verifies, and reports the added diff. For changes left
  uncommitted, `review-change` reports the paths and the cause and returns RETRY (recording that quality verification
  was not run), and `fix-change` takes over only the paths listed in the report and commits them.

### ABORT when not applicable, and starting over

If it turns out midway that the change is not applicable, `change` / `fix-change` / `review-change` / `verify-change`
leave the reason and the unfinished items on the Issue and ABORT. The worktree, branch, and uncommitted changes are
preserved; they do not edit session-state, change labels, or start another workflow.
Handing over to the standard dev or resuming midway is not part of the specification. If a re-run is needed, a human
decides, and the work starts over from the beginning, including the worktree.

1. A human checks the ABORT report and decides whether to re-run (with the standard dev, or with dev-small after resolving the cause)
2. After checking which work needs to be kept, delete the existing worktree / branch
   ([git-worktree.md § Removing a worktree](../guides/git-worktree.md))
3. Start without `--from`

```bash
kaji run .kaji/wf/official/dev.yaml 431              # from the beginning with the standard dev
kaji run .kaji/wf/custom/dev/dev-small.yaml 431      # resolve the cause and start dev-small from the beginning
```

An inconsistency where the completion criteria still contain an item that dev-small cannot satisfy (§ dev-small applicability conditions) is detected and ABORTed as follows.

- `change` detects it in the applicability check before implementation (Step 2), and ABORTs without moving on to policy, edits, or commit
- `review-change` / `verify-change` ABORT with priority over RETRY, regardless of whether there are other blocking findings
  (findings found at the same time are listed together in the ABORT report). The limited check scope of `verify-change` does not apply to this check
- `verify-change` decides acceptance for each row of fix-change's disposition table using the result categories of [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md),
  and includes regressions caused by the fix in its decision. The scope of the full review (when there is no fully reviewed SHA or it is not an ancestor) and of the checks at HEAD does not change
- None of them rewrite, delete, or check items in the Issue body. A human decides whether to change the item in the body
  to fit dev-small or to switch to the standard dev

The cycle consumption counts in `session-state.json` carry over per Issue. The dev-small cycle names (`small-*`) do not
overlap with `official/dev.yaml`, so they do not affect starting over with the standard dev. If dev-small itself is
re-run, an exhausted cycle stops again at its entry.
Releasing it is a human decision, following the `--reset-cycle` procedure in § Recovering from cycle exhaust.

### Evaluating the effect

The effect of the trial is judged by trying several comparable small fixes and recording the elapsed time, the tokens
that can be obtained, send-backs, and duplicate checks, together with the model, effort, and the cache conditions that
can be obtained. Values that could not be obtained are recorded as not obtained, and a reduction in the number of starts
or a fixed reduction rate is not used as the basis for a token reduction.
Whether to continue, revise, or make it official is decided separately from the trial results.

## docs

The workflow for Issues that only fix documentation. It does not change code, settings, or tests, and updates docs while auditing consistency with the current implementation.

Details: [docs_maintenance_workflow.md](docs_maintenance_workflow.md)

## Model assignment rules

The source of truth for agent / model / effort of the official workflows (`official/dev.yaml` / `official/docs.yaml` / `official/incident.yaml`).
custom is where users create workflows freely, so the principles and the reference table in this section can be used as
a starting point, with no obligation to follow them. However, § When changing assignments applies to all workflows, including custom.

### Principles

1. **Separate agents for generation and checking**: steps that create or fix artifacts go to Claude, and review and
   verification go to Codex, so that the same model does not check its own output. This also satisfies the model
   separation between the incident proposal role and reviewer role (#303 decision B).
2. **Non-routine Claude steps use opus**: Opus 5.5 is officially positioned as "For long-running agentic coding and knowledge work".
   In kaji, a failure in implement leads directly to rounds of review → fix → verify, so the judgment is based not on
   the price per token but on the cost per completed item ("Compare on cost per completed task, not per token").
3. **Strong checks use `gpt-6.3-astra`** at medium effort in `default` and high effort in `thorough`.
   Standard checks use `gpt-6.1-sol` in `default` and `gpt-6.3-astra` in `thorough`, both at medium effort.
   Routine steps (pr / close) use medium effort
   (`codex / gpt-6.1-terra` or `claude / sonnet`). start is an exec_script step that does not start an agent
   (`kaji-issue-start` → `kaji_harness.scripts.issue_start`; Issue #569) and has no model.
4. **Set an explicit timeout for long steps**: with `default_timeout` (2400 seconds) in `.kaji/config.toml`, some runs of
   opus / high implement do not fit (measured average 21.8 minutes, maximum 46.4 minutes). implement uses 6000 seconds (so that
   the `thorough` profile fits; Issue #612) and fix-code 3600 seconds. Timeouts are not part of profiles.

### Reference table (official/dev.yaml)

Each agent step declares a tier; the values below are what the `default` profile and, for reference, the
`thorough` profile (formerly `dev-thorough`) resolve to (`kaji validate --show-resolved` prints the current values).
`start` and `baseline` are exec_script steps without an agent.

| step | tier | `default` | `thorough` (reference) |
|------|------|-----------|------------------------|
| review-ready | `check-strong` | codex / gpt-6.3-astra / medium | codex / gpt-6.3-astra / high |
| fix-ready | `create-strong` | claude / opus / high | claude / opus / xhigh |
| design | `create-strong` | claude / opus / high | claude / opus / xhigh |
| review-design | `check-strong` | codex / gpt-6.3-astra / medium | codex / gpt-6.3-astra / high |
| fix-design | `create-strong` | claude / opus / high | claude / opus / xhigh |
| verify-design | `check-strong` | codex / gpt-6.3-astra / medium | codex / gpt-6.3-astra / high |
| implement | `create-strong` | claude / opus / high (6000s) | claude / opus / xhigh (6000s) |
| review-code | `check-strong` | codex / gpt-6.3-astra / medium | codex / gpt-6.3-astra / high |
| fix-code | `create-strong` | claude / opus / high (3600s) | claude / opus / xhigh (3600s) |
| verify-code | `check-strong` | codex / gpt-6.3-astra / medium | codex / gpt-6.3-astra / high |
| final-check | `check-standard` | codex / gpt-6.1-sol / medium | codex / gpt-6.3-astra / medium |
| pr / close | `routine` | codex / gpt-6.1-terra / medium | codex / gpt-6.1-terra / medium |
| review | `check-strong` | codex / gpt-6.3-astra / medium | codex / gpt-6.3-astra / high |
| pr-fix | `create-strong` | claude / opus / high | claude / opus / xhigh |
| pr-verify | `check-standard` | codex / gpt-6.1-sol / medium | codex / gpt-6.3-astra / medium |

`official/docs.yaml` maps doc-update / doc-review / doc-fix / doc-verify to the 4 design steps.
Only `doc-verify` differs from the design steps: it uses `check-standard`.
Routine steps (pr / close) use `routine`.
`official/incident.yaml` puts investigate / fix on `create-strong`, report on `create-standard`, review on `check-strong`, and verify on `check-standard`.

### When changing assignments

- A commit that changes model / effort / timeout states **the reason for the change** in its body. When asking an AI
  agent to commit, also tell it the reason (Issue #480 started because a model change without a reason was committed as
  `chore: update dev workflow agents`).
- If an official value is set to something that differs from this section, update this section in the same commit.
- Model names are not checked by `kaji validate` ([workflow-authoring.md](workflow-authoring.md) § Step fields).
  When you change a codex model, confirm that it matches a `slug` in `~/.codex/models_cache.json`.

## Step kinds (agent step / script step)

Steps in workflow.yaml fall into 2 kinds by execution path.

| Kind | Declaration | Execution path | LLM cost |
|------|------|---------|-----------|
| **agent step** | `skill:` + `agent:` | Runs the skill with an LLM agent | Incurred |
| **script step (exec)** | `exec:` (mutually exclusive with `skill:`) | Runs the declared command directly as a subprocess (deterministic) | Not incurred |

- An `exec:` step lets you declare deterministic processing confined to that workflow (metrics collection,
  artifact dumps, external CLI calls, etc.) in one place in workflow.yaml without adding skill files (Issue #205).
- Because an exec-step cannot have `agent:`, the invariant **presence of `agent:` = whether LLM cost is incurred**
  holds from workflow.yaml alone.
- For how to declare it, the conventions, and when to use `exec:` vs `exec_script:` (skill frontmatter), see
  [workflow-authoring.md § exec-step (script step)](workflow-authoring.md).

## Related documents

- [Completion criteria](workflow_completion_criteria.md) — completion criteria checklist per phase
- [Cross-skill rules](shared_skill_rules.md) — responsibility boundaries between skills
- [Documentation update criteria](documentation_update_criteria.md) — deciding whether documentation needs updating
