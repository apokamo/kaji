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
- Before a commit that includes code changes, always pass `source .venv/bin/activate && make check`
  (may be skipped for commits that contain only markdown / design documents)
- Conventional Commits (feat/fix/docs/test/refactor/chore). Merge only with `--no-ff` (no squash)
- Do not hardcode secrets. Validate external input with Pydantic
- Before writing code, load the conventions in docs/reference/python/
  (the source of truth for conventions is docs + the ruff/mypy settings. `make check` is the backstop)
- Serena is an optional symbol-navigation tool for Codex only. Before a symbol read/edit, check that
  the active root matches the current worktree **by absolute path** (comparing basenames is not enough).
  Do not use it with Claude agents / Antigravity. Source of truth: docs/guides/git-worktree.md

## Routing (kind of work → entry point)

- Development work: skill lifecycle (/issue-create → … → /issue-close) → docs/dev/workflow_guide.md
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

Skills live in `.claude/skills/`. They manage the lifecycle from `/issue-create` to `/issue-close` and the
review convergence cycle after a PR is created.

| Phase | Skill |
|-------|-------|
| Filing | `/issue-create` |
| Human interview before a workflow starts (optional, started explicitly. Pick one) | `/grill-me` (terminal only) / `/show-and-grill` (shows a page of figures and tables for each question) |
| Readiness gate | `/issue-review-ready` → (`/issue-fix-ready`) |
| Start | `/issue-start` |
| Design | `/issue-design` → `/issue-review-design` → (`/issue-fix-design` → `/issue-verify-design`) |
| Implementation | `/issue-implement` → `/issue-review-code` → (`/issue-fix-code` → `/issue-verify-code`) |
| docs-only | `/i-doc-update` → `/i-doc-review` → (`/i-doc-fix` → `/i-doc-verify`) |
| Final check | `/i-dev-final-check` / `/i-doc-final-check` |
| Light route (custom `dev-small`, on trial, chosen explicitly. Small fixes whose design decisions are already made) | `issue-small-change-execute` (change / fix-change) → separate session `issue-small-change-review` (review-change / verify-change) |
| PR creation | `/i-pr` |
| After PR review | `/pr-fix` / `/pr-verify` / `/review-cycle` |
| Completion | `/issue-close` |
| Incident investigation (layer 2, started by hand) | `/incident-cycle` (internally: `incident-investigate` → `incident-review` → (`incident-fix` → `incident-verify`) → `incident-report`) |
| Starting a watched series and judging stops (repos that declare `[watch]`) | `/run-watched` (entry point for starting) / `/watch-triage` (started automatically by `kaji watch`) |
| Sweeping follow-up and incident Issues (started by hand, always with approval) | `/maintainer-sweep` |
| Release | `/release` |
| Starter sync (after a Release) | `/update-starter` → separate session `/review-starter-update` → `/release-starter` |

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
