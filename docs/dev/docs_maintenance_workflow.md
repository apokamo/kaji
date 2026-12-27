# Docs Maintenance Workflow

[日本語版](docs_maintenance_workflow.ja.md)

The workflow for docs-only Issues.
It updates docs without changing code, configuration, or tests, while checking consistency with the current
implementation, CLI, and operating policy.

## Scope

- The main purpose is organizing `docs/`, `README.md`, `AGENTS.md`, `.kaji/wf/`, and `.claude/skills/`
- Issues whose consistency can be restored without implementation changes

If a code change becomes necessary, do not continue as docs-only; switch to the dev workflow.

## Flow

```mermaid
flowchart TB
    start([start]) --> cr["/kaji-issue-create"]
    cr --> rr["/kaji-issue-review-ready"]
    rr -->|PASS| s1["/kaji-issue-start"]
    rr -->|RETRY| rf["/kaji-issue-fix-ready"]
    rf --> rr
    rr -->|ABORT| abort([abort])
    s1 --> o1["/kaji-i-doc-update"]
    o1 --> o2["/kaji-i-doc-review"]
    o2 --> o2a{Approve?}
    o2a -->|No| o3["/kaji-i-doc-fix"]
    o3 --> o4["/kaji-i-doc-verify"]
    o4 -->|unresolved| o3
    o4 -->|resolved| o2a
    o2a -->|Yes| o5["/kaji-i-doc-final-check"]
    o5 -->|PASS| pr["/kaji-i-pr"]
    o5 -->|RETRY| o5
    o5 -->|BACK: docs| o1
    pr --> close["/kaji-issue-close"]
    close --> done([end])
```


## Phase overview

| Phase | Command | Main responsibilities |
|----------|----------|-----------|
| Filing | `/kaji-issue-create` | Create the Issue, add labels (`type:docs`) |
| Readiness review | `/kaji-issue-review-ready` → `/kaji-issue-fix-ready` loop | Quality gate for how the Issue body is written |
| Start | `/kaji-issue-start` | Create the worktree, add Worktree / Branch to the NOTE block of the Issue body |
| docs update | `/kaji-i-doc-update` | Fix docs, check reference consistency, check links |
| docs review | `/kaji-i-doc-review` | Review factual consistency, implementation consistency, and operational consistency (new findings allowed) |
| docs fix | `/kaji-i-doc-fix` | Respond to review findings (no new findings) |
| docs re-check | `/kaji-i-doc-verify` | Confirm the fixes (only regressions caused by the fix count toward the verdict as new findings; `_shared/rebuttal.md`) |
| Final check | `/kaji-i-doc-final-check` | Final decision on whether to proceed to a PR as docs-only (`make verify-docs`) |
| PR creation | `/kaji-i-pr` | `kaji issue create-pr --no-code-review` (push, create the PR; assumes a `--no-ff` merge) |
| Completion | `/kaji-issue-close` | PR merge, worktree cleanup, Issue close (run manually) |

## Execution constraints

- Do not change code, configuration, or tests
- read / search / command execution for fact checking is allowed
- For problems that docs alone cannot absorb safely, ABORT and propose switching to the dev workflow
- The shared `kaji-issue-review-ready` keeps the source of truth and the key policies specified by a human, and returns
  `ABORT` for undecided one-way doors before work starts. The source of truth for the decision is
  [critical-decision-checklist.md](../../.claude/skills/_shared/critical-decision-checklist.md)

## Consistency audit viewpoints

The 3 viewpoints checked in `/kaji-i-doc-update` / `/kaji-i-doc-review` / `/kaji-i-doc-verify`. For details, see [documentation_update_criteria.md](./documentation_update_criteria.md).

| Viewpoint | What to check |
|------|----------|
| Factual consistency | Matches the current code, CLI, and command output |
| Implementation consistency | Correspondence with the code diff (docs are not lagging behind the implementation) |
| Operational consistency | Matches AGENTS.md / workflow / skill structure; no broken links or outdated command examples |

## Responsibilities of the docs-only final-check

- Check the consistency of links, reference paths, and command examples (`make verify-docs`; the root `AGENTS.md` is
  also in scope of the check)
- Check consistency with the current implementation, CLI, and operating policy
- Check the outcomes in the Issue's completion criteria, excluding post-workflow checks
- Check that the change has an approval, from either the initial review or the re-check after a fix
  ([workflow_completion_criteria.md § Review approval in the docs workflow](./workflow_completion_criteria.md#review-approval-in-the-docs-workflow))
- Update the state of the Issue body and comments

Unfinished items in `### Post-workflow checks` are excluded from the final-check PASS decision and from the body
update, and `kaji-issue-close` transfers them to a follow-up Issue.

`make check` (`ruff` / `mypy` / `pytest`) is not a required condition of the docs-only final-check. If only docs are in scope, passing `make verify-docs` is enough. However, if there are signs that the impact goes beyond docs, such as Python tests tied to files under `.claude/skills/`, consider switching to the dev workflow.

## Handling of adding permanent tests

The docs-only workflow does not add permanent tests (pytest). The reason follows the 4 conditions in [testing-convention.md](./testing-convention.md): "no permanent test needs to be added for docs-only / metadata-only / packaging-only changes". Alternative verification is covered by `make verify-docs` and the consistency audit described in this document.

## Related documents

- [workflow_overview.md](./workflow_overview.md)
- [workflow_completion_criteria.md](./workflow_completion_criteria.md)
- [documentation_update_criteria.md](./documentation_update_criteria.md)
- [shared_skill_rules.md](./shared_skill_rules.md)
- [testing-convention.md](./testing-convention.md)
