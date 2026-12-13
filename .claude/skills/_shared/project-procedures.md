# Resolving project procedures (shared procedure)

kaji skills run in many repositories (Python, TypeScript, ...). A skill never hardcodes the
development procedures of one repository: environment activation, test commands, quality gates,
commit rules, worktree preparation, or coding conventions. It resolves them from the documents of
the repository it runs in, with the rules below, and only for the category the current step needs.

## Categories

| Category | Question it answers | Required? | Satisfied when (judged by content) |
|---|---|---|---|
| `develop` | Conventions to read before writing code; how to activate the development environment | Optional | A statement or a reachable linked section exists |
| `test` | How to run the tests; the conventions for test granularity (small / medium / large); the extra checks for a kind of change (docs, packaging, workflow definitions, ...) | **Required** for steps that run tests | At least one executable command (inline code or a code block) |
| `commit` | The quality gate that must pass before every commit; commit message and merge rules | **Required** for steps that commit or judge the pre-commit gate | At least one gate command run before committing. Message or merge rules alone do not satisfy it |
| `worktree` | Preparation needed after a worktree is created (installing dependencies, ...) | Optional | A statement or a reachable linked section exists |

## Where to look

1. **Entry document**: `[worktree_dir]/AGENTS.md`. If it does not exist, `[worktree_dir]/CLAUDE.md`.
   If neither exists, the result is `no_entry`.
2. **Collect candidates** for the category from the entry document. Collect both kinds, and never
   stop at the first one:
   - **Direct statement**: a line, list item, or section whose label names the category
     (`develop` / conventions / style; `test` / testing; `commit` / quality gate / pre-commit /
     before committing; `worktree` / worktree setup).
   - **Linked sections**: the relative Markdown links on those lines or in that section. Follow only
     these links. Read only the linked section (its heading and the body up to the next heading of
     the same or a higher level), not the whole file. A link without an anchor means the whole
     file is the section.
3. **Link problems**: a missing target file or heading is `broken_link`; a section with no body is
   `empty_section`. Keep collecting the other candidates.
4. **One content check for every candidate**, wherever it came from:
   - Required category (`test` / `commit`): extract the executable commands (inline code or code
     blocks) that the candidates give for the category. For `commit`, only commands that are run
     as the gate before committing count.
   - Optional category (`develop` / `worktree`): any non-empty candidate satisfies it.
5. **Result**:
   - Found: the commands (for `test` / `commit`) and the sources (`file#section`) they came from.
   - Missing: the category, the reason, and the documents searched. The reason is
     `no_entry` (no entry document, or it has neither a statement nor a link for the category),
     `empty_section`, `broken_link`, or `no_command` (statements exist but no executable command,
     for example `commit: Conventional Commits` only). When candidates exist but give no command,
     the reason is `no_command`; when there are no candidates, it is the first link problem found,
     or `no_entry`.

Resolve each category once per step and reuse the result. Run the commands from `[worktree_dir]`.

## When a required procedure is missing

Do not run the tests or commit, and do not treat the missing gate as passed. Do not substitute a
command of your own choice (such as a test runner you guess from the files). Stop before running
the tests or committing, and return `ABORT` with this `suggestion`:

```text
Missing project procedure: <category> (<reason>)
Searched: <entry document and every followed link>
Fix: add one line with the command to AGENTS.md, for example:
- <category>: before every commit run `<your gate command>`
```

## When an optional procedure is missing

Continue, and write `<category>: not defined` in the step report. A missing `worktree` procedure
means that no extra preparation is needed.

## Worktree preparation

In a workflow, the `start` step only creates the worktree and runs no agent, so it does not run the
`worktree` procedure. Every step that runs a `test` or `commit` command, or commits, prepares the
worktree itself: resolve `worktree` and, before the first `test` / `commit` command and before the
first commit of the step, run the preparation it describes in `[worktree_dir]` (for example installing
dependencies from a lockfile). The repository's preparation is expected to be safe to repeat, so
every such step runs it again.

- Defined and every command exits 0: continue, and quote the commands in the step's evidence.
- Defined and a command fails: stop before running the tests or committing, and return `ABORT`
  with the failing command and its output. Do not continue on an unprepared worktree.
- Missing: write `worktree: not defined` in the step report and continue.

An agentless step that uses the dependencies, such as `baseline` (it runs the tests), cannot prepare
the worktree itself. When such a step runs before any agent step that prepares, the workflow puts a
`prepare` step (`kaji-worktree-prepare`) in front of it, which runs only this preparation with the same
rules. `dev-small` runs `start` → `prepare` → `baseline`; in `dev` the `design` step, and in `docs` the
`doc-update` step, prepare before anything uses the dependencies.

## Before every commit

A step that commits (design documents, docs, code, tests, ...) resolves `commit` before the commit and
runs the gate commands in `[worktree_dir]`. It skips the gate only when the repository's documents
explicitly exempt that kind of commit (for example "may be skipped for commits that contain only
markdown"); quote the exemption and its source in the step report. Without an explicit exemption,
run the gate; a failing command means do not commit. If `commit` is missing, stop before committing
and return `ABORT` with the missing-procedure report above.

## Checks for a kind of change

Extra checks for a kind of change (docs links, packaging, workflow definitions, ...) come from the
`test` procedure or the design document's test strategy, never from a fixed command in a skill.
Run the ones that match the change in `[worktree_dir]`; exit 0 is required. When the repository
defines no check for that kind of change, write `<kind> check: not defined` in the step report and
use the manual check that the skill describes; do not report it as a passed command.

## When a resolved command fails

A failing command is a failed gate, never a success. Follow the failure handling of the skill.

## Baseline artifact

Steps of workflows that run the `baseline` step read
`[worktree_dir]/.kaji-artifacts/baseline/baseline.json`:

- `known_failures`: run the non-test part of the `commit` gate as is, and replace the plain test run
  with the comparison procedure that the repository documents (reach it from the `commit`
  category). If no comparison procedure is documented, stop with `ABORT` as a missing required
  procedure (`no_entry`).
- `clean`, `not_applicable`, or no artifact (workflows without a baseline step): run every resolved
  gate command as is. `not_applicable` gives no known-failure allowance.

## Evidence

Quote the resolved commands and their sources in the step's evidence, and paste the output of the
commands as the skill asks.
