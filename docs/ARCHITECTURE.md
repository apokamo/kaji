# Architecture: kaji_harness (V7)

[日本語版](ARCHITECTURE.ja.md)

**Version**: 7.0.0
**Last Updated**: 2026-03-09
**ADR**: [ADR 003: Shift to a CLI skill harness](adr/003-skill-harness-architecture.md)

---

## Overview

**kaji_harness** is a lightweight harness that runs Claude Code / Codex / Antigravity CLI skills according to a workflow YAML.

```
┌─────────────────────────────────────────────────┐
│  Harness (kaji_harness/)                         │
│  Interprets the workflow YAML, calls CLIs in turn│
├─────────────────────────────────────────────────┤
│  Skills (.claude/skills/, .agents/skills/)       │
│  The working prompt of each step. Loaded by CLI  │
├─────────────────────────────────────────────────┤
│  CLI (Claude Code / Codex / Antigravity)         │
│  Loads the skill and runs it in project context  │
└─────────────────────────────────────────────────┘
```

**Design principle**: the harness controls only "what to run, and in what order". Loading skills, reading project documents, and calling tools are delegated to the CLI.

---

## Three-layer architecture

### Layer 1: Workflow definition (YAML)

Written declaratively in `.kaji/wf/official/**/*.yaml` (provided officially by kaji) and `.kaji/wf/custom/**/*.yaml` (repository-specific). Defines steps, transition conditions, cycles, and the execution policy.

Example: the step sequence of `.kaji/wf/official/dev.yaml` is as follows (both design and code have a review → fix → verify cycle, and after the PR is created it still converges through the review-poll → pr-fix / pr-verify cycle. Each cycle ends in ABORT when `max_iterations` is exceeded).

```
design → review-design → (fix-design → verify-design) → baseline → implement
       → review-code → (fix-code → verify-code) → pr
       → review-poll → (pr-fix → pr-verify) → close → end
```

After the PR is created, `review-poll` watches the codex auto-review; if there are findings, it converges them through the `pr-fix` / `pr-verify` cycle (`max_iterations: 3` / `on_exhaust: ABORT`) and then proceeds automatically to `close` (merge + cleanup). In environments where the auto-review does not run, convergence is reached through the fallback to the `kaji-review` skill (codex agent), or by starting `/kaji-pr-fix` / `/kaji-pr-verify` by hand.

Reference: [Workflow definition manual](dev/workflow-authoring.md)

### Layer 2: Skill input/output contract

The interface between the harness and the skills.

- **Input**: context variables the harness injects into the prompt (issue_id, issue_ref, step_id, previous_verdict, and so on)
- **Output**: a verdict block (YAML enclosed in `---VERDICT---` / `---END_VERDICT---`). This is a strict output contract; for the fallback on the harness side, see "Verdict resolution mechanism" below

Reference: [Skill authoring manual](dev/skill-authoring.md)

### Layer 3: Skill body

