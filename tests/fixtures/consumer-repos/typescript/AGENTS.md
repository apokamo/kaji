# AGENTS.md

Instructions for agents working in this TypeScript repository.

## Development procedures

- develop: conventions in [docs/CONTRIBUTING.md#style](docs/CONTRIBUTING.md#style)
- test: `pnpm test` (unit), `pnpm test:e2e` (e2e). Details: [docs/CONTRIBUTING.md#testing](docs/CONTRIBUTING.md#testing)
- commit: before every commit run `pnpm lint && pnpm typecheck && pnpm test`. Conventional Commits.
- worktree: after creating a worktree run `pnpm install --frozen-lockfile`
