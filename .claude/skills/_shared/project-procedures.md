# Resolving project procedures (shared procedure)

kaji skills run in many repositories (Python, TypeScript, ...). A skill never hardcodes the
development procedures of one repository: environment activation, test commands, quality gates,
commit rules, worktree preparation, or coding conventions. It resolves them from the documents of
the repository it runs in, with the rules below, and only for the category the current step needs.

## Categories

| Category | Question it answers | Required? | Satisfied when (judged by content) |
|---|---|---|---|
| `develop` | Conventions to read before writing code; how to activate the development environment | Optional | A statement or a reachable linked section exists |
| `test` | How to run the tests; the conventions for test granularity (small / medium / large) | **Required** for steps that run tests | At least one executable command (inline code or a code block) |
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