`<name>/SKILL.md` under the canonical directory set by `paths.skill_dir` in `.kaji/config.toml`. `skill_dir` is relative to the project root (the directory that holds `.kaji/config.toml`), whatever the step's `workdir` is: preflight checks the files there, and the step prompt gives the agent the absolute path of the same place. The skills that the agent CLI loads by itself are a separate matter: it looks for them from its cwd, which is the step's `workdir`. Directories for other agents (for example `.agents/skills/`) are set up as symbolic links to the canonical directory. For a codex step, preflight requires that `.agents/skills/<skill>/SKILL.md` exists at one of the levels from workdir up to the Git repo root (both ends included; outside a Git repo, only directly under workdir), and if it is missing it stops with an error before starting Codex (#408 / #489).

The kaji standard skill set (the real files in `.claude/skills/`, 22 in total) is organized into the following categories in lifecycle order.

| Category | Skills |
|----------|--------|
| Lifecycle | `kaji-issue-create`, `kaji-issue-start`, `kaji-issue-close` |
| Ready gate (shared by all workflows) | `kaji-issue-review-ready`, `kaji-issue-fix-ready` |
| Design cycle | `kaji-issue-design`, `kaji-issue-review-design`, `kaji-issue-fix-design`, `kaji-issue-verify-design` |
| Implement cycle | `kaji-issue-implement`, `kaji-issue-review-code`, `kaji-issue-fix-code`, `kaji-issue-verify-code` |
| Docs cycle | `kaji-i-doc-update`, `kaji-i-doc-review`, `kaji-i-doc-fix`, `kaji-i-doc-verify` |
| Final check (docs-only) | `kaji-i-doc-final-check` |
| PR | `kaji-i-pr` |
| Post-PR-review cycle | `kaji-pr-fix`, `kaji-pr-verify` |
| Other | `kaji-run-verify` |

---

## Package layout

```
kaji_harness/
  __init__.py
  errors.py       # Error hierarchy (ConfigNotFoundError / SyncError, etc.) — foundation
  fsio.py         # atomic write helper (atomic_write / atomic_write_new / atomic_publish_new) — foundation
  gh.py           # The only place that starts `gh` (run_gh): time limit, and one retry when the caller asks for it — provider (#783)
  design_dir.py   # Convention for [paths].design_dir (LEGACY_DESIGN_DIR) and lexical validation — foundation (#397)
  agents.py       # agent capability registry — foundation
  deadline.py     # Hard deadline of an attempt (AttemptDeadline). Single source of computation for the prompt display and the runner backend — foundation (#421)
  baseline.py     # pytest baseline artifact schema, classification, 3-tuple comparison, scope evaluation
  pytest_baseline_plugin.py  # Internal plugin that produces a lossless pytest report
  config.py       # Discovery and parsing of .kaji/config.toml (KajiConfig, PathsConfig, ExecutionConfig)
  models.py       # Data classes: Workflow, Step, CycleDefinition, Verdict, CLIResult
  workflow.py     # YAML parser & validator
  profiles.py     # Profile selection, tier resolution, resolved table and profile.json (ADR 014)
  distribution/   # Bundled official assets in the wheel / sdist (Issue #670). A leaf: imports only errors.py and pydantic
    __init__.py   # load_bundle(): reads the installed data/ (index.json + files/ + profiles.toml) and checks hashes
    _builder.py   # allowlist validation, plan_bundle / check_sources / write_bundle (maintainers and setup.py)
    allowlist.toml  # The single list of shipped workflows / skills / agents / docs / profiles
  repo_init/      # Pure logic and file operations of `kaji init` (Issue #584) and `kaji update` (Issue #673). The only importer of distribution/; imported only by commands/init.py, commands/update.py, and doctor/ (labels, manifest, remotes only)
    remotes.py    # Remote URL parsing, GitHub candidates, --remote resolution
    state.py      # Repository state (not adopted / adopted / stop) and the stop listing in 5 categories
    manifest.py   # .kaji/manifest.json Pydantic model and read / write
    shared.py     # config.toml generation; new-only creation of the shared files and .agents/skills links
    update.py     # `kaji update`: manifest checks, 3-way classification (recorded / working tree / bundled), apply with re-checks
    local_profile.py  # Profile candidates; minimal edit and check of config.local.toml
    labels.py     # Required GitHub labels (name, color, description) and the missing set
    git.py        # git subprocess helper for repo_init
  doctor/         # Read-only diagnosis of `kaji doctor` (Issue #671). Never imports distribution/ or repo_init.shared
    checks.py     # The 11 checks (git, config, remote, gh, gh-auth, labels, workflows, manifest, agents, uncommitted, agents-md)
    runner.py     # Ordered execution with dependencies, exception → NG (class name only), DoctorContext
    proc.py       # Time-limited gh / git calls (gh 30 s, git 10 s); stderr is never returned
    redact.py     # Displayable parts of exceptions only (path, class name, TOML line/column, pydantic loc)
    model.py      # CheckResult and the OK / WARN / NG status
  verdict.py      # Verdict parser (3-stage fallback) and serialization with a round-trip guarantee (dump_verdict_yaml)
  verdict_history.py  # Rules of `kaji issue read-verdicts`: which past verdicts a step reads (Issue #720). Also selects the passed version for `kaji issue create-pr` and `--for review` (Issue #800 / #812)
  issue_markdown.py  # Line classification of an Issue body and the headings of the completion criteria — foundation (Issue #800)
  completion_criteria.py  # Extracts the completion criteria, their digest, and checks their boxes (Issue #800)
  verdict_publish.py  # Verdict publication contract for agent steps and the body of `kaji verdict publish` (#568)
  adapters.py     # CLI event adapters (Claude/Codex/Antigravity)
  cli.py          # CLI argument building & subprocess execution
  prompt.py       # Prompt builder
  skill.py        # Skill existence check & path traversal defense (based on config.paths.skill_dir)
  state.py        # Session state persistence (based on artifacts_dir)
  artifacts.py    # artifacts_dir resolution
  worktree_discovery.py  # worktree / branch discovery
  pull_request_target.py  # The one rule for which PR a workflow uses: harness, review-poll, `kaji issue resolve-pr`, `kaji close merge` (#816)
  logger.py       # JSONL structured logging
  runner.py       # WorkflowRunner (automatic transitions, cycle management)
  scripts/baseline_precheck.py  # agentless baseline measure / evaluate / compare entrypoint
  issue_start.py  # Body of kaji-issue-start worktree construction (fetch / matching / create-or-reuse decision / symlink / NOTE / report) (#569)
  scripts/issue_start.py  # Shared entry for the kaji-issue-start exec_script / `kaji issue start` (#569)
  series/         # schema / state / lock / runner / generator of ordered Issue series
  providers/      # Issue provider abstraction (GitHub) — depends only on foundation
    __init__.py   # facade. __all__ declares the package's public API
    base.py       # IssueProvider Protocol
    models.py     # Issue / Comment / Label / IssueContext / PRContext
    github.py     # GitHubProvider (delegates to the gh CLI)
    context.py    # Deterministic composition of branch / worktree / design path / issue ref / NOTE body
    markers.py    # Grammar, generation and parsing of the kaji-verdict marker / optional flag resolution
    _mappings.py  # label → branch_prefix mapping (private. Exposed through the facade)
    _worktree.py  # main worktree resolution (private. Exposed through the facade)
  commands/       # Implementation of the kaji CLI subcommand dispatcher (split and separated in Issue #283/#286. verdict.py in #568)
    init.py       # `kaji init`: arguments, prompts, output, exit codes (Issue #584)
    update.py     # `kaji update`: arguments, confirmation, plan and conflict output, exit codes (Issue #673)
    install_validation.py  # Validation of the official workflows with every profile after `kaji init` / `kaji update`
    doctor.py     # `kaji doctor`: report and exit code (Issue #671)
    issue_body.py  # Updates an Issue body or its PR line and reads it back to decide the result (Issue #800)
    issue_create_pr.py  # `kaji issue criteria` / `kaji issue create-pr` (Issue #800 / #815)
  cli_main.py     # Only for the console entry point `kaji` / `python -m` (compatibility shim removed in #284)
  runstate/       # Facts about run liveness, the latest run, the failed step, required artifacts (Issue #540)
  watch/          # Series monitoring `kaji watch` (opt-in `[watch]`. Uses only query from runstate. Issue #543)
  recovery/       # failure triage / recovery handler (Issue #288)
    models.py     # RecoveryDecision / FailureClassification / constants (budget, wait, denylist)
    snapshot.py   # Collects artifact / state / git state of a failed run
    classify.py   # Classification along the cause axis (pure functions)
    gates.py      # Safety gates for retry / series resume, RetryPlanner, RetryRecorder (Issue #540)
    report.py     # Generation of the triage comment / stderr summary (pure functions)
    handler.py    # decision planner (pure functions) + orchestrator
    target.py     # Selection and validation of the IssueContext / run targeted by recover
```

### Layer dependency direction (Issue #285 / ADR 009)

Dependencies must never point from a lower layer to an upper layer.

```
[foundation]  errors.py / fsio.py / design_dir.py / deadline.py / issue_markdown.py ← zero internal kaji_harness dependencies
      ▲
[provider]    providers/ / gh.py             ← depends only on foundation
      ▲
[application] state.py / artifacts.py / worktree_discovery.py / runner.py / series/ …
      ▲
[command]     commands/
      ▲
[shim]        cli_main.py                    (entrypoint only. re-exports removed in #284)
```

Start `gh` only with `gh.run_gh` and state what the call is for (`GhCall`). It sets the time limit, so a `gh` that never
returns cannot stop a step or `kaji watch` (Issue #783). [`tests/test_gh.py`](../tests/test_gh.py) checks that nothing else
in `kaji_harness/` starts `gh`.

Reading a private module (`_*.py`) from outside its package is forbidden; when something must be exposed, put only the
minimum necessary symbols in `__all__` of the `__init__.py` facade. The private boundary is enforced mechanically
in `make check` by [`tests/test_private_imports.py`](../tests/test_private_imports.py), and the runtime layer direction and the
completeness of module classification by [`tests/test_layer_imports.py`](../tests/test_layer_imports.py).
For the full rules, see [ADR 009](adr/009-module-boundary-private-import.md).

`distribution/` is classified as application but is a leaf: it imports only `errors.py`, pydantic, and the
standard library (the build hook in `setup.py` imports it in the isolated build environment). Only `repo_init/`
(application) imports it, and only `commands/init.py`, `commands/update.py`, and `doctor/` import `repo_init/`
(`doctor/` uses only the pure `labels` / `manifest` / `remotes` parts and imports neither `distribution/` nor
`repo_init.shared`).
Configuration, profiles, workflow, preflight, run, recovery, and `kaji doctor` therefore cannot read the bundled
initialization-only profile template (ADR 014 revision); only `kaji init` can (`kaji update` reads only the bundled
files and skill names, not the profile template). `tests/test_layer_imports.py` fixes these edges and the leaf direction.
Selection procedure: [dev/distribution.md](dev/distribution.md); adoption: [guides/adopting-kaji.md](guides/adopting-kaji.md).

### Layered structure of failure recovery (Issue #288)

Handling of failures is separated into 2 layers whose time scales and responsibilities do not overlap.

| Layer | Target | Time scale | Implementation |
|----|------|-------------|------|
| **attempt retry** | transient CLI failure within one step dispatch | tens of seconds to minutes, in-process | `cli.py` `execute_cli()` (`_MAX_RETRIES` / `_TRANSIENT_PATTERNS`) |
| **run recovery** | `ERROR` / triage-target `ABORT` termination of the workflow process | fixed 10-minute wait + new `kaji run`, once per chain | `recovery/` package (started at `cmd_run` termination / from `kaji recover`) |

Both layers share `cli.is_transient_error_text()` as the single source of truth for the transient decision.
The runner only takes care of the structured record of the failure (`failure_event` in `run.log` / `synthetic` in `result.json`);
classification, decisions, and side effects belong to the handler in the CLI layer. For operational rules, see
[`docs/dev/workflow_guide.md`](dev/workflow_guide.md).

---

## Data flow

`cmd_run` loads the workflow and selects a profile, then calls `apply_profile()` before
constructing `WorkflowRunner`. The runner and its preflight receive resolved steps.
See [ADR 014](adr/014-workflow-step-tier-profiles.md) and the
[configuration reference](reference/configuration.md#profiles) for the selection rules.

```
WorkflowRunner.run()
  │
  ├─ preflight_workflow(workflow)        # shared L2/L3 validation + skill metadata resolution
  │
  ├─ SessionState.load_or_create()      # load the issue-scoped state
  │
  └─ while current_step != "end":
       │
       ├─ load_skill_metadata(step.skill)  # skill-step only. skipped for exec-step
       │                                   # (resolves frontmatter `exec_script`)
       │
       ├─ if step.exec:                    # ── exec path (deterministic dispatch, Issue #205) ──
       │   │
       │   ├─ execute_exec(argv=step.exec) # runs an arbitrary argv as a subprocess with shell=False
       │   │   └─ context env injection (KAJI_ISSUE_ID, etc.)
       │   │
       │   └─ parse_verdict(stdout, ai_formatter=None)  # does not use the AI fallback
       │
       │  elif metadata.exec_script:        # ── exec_script path (deterministic dispatch) ──
       │   │
       │   ├─ execute_script(module=...)  # runs `python -m <module>` as a subprocess
       │   │   └─ context env injection (KAJI_ISSUE_ID, etc.)
       │   │
       │   └─ parse_verdict(stdout, ai_formatter=None)  # does not use the AI fallback
       │
       │  else:                            # ── agent path (existing, LLM dispatch) ──
       │   │
       │   ├─ build_prompt(step, state)   # injects context variables
       │   │
       │   ├─ if config.execution.agent_runner == "interactive_terminal":
       │   │     execute_interactive_terminal(step, prompt_path, verdict_path, ...)
       │   │       # starts the normal CLI in a Herdr pane and polls verdict.yaml (Issue #224 / #396 / #515)
       │   │   else:
       │   │     execute_cli(step, prompt)   # runs the existing headless CLI as a subprocess
       │   │       └─ CLIEventAdapter         # converts stream-json → text/session_id/cost
       │   │
       │   └─ parse_verdict(output)       # 3-stage fallback (including the AI Formatter)
       │
       ├─ logger.log_step_{start,end}(..., dispatch="exec"|"exec_script"|"agent")
       │
       ├─ state.record_step()             # persists the state
       │
       └─ next_step = step.on[verdict]    # decides the transition target
```

There are 2 deterministic dispatch paths: the `exec:` step in workflow.yaml (arbitrary argv, Issue #205), and
skills that have the `exec_script` frontmatter (`python -m <module>`, Issue #204. Examples: `kaji-review-poll`,
`kaji-issue-start` → `kaji_harness.scripts.issue_start`, Issue #569). Neither starts an LLM; both run as a
subprocess and do not call the AI formatter fallback. RunLogger distinguishes the 3 paths agent / exec /
exec_script with the `dispatch` field. For details, see
[Logging conventions](./reference/python/logging.md).

#### Two observability layers (machine-readable log ↔ launch console progress)

kaji's logs are split into 2 layers with different responsibilities (Issue #235). The **machine-readable log** is the
execution record that `RunLogger` (`logger.py`) writes to `run.log` as JSONL, and it is the source of truth that programs parse.
The **launch console progress**, on the other hand, is stdlib `logging` (the `kaji.*` namespace) configured by `console_log.py`;
it shows timestamped `[kaji]` lines (workflow / step / verdict / transition, plus the `[review-poll]` heartbeat of the exec step)
in chronological order for humans on the launch console where `kaji run` was invoked (`INFO` and below to stdout /
`WARNING` and above to stderr; the threshold is controlled with `--log-level`). The latter is a separate channel that does not
affect the JSONL contract of `RunLogger`, and it never gets mixed into `run.log`.

### Runner backend dispatch (headless ↔ interactive_terminal)

The launch backend of the agent path is chosen with `[execution] agent_runner` in the repository config (or
`kaji run --agent-runner`) (Issue #224).

- **`headless` (default)**: `execute_cli()` starts `claude -p --output-format stream-json` /
  `codex exec --json` / `agy -p`. The prompt is passed in argv, and the child CLI's stdin is fixed
  to `/dev/null` (it does not inherit kaji's stdin. Issue #494).
  Antigravity's stdout is not JSONL-decoded; all lines are kept as plain text.
- **`interactive_terminal`**: `execute_interactive_terminal()` starts the normal interactive `claude` /
  `codex` / `agy -i` in a Herdr pane (`[execution].interactive_terminal_backend` accepts only `herdr`. The tmux backend was
  removed in Issue #515). The first pane is split to the right of the origin, and later ones are split downward within the right
  column, keeping at most 2 kaji-managed agent panes in the right column (Issue #238); without reading stdout, it polls
  `verdict.yaml` in the attempt directory. Completion detection rides entirely on the artifact-primary path (Issue #220).
  It requires `HERDR_ENV=1` / `HERDR_PANE_ID` and Herdr >= 0.8.2, and uses the pane ID from the CLI JSON response and a
  source-scoped ownership token. `interactive_terminal_close_on_verdict` controls cleanup of owned panes after the verdict.
  The agent is started through the kaji-owned PTY recorder (`interactive_terminal_recorder.py`), which records raw PTY bytes in
  `terminal.log`. The recording method and recording state (`transcript_kind` / `transcript_recorder_state` / `transcript_truncated`,
  etc.) are recorded in `pane-metadata.json` ([ADR 007](./adr/007-interactive-terminal-runner.md) v5).

Module layout of `interactive_terminal` (Issue #474 / #515): the public entry `execute_interactive_terminal()` lives
in `interactive_terminal.py` and passes its arguments, including `deadline_monotonic`, unchanged to `interactive_terminal_herdr.py`
(the Herdr implementation). Building the wrapper's arguments and environment variables, Codex session resolution, session
resolution on abnormal exit, and terminal diagnostics are consolidated in `interactive_terminal_common.py` (dependency direction is
`interactive_terminal` → `_herdr` → `_common`). Because `interactive_terminal_recorder.py` is started by path inside the pane as
`python -I <path>`, it depends only on the standard library and does not import kaji modules.

For configuration and manual verification steps, see the
[Interactive Terminal Runner guide](./cli-guides/interactive-terminal-runner.md).
For the background of the technology choice, see [ADR 007](./adr/007-interactive-terminal-runner.md).

#### Transient error diagnosis on early pane exit (Issue #296)

When a pane exits without writing `verdict.yaml`, `_terminal_exit_detail()` uses
`extract_terminal_diagnostic()` to strip ANSI/control characters from the **entire** transcript (not just the 2000-character tail)
and then scans it with `cli.find_transient_pattern()` (the single source of truth `_TRANSIENT_PATTERNS`,
shared with attempt retry / run recovery). Even when a transcript is bloated by TUI redraws, provider errors
in the middle or near the start (for example `"at capacity"`) are not missed.

`CLIExecutionError` / `result.json.error` carry **only the matched pattern literal**
(for example `"...transient provider error detected (pattern: 'at capacity')"`), and never any substring of the
transcript. This structurally prevents the sensitive gate in `recovery/handler.py`
(`\btoken\b`, etc.) from misfiring on noise such as `Token usage:` on the same physical line. The ANSI-stripped
human-readable excerpt and tail (which may contain `Token usage`) are stored only under the `terminal_diagnostic`
key of `pane-metadata.json`, which the classifier / sensitive gate does not read. `kind` has 4 values, `"provider_error"` / `"no_pattern"` / `"no_log"` /
`"empty"`, distinguishing a temporary failure on the provider side from a failure of diagnostic extraction on the kaji side.
Thanks to this focusing, `recovery/classify.py` / `recovery/handler.py` establish
`recoverability_hint: candidate` without modification.

---

## Verdict resolution mechanism

### Verdict source resolution order (artifact → comment → stdout)

Since Issue #220, the runner resolves the verdict for each step dispatch in the following order (`resolve_verdict()`).

```
resolve_verdict(attempt_dir, full_output, valid_statuses, attempt_started_at, step_id, comment_loader, ai_formatter)
  │
  ├─ 1. artifact: attempt_dir/verdict.yaml exists → load_verdict_yaml (pure YAML)
  │       exists but is broken → fail-loud (does not fall through to comment / stdout). source="artifact"
  │
  ├─ 2. comment: only when the artifact is absent, comment_loader() is called lazily
  │       scans newest-first only the work report comments with created_at >= attempt_started_at
  │       whose line-1 marker does not point to another step,
  │       and adopts the trailing ---VERDICT--- block. source="comment"
  │       a provider fetch failure is WARNed and falls through to stdout
  │
  └─ 3. stdout: the 3-stage fallback on full_output (described below). source="stdout"
```

- **artifact primary**: the resolution target is always "the dir of the attempt just dispatched", and if `verdict.yaml` exists, comment / stdout are **not looked at**. This is the core invariant that keeps a stale comment from overriding a fresh artifact.
- **Attempt scoping of the comment fallback**: with `attempt_started_at` (local time recorded by the harness right before dispatch) as the lower bound, only comments with `created_at >= attempt_started_at` are considered. When the attempt did not produce a verdict on retry / resume, this avoids wrongly adopting the work report comment of a previous attempt. If no comment meets the lower bound, old comments are not picked up, and resolution falls through to stdout / `VerdictNotFound` (a fail-safe that prefers resolution failure over a false verdict).
- **Step scoping of the comment fallback (Issue #449)**: among the comments that meet the time condition, those whose body line 1 `<!-- kaji-verdict: step=... -->` marker points to another step, and those that look like a marker but are outside the grammar, are excluded from the candidates (the filter is applied before the newest-first scan). Comments without a marker remain candidates for backward compatibility. With second-precision `created_at`, a previous step's comment and this step's comment in the same second cannot be distinguished by time alone, so this step scoping fills the gap.
- **exec / exec_script steps do not use the comment fallback (Issue #449)**: the runner passes `comment_loader=None` to script-like steps. The verdict's source of truth is only stdout and `KAJI_VERDICT_PATH` (artifact), and another step's work report comment is never adopted.
- **Normalized save when source != "artifact"**: when the verdict is resolved from comment / stdout, the harness saves the same verdict in normalized form to `attempt_dir/verdict.yaml` (`dump_verdict_yaml` + `fsio.atomic_write`. Issue #568). Even if an unmigrated skill outputs only to stdout, a per-attempt `verdict.yaml` always remains. The resolution path is recorded in the `verdict_source` event of `run.log`.
- **Write order on the agent side**: the above is the harness's resolution order, a separate concept from the write order of the agent / script. In the interactive terminal runner, the appearance of `verdict.yaml` is the completion trigger for the next step, so the step's external side effects, such as the work report Issue comment, are completed first, and `verdict.yaml` is published last.
- **Publication path of agent steps (Issue #568)**: the agent does not hand-write `verdict.yaml`; it publishes with `kaji verdict publish --status= --reason= --evidence= [--suggestion=]`. Before starting the agent, the runner writes `attempt_dir/verdict-contract.json` (`schema_version` / `issue_id` / `run_id` / `step_id` / `attempt` / `verdict_path` / `valid_statuses` = the keys of `step.on`) with `fsio.atomic_write`, and passes its absolute path to the agent process in the env `KAJI_VERDICT_CONTRACT` (headless via `execute_cli(env=...)`, Herdr via the wrapper's `env K=V` prefix. Not passed to exec / exec_script). `verdict_publish.publish_agent_verdict` (1) validates the contract with Pydantic and checks that `verdict_path` is in the same dir as the contract, that `result.json` is absent, and that `verdict.yaml` is absent (violation is exit 2), (2) normalizes by stripping and replacing YAML-forbidden control characters with `U+FFFD`, (3) validates that status ∈ `valid_statuses`, that reason / evidence are non-empty, and that the suggestion of ABORT / BACK* is non-empty (violation is exit 1. `verdict.yaml` is not created, so it can be corrected in the same attempt), (4) uses `dump_verdict_yaml` to produce pure YAML that reads back through the existing parser identically (readable form → if mismatched, `allow_unicode=False` → if still mismatched, exit 3), and (5) publishes without overwriting via `fsio.atomic_publish_new` (write + fsync to `.verdict.yaml.<random>.tmp` in the same dir → `os.link` → delete the temporary file). The success of `os.link` is the commit point; a failure to delete the temporary file after that only produces a warning (exit 0). The schema of `verdict.yaml`, the resolution order, and fail-loud on a broken artifact are unchanged, and hand-written artifacts are still read as before.

The artifact / log layout is per attempt (`runs/<run_id>/steps/<step_id>/attempt-NNN/`; for details, see § Layout of execution artifacts).

### stdout fallback strategy

A 3-stage fallback that extracts the verdict from agent stdout. It is a design based on operational experience from V5/V6, restored in V7 (#77). It corresponds to Step 3 (the stdout path) of the resolution order above.

### Fallback strategy

```
parse_verdict(output, valid_statuses, ai_formatter)
  │
  ├─ Step 1: Strict Parse
  │   └─ exact match of ---VERDICT--- / ---END_VERDICT--- + YAML parse
  │
  ├─ Step 2a: Relaxed Delimiter + YAML
  │   └─ delimiter tolerating variations in case, whitespace, and underscores + YAML parse
  │
  ├─ Step 2b: Key-Value Pattern Extraction
  │   └─ KV form without delimiter (Result: PASS, Status: PASS, Japanese-key "status": PASS, etc.)
  │   └─ status is dynamically constrained by valid_statuses (prevents false detection)
  │   └─ if reason + evidence cannot both be obtained, go to Step 3
  │
  └─ Step 3: AI Formatter Retry (only when ai_formatter is provided **and** a delimiter was extracted)
      └─ input gate: if no `---VERDICT---` delimiter (strict / relaxed) at all was extracted
         in Step 1 / 2a, Step 3 is not started and `VerdictNotFound` is raised
         (structurally closes the path where the AI fabricates PASS from a natural-language progress report. Issue #193)
      └─ truncates raw output to 8000 characters head+tail
      └─ reformats into the canonical format with the agent CLI
      └─ re-parses the reformatted result with Step 1 → 2a → 2b
      └─ at most 2 retries (each retry incurs agent API cost)
      └─ if the formatter returns the `---NO_VERDICT_FOUND---` sentinel, immediately `VerdictNotFound`
         (cases such as a delimiter existing but containing only a progress report. No retry)
```

For each step, the runner creates a formatter with `create_verdict_formatter(agent, valid_statuses, model, workdir)` and passes it to `parse_verdict()`. The formatter starts the same agent CLI in plain text mode.

Normal well-formed output is handled in Steps 1-2, and Step 3 is started only when even delimiter / KV recovery cannot handle it. The additional API cost and latency are not constant; they occur only when this last resort is reached.

Thanks to the delimiter-presence-only gate, an agent session without a verdict (such as the case in Issue #184 where the main session ended while waiting on `ScheduleWakeup`) is not filled in by AI fabrication, and `VerdictNotFound` is mapped through `HarnessError` to `EXIT_RUNTIME_ERROR (= 3)`.

### Resolution path including output collection

The verdict resolution mechanism is not the parser alone; it holds only together with the collection layer that assembles `full_output`.

- `stream_and_log()` does not discard lines that fail JSONL decoding either; it keeps them in `full_output` as plain text
- `AntigravityAdapter` does not interpret stdout as JSONL; it keeps JSON-like lines, empty lines, and leading/trailing whitespace
  as plain text. It produces no session ID / token / cost / terminal event
- `CodexAdapter` extracts text not only from `agent_message` / `reasoning` but also from `result.content[].text` of `mcp_tool_call`
- Only with this collected `full_output` as input can `parse_verdict()` apply strict / relaxed / formatter retry

This premise is needed because in Codex `mcp_tool_call` mode the verdict can appear in non-JSON text or on the `result.content` side. Strengthening only the parser cannot recover a verdict whose text was dropped at the collection stage.

### Separation of parser and runner responsibilities

The responsibility of `parse_verdict()` is to extract a `Verdict` dataclass from `output` and validate it. `ABORT` is one of the parseable statuses, and the parser itself does not decide to end the workflow.

Deciding termination and transitions is the runner's responsibility: it matches `verdict.status` against `step.on` to choose the next step, and finally reflects `ABORT` in the workflow end status.

### Patterns tolerated by Relaxed Parse

A list of the typical output variations that Step 2 recovers.

**Delimiter variations (Step 2a):**

| Pattern | Example |
|----------|-----|
| underscore → space | `---END VERDICT---` (occurred in #73) |
| mixed case | `---verdict---`, `---Verdict---` |
| extra surrounding whitespace | `--- VERDICT ---` |

**KV pattern variations (Step 2b):**

| Pattern | Example |
|----------|-----|
| `Result:` / `Status:` | `- Result: PASS` |
| Markdown bold | `**Status**: PASS` |
| equals-sign separator | `Status = PASS`, `Result = ABORT` |
| Japanese key | the Japanese word for "status" (`\u30b9\u30c6\u30fc\u30bf\u30b9`) followed by `: PASS` |

### Failure boundary (not covered by the fallback)

The following are semantic errors, not format variations, and must not be recovered by the fallback.

- **`InvalidVerdictValue` (undefined status value)**: fails immediately. Common to all stages. A value outside `valid_statuses` is a prompt violation
- **Empty suggestion in an `ABORT`/`BACK` verdict**: fails immediately, because the information for the next step is missing

### Why strict parse alone is not enough

The following are not rare edge cases; they occur frequently in normal operation. With strict parse alone the workflow becomes unstable.

- `---END VERDICT---` (underscore → space, occurred in #73)
- `Result: PASS` / `Status: PASS` (KV form without delimiter)
- thinking traces and logs mixed in before or after the verdict block
- non-JSON text mixed in under Codex `mcp_tool_call` mode

When this mechanism was simplified to strict parse only during the V6→V7 migration, the whole workflow stopped in #73. That history is the direct reason for restoring it.

### Troubleshooting

When verdict parsing fails, first check whether the collected output is missing anything, rather than the parser.

- `stdout.log`: raw CLI output. Check whether the verdict block, `Result:` / `Status:`, or text from non-JSON lines actually appears
- `console.log`: human-readable output containing both the text the adapter could decode / extract and the non-JSON lines. Equivalent in content to `full_output`
- `stderr.log`: the CLI's own error output. Use it to isolate failures of the formatter subprocess or the main CLI
- `run.log`: execution log of the whole workflow. Check whether it failed with `VerdictNotFound` / `VerdictParseError` / `InvalidVerdictValue`

---

## Session management and resume

**session-state.json** (`<artifacts_dir>/<issue>/session-state.json`):

- `artifacts_dir` is determined by `paths.artifacts_dir` in `.kaji/config.toml` (a required setting)
- When a relative path is given, `kaji run` resolves it relative to the **main worktree (the worktree that has `provider.<type>.default_branch` checked out)** (Issue #177). Even when `kaji run` is run inside a feature worktree, artifacts are gathered under the main worktree, and the logs remain after `/kaji-issue-close` deletes the feature worktree. An absolute path is used as is. When not in git / no main worktree is set up / `provider` is not configured, it is resolved relative to `repo_root` as a legacy fallback
- The main worktree resolution above happens only on the `kaji run` path (`kaji validate` / `kaji issue` / `kaji pr`, etc. read `KajiConfig.artifacts_dir` relative to `repo_root` as before)
- One file per issue. The foundation for resuming after a crash
- `session_id`: session ID for CLI resume, saved per step
- `cycle_counts`: iteration count of each cycle
- `step_history`: step execution history and verdicts

**Resume command**:

```bash
kaji run .kaji/wf/official/dev.yaml 57 --from fix-code
```

Resumes from the step given with `--from`, restoring the CLI session using `session_id` in `session-state.json`.

**Recovery after cycle exhaust (`on_exhaust: ABORT`)** (Issue #189):

`--from` only chooses the starting step and does not touch `cycle_counts`. Therefore, after a cycle reaches
`max_iterations` and stops with `on_exhaust: ABORT`, re-running with only `--from <step in the cycle>`
immediately produces a synthetic ABORT verdict again at the same step. To recover, also use
`--reset-cycle`:

```bash
kaji run .kaji/wf/official/dev.yaml 184 --from review-ready --reset-cycle
```

`--reset-cycle` resolves the cycle that the step pointed to by `--from` belongs to with `workflow.find_cycle_for_step()`,
and before the workflow starts resets only that cycle's `cycle_counts[<cycle>]` to `0`
(other cycles' counts / `step_history` / `last_transition_verdict` are not changed).
Using it alone without `--from`, or together with a linear step that does not belong to a cycle, ends with an error
(on misuse, the state is not rewritten).

### Layout of execution artifacts

The outputs of run / step / attempt are separated per attempt (Issue #220).

`kaji run-series` stores the series state, separate from the per-Issue session state, in `<artifacts_dir>/_series/<series-id>/`
relative to the main worktree. `state.json` holds the series fingerprint and, per member, the
workflow / child PID / run ID / exit code / success gate / profile name decided at start (Issue #638); `lock` is used for non-blocking exclusion of the same series ID
via `fcntl.flock`. The series definition itself stays in `.kaji/series/<series-id>.yaml` and is not mixed with the state.

Before creating the state / lock, `validate_series_members()` loads every member workflow referenced by the
current plan, resolves its tiers with its effective profile, and calls `preflight_workflow()` for L2 (reference
consistency) and L3 (skill metadata), after L1 (parse/schema) in `load_workflow()`.
A member's profile name is, in order, its parent run's record (resumed members), the name the state recorded at
start (`--resume`), the member's `profile` in the series YAML, and the configured selection (Issue #638).
`validate-series` goes through `load_series()` (member `profile` and the current selection). `kaji run-series`
(dry-run and normal execution) uses `parse_series()` → `inherited_member_profiles()` and
`recorded_member_profiles()` (`--resume` only; a member whose Issue is already closed is neither resumed nor
started, so neither its parent record nor its recorded name is read) → `validate_series_members()`, then passes
the decided names to `SeriesRunner`, which records them in `state.json` and passes each to the child `kaji run`
with `--profile`. So if even one member is invalid, no member subprocess is started, and normal execution does
not depend on past dry-run results.

```text
<artifacts_dir>/<issue>/
  session-state.json
  progress.md
  launches/                       # launch records and .lock of running processes (Issue #540)
  runs/<run_id>/
    run.log                       # log of the whole workflow
    profile.json                  # selected profile name/source and resolved step values (ADR 014)
    recovery.json                 # failure triage decision result (failed runs only. Issue #288)
    recovery-chain.json           # chain identity of a recovery child run (only runs created by auto recovery, retry, series resume)
    process.json                  # liveness record of the run (pid, start ticks, boot id, hostname. Issue #540)
    steps/<step_id>/
      attempt-001/
        prompt.txt                # build_prompt result of an agent step (for reproduction)
        stdout.log / console.log / stderr.log
        terminal.log              # record of raw PTY bytes by the PTY recorder (Issue #515. Old tmux runs: record by pipe-pane)
        terminal.log.state        # recording state of the recorder (recording / complete / incomplete <ERRNO>. Internal contract)
        pane-metadata.json        # pane state snapshot of the interactive_terminal runner (for diagnosis. Issue #230)
        verdict.yaml              # saved in normalized form by the harness after resolution
        result.json               # attempt end information (Issue #222. See below)
      attempt-002/ ...            # numbered per re-dispatch by cycle / retry / resume
      latest -> attempt-002       # convenience symlink to the latest attempt (best-effort)
```

- `run_id` is basically second precision (`%y%m%d%H%M%S`); on a collision within the same second, a `-002` / `-003` ... suffix makes it unique. Even if the same step is dispatched several times in the same run, `attempt-NNN` keeps the correspondence of prompt / logs / verdict / result unique.
- The `latest` symlink is a convenience for humans / external tools. The harness's verdict resolution uses the attempt path held in memory and does not depend on `latest` (so it does not break on file systems without symlink support).
- New runs treat the new layout as canonical. Even if an old `runs/<run_id>/<step_id>/` (flat structure without attempts) remains, a new run leaves it intact and completes with the new layout (migration is not required).

#### Attempt-specific temporary working directory (Issue #407 / #508)

Before dispatching each attempt, the runner creates an attempt-specific temporary working directory under `tmp/` directly
under the project root (`config.repo_root` for `kaji run`; not the issue worktree), and passes its normalized absolute path
to the launched process as 4 environment variables, `KAJI_TMP_DIR` / `TMPDIR` / `TMP` / `TEMP` (always the same value).

```text
<project_root>/tmp/kaji/
  .gitignore     # content "*". Hides everything under tmp/kaji from git (created only the first time)
  <issue_id>/
    0001/        # = KAJI_TMP_DIR (1st dispatch)
    0002/        # 2nd dispatch (continues the Issue-wide sequence even when the run or step changes)
```

- Numbering (Issue #508): the path does not include run_id / step_id / attempt number; it uses a sequence number within the Issue
  (zero-padded to 4 digits; more digits after 9999). The next number is the maximum + 1 among directories directly under
  `<issue_id>/` whose names match `^[0-9]{4,6}$`. If `mkdir` hits `FileExistsError` due to concurrent execution, it retries with the next number.
  The old-layout run_id directories (`<issue_id>/<run_id>/<step_id>/attempt-NNN/`) do not match the regular expression, so they
  do not affect numbering, and they are not migrated. Transient headless retries within the same attempt use the same directory.
- Which step a directory belongs to is traced from the records: `step_start.tmp_dir` in `run.log` (written before dispatch) and
  `tmp_dir` in the attempt's `result.json` (below).

- Injection paths: `exec` / `exec_script` merge into the context env (`script_exec._run_argv` overrides the parent env),
  headless agents use `execute_cli(env=...)` (`Popen(env={**os.environ, **env})`), and interactive terminal prefixes
  the wrapper command with `env K=V ... <wrapper> <10 args>` (because the pane inherits the environment of the terminal side,
  not of kaji. Herdr embeds this command through the recorder into the launcher's `exec env PATH=... <command>`).
  Variables of the same name inherited from the parent environment are overridden with the attempt-specific values. Only these 4 variables are passed to the agent path.
- If creation fails (`OSError`, an invalid path component), the attempt fails with `TmpDirPreparationError`
  without dispatching.
- Deletion (Issue #509): the runner does not delete the dirs it created. The per-Issue `tmp/kaji/<issue_id>/` is deleted by
  `kaji-issue-close` after the Issue is closed (via the harness, the close step's own attempt dir and the parent dirs leading to it
  are kept). There is no deletion on other triggers or by retention period. The implementation is
  `kaji_harness/issue_tmp.py`, and the source of truth for the safety conditions is [`kaji close`](cli-guides/issue-close.md).
- It is not enforced. It only steers the standard temp APIs (`tempfile` / `mktemp` / Node `os.tmpdir()`, etc.); explicit
  writes to `/tmp` and tools that do not read the environment variables are out of scope.
- Note: because the temporary directory is inside the repository, processing that searches upward from it (searching for
  `.kaji/config.toml` / `.git`) finds the real repository.
- Path length (Issue #508): the pathname of an AF_UNIX socket is limited to `sun_path` minus the terminating NUL, i.e. Linux 107 /
  macOS 103 bytes. Chrome (Playwright, etc.) appends `/com.google.Chrome.XXXXXX/SingletonSocket` (41 bytes) after `TMPDIR`,
  so the general condition is `len(os.fsencode(tmp_dir)) + 41 <= limit`; that is, `KAJI_TMP_DIR` must fit within
  Linux 66 / macOS 62 bytes. The part after the root is `/tmp/kaji/<issue_id>/<NNNN>` and does not depend on the
  step / run_id / attempt number. With a 4-digit issue number and a 4-digit sequence number (`9999` or less) it is 19 bytes, so the length available for the project root is
  Linux 47 / macOS 43 bytes (the budget shrinks by the extra digits of the issue number and of sequence numbers from `10000` on). If, at creation, the byte length with this suffix added
  exceeds the limit, a warning is emitted as `tmp_dir_path_warning` in `run.log` and on the console, and dispatch continues (the warning is a
  guideline based on Chrome; tools that append a longer suffix are out of scope).

#### `result.json` (attempt end information, Issue #222)

Pure JSON (`AttemptResult` in `kaji_harness/result.py`) that stores the end information of each attempt in structured form. It is written for steps that involve dispatch, on both normal and abnormal termination. Even on abnormal termination such as 143 / SIGTERM / timeout / interruption, `status` / `exit_code` / `signal` / `error` are kept on a best-effort basis (a write failure does not swallow the original exception).

| Field | Type | Description |
|-----------|-----|------|
| `step_id` | `str` | step ID |
| `attempt` | `int` | attempt number starting at 1 |
| `status` | `str` | the resolved verdict.status on normal termination, `"ABORT"` on abnormal termination |
| `exit_code` | `int \| null` | the subprocess `returncode` (null if unavailable) |
| `signal` | `str \| null` | signal name derived from `exit_code` (null on clean exit / if not caused by a signal) |
| `started_at` / `ended_at` | `str` | UTC ISO 8601 right before dispatch / at the end |
| `duration_ms` | `int` | `ended_at - started_at` in ms |
| `session_id` | `str \| null` | agent session id (null for exec / exec_script / when not obtained) |
| `dispatch` | `str` | `"agent"` / `"exec_script"` / `"exec"` (exec-step, Issue #205) |
| `error` | `str \| null` | exception class name + short message on abnormal termination (null when normal) |
| `synthetic` | `bool` | `true` for a synthetic ABORT record (except path of dispatch / verdict), `false` for a verdict returned by the agent (Issue #288) |
| `tmp_dir` | `str \| null` | absolute path of the attempt-specific temporary working directory (`KAJI_TMP_DIR`) (Issue #508) |

- Readers **tolerate a missing** `result.json` (old runs / attempts that died before the best-effort write). Verdict resolution (`resolve_verdict`) does not depend on `result.json`, so its absence in old runs has no effect (no migration needed).
- `synthetic` is a field added at the end with a default. An old `result.json` (without the key) reads as `false`.
- `tmp_dir` is also a field added at the end with a default (Issue #508). An old `result.json` (without the key) reads as `null`.
- `ended_at` is the attempt end time, not the decision time or the time `verdict.yaml` was saved (on the normal path it is recorded after verdict resolution, so it is an upper bound of the decision). `verdict.yaml` itself has no timestamp; comparing the age of artifact-derived decisions is done with the `ended_at` output by `kaji issue resolve-verdict`. For why adding a timestamp was deferred and the conditions for reconsidering it, see [ADR 012](adr/012-verdict-yaml-no-timestamp.md).
- `step_start` / `step_end` in `run.log` carry `attempt`, and `step_end` also has `exit_code` / `signal` (it fires with a synthetic `ABORT` verdict on the abnormal termination path too). For details, see [`docs/reference/python/logging.md`](reference/python/logging.md).

#### `recovery.json` / `recovery-chain.json` (failure triage, Issue #288)

`recovery.json` stores the triage result of a failed run (`RecoveryDecision` in `kaji_harness/recovery/models.py`) as
pure JSON with `schema_version: 1`. It is overwritten each time the decision is updated, and
`failure_event` / `recovery_decision` / `recovery_scheduled` / `recovery_attempt_start` /
`recovery_attempt_end` are appended to `run.log` (it is append-only, so the history of the decision remains in run.log).

Main fields: `decision` (`resume` / `not_resumable` / `exhausted` / `comment_only` /
`bug_issue_created` / `cancelled_newer_run_detected` / `cancelled_interrupted`),
`classification` (`cause` and the orthogonal attribute `synthetic`), `resume_command`, `resume_scheduled_at` /
`resume_started_at`, `recovery_root_run_id` / `recovery_parent_run_id` /
`recovery_child_run_id` / `recovery_child_final_status`, `triage_comment_ref`, `bug_issue`.

`recovery-chain.json` is `{root_run_id, parent_run_id}`, written right after startup by a child run created by auto recovery.
The mere existence of that file decides that "this run is a recovery child" = the budget is already consumed, so
a retry storm across chains structurally cannot happen.
Since Issue #540 it also has `chain_index` (sequence number within the chain) and `trigger` (`auto_recover` /
`retry_failed_step` / `series_resume`). Requests and results of `--retry-failed-step` / series resume remain in
`retries` of `recovery.json` and in `retry_requested` / `retry_refused` / `retry_child_end` of run.log.

#### Facts about run state and safety gates (Issue #540)

`kaji_harness/runstate/` is the only implementation of the decisions about "run liveness, the latest run, the failed step, required artifacts",
shared by `kaji status` (read-only), `kaji recover --retry-failed-step`, and `kaji run-series --resume`.

- `runstate.process`: the liveness record `ProcessRecord` (pid, start ticks from field 22 of `/proc/<pid>/stat`, boot id,
  hostname) and `probe_liveness` (judges pid reuse, zombie, reboot; `None` when undecidable). Runs that cannot be judged
  from the record are supplemented by the termination conditions of run.log (`finished_by_log`)
- `runstate.launch`: per-Issue launch records (`<artifacts>/<issue>/launches/`) and `LaunchLock` (`flock`).
  `kaji run` writes them before Issue resolution by the provider, and launchers (retry / series) before starting a child
- `runstate.runlog`: interpretation of run.log (unfinished steps) and the judgment of required artifacts. Also used by the recovery snapshot
- `runstate.facts`: `collect_issue_facts` / `collect_run_facts` (unreadable items go into `read_errors`)
- `runstate.schema`: schema v1 of `kaji status --json`
- `runstate.query`: the read boundary for monitoring (`collect_status` / `list_series` / `locate_step_artifacts`).
  It only reuses existing collectors, and the Issue-specified path of `kaji status` also goes through here. `kaji_harness/watch/` imports
  only this from runstate (checked by AST in `tests/test_watch_runstate_contract.py`. Issue #543)
- `recovery.gates`: safety gates shared with triage (`GateHit`), `RetryPlanner`, `prepare_retry`
  (gate decision inside the LaunchLock → launcher record), `RetryRecorder` (`retries` of `recovery.json` and run.log)

The decision order and decisions of triage (the handler at `kaji run` termination and `kaji recover` without `--retry-failed-step`) are
unchanged.

#### Resolution rules of `kaji issue resolve-verdict` (Issue #426)

`resolve-verdict` is a read-only CLI that returns provenance, and it is independent of the runner's `resolve_verdict()`.
`kaji issue read-verdicts` (Issue #720) is another command: it applies the rules of `verdict_history.py` to the markers of
several steps, never reads artifacts, and fetches with `list_issue_comments_strict()`, which fails on any broken element
instead of dropping it.

- **marker first**: if a verdict marker exists in the Issue comments, it is resolved as before and the artifact is not read at all.
  The output is `{step, status, meta, created_at}`, unchanged. An invalid latest marker (exit 5) and missing required meta (exit 6) are
  not rescued by the artifact either. A comment fetch failure is not bypassed through the artifact either
- **artifact fallback**: only when there is no marker and there is a run context, the run's
  `steps/<step>/attempt-NNN/verdict.yaml` is read. The run context is identified, in order, from `--run <run_id>` (lazily resolving the
  artifacts dir relative to the main worktree), `--current-verdict-path <verdict_path>`, and the environment variable `KAJI_VERDICT_PATH`
  (if the env is invalid, it is treated as "unidentifiable" and exits 4)
- **Choosing run / attempt**: only when the target step has no directory, `parent_run_id` in
  `recovery-chain.json` is followed (other runs in the same runs dir are not searched. Invalid entries, cycles, and a chain that does not
  reach its `root_run_id` exit 4). A broken step directory or latest attempt also exits 4, without going back to earlier attempts. If attempts exist,
  only the single one with the highest number is adopted, depending neither on the `latest` symlink nor on past attempts
- **Not adoptable (exit 7)**: the latest attempt's `verdict.yaml` is missing, unparsable, or has a status outside the vocabulary, or
  `result.json` is unreadable, shows abnormal termination (`synthetic: true` / non-null `error`), or contradicts the status in `verdict.yaml`.
  A missing `result.json` is tolerated (`ended_at` is `null`)
- **Output**: `{step, status, meta: {}, source: "artifact", run_id, requested_run_id, attempt, verdict_path,
  ended_at}`. `ended_at` is the value recorded in `result.json` (ISO 8601 with tz), and `null` if it cannot be obtained
  (not supplemented with mtime or the current time). With `--require-meta`, meta is not guessed and it exits 6

#### review-poll approval evidence (`review-poll-evidence.json`, Issue #429 / #473 / #557 / #572)

When `review-poll` (`exec: [kaji, pr, review-poll]` → `review_poll_entry` → `codex_review_poll`) returns `PASS`,
it saves the approved PR, the full head SHA, and the approval signals as schema-versioned JSON in
`steps/review-poll/attempt-NNN/review-poll-evidence.json` (next to `verdict.yaml`).
Both the PR and its reviews come from `[provider.github] repo`, and so do `repository` and `pull_request.url` in the evidence. The git
remote is not read ([which PR](cli-guides/github-mode.md#213-which-pr-a-workflow-uses-kaji-issue-resolve-pr), Issue #816).
The implementation is `kaji_harness/review_poll_evidence.py` (`ReviewPollEvidenceV3` / `ReviewPollEvidenceV2`, `extra="forbid"` +
validation of invariants). The producer writes only `schema_version: 3`. `load_evidence()` and the consumer accept `2` and `3`
(`2` is to close evidence of attempts created before Issue #557. v2 does not accept the null path of security_review).

- **Basis for approval**: a `+1` reaction carries no commit SHA, so it alone is not approval. Only when the 2 signals, a bot signal
  carrying the SHA and a subsequent `+1`, are both present does it become a `PASS` candidate. The signal carrying the SHA is
  `<!-- codex-review-state:v1 {JSON} -->` in the trusted bot's review summary comment (the latest one starting with
  `<!-- codex-pull-request-review-summary -->`). The conditions: `code_review` is `status: "completed"`, `has_any_findings: false`
  with the full SHA of the current head; if there is a `security_review` for the head, it too is completed with no findings;
  there is no bot review on the head; and the `+1` was added in a second later than the summary comment's `updated_at`
  (and at or after the head commit) (Issue #473)
  - **Null path of security_review (Issue #557)**: since 2026-11 the bot returns `security_review` as `completed` with
    `has_any_findings: null`. The meaning of null is not officially defined, so following the maintainer decision (2026-11-09 / 11-12),
    only for a null aimed at the head, it is treated as "no security findings" only when, in addition to the conditions above, all of the following hold:
    (a) there is no unresolved head bot thread (at confirmation, fetch all pages of GraphQL `reviewThreads`, and count threads with
    `isResolved == false` where a comment by the trusted bot (`Bot.databaseId == 199175422`) has a `commit` /
    `originalCommit` that hits the head or cannot be proven not to be the head, as well as threads whose comments cannot all be seen),
    and (b) there is no PR Issue comment by the trusted bot other than the summary (not judged by wording). (b) is evaluated at poll time and at
    confirmation. A null `commit_sha` (#519 type), a null not aimed at the head, and violations of (a)(b) are immediately
    `BACK_FALLBACK`. `has_any_findings: true` is `RETRY` as before (code's `true` is judged before security's
    null). This acceptance depends on undocumented bot behavior (the meaning of 👍, that `true` and an inline review appear when there are findings),
    so revisit it when upstream defines or fixes the meaning of null
  - When a state exists but cannot be parsed (unknown version, multiple, broken JSON, validation failure; including a review with code_review
    `completed` and `has_any_findings: null`, or one that is `completed` but whose `commit_sha` is null), no decision is made and it is immediately `BACK_FALLBACK`
  - When the `code_review` / `security_review` of the current head (full SHA match) is `status: "failed"` (the bot could not complete the review),
    it becomes `BACK_FALLBACK` immediately, after the `RETRY` decision for `completed` with findings. Even if `eyes` remains, it does not wait for
    `IN_PROGRESS_TIMEOUT_SEC`. `failed` becomes neither a PASS candidate nor RETRY, and `has_any_findings` is not looked at.
    A security `failed` with a null `commit_sha` keeps waiting with approval pending (Issue #572)
  - When the summary has no state, PASS / RETRY is not decided (no terminal signal). If `eyes` is not observed,
    it becomes `BACK_FALLBACK` at `NO_REACTION_TIMEOUT_SEC` (60s); after it is observed, `ABORT` at `IN_PROGRESS_TIMEOUT_SEC` (1800s)
    (Issue #478)
- **Confirmation check**: when confirming a PASS candidate, `pulls/{n}` is re-fetched to check the head (right before and right after the decision).
  Approval requires an exact full SHA match, so PR commits are not fetched. If the head has moved, `ABORT` (fail-closed).
  On the null path of security_review, between these 2 head checks, the Issue comments are re-fetched and all pages of GraphQL `reviewThreads`
  are fetched, and the counts of (a)(b) are recorded in `checks.security_null_checks` (if either is 1 or more, `BACK_FALLBACK`.
  Fetch failures and shape violations (GraphQL threads are validated with a Pydantic strict model) are counted as API failures in the consecutive-failure counter, and 3 in a row give
  `ABORT`). If the state of the re-fetched summary differs from the PASS candidate, it does not confirm with the old candidate; it decides again and returns `RETRY` /
  `BACK_FALLBACK`, or re-evaluates on the next poll. close does not re-fetch these additional checks
- **Write order**: atomic write of the evidence → `PASS` verdict to stdout → the runner writes `verdict.yaml`.
  If `verdict.yaml` is PASS, the evidence always exists in the same attempt. Evidence is not written for anything other than `PASS`
- **consumer**: [`kaji close merge`](cli-guides/issue-close.md) (run by `kaji-issue-close`) finds the `review-poll` attempt from the `verdict_path` of the close step,
  validates the consistency invariants (I1 to I9) with `load_evidence()`, matches the evidence against the current PR (number, URL,
  `headRefOid`, `OPEN`), and merges with `--match-head-commit <reviewed_head.sha>` (Issue #721).
  Missing or mismatched evidence is not filled in from the current state of the PR; it stops. The presence of an Issue verdict marker is not used in the decision

**Consistency invariants (the producer and the consumer validate them with the same Pydantic models)**: if even one is missing, has the wrong type, or mismatches,
the producer does not output PASS but `ABORT` (`evidence unavailable`), and the consumer stops without merging.

| ID | Invariant |
|----|----------|
| I1 | The key sets of the top level and of each section match exactly (no extra and no missing keys). Top level is `schema_version` / `kind` / `result` / `provider` / `repository` / `pull_request` / `reviewed_head` / `approval` / `checks` / `fetched_at` / `decided_at`; `approval` is `bot` / `reaction` / `review_state`; `review_state` is `comment_id` / `url` / `comment_updated_at` / `state_version` / `code_review` / `security_review`; each review is `commit_sha` / `status` / `has_any_findings`; `checks` is `head_sha_at_start` / `head_sha_before_decision` / `head_sha_after_decision` / `current_head_bot_reviews` in v2, and v3 adds `security_null_checks` to that. The values of each review: `commit_sha` is 40-digit hex or null, `status` is a non-empty string or null, `has_any_findings` is bool or null. In v3, `security_null_checks` is null or an object with the key set `unresolved_head_bot_threads` / `bot_non_summary_issue_comments` whose values are integers of 0 or more. `schema_version` is `2` or `3` (the consumer treats anything else as an I1 violation), `kind == "kaji.review-poll.approval"`, `result == "PASS"`, `provider == "github"` |
| I2 | `repository.owner` / `name` are non-empty strings. `pull_request.number` is a positive integer; `url` starts with `https://github.com/` and ends with `/pull/<number>` |
| I3 | `reviewed_head.sha` is `^[0-9a-f]{40}$`; `committed_at` is a parsable ISO 8601 UTC |
| I4 | `approval.bot.id == 199175422`; `login` starts with `chatgpt-codex-connector` |
| I5 | `approval.reaction`: `id` is a positive integer, `content == "+1"`, `created_at` is parsable, `api_path == "repos/<owner>/<name>/issues/<number>/reactions"` |
| I6 | `review_state.comment_id` is a positive integer, `url` ends with `#issuecomment-<comment_id>`, `state_version == "v1"`, `comment_updated_at` is parsable. `code_review.commit_sha == reviewed_head.sha`, `status == "completed"`, `has_any_findings == false`. In v2, `security_review` is one of "`status == null`", "a 40-digit SHA `commit_sha` different from the head", or "`status == "completed"` and `has_any_findings == false` with the head's `commit_sha`". In v3, either it is one of "`status == null`", "a 40-digit SHA `commit_sha` different from the head, and not `status == "completed"` with `has_any_findings == null`", or "`status == "completed"` and `has_any_findings == false` with the head's `commit_sha`", with `checks.security_null_checks == null`; or it is "`status == "completed"` and `has_any_findings == null` with the head's `commit_sha`", with both counts of `checks.security_null_checks` equal to 0 (Issue #557) |
| I7 | `reaction.created_at >= floor(review_state.comment_updated_at) + 1s`, `reaction.created_at >= reviewed_head.committed_at` |
| I8 | All 3 head SHAs (`head_sha_at_start` / `head_sha_before_decision` / `head_sha_after_decision`) are `reviewed_head.sha`; `current_head_bot_reviews == 0` |
| I9 | `fetched_at` / `decided_at` are parsable, and `reaction.created_at <= fetched_at <= decided_at` |

---

## CLI support matrix

| Feature | Claude Code | Codex | Antigravity |
|------|-------------|-------|-------------|
| Non-interactive execution | `-p` | `exec --json` | `agy -p` |
| Streaming | `--output-format stream-json --verbose` | `--json` | plain stdout |
| Session resume | `--resume <session_id>` | `resume <thread_id>` | not supported (rejected by validation) |
| Approval bypass (auto) | `--permission-mode bypassPermissions` | `--dangerously-bypass-approvals-and-sandbox` | `--dangerously-skip-permissions` |
| sandbox | agent default | new: `-s workspace-write` / resume: `-c sandbox_mode="workspace-write"` | `--sandbox` |
| Model selection | `--model` | `-m` | `--model` |
| token / cost | supported | token supported | not supported |

---

## Error hierarchy

```
HarnessError
├── WorkflowValidationError    # YAML definition error
├── SeriesValidationError      # series YAML / state schema error
├── SeriesInputError           # lock / fingerprint / resume launch condition error
├── SeriesAbortedError         # stop due to member failure / inconsistent external state
├── SeriesRuntimeError         # runtime error such as child launch
├── MissingResumeSessionError  # no session to resume
├── InvalidTransition          # undefined verdict transition
├── VerdictNotFound            # no verdict block
├── VerdictParseError          # verdict YAML parse error
├── InvalidVerdictValue        # undefined verdict value
├── ConfigNotFoundError         # .kaji/config.toml not found
├── CLINotFoundError           # CLI command not found
├── CLIExecutionError          # CLI execution error
├── StepTimeoutError           # timeout
├── SkillNotFoundError         # no skill file
├── PathTraversalError         # path traversal defense
├── CycleLimitExhausted        # cycle limit reached
└── DistributionError          # bundled official assets (Issue #670)
    ├── AllowlistError         # allowlist.toml cannot be read or validated
    ├── BundleUnavailableError # no bundled data (editable install)
    └── BundleIntegrityError   # index.json invalid or hashes do not match
```

---

## Memory structure

| Layer | Medium | Purpose | Lifetime |
|---|------|------|------|
| Short-term | CLI resume session | Context continuity within the same agent | Within the session |
| Mid-term | `session-state.json`, run logs | State checks, re-running with `--from` | While the workflow runs |
| Long-term | GitHub Issue (body, comments) | Knowledge sharing across agents and sessions | Permanent |

---

## V6 → V7 migration

- V5/V6 files have been moved to `legacy/` (done in #59)

---

## Related documents

| Document | Contents |
|-------------|------|
| [ADR 003](adr/003-skill-harness-architecture.md) | Architecture decision record |
| [Workflow definition manual](dev/workflow-authoring.md) | How to write YAML definitions |
| [Skill authoring manual](dev/skill-authoring.md) | How to write skills, verdict conventions |
| [Testing conventions](dev/testing-convention.md) | S/M/L test size definitions |
| [Workflow guide](dev/workflow_guide.md) | Workflow selection criteria, overview |
| [Claude Code CLI guide](cli-guides/claude-code-cli-guide.md) | claude command specification |
| [Codex CLI Guide](cli-guides/codex-cli-session-guide.md) | codex command specification |
| [Antigravity CLI guide](cli-guides/antigravity-cli-session-guide.md) | agy command specification and the no-resume contract |
