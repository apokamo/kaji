---
description: Creates an Issue and adds its label. The starting point of the development workflow. Guides the body so that it meets the common and type-specific aspects of review-ready.
name: kaji-issue-create
---

# Issue Create

Create a GitHub Issue and add the right label.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

When you decide or recommend a policy, follow [_shared/principles.md](../_shared/principles.md).

The goal of this skill is a body good enough that `kaji-issue-review-ready` (the common and type-specific aspects in `.claude/skills/kaji-issue-review-ready/SKILL.md`) does not return RETRY. Do not just fill in a template: keep asking in the dialogue until the body states "what", "where", "why", "what must be true to be done", and "the evidence for it".

## When to use

| Timing | Use this skill |
|--------|----------------|
| Before starting a new feature, bug fix, or refactor | ✅ Required |
| An Issue already exists | ❌ Not needed |

**Position in the workflow**: **create** → (kaji-grill-me or show-and-grill: optional, started explicitly) → review-ready → start → ...

## Arguments

```
$ARGUMENTS = <title> [type] [description]
```

- `title` (required): Issue title
- `type` (optional): `feat` / `fix` / `refactor` / `docs` / `test` / `chore` / `perf` / `security` (default: feat)
- `description` (optional): details. If omitted, collect them in the dialogue.

## type → label mapping

> **Reference**: `docs/rfc/github-labels-standardization.md` (GitHub Labels standardization document)

| type | Label | Use |
|------|-------|-----|
| `feat` | `type:feature` | New feature |
| `fix` | `type:bug` | Bug fix |
| `refactor` | `type:refactor` | Refactoring |
| `docs` | `type:docs` | Documentation |
| `test` | `type:test` | Adding or improving tests |
| `chore` | `type:chore` | Chores and dependency cleanup |
| `perf` | `type:perf` | Performance improvement |
| `security` | `type:security` | Security work |

## Steps

### Step 1: Parse the arguments

Get `title`, `type`, and `description` from `$ARGUMENTS`.

- If `type` is not given, default to `feat`
- If `description` is not given or lacks information, ask the user for details in the dialogue

### Step 2: Collect material along the review-ready aspects

Before drafting the body, check that the following is available. If something is missing, **fill it in through the dialogue**, or confirm the facts by running commands and reading files. Do not fill gaps with guesses.

| # | Aspect (review-ready) | Information to collect |
|---|----------------------|------------------------|
| 1 | Complete structure | Material for the three sections Summary, Purpose, and Completion criteria |
| 2 | Concrete summary | "What" and "where": target module / directory / file path, target document path |
| 3 | Grounded purpose | Background and motivation: the concrete problem in existing code / documents / operations |
| 4 | Verifiable completion criteria | Conditions that can be judged objectively (what the reader or user can decide or do, observable behavior, CLI results, file existence, etc.) |
| 5 | Explicit primary sources | One of: external URL, `docs/` path, related Issue/PR number, log, CLI output |
| 6 | Consistency between statements | Summary, Purpose, and Completion criteria do not contradict each other |
| 7 | Inferable work scope | dev: target files / directories / tech stack. docs-only: target document paths or area |
| 14 | Judgeable within the workflow | Material to separate conditions that give the same result independent of the environment when the workflow is retried (RETRY) from checks that come after merge, real-environment rollout, or an external response |
| 15 | Key decisions ready to start | Following the [common source of truth](../_shared/critical-decision-checklist.md), collect the designated source of truth, the policies humans have already decided and their sources, and the open key decisions with their reversibility. Confirm one-way doors with a human when filing |

**Hints for strengthening**:
- For a motivation that stops at "I want to ...", add one sentence on **which part of the current state is the problem**
- Replace subjective words such as "improve" or "optimize" with measurable conditions (e.g. "runs within X seconds", "Y is shown", "from the procedure, the reader can decide whether to go on to the initial setup or the reconfiguration")
- Do not state guesses ("apparently", "should be") as facts. Do not put anything you cannot confirm into the Issue; confirm the facts first

### Step 3: Write the Issue body (Read and apply the template for the type)

Depending on the `type` fixed in Step 1, read the template file below with the Read tool and build the Issue body following its structure.

| type | Template file |
|------|---------------|
| `feat` | `.claude/skills/kaji-issue-create/templates/issue-feat.md` |
| `fix` | `.claude/skills/kaji-issue-create/templates/issue-bug.md` |
| `refactor` | `.claude/skills/kaji-issue-create/templates/issue-refactor.md` |
| `docs` | `.claude/skills/kaji-issue-create/templates/issue-docs.md` |

