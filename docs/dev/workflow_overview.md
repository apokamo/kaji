# Workflow Overview

[日本語版](workflow_overview.ja.md)

The entry-point document for choosing which workflow to use depending on the kind of Issue.

## Human interview before a workflow starts

After `/kaji-issue-create`, for an important Issue that may contain a one-way door, a human can explicitly start
one of the following two. Both check the open decision tree one question at a time with a recommended answer,
and pin the result in the Issue body `## Decisions` and a provenance comment.
Minor Issues with no one-way door, such as typo or link fixes, may skip this.

| skill | Display | Suited to |
|-------|---------|-----------|
| [`/kaji-grill-me <issue_id>`](../../.claude/skills/kaji-grill-me/SKILL.md) | Terminal only | Decisions where the options can be compared in prose. Environments where a browser cannot be used |
| [`/show-and-grill <issue_id>`](../../.claude/skills/show-and-grill/SKILL.md) | Opens a page of figures and tables in the browser for each question; answers are given in the terminal (`cui` for terminal only) | Decisions you want to compare with figures or tables, such as screen layout, data flow, or processing order |

```text
/kaji-issue-create → (/kaji-grill-me or /show-and-grill: optional, started explicitly, human-attended) → /kaji-issue-review-ready → /kaji-issue-start → …
```

Neither is a step in a workflow YAML, and neither brings synchronous dialogue into headless / auto execution.
They also do not replace the independent readiness judgment of `/kaji-issue-review-ready`. The decision axes and stop
conditions for questions use
[critical-decision-checklist.md](../../.claude/skills/_shared/critical-decision-checklist.md)
as the source of truth.

`show-and-grill` is a vendored skill imported with `install.sh` from an external repo (apokamo/show-and-grill);
do not rewrite its SKILL.md. Because it is built to follow the repository's decision criteria and recording
destination, the checklist above and recording into `## Decisions` apply as is. The heading of the provenance
comment is `## show-and-grill provenance`. To update it, re-run `install.sh`.

## Which workflow to use

| Condition | Workflow to use | Main skills |
|-----------|-----------------|-------------|
| Includes code changes | dev workflow | `/kaji-issue-create` → `/kaji-issue-review-ready` → `/kaji-issue-start` → `/kaji-issue-design` → `/kaji-issue-review-design` → `/kaji-issue-implement` → `/kaji-issue-review-code` → `/kaji-i-pr` → `/kaji-issue-close` |
| Changes docs only | docs-only workflow | `/kaji-issue-create` → `/kaji-issue-review-ready` → `/kaji-issue-start` → `/kaji-i-doc-update` → `/kaji-i-doc-review` → `/kaji-i-doc-final-check` → `/kaji-i-pr` → `/kaji-issue-close` |
| A small fix that includes code changes, but whose expected behavior and fix scope are settled in the Issue and leaves no large design decisions (chosen explicitly by whoever starts it) | dev-small (custom, on trial) | `/kaji-issue-create` → `/kaji-issue-review-ready` → `/kaji-issue-start` → `kaji-worktree-prepare` → `kaji-issue-small-change-execute` → `kaji-issue-small-change-review` → `/kaji-i-pr` → `/kaji-issue-close` |

Choose between the dev workflow and dev-small by the size of the remaining design decisions, not by the number of
changed lines. When in doubt, use the dev workflow.
For dev-small applicability conditions, concrete examples, stopping and resuming, and redoing when it does not apply,
see [workflow_guide.md § dev-small](workflow_guide.md).

## Flow branching by type (within the dev workflow)

The dev workflow is expressed as a single flow diagram, but the **contents** of each skill branch according to the
Issue's `type:` label. The overall shape of the workflow (which skills are called) does not depend on type — what
branches is the check viewpoints, templates, and implementation procedures each skill applies.

| type | Target Issue | Main nature of the branch |
|------|--------------|---------------------------|
| `type:feature` | Adding a new feature | Centered on use cases / interface design. Standard TDD |
| `type:bug` | Bug fix | OB / EB / reproduction steps are required. TDD with the reproduction test first |
| `type:refactor` | Refactoring | Measurable improvement metrics are required. Guaranteeing no behavior change is an absolute requirement |
| `type:docs` | docs-only change | Routed to the docs-only workflow instead of the dev workflow |

**Skills that branch**: `kaji-issue-review-ready` / `kaji-issue-create` / `kaji-issue-design` / `kaji-issue-implement` / `kaji-issue-review-design` / `kaji-issue-review-code`

**Skills that do not branch**: `kaji-issue-fix-ready` / `kaji-issue-fix-design` / `kaji-issue-fix-code` / `kaji-issue-verify-design` / `kaji-issue-verify-code` / `kaji-pr-fix` / `kaji-pr-verify` — type branching is **not** added to them, because it would undermine the convergence guarantee of the review cycle (the handling of regressions caused by fixes in [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md)).

**Fallback for non-canonical types**: when `type:test` / `type:chore` / `type:perf` / `type:security` is received, the skills that branch above apply the same path as `type:feature`.

## Common principles

- Detailed rules use `docs/dev/` as the source of truth, not the skill bodies
- Each skill reads only the docs it needs
- In-workflow completion criteria are checked step by step in each phase, and `review-code` (dev) or final-check (docs-only) settles the whole except for post-workflow checks
- `.claude/skills/` holds the real files, and `.agents/skills/` follows them via symlinks (required for skills used in codex steps; preflight verifies it)

## Shared skills

- `/kaji-i-pr`: has no workflow-specific judgment and focuses on creating the PR
- `/kaji-issue-close`: in addition to cleanup after merge, transfers incomplete post-workflow checks to a follow-up Issue before closing the parent Issue

For the boundaries of shared skills, see [shared_skill_rules.md](./shared_skill_rules.md).

## Individual workflows

- [development_workflow.md](./development_workflow.md)
- [docs_maintenance_workflow.md](./docs_maintenance_workflow.md)

## Related documents

- [workflow_completion_criteria.md](./workflow_completion_criteria.md)
- [documentation_update_criteria.md](./documentation_update_criteria.md)
- [testing-convention.md](./testing-convention.md)
- [../../AGENTS.md](../../AGENTS.md) — always-apply rules (the pre-commit contract and so on). For the list of commands, see the Makefile (`make help`) / README § Development
