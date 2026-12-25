# Documentation index

[日本語版](README.ja.md)

The list of kaji documents, organized by the [Diataxis framework](https://diataxis.fr/).

## Translation file policy (.ja.md)

Documents are managed as "base name = English (source of truth), `.ja.md` = optional Japanese translation"
(examples: `README.md` + `README.ja.md`, [python-starter.md](guides/python-starter.md) +
[python-starter.ja.md](guides/python-starter.ja.md)).

- The body of the base-name file (e.g. `reference/configuration.md`) is the English source of truth. Make content updates in the base-name file
- A `.ja.md` file is a best-effort Japanese translation. It may not follow updates to the English version
- When the two differ, the English version (base name) is correct
- The `.en.md` suffix is not used (the old `configuration.en.md` style is retired)
- `adr/` and `rfc/` are records of decisions and stay in the language they were written in. Every other document is English under its base name, and its Japanese version may be kept as `.ja.md` (decided in #582, translated in #583)

## How-to (development workflow)

| Document | Summary |
|-------------|------|
| [Workflow overview](dev/workflow_overview.md) | Entry point for choosing a workflow from the Issue type ([日本語](dev/workflow_overview.ja.md)) |
| [dev](dev/development_workflow.md) | TDD-based development workflow from design → implementation → review → PR → close ([日本語](dev/development_workflow.ja.md)) |
| [docs](dev/docs_maintenance_workflow.md) | Workflow dedicated to docs-only Issues with no code changes ([日本語](dev/docs_maintenance_workflow.ja.md)) |
| [Workflow guide](dev/workflow_guide.md) | Criteria for choosing dev / docs-only and guidance for choosing skills ([日本語](dev/workflow_guide.ja.md)) |
| [Completion criteria](dev/workflow_completion_criteria.md) | Concrete checklists for treating each phase as PASS ([日本語](dev/workflow_completion_criteria.ja.md)) |
| [Testing convention](dev/testing-convention.md) | Test strategy per S/M/L size and the Given-When-Then principle ([日本語](dev/testing-convention.ja.md)) |
| [Baseline Check](dev/baseline-check.md) | Source of truth for the dev workflow's pre-change pytest artifact, stop criteria, and regression comparison ([日本語](dev/baseline-check.ja.md)) |
| [Implementation quick reference](dev/implement-quickref.md) | Minimal discipline of `/kaji-issue-implement` and pointers to the source of truth per situation ([日本語](dev/implement-quickref.ja.md)) |
| [Documentation update criteria](dev/documentation_update_criteria.md) | Framework for deciding whether docs need an update for each code change ([日本語](dev/documentation_update_criteria.ja.md)) |
| [Shared skill rules](dev/shared_skill_rules.md) | Separation of duties in the review / fix / verify cycle, and handling of rebuttals and regressions caused by fixes ([日本語](dev/shared_skill_rules.ja.md)) |
| [GitHub label operations](dev/labels.md) | Managing `.github/labels.yml`, adding and removing labels, and the boundary with bot-owned labels ([日本語](dev/labels.ja.md)) |
| [Incident labels](dev/incident-labels.md) | Labels of the layer 2 incident investigation ([日本語](dev/incident-labels.ja.md)) |
| [Workflow authoring](dev/workflow-authoring.md) | How to write steps / cycles / verdict transitions in .kaji/wf/official/**/*.yaml and .kaji/wf/custom/**/*.yaml ([日本語](dev/workflow-authoring.ja.md)) |
| [Skill authoring](dev/skill-authoring.md) | Structure of skill files under `.claude/skills/` and the verdict rules ([日本語](dev/skill-authoring.ja.md)) |
| [Distribution of official assets](dev/distribution.md) | Selecting the workflows, skills, documents, and profile template shipped in the wheel / sdist, and how to check them ([日本語](dev/distribution.ja.md)) |

## Tutorials (guides)

| Document | Summary |
|-------------|------|
| [Adopting kaji](guides/adopting-kaji.md) | Add kaji to an existing GitHub repository with `kaji init`: first-time install, joining a team, non-interactive use, labels; check the setup before the first run with `kaji doctor`; adopt with an AI agent through [INSTALL.md](../INSTALL.md) and `/kaji-onboard` (English source) |
| [Python Starter Guide](guides/python-starter.md) | Create, set up, and customize a repository from the kaji-starter-python template (English source, [日本語](guides/python-starter.ja.md)) |
| [TypeScript Starter Guide](guides/typescript-starter.md) | Create, set up, and customize a Node.js/TypeScript repository from kaji-starter-typescript (English source, [日本語](guides/typescript-starter.ja.md)) |
| [Git Worktree Guide](guides/git-worktree.md) | Bare Repository + Worktree pattern and Serena code intelligence operations (source of truth) ([日本語](guides/git-worktree.ja.md)) |
| [Git commit strategy](guides/git-commit-flow.md) | git absorb + --no-ff workflow ([日本語](guides/git-commit-flow.ja.md)) |

## Reference

| Document | Summary |
|-------------|------|
| [Architecture](ARCHITECTURE.md) | System structure and module dependencies ([日本語](ARCHITECTURE.ja.md)) |
| [Configuration reference](reference/configuration.md) | Source of truth for every section/key of `.kaji/config.toml` and the overlay (English source, [日本語](reference/configuration.ja.md)) |
| [Test size guide](reference/testing-size-guide.md) | Criteria for S/M/L boundary cases ([日本語](reference/testing-size-guide.ja.md)) |
| [Stability and breaking changes](reference/stability.md) | Surfaces that can change before 1.0 (CLI, workflow YAML, verdict format, skill contracts, config) and how BREAKING changes are announced (English source. The policy's source of truth is [ADR 008](adr/008-no-backward-compat-layer.md)) |
| [CLI guides](cli-guides/) | CLI operation reference ([GitHub Mode](cli-guides/github-mode.md) (English source, [日本語](cli-guides/github-mode.ja.md)) / [Interactive Terminal Runner](cli-guides/interactive-terminal-runner.md) (English source, [日本語](cli-guides/interactive-terminal-runner.ja.md)) / [Failure Triage / Recovery](cli-guides/failure-recovery.md) (English source, [日本語](cli-guides/failure-recovery.ja.md)) / [Run Status](cli-guides/run-status.md) (English source, [日本語](cli-guides/run-status.ja.md)) / [Closing an Issue](cli-guides/issue-close.md) (English source, [日本語](cli-guides/issue-close.ja.md)) / [Claude Code CLI](cli-guides/claude-code-cli-guide.md) (English source, [日本語](cli-guides/claude-code-cli-guide.ja.md)) / [Codex CLI](cli-guides/codex-cli-session-guide.md) (English source, [日本語](cli-guides/codex-cli-session-guide.ja.md)) / [Antigravity CLI](cli-guides/antigravity-cli-session-guide.md) (English source)) |

[Series monitoring (`kaji watch`)](cli-guides/watch.md) ([日本語](cli-guides/watch.ja.md)) explains
how to set up monitoring, the label contract, starting with `/kaji-run-watched`, and decisions at a stop with `/kaji-watch-triage`.

### Python quality conventions

| Document | Summary |
|-------------|------|
| [Python style conventions](reference/python/python-style.md) | Conventions for formatting, imports, and class design ([日本語](reference/python/python-style.ja.md)) |
| [Naming conventions](reference/python/naming-conventions.md) | Naming patterns for variables, functions, and kaji-specific terms ([日本語](reference/python/naming-conventions.ja.md)) |
| [Type hints](reference/python/type-hints.md) | How to write type annotations and dataclasses ([日本語](reference/python/type-hints.ja.md)) |
| [Docstring style](reference/python/docstring-style.md) | Rules for writing Google style docstrings ([日本語](reference/python/docstring-style.ja.md)) |
| [Error handling](reference/python/error-handling.md) | HarnessError hierarchy and exception handling patterns ([日本語](reference/python/error-handling.ja.md)) |
| [Logging](reference/python/logging.md) | RunLogger JSONL contract and event specification ([日本語](reference/python/logging.ja.md)) |

## Operations

| Document | Summary |
|-------------|------|
| [Release Runbook](operations/release/runbook.md) | Release operations based on the `/kaji-release` skill (no CI dependency / run on the maintainer's machine) and the emergency fallback ([日本語](operations/release/runbook.ja.md)) |
| [Managed Starter Sync Runbook](operations/release/starter-sync-runbook.md) | Following a kaji Release in the starters, independent review, and publishing a verified snapshot ([日本語](operations/release/starter-sync-runbook.ja.md)) |
| [Release-Please Admin setup (historical)](operations/release/admin-setup.md) | Initial admin setup for the old GitHub release-please operation. Not in use now. Reference material if GitHub-based operation is resumed ([日本語](operations/release/admin-setup.ja.md)) |

## Explanation (concepts)

| Document | Summary |
|-------------|------|
| [AI-driven development strategy](concepts/ai-driven-strategy.md) | The 95% AI / 5% human development model (English source, [日本語](concepts/ai-driven-strategy.ja.md)) |
| [AI documentation management policy](concepts/ai-docs-management.md) | Docs-as-Code operating rules (English source, [日本語](concepts/ai-docs-management.ja.md)) |

## ADR (Architecture Decision Records)

See [docs/adr/](adr/).

## RFC (proposals and standardization)

| Document | Summary |
|-------------|------|
| [GitHub label standardization](rfc/github-labels-standardization.md) | The `type:` prefix scheme |
| [Proportionate AI review](rfc/review-proportionality.md) | Proposal for deciding which findings require a fix and evaluating rebuttals (Japanese) |
