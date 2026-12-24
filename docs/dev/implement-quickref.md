# Issue Implement Quick Reference

[日本語版](implement-quickref.ja.md)

The minimum discipline and pointers to the source of truth that `/kaji-issue-implement` reads at start.
Do not duplicate the details, exceptions, or thresholds of rules here; read the corresponding source-of-truth section when it becomes necessary.

## Minimum discipline to keep from the start

- Treat the approved design document as the contract, and do not break the Red → Green → Refactor order.
- Read the design document only once from its resolved exact path, and do not fetch it twice through shell output.
- For files already read, do a partial Read of the target section; do not re-Read the whole file unconditionally.
- Resolve the `develop` / `test` / `commit` procedures from the repository's AGENTS.md with `.claude/skills/_shared/project-procedures.md`; if `test` or `commit` is missing, stop with `ABORT` before running tests or committing.
- Before writing code, load the conventions the `develop` procedure links to (for kaji: `docs/reference/python/*.md`).
- Before committing, pass every command of the resolved `commit` gate (for kaji: `make check`), and keep the results as evidence.
- Do not skip the Baseline Check and the Pre-Handoff Review. Defer reading their detailed procedures until the corresponding Step.
- Do not mix in changes outside the Issue scope, and validate external input with Pydantic.

## Situation → source of truth

| Situation | Source-of-truth section to read | When to read |
|------|--------------------|----------|
| worktree resolution | `.claude/skills/_shared/worktree-resolve.md` | Step 1 |
| baseline artifact, stop criteria, regression comparison | `docs/dev/baseline-check.md` | Step 2.5 |
| TDD per type | `.claude/skills/_shared/implement-by-type/{feat,bug,refactor}.md` | After the type is fixed |
| Development procedures (`develop` / `test` / `commit` / `worktree`) | `.claude/skills/_shared/project-procedures.md` → the repository's AGENTS.md | Step 2.7 |
| S/M/L, permanent tests, change-specific verification | the test conventions the `test` procedure links to (for kaji: `docs/dev/testing-convention.md` § Test size definitions / § Test strategy principles) | Before starting tests |
| Style, naming, types, docstrings, exceptions, logging | the conventions the `develop` procedure links to (for kaji: `docs/reference/python/*.md`) | Before starting code |
| Whether docs need updating | `docs/dev/documentation_update_criteria.md` § Cases that often require an update / § Cases where docs-only should stop | When judging docs impact |
| Staged evidence for completion criteria | `docs/dev/workflow_completion_criteria.md` § Evidence duties of each step | Step 7.5 |
| workflow transitions and per-type differences | `docs/dev/workflow_guide.md` | Only when a transition decision is needed |
| Unrelated problems | `.claude/skills/_shared/report-unrelated-issues.md` | When found |
| Comparing the design document with the implementation and tests before handoff | `.claude/skills/kaji-issue-implement/references/pre-handoff-review.md` | Step 8.5, after commit |
| Implementation completion report | `.claude/skills/kaji-issue-implement/templates/implement-report.md` | Right before Step 9 |

## Partial Read procedure

1. Find the starting line of the target section with `rg -n '^#{1,3} <heading>' <file>`.
2. Read up to the next heading of the same level.
3. Read the whole file only when one of these holds: the body is not in the current session, it changed after the previous Read, or a partial Read alone is not enough to decide.

The sync responsibility between this quickref and the source of truth is defined in [documentation_update_criteria.md](./documentation_update_criteria.md) § Syncing quickrefs with the source of truth.
