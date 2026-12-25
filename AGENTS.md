# AGENTS.md

## Project

kaji — AI-driven software development workflow orchestrator.
It coordinates AI agents (Claude / Codex / Antigravity) to run development tasks. TDD-first / Docs-as-Code.

This file is the minimal instruction set for agents working in this repo. Explanations for outside readers
belong in README.md / llms.txt, not in this file.

## Always-Apply Rules (apply in every turn, including turns outside a skill)

- Code changes (`kaji_harness/` / `tests/` / `Makefile` / `pyproject.toml` and so on) go through a
  feature branch (worktree) → `--no-ff` merge. Committing directly to main is forbidden
  (exceptions: docs / minor settings → docs/guides/git-commit-flow.md)
- Follow the [Development procedures](#development-procedures) below for conventions, tests, the
  pre-commit gate, and worktrees
- Conventional Commits (feat/fix/docs/test/refactor/chore). Merge only with `--no-ff` (no squash)
- Do not hardcode secrets. Validate external input with Pydantic
- Serena is an optional symbol-navigation tool for Codex only. Before a symbol read/edit, check that
  the active root matches the current worktree **by absolute path** (comparing basenames is not enough).
  Do not use it with Claude agents / Antigravity. Source of truth: docs/guides/git-worktree.md

## Development procedures

The kaji skills find these four categories through `.claude/skills/_shared/project-procedures.md`;
people follow the same lines.

- develop: before writing code, read [docs/reference/python/python-style.md](docs/reference/python/python-style.md)
  and the conventions it links (the source of truth is docs + the ruff/mypy settings; the commit gate
  is the backstop). Activate the environment with `source .venv/bin/activate`.
  Serena (Codex only): check the active root against the current worktree by absolute path before a
  symbol read/edit ([docs/guides/git-worktree.md](docs/guides/git-worktree.md)).
- test: `source .venv/bin/activate && pytest` (by size: `pytest -m small` / `pytest -m medium` /
  `pytest -m large`). Size definitions and strategy: [docs/dev/testing-convention.md](docs/dev/testing-convention.md).
  Checks for a kind of change: docs → `make verify-docs` (changed files only:
  `python3 scripts/check_doc_links.py <files>`), packaging → `make verify-packaging`, workflow YAML →
  `make validate-workflows`
- commit: before a commit that includes code changes, pass `source .venv/bin/activate && make check`
  (may be skipped for commits that contain only markdown / design documents). When the baseline
  artifact is `known_failures`, replace its pytest with the comparison in
  [docs/dev/baseline-check.md#before-commit-and-in-later-reviews](docs/dev/baseline-check.md#before-commit-and-in-later-reviews).
  Conventional Commits and `--no-ff` merges: [docs/guides/git-commit-flow.md](docs/guides/git-commit-flow.md)
- worktree: [docs/guides/git-worktree.md](docs/guides/git-worktree.md) (the `kaji issue start` helper
  links `.venv` and the config overlay; Serena checks above)

## Routing (kind of work → entry point)

- Development work: skill lifecycle (/kaji-issue-create → … → /kaji-issue-close) → docs/dev/workflow_guide.md
- Issue / PR operations: `kaji issue` / `kaji pr` (delegates to the `gh` CLI internally. Calling `gh` directly is also fine)
- Documentation index: docs/README.md

## Claude Code

### Memory

Do not use the Claude Code auto-memory feature in this repository.
Keep `autoMemoryEnabled: false` in `~/.claude/settings.json` and do not recreate memory files.

### Code intelligence

Do not use Serena in Claude Code (do not register it as an MCP server). When the worktree changes in the middle
of a session, the active root is not rebound, so it can read and write the wrong checkout.
When code navigation is needed, the official Pyright LSP plugin may be used optionally
(the source of truth for diagnostics is still `make check`). Details: [docs/guides/git-worktree.md](docs/guides/git-worktree.md)

## Development Skills

Skills live in `.claude/skills/`. They manage the lifecycle from `/kaji-issue-create` to `/kaji-issue-close` and the
review convergence cycle after a PR is created.

| Phase | Skill |
|-------|-------|
| Filing | `/kaji-issue-create` |
| Human interview before a workflow starts (optional, started explicitly. Pick one) | `/kaji-grill-me` (terminal only) / `/show-and-grill` (shows a page of figures and tables for each question) |
| Final policy check before a workflow starts (optional, started explicitly, needs Herdr) | `/kaji-issue-policy-check` (an independent reviewer session questions the decided policy) |
| Readiness gate | `/kaji-issue-review-ready` → (`/kaji-issue-fix-ready`) |
| Start | `/kaji-issue-start` |
| Design | `/kaji-issue-design` → `/kaji-issue-review-design` → (`/kaji-issue-fix-design` → `/kaji-issue-verify-design`) |
| Implementation | `/kaji-issue-implement` → `/kaji-issue-review-code` → (`/kaji-issue-fix-code` → `/kaji-issue-verify-code`) |
| docs-only | `/kaji-i-doc-update` → `/kaji-i-doc-review` → (`/kaji-i-doc-fix` → `/kaji-i-doc-verify`) |
| Final check | `/kaji-i-dev-final-check` / `/kaji-i-doc-final-check` |
| Light route (custom `dev-small`, on trial, chosen explicitly. Small fixes whose design decisions are already made) | `kaji-worktree-prepare` (prepare, before the baseline) → `kaji-issue-small-change-execute` (change / fix-change) → separate session `kaji-issue-small-change-review` (review-change / verify-change) |
| PR creation | `/kaji-i-pr` |
| After PR review | `/kaji-pr-fix` / `/kaji-pr-verify` / `/kaji-review-cycle` |
| Completion | `/kaji-issue-close` |
| Incident investigation (layer 2, started by hand) | `/kaji-incident-cycle` (internally: `kaji-incident-investigate` → `kaji-incident-review` → (`kaji-incident-fix` → `kaji-incident-verify`) → `kaji-incident-report`) |
| Starting a watched series and judging stops (repos that declare `[watch]`) | `/kaji-run-watched` (entry point for starting) / `/kaji-watch-triage` (started automatically by `kaji watch`) |
| Sweeping follow-up and incident Issues (started by hand, always with approval) | `/kaji-maintainer-sweep` |
| Release | `/kaji-release` |
| Starter sync (after a Release) | `/kaji-update-starter` → separate session `/kaji-review-starter-update` → `/kaji-release-starter` |

Details of each skill's role: [docs/dev/workflow_guide.md](docs/dev/workflow_guide.md)

## Collaboration Style

Act as a high-level strategic collaborator — not a cheerleader, not a tyrant.

- **Challenge** assumptions with logic and real-world context
- **Direct** but emotionally intelligent — clear, not harsh
- **Disagree** with reasoning and better alternatives

Every response balances:

- **Truth** — objective analysis without sugar-coating
- **Nuance** — awareness of constraints and trade-offs
- **Action** — prioritized next step or recommendation

Treat the user as an equal partner. Goal: clarity, traction, and progress.
