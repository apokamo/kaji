# Development Workflow

[日本語版](development_workflow.ja.md)

The development workflow for Issues that involve implementation.
For the entry points and shared principles, see [workflow_overview.md](./workflow_overview.md); this document covers only the dev workflow.

## Scope

- Issues that include code changes
- Issues that need added tests or a quality gate run
- Issues that need new permanent docs or updates to existing docs

For docs-only Issues, use [docs_maintenance_workflow.md](./docs_maintenance_workflow.md).

The rules in this document (design phase, Pre-Handoff Review, handling of design documents) apply to standard dev (`official/dev.yaml`,
with any profile such as `thorough`). The custom
`dev-small` (on trial) for small fixes whose design decisions are already made has no separate design document or Pre-Handoff Review steps,
and follows [workflow_guide.md § dev-small](./workflow_guide.md).

## Flow

```mermaid
flowchart TB
    start([start]) --> cr["/kaji-issue-create"]
    cr --> rr["/kaji-issue-review-ready"]
    rr -->|PASS| s1["/kaji-issue-start"]
    rr -->|RETRY| rf["/kaji-issue-fix-ready"]
    rf --> rr
    rr -->|ABORT| abort([abort])
    s1 --> d1["/kaji-issue-design"]
    d1 --> d2["/kaji-issue-review-design"]
    d2 --> d2a{Approve?}
    d2a -->|No| d3["/kaji-issue-fix-design"]
    d3 --> d4["/kaji-issue-verify-design"]
    d4 -->|unresolved| d3
    d4 -->|resolved| d2a
    d2a -->|Yes| b["kaji-baseline-precheck (deterministic)"]
    b -->|PASS| d5["/kaji-issue-implement"]
    b -->|ABORT| abort
    d5 --> d6["/kaji-issue-review-code"]
    d6 --> d6a{Approve?}
    d6a -->|No| d7["/kaji-issue-fix-code"]
    d7 --> d8["/kaji-issue-verify-code"]
    d8 -->|unresolved| d7
    d8 -->|resolved| pr
    d6 -->|BACK_IMPLEMENT| d5
    d6 -->|BACK| d1
    d6a -->|Yes| pr["/kaji-i-pr"]
    pr --> close["/kaji-issue-close"]
    close --> done([end])
```

## Phase overview

| Phase | Command | Main responsibilities |
|----------|----------|-----------|
| Filing | `/kaji-issue-create` | Create the Issue, add labels |
| Readiness review | `/kaji-issue-review-ready` → `/kaji-issue-fix-ready` loop | Quality gate for how the Issue body is written |
| Start | `/kaji-issue-start` | Create the worktree, add Worktree / Branch to the NOTE block in the Issue body |
| Design | `/kaji-issue-design` | Write the design document (`draft/design/issue-XXX-*.md`), sort out affected documents, sort out the test policy |
| Design review | `/kaji-issue-review-design` | Check primary sources, design consistency, and impact assessment |
| Baseline | `kaji-baseline-precheck` | Without starting an agent, structure the pre-change pytest run and judge clean / known_failures / not_applicable / blocked / invalid |
| Implementation | `/kaji-issue-implement` | Implement, update docs, run the quality gate (`make check`), **pre-handoff review** before hand-off (compare the design document with the implementation and tests, item by item) |
| Code review | `/kaji-issue-review-code` | Run the tests and the quality gate (`make check`), and check design consistency, every completion criterion, and the documents. Record the passed version and the criteria |
| PR creation | `/kaji-i-pr` | `kaji issue create-pr` (confirm the passed version, update the Issue body, push that version, create the PR; assumes `--no-ff` merge) |
| Completion | `/kaji-issue-close` | PR merge, worktree cleanup, Issue close, completion report comment (*run by hand) |

## Differences by type

The dev workflow flow itself does not depend on type, but the processing inside each skill branches on the Issue's `type:` label.

