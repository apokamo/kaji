# Workflow Definition Manual

[日本語版](workflow-authoring.ja.md)

How to write the YAML workflow definitions that kaji_harness loads.

## Prerequisites

A project that runs workflows needs `.kaji/config.toml`. It serves as the marker of the project root.

```toml
# .kaji/config.toml (minimal configuration)
[paths]
artifacts_dir = ".kaji/artifacts"     # Required: where artifacts are stored
skill_dir = ".claude/skills"          # Required: skill directory

[execution]
default_timeout = 1800               # Required: default timeout value (seconds)
```

The above is the minimal configuration required to run a workflow. For the source of truth on every section / key
of `.kaji/config.toml` / overlay (type / default / validation rules / overlay merge), see the
[configuration reference](../reference/configuration.md).

> **How `artifacts_dir` is resolved** (Issue #177): when a relative path is given, `kaji run` resolves it relative to the main worktree (the worktree that has `provider.<type>.default_branch` checked out). Even if `kaji run` is executed inside a feature worktree, artifacts/logs are collected under the main worktree, so logs are not lost by `git worktree remove`. Absolute paths are used as is.

> **The runner backend is the responsibility of the repository config** (Issue #224 / #230): whether an agent step is started with the headless CLI or with the interactive CLI in a Herdr pane is chosen with `[execution] agent_runner` (or `kaji run --agent-runner`). This is the **responsibility of the repository config / runtime option**, and is not written in the step definitions of a workflow YAML. Steps stay backend-independent. Details: [Interactive Terminal Runner guide](../cli-guides/interactive-terminal-runner.md).

## File layout

Workflow YAMLs are split into two lines by ownership. This section is the source of truth for the official / custom contract.

```text
.kaji/wf/
├── official/                       # Provided, updated, and tested by kaji
│   ├── dev.yaml
│   ├── docs.yaml
│   └── incident.yaml
└── custom/                         # Repository-specific, managed by the user
    ├── dev/
    │   └── dev-small.yaml             # For small fixes whose design decisions are already made (on trial)
    └── operations/
        └── starter-sync.yaml
```

`custom/operations/` is the category for incident response, maintenance, and migration workflows. Because Git cannot
track empty directories, the practice has been not to create it until a real file is needed, and the managed starter
sync (`starter-sync.yaml`) exists as its first real file.

Files directly under `official/` are for the GitHub provider.
Provider consistency is also verified fail-fast through each YAML's `requires_provider`. Until kaji officially provides
a forge provider other than GitHub, provider-symmetric directories such as `official/github/` are not created.

### Ownership

| Location | Owner | Updated by kaji |
|----------|-------|-----------------|
| `.kaji/wf/official/**` | kaji (officially provided) | ✅ May be updated by a Release |
| `.kaji/wf/custom/**` | Repository user | ❌ kaji does not touch it |

### Do not edit official directly

Users of downstream repositories do not edit `official/**` directly. Changes would be lost with a kaji update, or would
conflict at update time. If you want to change agent / model / effort, copy the file to `custom/**` and manage it there.

```bash
mkdir -p .kaji/wf/custom/dev
cp .kaji/wf/official/dev.yaml .kaji/wf/custom/dev/dev-opus.yaml
# Set name: to the new filename stem (dev-opus), and edit agent / model / effort
kaji validate .kaji/wf/custom/dev/dev-opus.yaml
```

`name:` must match the filename stem (on the official side, this invariant is pinned by pytest).

### Shipping official workflows

Every `.kaji/wf/official/*.yaml` must be listed in `[workflows] include` of
`kaji_harness/distribution/allowlist.toml` (Issue #670); the build ships it in the wheel and sdist together with
the skills its `skill:` steps use. An official workflow that is not listed, or a `skill:` that is not shipped, stops
`make check`. Procedure: [distribution.md](distribution.md).

### Responsibility boundary of quality assurance

| Target | pytest (inventory / contract / structural and routing invariants) | `make validate-workflows` (L1/L2/L3) |
|--------|:---:|:---:|
| `.kaji/wf/official/**/*.yaml` | ✅ | ✅ |
| `.kaji/wf/custom/**/*.yaml` | ❌ (intentionally out of scope) | ✅ (tracked ones) |

kaji's pytest structurally excludes custom by using `official/` as the glob root
(it is not an exclusion-list approach, so adding a custom category does not leak into the official regression tests).
Tracked custom YAMLs are statically verified by `make validate-workflows` at L1 (parse / schema) / L2 (reference
consistency within the workflow) / L3 (skill metadata resolution).

Therefore **syntax and reference breakage** in custom workflows can be detected by static verification, but
**behavior** regressions are not detected by kaji's test suite. This is an intentional trade-off that prioritizes the
ownership boundary.

## Overall structure

```yaml
name: dev                          # Required: workflow name
description: "Design → implement → PR flow" # Required: description
execution_policy: auto             # Required: auto / sandbox / interactive
default_timeout: 600               # Optional: default timeout for the whole workflow (seconds)
workdir: /home/user/project        # Optional: default working directory for all steps
requires_provider: github          # Optional: github / any (default: any)

cycles:                            # Optional: loop cycle definitions
  <cycle-name>:
    entry: <step-id>
    loop: [<step-id>, ...]
    max_iterations: 3
    on_exhaust: ABORT

steps:                             # Required: list of steps (executed from top to bottom)
  - id: <step-id>
    skill: <skill-name>
    agent: claude                  # claude / codex / antigravity (may be omitted only for exec_script skills)
    on:
      PASS: <next-step-id>
      RETRY: <step-id>
```

### When `agent` may be omitted (exec_script skill)

When `exec_script` is declared in a skill's SKILL.md frontmatter, a step that calls that skill may omit
`agent` / `model` / `effort`. The harness does not start an agent; it runs the Python module named in `exec_script`
directly as a subprocess with ``python -m <module>``
(see `docs/dev/skill-authoring.md` § exec_script).

```yaml
# OK: a skill with exec_script frontmatter may omit agent
- id: summarize-artifacts
  skill: summarize-artifacts
  on:
    PASS: close
    ABORT: end
```

`kaji-review-poll` can also be started standalone and reused as an exec_script skill, but the official workflows
(`official/dev.yaml` / `official/docs.yaml`) and their custom variants dispatch it through the installed `kaji` CLI
(`kaji pr review-poll` → `review_poll_entry`) with `exec: [kaji, pr, review-poll]`.
The source of truth for dispatch is the `exec` step on the workflow YAML side.

Verification layers (consistent with the exec_script specification in `docs/dev/skill-authoring.md`):

| Layer | Location | Contents |
|-------|----------|----------|
| L1: YAML parse/schema | `kaji_harness/workflow.py` | Verifies YAML parsing, types, required fields, mutual exclusion, and allowed values |
| L2: workflow reference consistency | `kaji_harness/workflow.py` | Verifies references within the workflow, such as step ID uniqueness, step/cycle transition targets, resume, verdicts, and reachability |
| L3: skill metadata | `kaji_harness/preflight.py` | Verifies the skill's existence, its frontmatter, and the conditions for omitting `agent`. Specifying `exec_script` together with agent/model/effort is a warning |

`preflight_workflow_path()` implements L1→L2→L3, and `preflight_workflow()` implements L2→L3 for an already loaded
workflow, as shared implementations. `kaji validate`, `kaji run`, `kaji recover`, and each series entry point use this
preflight, so the validation rules are not implemented separately for each entry point.


### exec-step (script step)

A step can have `exec` instead of `skill`. An `exec:` step is a deterministic step that **runs the declared command
directly as a subprocess without going through the skill layer** (Issue #205). "Deterministic processing closed within
that workflow", such as ad-hoc metrics collection / artifact dumps / external CLI calls, can be declared in
workflow.yaml alone without adding a single SKILL.md file.

```yaml
# String form (split into argv with shlex.split)
- id: collect-metrics
  exec: python -m kaji_harness.scripts.collect_metrics
  timeout: 120
  on: { PASS: end, ABORT: end }

# List form (safe when arguments contain spaces or special characters)
- id: artifact-dump
  exec: ["python", "-m", "kaji_harness.scripts.dump_artifacts", "--issue", "205"]
  on: { PASS: end }
```

exec-step rules:

- **Mutual exclusion**: cannot be specified together with `skill`. A step is either a skill-step or an exec-step.
- **Agent-only fields are forbidden**: `agent` / `model` / `effort` / `resume` /
  `max_budget_usd` cannot be specified (they are meaningless because an exec-step does not call an LLM). Specifying
  them raises `WorkflowValidationError`. The allowed fields are `id` / `exec` / `timeout` / `workdir` / `on`.
- **Readability invariant**: because an exec-step cannot have `agent`, the invariant **presence of `agent` = whether
  an LLM cost is incurred** holds from workflow.yaml alone.
- **Execution**: argv is started with `shell=False` (shell metacharacter expansion and injection structurally cannot
  occur). cwd follows the workdir resolution rule (step.workdir → workflow.workdir → project_root).
- **context env**: the same `KAJI_*` environment variables as an `exec_script` skill (`KAJI_ISSUE_ID` /
  `KAJI_STEP_ID` / `KAJI_WORKTREE_DIR` / `KAJI_VERDICT_PATH` and so on) are injected. A script can signal completion
  through the artifact-primary path of writing `verdict.yaml` to `KAJI_VERDICT_PATH`.
  In addition, an attempt-specific temporary working directory is injected as `KAJI_TMP_DIR` / `TMPDIR` / `TMP` /
  `TEMP` (same value, Issue #407). Agent steps receive only these 4 variables and `KAJI_VERDICT_CONTRACT`, which points
  to the verdict publication contract (Issue #568). For details, see the exec_script input table in
  [skill-authoring.md](./skill-authoring.md).
- **Verdict resolution**: artifact → stdout, in that order (since Issue #449, exec steps **do not use the comment
  fallback**. A verdict left only in an Issue comment is not adopted). Because it is a deterministic step, it
  **does not call the AI formatter fallback** (to prevent fabrication).
- **fail-loud**: a subprocess exit code != 0 is `ScriptExecutionError`, and exceeding the timeout is
  `StepTimeoutError`. The runner records an ABORT verdict in the attempt and re-raises the original exception
  (regardless of whether stdout contains a verdict).
- **Verification layers**: mutual exclusion, types, and required fields fail fast both at parse (`load_workflow`) and
  in `validate_workflow`. `kaji validate` / runner preflight skip skill resolution for exec-steps
  (because no skill file is needed).

#### Choosing between `exec:` and `exec_script:`

`exec_script:` (SKILL.md frontmatter, Issue #204) and `exec:` (step field, this feature) **coexist**. Both are
deterministic subprocess dispatch, but their purposes differ.

| Aspect | `exec:` (step field) | `exec_script:` (skill frontmatter) |
|--------|----------------------|------------------------------------|
| Where declared | A step in workflow.yaml | SKILL.md frontmatter (the step references it with `skill:`) |
| Skill file | Not needed | Required |
| Command run | Any argv (`shell=False`) | Fixed to `python -m <module>` (Python dotted-path restriction) |
| Reusability | Workflow-local (dedicated to that workflow) | Can be shared across multiple workflows as a named skill |
| Documentation surface | Only comments in workflow.yaml | Background and usage can be written in SKILL.md |

- **Prefer `exec:`**: ad-hoc / inline deterministic steps closed within that workflow. Things that need neither reuse
  nor detailed documentation, such as metrics collection, artifact dumps, and external (non-Python) CLI calls.
- **Prefer `exec_script:`**: named, reusable deterministic skills with documentation value. The safety restriction of
  limiting to Python modules also pays off. As an exception, `kaji-review-poll` keeps its standalone start and reuse
  contract in SKILL.md, while the builtin workflows start the entry module directly with an `exec` step.


### `requires_provider`

Introduced in Phase 4. Declares the provider a workflow requires. When `kaji run` starts, it is checked against
`config.provider.type`, and a mismatch fails fast with **exit 2**.

| Value | Meaning |
|-------|---------|
| `github` | Requires forge features such as `kaji-i-pr` / `kaji-pr-fix` / `kaji-pr-verify` / `kaji pr ...` through the GitHub path |
| `any` | Provider-neutral. Design only / Issue operations only, and does not call the forge |

When unspecified, it is `any` (to avoid breaking existing workflows).

**Recommended migration for custom workflows**:

- A custom workflow that includes forge features (`kaji-i-pr` / `pr-*` skills / `kaji pr ...`) can opt in to early
  fail-fast protection by adding `requires_provider: github`
- A custom workflow without this change is not protected by this guard, and stops near the end of the workflow as
  before (the guard only provides early detection through fail-fast; the semantic behavior of the workflow does not
  change)

`kaji validate` verifies the **validity of the value** (enum) of `requires_provider`, but the check against
`config.provider.type` happens only in `kaji run`. `kaji validate` uses the configuration to resolve tiers
with profiles, without checking the provider match.

## Step fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `id` | str | ✅ | Step ID. Alphanumerics and hyphens. Must be unique within the workflow (duplicates raise `WorkflowValidationError`). **Validation scope**: only the type (non-empty str) is enforced at parse time (Issue #357). The alphanumerics-and-hyphens format is a documented contract but is not enforced by validation |
| `skill` | str | △ | Skill name (lookup key for `<agent>.skills/<name>`). Mutually exclusive with `exec` (see "skill-step and exec-step" below) |
| `exec` | str \| list[str] | △ | Command/argv to run directly. Mutually exclusive with `skill`. See "exec-step (script step)" |
| `agent` | str | △ | `claude` / `codex` / `antigravity`. Required together with `model` and `effort` in direct form; omitted in tier form. Cannot be specified for exec-steps / may be omitted for exec_script skills |
| `on` | mapping | ✅ | Mapping from verdict → next step ID. Must be non-empty |
| `tier` | str | — | Role-and-strength class resolved by the selected profile (Issue #612). Exclusive with `agent` / `model` / `effort`. Cannot be specified for exec-steps |
| `model` | str | △ | Model name. Required in direct form; omitted in tier form. Cannot be specified for exec-steps |
| `effort` | str | △ | Required in direct form; omitted in tier form. Written with the allowed values for each agent. See "effort values" below. Cannot be specified for exec-steps |
| `max_budget_usd` | float | — | Cost cap (USD). Cannot be specified for exec-steps |
| `timeout` | int | — | Timeout (seconds). Fallback: step.timeout → workflow.default_timeout → config.execution.default_timeout. For agent steps, a hard deadline measured from the start of the attempt (see "Timeout and attempt deadline" below) |
| `workdir` | str | — | Working directory (absolute path). Fallback: step.workdir → workflow.workdir → project_root |
| `resume` | str | — | Step ID to resume (continue the session of the same agent). Cannot be specified for exec-steps |

> **`△` for `skill` / `exec` (exactly one required)**: a step must be **exactly one** of a **skill-step** with
> `skill` or an **exec-step** with `exec`. Specifying both / neither raises
> `WorkflowValidationError` (fail-fast both at parse and in `validate_workflow`).

> **Who runs a step (Issue #612)**: write exactly one of three forms. (1) **tier form**: `tier:` only
> (`^[a-z][a-z0-9-]*$`); the profile selected by `kaji run --profile` / `[execution] profile` maps it to
> `agent` / `model` / `effort` (see [configuration.md § `[profiles]`](../reference/configuration.md)).
> (2) **direct form**: all of `agent`, `model`, and `effort` (pins the assignment). (3) **agent-less**: none
> of them (exec-steps and `exec_script` skills). Mixing `tier` with any direct key, or writing only one or
> two of the direct keys, is a `WorkflowValidationError` at load time. `kaji validate` checks tier
> workflows with every profile; `--show-resolved` prints the resolved table.

When `agent` is specified, it must be one of `claude` / `codex` / `antigravity`.
Model names vary by agent, so they are not subject to enum validation.

### effort values

The allowed **lowercase** values differ by agent. A runtime validator rejects values using the per-agent allowed
values when `workflow.py` parses the YAML, so writing a value outside this specification (especially uppercase
`High` / `xHigh`) raises `WorkflowValidationError`.

| agent | Allowed values (lowercase) | Primary source |
|-------|----------------------------|----------------|
| `claude` | `low`, `medium`, `high`, `xhigh`, `max` | The `--effort` enumeration in `claude --help` |
| `codex` | `none`, `minimal`, `low`, `medium`, `high`, `xhigh` | codex error message: `expected one of \`none\`, \`minimal\`, \`low\`, \`medium\`, \`high\`, \`xhigh\` in \`model_reasoning_effort\`` |
| `antigravity` | `low`, `medium`, `high` | The `--effort` enumeration in AGY v1.1.6 `agy --help` |

> **Pitfall (difference between UI display and YAML values)**: the interactive UIs of both claude and codex display
> effort in **uppercase** (`Low` / `Medium` / `High` / `Extra high`).
> However, the internal values passed to the CLI are **lowercase**. If you copy the UI display into YAML as is,
> the workflow stops with ERROR on the codex side with `unknown variant 'High'` (the claude side may pass through
> implicit lowercasing, but the allowed-value policy is unified).

Adopted policy (Issue #376): an **agent capability registry** is kept in
`kaji_harness/agents.py`, looked up by `step.agent`, and used to reject values.
Values are not restricted to the common subset (`low/medium/high/xhigh`) (so that claude `max` / codex
`none/minimal` remain usable in the future). When adding a new agent, add its definition to
`AGENT_CAPABILITIES`.

### `on` mapping

The `PASS` key is required for every step. Its value is a **step ID** or **`end`**.
Agent-backed skills, exec_script skills, and direct exec can all produce `PASS` on success, so there is no exception
by step kind.

| verdict | Meaning |
|---------|---------|
| `PASS` | Success. Go to the next step |
| `RETRY` | Retry. Re-run the same step |
| `BACK` | Send-back. Re-run an earlier step |
| `ABORT` | Abort. Stop the whole workflow |

Specifying `end` as a value ends the workflow.

#### `BACK_*` prefix extension

When you want to resolve the send-back target by root cause, you can define additional verdicts in the form `BACK_*`
(suffix of one or more characters). Example: `BACK_DESIGN: design` / `BACK_IMPLEMENT: implement`.

- The standard statuses remain the 4 kinds `PASS / RETRY / BACK / ABORT`. `BACK_*` is an **extension point**
- The suffix of `BACK_*` is limited to **uppercase alphanumerics + underscore (`[A-Z0-9_]+`)**.
  Because the relaxed verdict parser (`kaji_harness/verdict.py:_parse_relaxed_fields`) normalizes the status with
  `.upper()`, allowing lowercase / mixed case would pass the validator but be converted to a different status on the
  parser fallback path and cause `InvalidVerdictValue`
- `BACK_*` is formally accepted by `validate_workflow`. The meaning of the suffix is defined by the workflow designer
- `BACK_` alone (empty suffix) and lowercase / mixed-case suffixes such as `BACK_design` are invalid and rejected by `validate_workflow`
- Like `BACK` / `ABORT`, `BACK_*` requires the verdict's `suggestion` field
- When a shared skill is used in multiple workflows, each workflow's `step.on` keys are injected into the skill via
  the prompt (`valid_statuses = list(step.on.keys())` at `prompt.py:75, 92-97`). The skill side treats these valid
  statuses in the prompt as authoritative, and does not return statuses the YAML does not allow
- `cycle.on_exhaust` shares the same check function (`BACK_DESIGN` and so on can be specified)

## Cycle definitions

Declare loops such as review → fix → verify.

```yaml
cycles:
  code-review:
    entry: review-code      # Entry step into the cycle
    loop:                   # Loop steps on RETRY
      - fix-code
      - verify-code
    max_iterations: 3       # Counts fix→verify as 1 iteration
    on_exhaust: ABORT       # Verdict issued when max_iterations is reached
```

**Constraint**: `on.RETRY` of the last step in `loop` must point to the first step in `loop`.

**Constraint**: a **self-RETRY step** whose `on.RETRY` points to itself (for example, the 1-step loops of `implement` /
`final-check`) must belong to the `loop` of some cycle, and must be the last step in that `loop` (the only element for
a 1-step cycle). The runner enforces the RETRY limit only through cycles (the increment condition is
"the step is `cycle.loop[-1]` and the verdict is `RETRY`"), so a self-RETRY step that belongs to no cycle does not get
`max_iterations` applied and can loop forever. If it cannot be put into a cycle, confirm that the self-RETRY edge is
dead (the producer skill does not return RETRY) and remove the edge. This invariant is verified mechanically by
`tests/workflows/test_self_retry_cycle_membership.py`.

**Recovering from `on_exhaust: ABORT`** (Issue #189): when `max_iterations` is reached, the run stops with the
`on_exhaust` verdict (usually `ABORT`). `cycle_counts` in `session-state.json` persists across runs, so re-running with
only `--from` makes the same cycle exhaust again immediately. After a human fixes the Issue body or the design document,
specifying `kaji run <wf> <issue> --from <step in the cycle> --reset-cycle` resets only the `cycle_counts` of the target
cycle to `0` and resumes (for details, see `--reset-cycle` in the "Run commands" section).

## Timeout and attempt deadline

The timeout of an agent step is a **hard deadline measured from the attempt start time**, and it is not extended
(Issue #421).

- **Resolution order**: `step.timeout` → `workflow.default_timeout` → `config.execution.default_timeout` (unchanged).
  The resolved value becomes `timeout_seconds` of `AttemptDeadline` (`kaji_harness/deadline.py`)
- **The start point is taken only once**: at attempt start (right before prompt generation), the runner takes the UTC
  wall clock and `time.monotonic()` at the same time with `AttemptDeadline.start()`. This single value is distributed
  to (1) the prompt context variables `step_timeout_seconds` / `attempt_started_at_utc` / `attempt_deadline_utc`, (2)
  the hard deadline of the headless / Herdr runners, and (3) `started_at` in `result.json`. The displayed deadline and
  the actual deadline share the same start point
- **Position of the start point**: in the interactive terminal (Herdr), the startup time of the pane / launcher is also
  included in the timeout (previously it was measured from after startup; the difference is usually a few seconds). If
  pane startup cannot proceed before the deadline, the pane is not started and the result is `StepTimeoutError`. The wait
  for the Herdr launcher to start is `min(launcher limit of 10 seconds, attempt deadline)`, and if the attempt deadline
  comes first, it follows the normal timeout path (session resolution, pane cleanup), not a launcher failure
- **Headless transient retry**: retries are limited to the remaining time of the attempt deadline. If the backoff wait
  is at least the remaining time, it neither waits nor restarts, and returns the original error (previously each retry
  restarted with the full timeout). The retry count limit (3 times) is unchanged
- **No extension**: there is no automatic timeout extension and no unlimited retry. Cycle `max_iterations`, the
  `timeout` values in each workflow YAML, and verdict-last (publishing `verdict.yaml` last, after external side effects
  are complete; agent steps use `kaji verdict publish` (Issue #568).
  [ADR 005](../adr/005-artifact-primary-verdict.md)) also do not change
- **Limits of wall-clock estimation**: the hard deadline is judged with the monotonic clock, but the remaining time an
  agent sees with `date -u` is an estimate based on the wall clock. If the wall clock runs faster than the monotonic
  clock during execution (about 10% in Incident #393), the remaining time looks shorter than the real remaining time
  (the conservative side). Conversely, if it runs slower, it looks longer than the real remaining time, so the skill side
  takes a reserve time (reserve time R in `kaji-issue-implement`) and wraps up early. R absorbs errors within that range, and
  does not guarantee arbitrary clock correction
- **Pre-deadline checkpoint**: the procedure when work cannot be completed within the deadline (statuses only from the
  keys of `step.on`) is defined by the skill. `kaji-issue-implement` hands off to the next attempt with the existing `RETRY`
  (counted by the `implementation` cycle). For how to write the rule, see [skill-authoring.md](skill-authoring.md)
  § Execution deadline and pre-deadline checkpoint

### Placement of long-running acceptance

Acceptance processing that does not fit deterministically within the timeout of one attempt, such as a nested full
workflow, dogfooding that includes external agents, or repeated acceptance in a fresh environment, is not placed in a
single step attempt. At the design stage (`kaji-issue-design` / `kaji-issue-review-design`), either show numeric grounds (bounded
grounds) that the whole attempt of the target step fits within the timeout, or split it into an independent acceptance
step or a separate workflow. Do not handle it by extending the timeout. The design document has a section for this only
when the change includes such acceptance processing.

## execution_policy

**Required field** (a validation error when unset).

| Value | Behavior |
|-------|----------|
| `auto` | Uses each agent's auto-approval flag |
| `sandbox` | Runs automatically inside a sandbox (restricts file writes) |
| `interactive` | Approval flow enabled (with human confirmation) |

### CLI flags by agent

| policy | Claude | Codex | Antigravity |
|--------|--------|-------|-------------|
| `auto` | `--permission-mode bypassPermissions` | `--dangerously-bypass-approvals-and-sandbox` | `--dangerously-skip-permissions` |
| `sandbox` | (no flag) | `-s workspace-write` | `--sandbox` |
| `interactive` | (no flag) | (no flag) | (no flag) |

In Antigravity, sandbox (containment) and permission (tool approval) are separate axes.
No approval bypass is added to the `sandbox` policy. This mapping is shared by both the headless and the interactive
terminal runners.

## resume (session continuation)

Specify it when carrying over context within the same agent.

`agent: antigravity` does not support resume because a public session ID cannot be obtained.
If `resume:` is specified, `kaji validate` and the pre-run preflight return a `WorkflowValidationError` that includes
the step name, the agent name, and the `resume` capability.

```yaml
steps:
  - id: design
    skill: design
    agent: claude
    on:
      PASS: implement

  - id: implement
    skill: implement
    agent: claude
    resume: design          # Continue the session of the design step
    on:
      PASS: end
```

If the `agent` differs from the `resume` target step, it is a validation error.

### Removed fields

#### `inject_verdict`

`inject_verdict` was removed from the engine and the public workflow schema in Issue #383 (the full-removal stage of
Issue apokamo/kaji#310). A step containing this key becomes a **`WorkflowValidationError` at L1 parse time**, and
none of `kaji validate` / `kaji run` / `kaji recover` / series member validation silently ignore it; they fail fast
(regardless of the value's truthiness; the decision is based only on the key's presence). For details of the breaking
change, see the corresponding `[Unreleased]` BREAKING entry in `CHANGELOG.md`.

**How to detect**: `rg -n 'inject_verdict' .kaji/wf/` (no impact if there are 0 hits).

**How to migrate**:

- For session continuation within the same agent, replace it with `resume: <step-id>` (recommended, first choice).
- For steps where `resume` cannot be used, such as cross-agent ones, explicitly obtain the target step's latest
  verdict with `kaji issue resolve-verdict <issue-id> --step <step-id>`. In an agent step, pass the
  `[verdict_path]` injected into the prompt as `--current-verdict-path [verdict_path]`. This allows resolution from the
  same run's `verdict.yaml` (latest attempt) even when the producer's verdict marker is missing
  (exec / exec_script steps automatically use the runner-injected `KAJI_VERDICT_PATH`). If the marker exists, the
  marker takes precedence as before. For the output contract, see
  [shared_skill_rules.md](shared_skill_rules.md) § resolve-verdict consumer.

```yaml
# Before (removed; raises an error)
steps:
  - id: fix-code
    skill: kaji-issue-fix-code
    agent: claude
    inject_verdict: true
    on:
      PASS: end

# After (session continuation within the same agent)
steps:
  - id: fix-code
    skill: kaji-issue-fix-code
    agent: claude
    resume: review-code
    on:
      PASS: end
```

## Complete sample

```yaml
name: dev
description: "Standard design → implement → code review flow"
execution_policy: auto

cycles:
  code-review:
    entry: review-code
    loop:
      - fix-code
      - verify-code
    max_iterations: 3
    on_exhaust: ABORT

steps:
  - id: design
    skill: kaji-issue-design
    agent: claude
    model: claude-sonnet-4-6
    effort: medium
    on:
      PASS: implement
      ABORT: end

  - id: implement
    skill: kaji-issue-implement
    agent: claude
    resume: design
    on:
      PASS: review-code
      ABORT: end

  - id: review-code
    skill: kaji-issue-review-code
    agent: codex
    on:
      PASS: final-check
      RETRY: fix-code
      BACK: design
      BACK_IMPLEMENT: implement
      ABORT: end

  - id: fix-code
    skill: kaji-issue-fix-code
    agent: claude
    on:
      PASS: verify-code
      ABORT: end

  - id: verify-code
    skill: kaji-issue-verify-code
    agent: codex
    resume: review-code
    on:
      PASS: final-check
      RETRY: fix-code
      ABORT: end

  - id: final-check
    skill: kaji-i-dev-final-check
    agent: claude
    on:
      PASS: pr
      RETRY: final-check
      ABORT: end

  - id: pr
    skill: kaji-i-pr
    agent: claude
    model: sonnet
    on:
      PASS: end
      RETRY: pr
      ABORT: end
```

## Run commands

```bash
# Normal run (from the first step)
kaji run .kaji/wf/official/dev.yaml 57

# Resume partway (specify the start step with --from)
kaji run .kaji/wf/official/dev.yaml 57 --from fix-code

# Single run (run only 1 step and exit)
kaji run .kaji/wf/official/dev.yaml 57 --step review-code

# Stop right before dispatching the given step (exclusive barrier; the given step is not run)
kaji run .kaji/wf/official/dev.yaml 57 --before implement

# Combined with `--from`: run only the fix loop (from A up to just before B)
kaji run .kaji/wf/official/dev.yaml 57 --from fix-design --before implement

# Recovery after cycle exhaust (on_exhaust: ABORT): reset the target cycle's iteration count to 0 and resume
kaji run .kaji/wf/official/dev.yaml 57 --from review-code --reset-cycle

# Specify the starting directory for config discovery (different from the YAML workdir)
kaji run .kaji/wf/official/dev.yaml 57 --workdir ../kaji-feat-57

# Suppress streaming display of agent output
kaji run .kaji/wf/official/dev.yaml 57 --quiet
```

**Note**: `--from` and `--step` are mutually exclusive options (cannot be specified together). `--step` and `--before` are also mutually exclusive. `--reset-cycle` requires `--from` as its partner; specifying it without `--from` is a definition error (exit 2).

### Choosing between `--from` / `--step` / `--before` / `--reset-cycle`

| Flag | Meaning | Is the given step run? | Loop behavior |
|------|---------|------------------------|---------------|
| `--from <step>` | Specifies the start point (runs from the given step) | ✅ Run | As usual |
| `--step <step>` | Single run (runs only 1 step and exits) | ✅ Run | No looping |
| `--before <step>` | Specifies the stop point (stops right before dispatch) | ❌ Not run | As usual until the barrier is reached |
| `--reset-cycle` (requires `--from`) | Resets the `cycle_counts` of the cycle that the `--from` step belongs to to `0`, then runs | Follows the semantics of `--from` | The cycle counts again as usual after the reset |

`--from` / `--step` can specify only steps reachable on the canonical graph traced through `on` transitions with the
workflow's first step as the root. They cannot be used to declare an isolated step dedicated to partial runs as an
additional root.

**Semantics of `--reset-cycle`**:

- Resolves the cycle that the step pointed to by `--from <step>` belongs to with `workflow.find_cycle_for_step()`, and before the workflow starts, resets only that cycle's `cycle_counts[<cycle>]` to `0`. Other cycles' counts / `step_history` / `last_transition_verdict` are not changed.
- If the `--from` step is a linear step that belongs to no cycle, it is treated as misuse and is a definition error (exit 2).
- On misuse (`--from` not specified / a step outside any cycle specified), `session-state.json` is not rewritten at all.

**Semantics of `--before`**:

- An exclusive barrier that stops the moment "the step ID about to be dispatched next" matches the `--before` value.
- Loops (such as `verify ⇄ fix`) run as many times as needed until PASS, and it stops when the transition target after PASS matches the barrier value.
- If branching means the barrier is never reached and the workflow completes naturally, a WARN log (`stop point '<X>' was never reached; workflow completed naturally`) is written to stderr and it exits with exit code 0.
- `--before end` is allowed (equivalent to the default behavior).
- Specifying a step ID that does not exist in the workflow is a definition error at startup (exit 2).

**Caution when combining with `resume:`**: in a workflow that places a step with `resume:` right after the barrier, if you stop with `--before` and then resume with `--from`, the earlier agent's context is carried over through `SessionState`, so depending on when the barrier is inserted, context consistency can break. Place barriers as "stop points for human review" at positions that do not require context continuation.

### Validation

You can verify a workflow YAML before running it:

```bash
# Validate a single file
kaji validate .kaji/wf/official/dev.yaml

# Validate multiple files at once
make validate-workflows   # validates tracked official + custom at once
```

`kaji validate` verifies L1/L2/L3 at once: not only the YAML parse/schema, but also step/cycle reference consistency
and the existence and frontmatter of skills against the configured `paths.skill_dir`.
Static verification also checks the agent enum, `on.PASS` of every step, and reachability from the first step.
A cycle's `entry` / `loop` and a step's `resume` are not execution transitions, so they are not counted as edges for
reachability. All violations are aggregated as `WorkflowValidationError`.

**Example output**:

```
✓ .kaji/wf/official/dev.yaml
✗ .kaji/wf/custom/dev/bad.yaml
  - Step 'review' transitions to unknown step 'fix' on RETRY

Validation failed: 1 of 2 files had errors.
```

- Success: `✓ <filename>` is written to stdout, exit 0
- Failure: `✗ <filename>` + error details are written to stderr, exit 1
- No arguments: argparse error, exit 2

### Exit codes

| Exit code | Meaning |
|-----------|---------|
| 0 | Normal exit |
| 1 | Workflow ABORT or unexpected error |
| 2 | Definition error (invalid YAML, skill not found, argument error, `.kaji/config.toml` not found, etc.) |
| 3 | Runtime error (CLI execution failure, timeout, verdict parse failure, etc.) |

## Related documents

- [Skill authoring manual](skill-authoring.md)
- [Architecture](../ARCHITECTURE.md)
