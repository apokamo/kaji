# kaji

Language: English | [Japanese](https://github.com/apokamo/kaji/blob/main/README.ja.md)

[![PyPI](https://img.shields.io/pypi/v/kaji)](https://pypi.org/project/kaji/)
[![Downloads](https://img.shields.io/pypi/dm/kaji)](https://pypi.org/project/kaji/)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://github.com/apokamo/kaji/blob/main/pyproject.toml)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue)](https://github.com/apokamo/kaji/blob/main/LICENSE)

https://github.com/user-attachments/assets/b1e3fb2e-6b92-4798-8f4c-0227b0727ce1

<p align="center">
  <a href="https://github.com/apokamo/kaji/blob/main/docs/assets/demo.mp4">Watch the terminal demo (MP4)</a>
</p>

Closed-loop agentic development for Claude Code, Codex, and Antigravity CLI.

kaji turns an issue into a resumable design -> implement -> review -> fix
-> verify -> PR loop, with human-in-the-loop gates and artifact-backed
verdicts. It is built for developers who want AI agents to do real work without
turning the development process into a black box.

**What one run does.** `kaji run .kaji/wf/official/dev.yaml <issue-id>` takes a
GitHub issue from a readiness review through design, implementation, code
review, a pull request, and PR review to close. Most steps run Claude Code,
Codex, or Antigravity CLI with a skill; some run a command directly, such as
the step that polls the PR review state. Every step ends with a verdict such as
`PASS`, `RETRY`, `BACK` (or a named variant like `BACK_IMPLEMENT`), or `ABORT`.
kaji reads that verdict and picks the next step from the workflow YAML. Review
loops stop at a set number of iterations.

**What stays with you after the run:**

- the pull request and its commits. The final `close` step merges the PR, then
  deletes the work branch and its worktree.
- on the issue: the PR number and the design document, added to the issue body
  (the draft from `draft/design/`, or the version promoted into `docs/`), and
  the report comments that steps such as the readiness review, design review,
  code review, and final check post, each ending with its verdict
- for each step attempt, a directory
  `.kaji-artifacts/<issue>/runs/<run_id>/steps/<step>/attempt-NNN/` with
  `verdict.yaml`, `result.json`, and the step's output (`stdout.log` /
  `console.log`, or `terminal.log` with the interactive runner). Agent steps
  also keep `prompt.txt`, the prompt sent to the agent. These show why each
  transition happened.

If a run stops, `--from <step>` starts it again from the step you name. That
step's preconditions still apply: a step that continues an earlier agent
session (for example `fix-design`, which continues `design`) needs that
session, and a review loop that reached its iteration limit also needs
`--reset-cycle`. See [Run a workflow](https://github.com/apokamo/kaji#run-a-workflow).

**Next:** [Quick start](https://github.com/apokamo/kaji#quick-start) · [How it works](https://github.com/apokamo/kaji#how-it-works) ·
[Stability and breaking changes](https://github.com/apokamo/kaji/blob/main/docs/reference/stability.md)

> `kaji` means "rudder" in Japanese: the human keeps direction, agents do the
> rowing.

## Quick start

The shortest path: ask your AI agent (Claude Code, Codex, ...) in the root of your repository:

```text
Install kaji in this repository by following https://github.com/apokamo/kaji/blob/main/INSTALL.md
```

[INSTALL.md](https://github.com/apokamo/kaji/blob/main/INSTALL.md) walks the agent from a read-only survey
through `uv tool install kaji`, `kaji init`, `kaji doctor`, and your first Issue to the first `kaji run`,
asking for your approval before every external change. It keeps your `AGENTS.md`, `CLAUDE.md`, and custom
skills, and proposes procedure lines (with the bundled `/kaji-onboard` skill) only when your repository
does not document them yet. The steps below do the same by hand.

### Prerequisites

- Python 3.11 or newer
- `uv`
- Claude Code, Codex, or Antigravity CLI (`agy`) installed for the agents you want to run
- `gh` 2.50.0 or newer, authenticated, if you use GitHub-backed issue and PR operations
- [Herdr](https://herdr.dev/) 0.8.2 or newer if you use the interactive terminal runner
- A git repository with a remote on `github.com`. `kaji init` puts the kaji skills under `.claude/skills/`

If you run Claude Code, note that kaji's agent instructions live in `AGENTS.md` (there is no root
`CLAUDE.md`). Claude Code reads `AGENTS.md` only under these conditions:

- Claude Code v2.1.277 or newer. Some sessions, such as those on Amazon Bedrock or with telemetry
  disabled, need v2.1.281 or newer.
- With the default Project instructions setting in `/config` (`claude-md-or-agents-md`), Claude Code
  does not read `AGENTS.md` when a `CLAUDE.md` (including `CLAUDE.local.md` and `.claude/CLAUDE.md`)
  exists in the working folder or a folder above it. Choose `claude-md-and-agents-md` to read both.
- If you disable the built-in plugin that reads `AGENTS.md` with `/plugin`, Claude Code does not read it.
- The first session right after upgrading from v2.1.276 or older may not read it.

See [Choose which instruction files load](https://code.claude.com/docs/en/memory#choose-which-instruction-files-load)
and [When AGENTS.md support is unavailable](https://code.claude.com/docs/en/memory#when-agentsmd-support-is-unavailable).

### Install kaji

Install from PyPI:

```bash
uv tool install kaji
kaji --help
```

For unreleased development builds, install from Git:

```bash
uv tool install git+https://github.com/apokamo/kaji.git
```

### Update kaji

To update an existing installation, use `uv tool upgrade`, then check the
version of the `kaji` that uv updated:

```bash
uv tool upgrade kaji
"$(uv tool dir --bin)/kaji" --version
```

The second command runs the `kaji` in the uv tool bin directory
(`~/.local/bin` by default) directly. A plain `kaji --version` shows the first
`kaji` on your PATH, which can be another installation, such as one in a
project `.venv`.

Running `uv tool install kaji` again does not update an existing installation.
It exits 0 and prints `Installed 1 executable: kaji`, but the old version stays.

If you installed a pinned version (for example `uv tool install kaji==0.23.0`),
`uv tool upgrade kaji` prints `Nothing to upgrade`. Reinstall the latest
version instead:

```bash
uv tool install kaji@latest
"$(uv tool dir --bin)/kaji" --version
```

Keep the global `kaji` up to date even if you run workflows with another
`kaji`, such as one in a project `.venv`. With the interactive terminal runner,
agent steps publish their verdict with `kaji verdict publish`, using the first
`kaji` on the PATH of the agent's command shell. That shell can load your shell
profile and put `~/.local/bin` (where `uv tool` installs `kaji`) first on the
PATH. An older global `kaji` then fails, for example with
`invalid choice: 'verdict'`, and the step cannot publish its verdict. Keep the
global `kaji` at the same version as, or a newer version than, the `kaji` that
runs the workflow. `which -a kaji` lists the `kaji` executables on your PATH.

Upgrading the CLI does not change the workflows and skills that `kaji init`
copied into your repositories. In each repository, commit your work, then bring
them up to the new version with `kaji update`. It updates only the files you
have not edited and writes nothing when any path conflicts
([Updating kaji's assets](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md#updating-kajis-assets)):

```bash
kaji update --dry-run    # see the additions, updates, removals, and conflicts
kaji update              # apply after confirming (kaji update --yes without a terminal)
```

### Configure your repository

In the repository where you want to run kaji, preview and run `kaji init`. It writes `.kaji/config.toml`,
the official workflows under `.kaji/wf/official/`, and the skills under `.claude/skills/` (linked from
`.agents/skills/` for Codex), and asks for your profile (`default`, `claude-only`, or `codex-only`):

```bash
kaji init --dry-run
kaji init
kaji doctor
```

Then commit and push the shared files before the first run. `kaji doctor` shows what is still missing
and how to fix it. If your repository does not document its test and commit procedures in `AGENTS.md`
yet, the bundled `/kaji-onboard` skill proposes the lines from your existing files.
See [Adopting kaji in an existing GitHub repository](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md)
for the options, the labels, and joining a team.

For the full `.kaji/config.toml` reference, including overlays and all
available keys, see
[Configuration Reference](https://github.com/apokamo/kaji/blob/main/docs/reference/configuration.md).

### Run a workflow

Workflow files are run from `.kaji/wf/` in each repository, split by ownership:
`.kaji/wf/official/**` is provided, updated, and regression-tested by kaji, while
`.kaji/wf/custom/**` is owned by the repository — do not edit `official/**` in place,
copy it into `custom/**` instead (see
[workflow-authoring.md](https://github.com/apokamo/kaji/blob/main/docs/dev/workflow-authoring.md#file-layout)). This repository
ships `.kaji/wf/official/dev.yaml` and `.kaji/wf/official/docs.yaml` as the official
GitHub-backed workflow set, plus repository-specific workflows such as
`.kaji/wf/custom/dev/dev-small.yaml`. Steps declare a `tier`, and the profiles in
`.kaji/config.toml` (`[profiles]`) pick the agent, model, and effort; choose one with
`kaji run --profile <name>` or `[execution] profile` in `.kaji/config.local.toml`
(see [configuration.md](https://github.com/apokamo/kaji/blob/main/docs/reference/configuration.md)). To start a new project with these
workflows preconfigured, use the
[Python starter](https://github.com/apokamo/kaji-starter-python) or the
[TypeScript starter](https://github.com/apokamo/kaji-starter-typescript).
Setup details are in the [Python Starter Guide](https://github.com/apokamo/kaji/blob/main/docs/guides/python-starter.md)
and [TypeScript Starter Guide](https://github.com/apokamo/kaji/blob/main/docs/guides/typescript-starter.md).

The `dev.yaml` example assumes that a GitHub issue already exists, required
skills are available, selected agent CLIs are installed, and `/kaji-issue-create` has
already been completed. The workflow runs `kaji-issue-start` itself.

Run a workflow:

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id>
```

Resume from a specific step:

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id> --from fix-code
```

Run only one step:

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id> --step review-code
```

Run an explicitly ordered series of GitHub Issues:

```bash
kaji validate-series .kaji/series/my-series.yaml
kaji run-series .kaji/series/my-series.yaml --dry-run
kaji run-series .kaji/series/my-series.yaml
# after a stopped or interrupted run (failed members restart from their failed step)
kaji run-series .kaji/series/my-series.yaml --resume
```

Check run and series state without reading kaji's internal files, and retry a failed run from its
failed step behind safety gates:

```bash
kaji status --json <issue-id>
kaji status --json --series my-series
kaji recover .kaji/wf/official/dev.yaml <issue-id> --retry-failed-step
```

Use `/kaji-series-create <issue>... --id <series-id>` to generate a validated definition without
starting execution. The runner advances only after the preceding workflow exits successfully and
the Issue is closed with reason `completed`.

In a repository that declares `[watch]` in `.kaji/config.toml`, `kaji watch start` (inside a
Herdr pane, with `[execution] herdr_workspace` set to the label of the workspace to start in) keeps `state:*` labels in sync with run state and launches `/kaji-watch-triage` when a
run stops; `/kaji-run-watched` creates, commits and launches a watched series from an explicit
request. See [docs/cli-guides/watch.md](https://github.com/apokamo/kaji/blob/main/docs/cli-guides/watch.md).

### Develop kaji itself

Use this path only when you want to work on kaji, not just run it in another
repository:

```bash
git clone https://github.com/apokamo/kaji.git
cd kaji
uv sync
source .venv/bin/activate
kaji --help
```

## Why kaji

AI coding agents are powerful, but one-shot prompting is hard to govern. The
missing layer is often the workflow around the agent: when to design, when to
review, when to fix, when to stop, and when a human should decide.

kaji provides that layer.

- Define the development process as workflow YAML.
- Route each agent step to Claude Code, Codex, or Antigravity CLI.
- Use bounded review/fix/verify loops instead of endless chat.
- Capture decisions as structured verdict artifacts.
- Resume from a specific step when work is interrupted.
- Keep human approval at the points that matter.

Beyond vibe coding: kaji gives AI-assisted development a loop, a log, and a
quality gate.

## How it works

```mermaid
flowchart TB
  Issue["Issue"] --> Ready{"Ready gate"}
  Ready -- "PASS" --> Start["Issue start"]
  Ready -- "RETRY" --> FixReady["Fix ready"]
  FixReady --> Ready

  Start --> Design["Design"]
  Design --> DesignReview{"Design review"}
  DesignReview -- "PASS" --> Baseline["Baseline check"]
  DesignReview -- "RETRY" --> FixDesign["Fix design"]
  FixDesign --> VerifyDesign["Verify design"]
  VerifyDesign -- "PASS" --> Baseline
  VerifyDesign -- "RETRY" --> FixDesign
  Baseline -- "PASS" --> Implement["Implement"]

  Implement -- "PASS" --> CodeReview{"Code review"}
  Implement -- "RETRY" --> Implement
  Implement -- "BACK" --> Design
  CodeReview -- "PASS" --> FinalCheck["Final check"]
  CodeReview -- "RETRY" --> FixCode["Fix code"]
  CodeReview -- "BACK" --> Design
  CodeReview -- "BACK_IMPLEMENT" --> Implement
  FixCode --> VerifyCode["Verify code"]
  VerifyCode -- "PASS" --> FinalCheck
  VerifyCode -- "RETRY" --> FixCode

  FinalCheck -- "PASS" --> PR["Pull request"]
  FinalCheck -- "RETRY" --> FinalCheck
  FinalCheck -- "BACK_DESIGN" --> Design
  FinalCheck -- "BACK_IMPLEMENT" --> Implement

  PR -- "PASS" --> ReviewPoll{"PR review poll"}
  PR -- "RETRY" --> PR
  ReviewPoll -- "PASS" --> Close["Issue close"]
  ReviewPoll -- "RETRY" --> PRFix["PR fix"]
  ReviewPoll -- "BACK_FALLBACK" --> Review["Fallback review"]
  PRFix --> PRVerify["PR verify"]
  PRVerify -- "PASS" --> Close
  PRVerify -- "RETRY" --> PRFix
  Review -- "PASS" --> Close
  Review -- "RETRY" --> PRFix
```

Every agent step returns a verdict:

| Verdict | Meaning |
|---------|---------|
| `PASS` | Continue to the next step. |
| `RETRY` | Fix the current problem and verify again. |
| `BACK` | Return to an earlier phase, such as design or implementation. |
| `ABORT` | Stop the workflow with an explicit reason. |

The harness reads structured outputs such as `verdict.yaml`, records attempt
artifacts, and advances the workflow deterministically from each verdict.

## Core features

- **Multi-agent workflow orchestration**: run Claude Code, Codex, and Antigravity CLI
  from one workflow definition.
- **Closed review loops**: model review feedback as explicit
  review -> fix -> verify cycles.
- **Interactive terminal runner**: run normal CLI agents in Herdr panes while kaji
  watches for artifact-backed verdicts and records raw terminal logs.
- **Headless runner**: keep existing non-interactive automation paths for CI-like
  execution.
- **Deterministic exec steps**: run subprocess steps directly when no LLM is
  needed.
- **Artifact-primary verdicts**: prefer `verdict.yaml`, then fall back to issue
  comments or stdout parsing.
- **Issue and PR lifecycle**: coordinate GitHub issue, branch, PR, review, and
  close workflows.
- **TDD and docs-as-code**: keep implementation, review, tests, and docs in the
  same process.

## How kaji compares

kaji is intentionally narrower than a general-purpose agent platform or swarm
framework. It focuses on making a repository's issue-to-PR development process
explicit, bounded, resumable, and auditable across existing coding-agent CLIs.
The comparison below is about each tool's primary abstraction, not a feature
checklist.

| Comparison | kaji | [Ruflo](https://github.com/ruvnet/ruflo) (formerly claude-flow) | [OpenHands](https://docs.openhands.dev/openhands/usage/agent-canvas/overview) | [Claude Code subagents](https://code.claude.com/docs/en/sub-agents) alone |
|---|---|---|---|---|
| Primary abstraction | A repository-owned issue-to-PR development workflow | An agent meta-harness for Claude Code and Codex | A coding-agent runtime and SDK, with Agent Canvas as a control surface | A specialized delegated agent inside a Claude Code session |
| Orchestration model | Explicit workflow YAML with named steps and transitions; each agent step can route to Claude Code, Codex, or Antigravity CLI | Routing, swarm topologies, plugins, loops, and shared memory | Agent conversations, automations, and programmable SDK workflows; Agent Canvas can also run ACP-compatible agents | The parent session delegates parallel or nested work to agents with separate contexts |
| Review convergence | Explicit review -> fix -> verify cycles with iteration ceilings and defined exhaustion behavior | Autonomous loops, consensus mechanisms, and reusable workflow plugins | An [experimental Critic](https://docs.openhands.dev/openhands/usage/agent-canvas/critic) can score work and run bounded iterative refinement; the SDK also supports custom loops | Reviews can be composed with prompts, hooks, and delegated agents, but the subagent primitive does not prescribe an issue-to-PR review lifecycle |
| State and resume | Structured `PASS`, `RETRY`, `BACK`, and `ABORT` verdicts, per-attempt artifacts, and restart from a named workflow step | Persistent memory, agent state, telemetry, and cross-session restoration | Typed conversation events, persisted or resumed conversations, critic scores, and automation history | Results return to the parent; subagent context and transcripts can be resumed within the retained Claude Code session |
| Control boundary | Named transitions and explicit stop or exhaustion states keep human gates around issue and PR decisions | Hooks, security controls, audit features, and circuit breakers govern autonomous coordination | Action confirmation, pause and resume controls, sandbox choices, and automation management | Per-agent tools, permissions, hooks, and parent-session supervision |
| Starting point | The complete [`kaji-starter-python`](https://github.com/apokamo/kaji-starter-python) repository connects workflows, skills, `AGENTS.md`, development conventions, tests, linting, type checking, and Make targets | `ruflo init` scaffolds agents, plugins, MCP integration, hooks, memory, and supporting services | SDK and platform quickstarts, plugins, automations, sandbox backends, and examples that teams assemble around their process | Reusable agent definitions; the repository workflow and quality gates remain project choices |
| Best fit | Teams that want a governed, repeatable issue-to-PR process on top of their existing coding-agent CLIs | Broad or dynamic multi-agent systems centered on coordination, memory, and swarm behavior | Teams that need a coding-agent runtime, sandbox, browser UI, SDK, or hosted automation | Lightweight specialization and parallel delegation within Claude Code |

These tools are not mutually exclusive. Claude Code subagents can perform work
inside a kaji step. Ruflo or OpenHands may be the better center of gravity when
the primary need is broad agent coordination, a programmable or managed
runtime, or sandboxed execution.

kaji keeps the development process itself at the center: phases, bounded
feedback loops, durable verdicts, step-level resume, and human-controlled
transitions are explicit. Its starter repository delivers those pieces as one
connected system, so teams can begin with working workflow guards and quality
gates instead of designing every connection from scratch.

kaji is also different from skill collections such as
[pstack](https://github.com/cursor/plugins/tree/main/pstack). A skill
collection runs inside the agent session: the agent reads the skills and
decides what to do next. kaji runs outside the agent: an agent step starts the
agent with a skill, other steps run a command directly, and after every step
kaji reads the verdict and moves to the next step by the transitions written in
the workflow YAML, the same way every time. The two can be used together,
because each agent step in kaji runs a skill; skills from a collection can do
the work inside kaji's agent steps.

## Extensibility

kaji currently focuses on Claude Code, Codex, and Antigravity CLI. The runner and
workflow model are designed to support additional coding-agent CLIs when there
is real demand.

Have another coding agent you want to plug into the loop? Open an issue and
tell us what workflow you want to run.

## Interactive terminal runner (Herdr)

Use this when you want kaji to launch normal Claude Code, Codex, or Antigravity
CLI sessions inside Herdr panes instead of using the headless runner. Antigravity
steps are single-run only; workflow `resume:` is rejected during validation.

> [!IMPORTANT]
> The tmux backend was removed (deprecated in 0.23.0). `interactive_terminal_backend = "tmux"` now
> fails config loading even for headless runs. Change or remove it in both `.kaji/config.toml` and
> `.kaji/config.local.toml` — see
> [Migrating from tmux](https://github.com/apokamo/kaji/blob/main/docs/cli-guides/interactive-terminal-runner.md#migrating-from-tmux).

```toml
[execution]
default_timeout = 2400
agent_runner = "interactive_terminal"
interactive_terminal_backend = "herdr"   # optional; herdr is the default and only backend
interactive_terminal_close_on_verdict = true
```

Then run from inside a Herdr pane:

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id> --agent-runner interactive-terminal
```

The runner opens managed panes, records raw terminal transcripts through a PTY recorder, waits for
`verdict.yaml`, and advances the workflow. This is useful for live observation,
subscription CLI usage, and debugging agent behavior.

Read more:
[Interactive Terminal Runner](https://github.com/apokamo/kaji/blob/main/docs/cli-guides/interactive-terminal-runner.md)
([Japanese](https://github.com/apokamo/kaji/blob/main/docs/cli-guides/interactive-terminal-runner.ja.md))

## Workflow example

```yaml
name: minimal-code-review
description: "Bounded implement -> review -> fix -> verify loop"
execution_policy: auto

cycles:
  code-review:
    entry: review-code
    loop: [fix-code, verify-code]
    max_iterations: 3
    on_exhaust: ABORT

steps:
  - id: implement
    skill: kaji-issue-implement
    agent: claude
    on:
      PASS: review-code
      ABORT: end

  - id: review-code
    skill: kaji-issue-review-code
    agent: codex
    on:
      PASS: end
      RETRY: fix-code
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
      PASS: end
      RETRY: fix-code
      ABORT: end
```

The review loop is bounded by `cycles.code-review.max_iterations`. The skill
names above match kaji's standard skill set; your repository must provide those
skill files. `model` and `effort` are optional in the YAML schema and omitted in
this compact example; production workflows often pin them.

`resume` tells kaji to continue from a previous session for the same agent when
the runner supports it.

## Documentation

| Topic | Link |
|-------|------|
| Architecture | [docs/ARCHITECTURE.md](https://github.com/apokamo/kaji/blob/main/docs/ARCHITECTURE.md) ([Japanese](https://github.com/apokamo/kaji/blob/main/docs/ARCHITECTURE.ja.md)) |
| Workflow overview | [docs/dev/workflow_overview.md](https://github.com/apokamo/kaji/blob/main/docs/dev/workflow_overview.md) ([Japanese](https://github.com/apokamo/kaji/blob/main/docs/dev/workflow_overview.ja.md)) |
| Workflow authoring | [docs/dev/workflow-authoring.md](https://github.com/apokamo/kaji/blob/main/docs/dev/workflow-authoring.md) ([Japanese](https://github.com/apokamo/kaji/blob/main/docs/dev/workflow-authoring.ja.md)) |
| Skill authoring | [docs/dev/skill-authoring.md](https://github.com/apokamo/kaji/blob/main/docs/dev/skill-authoring.md) ([Japanese](https://github.com/apokamo/kaji/blob/main/docs/dev/skill-authoring.ja.md)) |
| Interactive terminal runner | [docs/cli-guides/interactive-terminal-runner.md](https://github.com/apokamo/kaji/blob/main/docs/cli-guides/interactive-terminal-runner.md) ([Japanese](https://github.com/apokamo/kaji/blob/main/docs/cli-guides/interactive-terminal-runner.ja.md)) |
| Antigravity CLI | [docs/cli-guides/antigravity-cli-session-guide.md](https://github.com/apokamo/kaji/blob/main/docs/cli-guides/antigravity-cli-session-guide.md) |
| AI-driven development strategy | [docs/concepts/ai-driven-strategy.md](https://github.com/apokamo/kaji/blob/main/docs/concepts/ai-driven-strategy.md) ([Japanese](https://github.com/apokamo/kaji/blob/main/docs/concepts/ai-driven-strategy.ja.md)) |
| CLI guides | [docs/cli-guides/](https://github.com/apokamo/kaji/tree/main/docs/cli-guides/) |
| Stability and breaking changes | [docs/reference/stability.md](https://github.com/apokamo/kaji/blob/main/docs/reference/stability.md) |

## AI-readable docs

For AI assistants and crawlers, [llms.txt](https://github.com/apokamo/kaji/blob/main/llms.txt) provides a compact index of
the most important docs, commands, and workflow concepts.

## Project status

kaji is under active development, and the supported user-facing entry point is
the `kaji` CLI. The PyPI badge at the top of this page shows the latest
release; `kaji --version` shows the version you have installed. Which parts of
kaji can change, and how breaking changes are announced, are described in
[Stability and breaking changes](https://github.com/apokamo/kaji/blob/main/docs/reference/stability.md).

The `legacy/` directory contains historical code and is not part of the current
supported runtime.

## Development

```bash
source .venv/bin/activate
make check
```

Individual targets:

```bash
make lint
make format
make typecheck
make test
make verify-docs
make verify-packaging
```

## License

Apache-2.0