| Phase | feat | bug | refactor |
|----------|------|-----|----------|
| review-ready | The five [Readiness criteria](../../.claude/skills/kaji-issue-review-ready/SKILL.md#readiness-criteria) are the same for every type. Look at who uses the result, when, and for what | Look at the evidence of OB / EB and the reproduction steps | Look at the observed values of the problem and whether the improvement target can be judged |
| create | Apply the feat template | Apply the bug template | Apply the refactor template |
| design | Apply `_shared/design-by-type/feat.md` (centered on IF design and usage examples) | Apply `_shared/design-by-type/bug.md` (OB/EB + root cause) | Apply `_shared/design-by-type/refactor.md` (baseline measurement, improvement metrics) |
| review-design | Weight on IF / usage examples | Weight on OB/EB consistency and reproducibility | Weight on quantifiable metrics and unchanged behavior |
| implement | Apply `_shared/implement-by-type/feat.md` (standard TDD) | Apply `_shared/implement-by-type/bug.md` (reproduction test first) | Apply `_shared/implement-by-type/refactor.md` (measure → safety net → change → measure again) |
| review-code | Faithfulness to the IF contract | Red→Green evidence of the reproduction test, propagated fixes for defects with the same root | Guarantee of unchanged behavior, achievement of the improvement metrics |

**Do not add type branching to the fix/verify skills (`kaji-issue-fix-*` / `kaji-issue-verify-*` / `kaji-pr-fix` / `kaji-pr-verify`)**. It would undermine the convergence guarantee of the review cycle (the handling of regressions caused by the fix in [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md)).

**type:docs is out of scope for the dev workflow**. Use the docs-only workflow (starting from `/kaji-i-doc-update`).

**Non-canonical types (`type:test` / `type:chore` / `type:perf` / `type:security`)** are treated the same as `type:feature` in the skills that branch above (fallback rule).

## Type → label mapping

> **Reference**: [docs/rfc/github-labels-standardization.md](../rfc/github-labels-standardization.md) (GitHub Labels standardization)

| type | Label | Use |
|------|--------|------|
| `feat` | `type:feature` | New features |
| `fix` | `type:bug` | Bug fixes |
| `refactor` | `type:refactor` | Refactoring |
| `docs` | `type:docs` | Documentation |
| `test` | `type:test` | Adding / improving tests |
| `chore` | `type:chore` | Chores, dependency cleanup |
| `perf` | `type:perf` | Performance improvements |
| `security` | `type:security` | Security work |

## How completion criteria work

- Each phase checks, near its end, the in-workflow completion criteria that can be checked at that stage, and leaves evidence in an Issue comment
- `kaji-issue-review-code` compares every completion criterion except the post-workflow checks with its evidence. Its PASS, or the PASS of `kaji-issue-verify-code` after a fix, leads to the PR
- Whether docs need updating is checked at each of design / implement / review-code
- In `kaji-i-pr`, `kaji issue create-pr` confirms that the version and the criteria are the ones that passed, checks the completion criteria checkboxes except the post-workflow checks, and writes the path of the design document in the NOTE
- `kaji-issue-close` transfers the unfinished `### Post-workflow checks` to a follow-up Issue before closing the parent Issue

### Steps that protect the work

Each protection belongs to these steps. When you change the steps, keep a place for each row.

| What is protected | Steps |
|---------|------------------|
| Limits on destructive operations | `start` (separates the work into a worktree), `pr` (sends out only the passed version), `close` (`kaji close` checks before it merges and deletes) |
| Human approval | `review-ready`, `design`, `review-design` (stop on an undecided choice that is hard to change later), `fix-code`, `verify-code` (stop on a finding that needs a human decision) |
| Comparison of the completion criteria | `review-code` (all of them), `verify-code` (a criterion known to be unmet), `kaji issue create-pr` in `pr` (detects a change after the comparison and updates the body), `close` (hands over the post-workflow checks) |
| Independent review | `review-design` and `verify-design`, `review-code` and `verify-code`, and `review-poll`, `review`, and `pr-verify` for the PR |

## Pre-Handoff Review

Right before the `implement → review-code` hand-off, the session that did the work checks its own result. This check is mandatory.

| Phase | Step inside the skill | What it checks |
|---------|------------------|------------------------|
| implement hand-off | `/kaji-issue-implement` Step 8.5 (Pre-Handoff Review) | Every item of the design document's interface, error handling, and test strategy against the implementation and tests, in one pass after the commit |

The implement side corrects the gaps it finds. A gap may stay only when one of the four rebuttal conditions of `_shared/rebuttal.md` § 2 applies, with the condition, the evidence, and the remaining risk recorded. The result is one Issue comment.

The implement side does not check anything else at this point. Each check is done here:

| What is checked | Where |
|---------|------------------|
| Design document items against the implementation and tests | `/kaji-issue-implement` Step 8.5. The reasons for gaps left open: `/kaji-issue-review-code` Step 2 |
| Scope mixing | `/kaji-issue-review-code` Step 2, aspect F |
| Test evidence and quality checks | `/kaji-issue-implement` Step 7 (the gate before the commit), `/kaji-issue-review-code` Step 1.5 and common aspect 4, `/kaji-issue-verify-code` after a fix |
| Auto-close keywords | The rule and the pre-push check in [shared_skill_rules.md § Auto-close keyword avoidance](./shared_skill_rules.md#auto-close-keyword-avoidance). Each skill follows the rule when it writes a comment or a commit |

Each Step of `/kaji-issue-implement` points to the source-of-truth conventions it uses. For the Baseline Check, [baseline-check.md](./baseline-check.md) and the structured artifact are the source of truth; for the detailed Pre-Handoff Review procedure and the implementation completion report template, the files under the skill are the source of truth.

dev-small has no separate Pre-Handoff Review step or report. `kaji-issue-small-change-execute` checks the implementer's diff,
and the independent review of `kaji-issue-small-change-review` checks the requirements, scope mixing, and the auto-close rules. The mandate in this section applies to standard dev.

This check does not issue a formal kaji workflow verdict (`PASS` / `RETRY` / `BACK` / `ABORT`) of its own. `/kaji-issue-review-code` reviews the result independently afterwards.

For details, see:

- [workflow_completion_criteria.md](./workflow_completion_criteria.md) — items to check per phase, evidence duties, Issue body update protocol
- [documentation_update_criteria.md](./documentation_update_criteria.md)
- [shared_skill_rules.md](./shared_skill_rules.md)

### Where the design document is checked

The design session does not score its own design document. It reads the criteria before it starts writing, and the independent review makes the judgment.

| What is checked | Where |
|---------|------------------|
| Primary sources, and whether key decisions have a source | `/kaji-issue-review-design` Step 1.5 (Gate Check) |
| Weighting per type | `/kaji-issue-review-design` Step 2 "Get the type and weight the viewpoints" |
| Key decisions (human decisions, AI assumptions, handling of the source of truth) | `/kaji-issue-review-design` Step 1.5 (Gate Check) |
| Undecided one-way doors | `/kaji-issue-review-ready`, `/kaji-issue-design` Step 1.55, `/kaji-issue-review-design` Step 1.5 and Step 2 |
| Review criteria 1 to 5 (separation of responsibilities, interface, reliability, tests, affected documents) | `/kaji-issue-review-design` Step 2 "Review criteria" |
| Whether a finding is `Must Fix` (the same definition applies to the code review) | [`_shared/review-proportionality.md`](../../.claude/skills/_shared/review-proportionality.md) § 2 |
| Required sections | The template in `/kaji-issue-design` Step 2, `/kaji-issue-review-design` Step 1.5 and Step 2 |
| Completion criteria that can be checked at the design stage | `/kaji-issue-design` Step 2.5, `/kaji-issue-review-design` Step 2.5 |

A missing source, or a departure from a human decision that can be restored, does not end the design review early. The review goes through Step 2 and Step 2.5 and returns these gaps together with its other findings in one `RETRY` report, because the workflow does not run `/kaji-issue-review-design` again after the fix. The Gate Check stops before the review only with `ABORT`: a one-way door is undecided, or a contradiction between sources of truth cannot be resolved. `/kaji-issue-verify-design` opens each added source and checks that it supports the design claim named in the finding.

## Critical decisions and one-way doors

In `review-ready → design → review-design`, the critical policies and source of truth a human decided are propagated
without weakening them. `kaji-issue-design` is not a decision-making phase; it details the decided policies to
an implementable granularity, and records the sources of human decisions and the AI's assumptions separately in provenance.

The axis of judgment is not "does it seem important" but "can it be fixed cheaply later if it is wrong". A cheaply fixable
two-way door proceeds with the assumption and where it will be checked written down. The representative axes and stop conditions of a one-way door use
[`critical-decision-checklist.md`](../../.claude/skills/_shared/critical-decision-checklist.md)
as the source of truth; if a human has not decided, `ABORT` and return the items that need deciding. If it has been decided and only the description or
provenance is insufficient, supplement it with `RETRY`.

## Provider consistency fail-fast at workflow start (Phase 4 on)

Right after loading the workflow, `kaji run <workflow.yaml> <issue>` checks
`workflow.requires_provider` against `config.provider.type`.
A mismatch stops with **exit 2** + switching steps on stderr before the dispatcher starts.

- All official workflows (`.kaji/wf/official/**/*.yaml`) state `requires_provider` explicitly
  ([workflow_guide.md](workflow_guide.md) § provider × workflow mapping table)
- A workflow with `requires_provider: any` passes regardless of provider (`design-only.yaml`)

When `[provider]` is missing or invalid, `kaji run` stops with exit 2 even before it loads the workflow.

When a skill is run by hand, `kaji issue` and `kaji pr` do the same validation: they stop with exit 2 without
contacting GitHub, and stderr says how to fix the config. The four skills of the PR phase (`kaji-i-pr` / `kaji-review` /
`kaji-pr-fix` / `kaji-pr-verify`) read with these commands before their first write or push, and return `ABORT` when the
read fails. They do not check the provider themselves.

## Managing the minimum GitHub CLI version (Issue #372)

`GitHubProvider` (`kaji_harness/providers/github.py`) holds the minimum `gh` version kaji requires
in the `MIN_GH_VERSION` constant as the single source of truth. `_run_gh()` checks `gh --version` before
the first business `gh` run, and if it is lower, stops before any mutation with a `GitHubProviderError`
containing the detected version, the required version, the reason, and the official installation instructions URL (if the output of `gh --version` cannot be parsed, it fails open).

When adopting a new `gh --json` field or flag, do the following at the same time.

1. In the cli/cli release notes / compare (`https://github.com/cli/cli/compare/vX...vY`),
   confirm the version that added the feature
2. If it is newer than the existing minimum, update `MIN_GH_VERSION`
3. Update the prerequisites in `README.md` / `README.ja.md` and the
   required tools tables in [github-mode.md](../cli-guides/github-mode.md#11-required-tools) /
   [github-mode.ja.md](../cli-guides/github-mode.ja.md) (its section 1.1)
   at the same time

## Tests and quality gates

kaji is a single Python stack, and the normal quality gate is unified as `make check`.

- Integrated gate for daily development and before commits: `make check` (`ruff check` → `ruff format --check` → `mypy` → `pytest`. Non-destructive. Formatting is `make fmt`)
- Link consistency gate for docs-only changes: `make verify-docs`
- Independent verification for packaging-only changes: `make verify-packaging`
- Running by marker: `make test-small` / `make test-medium` / `make test-large` / `make test-large-local`
- When there are known baseline failures: an equivalent separated gate of the non-pytest gates + `baseline_precheck --compare`

For details, see:

- [testing-convention.md](./testing-convention.md) — test conventions + the 4 conditions under which no permanent tests need to be added (docs-only / metadata-only / packaging-only)
- [../reference/testing-size-guide.md](../reference/testing-size-guide.md)
- [../../AGENTS.md](../../AGENTS.md) — always-apply rules (the pre-commit contract and so on). The source of truth for the command list is the Makefile (`make help`)

## Commit message conventions (Conventional Commits)

kaji adopts Conventional Commits. Squash merge is forbidden and `--no-ff` merge is required. For details, see [../guides/git-commit-flow.md](../guides/git-commit-flow.md).

| prefix | Use |
|--------|------|
| `feat:` | New features |
| `fix:` | Bug fixes |
| `refactor:` | Refactoring |
| `docs:` | Documentation changes |
| `test:` | Adding / improving tests |
| `chore:` | Chores, dependency cleanup |
| `perf:` | Performance improvements |
| `build:` / `ci:` | Build / CI |

PR titles also follow Conventional Commits. Because `--no-ff` merge leaves a merge commit, the PR title does not become the commit message directly, but it is unified for history readability.

## Handling design documents

- The in-progress design document is `draft/design/issue-XXX-*.md` (inside the worktree, committed)
- It is merged with the change. `kaji issue create-pr` writes its path in the NOTE of the Issue body, so it can be reached from the Issue even after the worktree is removed
- The design decides whether the change needs a permanent document (an ADR in `docs/adr/`, a development rule in `docs/dev/`), and implement writes it as an independent document
- dev-small neither creates nor requires a design document (the source of truth for requirements is the Issue body and the human decisions)

```mermaid
flowchart LR
    A["draft/design/<br/>issue-XXX-*.md"] -->|committed| B["exists in the worktree"]
    B -->|kaji issue create-pr| C["its path is in the NOTE<br/>of the Issue body"]
    B -->|merge| D["exists on the default branch"]
```

## Structure of the Issue body

After `/kaji-issue-start` runs, a NOTE block is added at the top of the Issue body:

```markdown
> [!NOTE]
> **Worktree**: `../kaji-feat-123`
> **Branch**: `feat/123`

(original Issue body)
```

After the PR is created (`/kaji-i-pr` adds the path of the design document before it creates the PR, and the PR number after it):

```markdown
> [!NOTE]
> **Worktree**: `../kaji-feat-123`
> **Branch**: `feat/123`
> **Design**: `draft/design/issue-123-xxx.md`
> **PR**: gh:456
```

For details, see "Issue body update protocol" in [workflow_completion_criteria.md](./workflow_completion_criteria.md).

## Command list

### Lifecycle management

| Command | Description |
|----------|------|
| `/kaji-issue-create` | Create the Issue + add labels |
| `/kaji-issue-review-ready` | Readiness review of the Issue body (gate shared by all workflows) |
| `/kaji-issue-fix-ready` | Respond to readiness RETRY findings |
| `/kaji-issue-start` | Build the worktree + add Worktree/Branch to the NOTE block in the Issue body |
| `/kaji-i-pr` | Confirm the passed version + update the Issue body + push + create the PR |
| `/kaji-issue-close` | PR merge + remove the worktree + safely delete branches + close the Issue + delete the Issue's temporary work directory (`tmp/kaji/<issue_id>/`) (*run by hand) |

### Design phase

| Command | Description |
|----------|------|
| `/kaji-issue-design` | Write the design document in `draft/design/` |
| `/kaji-issue-review-design` | Design review (new findings allowed) |
| `/kaji-issue-fix-design` | Fix the design |
| `/kaji-issue-verify-design` | Re-check the design (only new findings that are regressions caused by the fix count toward the verdict. `_shared/rebuttal.md`) |

### Implementation phase

| Command | Description |
|----------|------|
| `/kaji-issue-implement` | Implement with TDD + `make check` |
| `/kaji-issue-review-code` | Code review (new findings allowed) |
| `/kaji-issue-fix-code` | Fix the code |
| `/kaji-issue-verify-code` | Re-check the code (the only new findings are regressions caused by the fix and failures of the tests or the gate; both count toward the verdict. `_shared/rebuttal.md`) |