**Fallback for non-canonical types**: for `test` / `chore` / `perf` / `security`, use `issue-feat.md` (a limit of the dispatch method).

> **Dispatch method**: pattern A (static selective read with the Read tool). Keep SKILL.md thin and manage the template bodies in external files.

Besides the body skeleton, each template lists type-specific checkpoints (e.g. use cases for feat, OB/EB for bug, metrics for refactor, target paths for docs). Always confirm the "checkpoints" at the end of the template in the dialogue before finalizing the body.

**Common additional rules** (all types):
- If the location of the design document is clear, you may announce `<design_dir>/issue-<issue_id>-<slug>.md` in the References section (`<design_dir>` is the output of `kaji config design-dir`)
- Do not write guesses or "apparently ..." as facts
- Always list the primary sources collected in the dialogue (URL / docs path / Issue number / log) in the References section
- Always record in the body the key decisions fixed in the dialogue for aspect 15 (the designated source of truth, the
  policies humans have already decided and their sources, and open one-way door items) in a `### Key decisions`
  subsection at the end of the References section. If they are not recorded, they remain only in the creation dialogue;
  because `kaji-issue-review-ready` inspects only the Issue body and human comments (`kaji-issue-review-ready/SKILL.md` Step 1),
  the provenance is lost and the work either ends in RETRY/ABORT or proceeds without provenance. Use the format
  `Decision / Policy / Source (reference to the human decision) / Open items`; if there is nothing to decide, write
  `- None` and the evidence for that check. The source of truth for the decision axes is
  [`_shared/critical-decision-checklist.md`](../_shared/critical-decision-checklist.md)
- Write the outcomes specific to the Issue in `## Completion criteria`. Do not add the common steps or checks that the
  workflow and skills already require (writing a design document, a review step giving PASS, the pre-commit gate, etc.).
  Keep a check that the requester explicitly asked for in addition. The source of truth is
  [`workflow_completion_criteria.md` § What to write in the completion criteria](../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)
- Put `### Post-workflow checks` at the end of `## Completion criteria`. Move here only the checks after merge,
  real-environment rollout, or an external response, which do not give the same result independent of the
  environment when the workflow is retried (RETRY)
- If there are no post-workflow checks, write `- None` in that subsection and leave no unchecked placeholder
- When you write post-workflow checks, add `#### When it can be checked` after the check items and state when the
  check can be done. The source of truth for the format is [`workflow_completion_criteria.md` § Check timing formats](../../../docs/dev/workflow_completion_criteria.md#check-timing-formats)
- The source of truth for the classification is [`docs/dev/workflow_completion_criteria.md` § Separating in-workflow completion criteria from post-workflow checks](../../../docs/dev/workflow_completion_criteria.md#separating-in-workflow-completion-criteria-from-post-workflow-checks)

### Step 4: Create the Issue and add the label

```bash
kaji issue create --title "[title]" --body "[body]" --label "[label]"
```

### Step 5: Completion report

After creating the Issue, decide whether an interview is needed before the workflow starts, using the same criteria as
the "need gate" in `.claude/skills/kaji-grill-me/SKILL.md`. For an important Issue that may contain a one-way door,
recommend an interview and present both `/kaji-grill-me [issue_id]` (terminal only) and `/show-and-grill [issue_id]`
(shows a page of figures and tables for each question) so that the human can pick one.
For a minor Issue that does not need one, point to `/kaji-issue-review-ready [issue_id]`.
Start neither automatically, and do not run the interview inside `kaji-issue-create`.

Report in the following format.

```
## Issue created

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Title | [title] |
| Type | [type] |
| Label | [label] |
| URL | [issue-url] |

### Next steps

- Interview recommended: start either `/kaji-grill-me [issue_id]` (terminal only) or `/show-and-grill [issue_id]` (with pages of figures and tables) explicitly, then `/kaji-issue-review-ready [issue_id]` when it is done
- Interview not needed: `/kaji-issue-review-ready [issue_id]`
```

## Verdict output

When done, output the verdict in the following format.

```
---VERDICT---
status: PASS
reason: |
  Issue created
evidence: |
  Created Issue [issue_ref] and added the label
suggestion: |
---END_VERDICT---
```

**Important**: print the verdict **as is to stdout**. Apart from Issue comments and Issue body updates, the final verdict block must remain on stdout.

### Choosing the status

| status | Condition |
|--------|-----------|
| PASS | The Issue was created |
| ABORT | Creation failed, or the material needed for the review-ready aspects cannot be collected even through the dialogue |
