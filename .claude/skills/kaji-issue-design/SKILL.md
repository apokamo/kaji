---
description: Creates the design document of an Issue based on the Issue requirements. Must be run inside a worktree.
name: kaji-issue-design
---

# Issue Design

Creates the design document (Markdown) of an Issue, after `/kaji-issue-start` and before `/kaji-issue-review-design`.
`kaji-i-dev-final-check` later archives it in the Issue body.

Write human-readable output (Issue comments, the design document, verdict reason / evidence / suggestion) in the
output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

`issue_id`, `issue_ref`, `worktree_dir`, `design_path`, `git_remote` and `default_branch` are context variables.
`[design_dir]` below is the directory part of `design_path`.

In a manual run:

- `issue_id` is the first argument of `$ARGUMENTS`, and `issue_ref` is `#<issue_id>`
- `worktree_dir` comes from [_shared/worktree-resolve.md](../_shared/worktree-resolve.md)
- `[design_dir]` is the output of `kaji config design-dir`, and `design_path` is `[design_dir]/issue-[issue_id]-[short-name].md`
- `git_remote` and `default_branch` come from the `provider.<type>` config

## Background knowledge to load

1. **Development procedures**: resolve the `develop` procedure (coding conventions) and the `test` procedure
   (test size definitions and strategy) with [_shared/project-procedures.md](../_shared/project-procedures.md),
   and read only the linked sections. This step runs no tests: when a category is missing, write
   `<category>: not defined` in the report and continue
2. **Critical decision checklist**: [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md),
   the source of truth for human key decisions, AI assumptions, one-way doors, and the stop conditions
3. **Review criteria**: `.claude/skills/kaji-issue-review-design/SKILL.md` Step 1.5 and Step 2. The independent review judges the design document by these criteria

When you find a problem unrelated to the Issue, follow [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md).

## Design document rules

| Rule | Description |
|------|-------------|
| **What & Constraint** | Inputs/outputs and constraints only |
| **Minimal How** | Implementation details as approach only. Pseudocode is OK |
| **Primary Sources** | List the URL/path of each primary source, with the quote or summary that supports the design decision |
| **API specifications** | Refer to the official link (no copy-paste) |
| **Test Strategy** | Put the verification viewpoints into words instead of listing IDs |
| **Decision Provenance** | Separate the source of human decisions, AI assumptions, and the refinements made in the design |

### Accessibility rule for primary sources

The reviewer (an agent) must be able to open every primary source.

| Kind of information | How to handle it |
|---------------------|------------------|
| Public URL | List it as is |
| Login required / paid | Place a copy in the repository, or quote the relevant part |
| Internal only / NDA | Not allowed. Use a public version, or a screenshot or quote of the relevant part |

## Procedure

### Step 1: Get the Worktree information

Use `worktree_dir`. If the directory does not exist, `ABORT` and point to `/kaji-issue-start [issue_id]`.

### Step 1.5: Determine the type and load the type-specific guide

```bash
kaji issue view [issue_id] --json labels --jq '[.labels[].name] | map(select(startswith("type:")))'
```

| Result | Action |
|--------|--------|
| No label, or 2 or more | `ABORT`: send back to `/kaji-issue-review-ready` |
| `type:docs` | `ABORT`: use `/kaji-i-doc-update` |
| `type:bug` / `type:refactor` | Read `.claude/skills/_shared/design-by-type/bug.md` / `refactor.md` |
| `type:feature`, or any other type | Read `.claude/skills/_shared/design-by-type/feat.md` |

The guide says what the type adds to the template in Step 2: extra sections, and what to write in the sections of the
template.

### Step 1.55: Classify key decisions and decide whether to stop

This step refines decided approaches to an implementable level of detail; it does not make new key decisions.
Classify the decisions in the Issue body, human Issue comments, the designated source of truth, and the provenance of an
existing design document, by the three categories of `_shared/critical-decision-checklist.md`:

1. **Refining a decided policy**: record the source and the refinement. If a human decision exists and only its
   reference or format is missing, supplement it in the design document and continue
2. **Undecided two-way door**: record the AI assumption, its basis, and where a later step checks it, and continue
3. **Undecided one-way door**, or sources of truth that contradict each other with no priority set by a human: `ABORT`
   before Step 2. In `suggestion`, list the items to decide, the competing options and sources, and the condition for
   resuming

### Step 1.6: Detect a restart via BACK and branch

A later step can send the work back here (`BACK` / `BACK_DESIGN`), before or after the implementation is committed. The
design document already exists then. Observe three things before writing:

```bash
# 1. A design document exists (under any short name)
ls [worktree_dir]/[design_dir]/issue-[issue_id]-*.md 2>/dev/null
# 2. Later commits exist: 2 or more commits on the branch, and at least 1 that changes something other than
#    the design document (other files in [design_dir]/ count as changes)
git -C [worktree_dir] log --oneline [git_remote]/[default_branch]..HEAD
git -C [worktree_dir] log --oneline [git_remote]/[default_branch]..HEAD -- ':(exclude,glob)[design_dir]/issue-[issue_id]-*.md'
# 3. An open send-back exists: open_count is 1 or more
kaji issue read-verdicts [issue_id] --for design
```

Take the first row that matches:

| 1 | 2 | 3 | Action |
|:-:|:-:|:-:|--------|
| any | any | exit code other than 0 | `ABORT`, with the exit code and stderr in the evidence. A failed read does not mean "no send-back" |
| ✓ | ✓ | ✓ | Restart via BACK: go to Step 1.7 |
| ✓ | ✓ | ✗ | `ABORT`: writing now would overwrite an existing design (see below) |
| ✓ | ✗ | ✓, and `latest_open_after_pass` is `true` | Restart via BACK: go to Step 1.7 |
| any | any | any | First run: go to Step 2 |

`latest_open_after_pass` is `true` when the latest open send-back was posted after the last `design` `PASS`. An older
send-back that is already handled can still count as open; it does not match the fourth row.

For the third row, look for a send-back comment after the latest `design` `PASS` comment, and write in `suggestion`:

- **No send-back comment**: the send-back is already handled, so do not repost it. Resume the workflow from the step
  after design, or rerun the step that should issue a new send-back
- **A send-back comment without a verdict marker**: repost only that comment, with the step and status that issued it, using
  `kaji issue comment [issue_id] --verdict-step [step] --verdict-status [status] --body <reposted content>`, and run
  `/kaji-issue-design [issue_id]` again

### Step 1.7: Fix / recheck flow on a restart via BACK

A restart, or implementation commits that already exist, is not a reason to `ABORT`: this flow normally returns `PASS`.

1. Read the existing design document, and the findings in `latest_open.body` of the Step 1.6 result. If `latest_open`
   is `null`, `ABORT`
2. Decide for each finding whether the design document causes it (a missing or wrong interface, test strategy, source,
   and so on) or only the implementation deviates from a correct design
3. Correct only the parts of the design document that cause a finding, and commit as in Step 3. If there are none,
   leave it unchanged
4. Post a comment with the command of Step 4, under the heading `## Design recheck result (restart via BACK)`: the
   issuing step, each finding with its cause and the basis for that decision, and the parts you changed
5. Return `PASS` and skip Step 2 and later; the workflow goes on to `review-design`. Return `ABORT` (with
   `--verdict-status ABORT`) only when the design cannot be corrected, for example when a primary source is gone or
   the premise of the requirements has collapsed

When the issuer is `final-check` (`BACK_DESIGN`), also put the Disposition table of
[_shared/rebuttal.md](../_shared/rebuttal.md) § 1 in the comment, with its Remaining items as input. `Rebuttal` rows do
not change the design document; the next `kaji-i-dev-final-check` decides whether to accept them (§ 6).

### Step 2: Create the design document

Write it to `[worktree_dir]/[design_path]`, with the headings in the output language
([_shared/output-language.md](../_shared/output-language.md) § 5 "Design document"):

The template is the base for every type, including "Constraints and assumptions" and "Key decision provenance". Add the
sections and the contents that the guide of Step 1.5 gives.

```markdown
# [Design] Title

Issue: [issue_ref]

## Summary

(What it achieves, in 1-2 sentences)

## Background and purpose

(Why this change is needed)

## Interface

### Input

(Arguments, parameters, settings, etc.)

### Output

(Return values, side effects, artifacts, etc.)

### Usage examples

(Example user code)

## Constraints and assumptions

(Technical and business constraints, dependencies)

## Approach

(The general implementation approach. Pseudocode is OK)

## Key decision provenance

| Decision | Approach | Source or assumption | Refinement made in the design |
|----------|----------|----------------------|-------------------------------|
| (A decision that a later step can check independently) | (Adopted approach) | (Issue body / human comment / existing contract, or "AI assumption" + basis + where a later step checks it) | (What was made concrete within the scope of the decision) |

(When there is no key decision, write "None" and the basis for that check)

## Test strategy

(Use the part below that fits the change type. For each size you omit, and when you add no permanent test, give the
reason along the 4 conditions of the repository's `test` conventions)

### Change type
- (Runtime code change / docs-only / metadata-only / packaging-only)

### For runtime code changes

#### Small tests
- (What is verified: unit logic, validation, mapping, etc.)

#### Medium tests
- (What is verified: DB integration, internal service integration, etc.)

#### Large tests
- (What is verified: real API connectivity, E2E data flow, etc.)

### For docs-only / metadata-only / packaging-only changes

#### Change-specific verification
- (e.g. the repository's docs check, installing the package in an isolated environment)

#### Why no permanent tests are added
- (The reason)

## Affected documents

| Document | Affected | Reason |
|----------|----------|--------|
| docs/adr/ | Yes/No | (When there is a new technology choice) |
| docs/ARCHITECTURE.md | Yes/No | (When the architecture changes) |
| docs/dev/ | Yes/No | (When the workflow or development procedure changes) |
| docs/reference/ | Yes/No | (When API specifications or conventions change) |
| docs/cli-guides/ | Yes/No | (When the CLI specification changes) |
| AGENTS.md | Yes/No | (When conventions change) |

## References (Primary Sources)

| Source | URL/path | Basis (quote/summary) |
|--------|----------|-----------------------|
| (Official documentation name) | (URL) | (Quote or summary that supports the design decision) |
```

**Long-running acceptance**: add `### Placement of long-running acceptance` to the Test strategy only when the
verification includes a nested `kaji run`, a check that uses an external agent, acceptance repeated in a fresh
environment for each fix, or any verification whose estimate for one run exceeds 25% of the timeout of the step it is
placed in. The deadline of a step is not extended
([workflow-authoring.md](../../../docs/dev/workflow-authoring.md#placement-of-long-running-acceptance)), so write one of:

- **(a) Bounded basis**: numbers that show the whole attempt fits within the timeout T of that step. Implementation and
  fixing failures + verification other than acceptance + upper limit of acceptance runs × estimate for one run +
  reporting, commit and saving the verdict + reserve time R ≤ T, where R = `min(max(300 seconds, 0.1 × T), 0.25 × T)`
- **(b) Separation**: the independent step or the other workflow that runs it, and where its evidence is kept, stated as
  a Completion criterion of this Issue

Dropping a required acceptance, moving it to another Issue, or needing a workflow change outside the Issue's scope is a
human decision: `ABORT` as in Step 1.55.

### Step 2.5: Staged check of the Completion criteria

1. Check that the design covers each item of the Issue's `## Completion criteria` that can be judged at the design stage
   (not `### Post-workflow checks`), and supplement the design document where it does not
2. Check that each item is on the right side of
   [the separation from post-workflow checks](../../../docs/dev/workflow_completion_criteria.md#separating-in-workflow-completion-criteria-from-post-workflow-checks):
   an ordinary criterion gives the same result on a `RETRY` in any environment. To move a misplaced item, in either direction:
   - Resolve `[skill_tmp_dir]` once with [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md). If it
     fails, `ABORT` without editing the body
   - Save the current body to `[skill_tmp_dir]/issue-body.md` and move the item, with its wording and check state
     unchanged. `### Post-workflow checks` is the last subsection of `## Completion criteria`; when it has no items,
     delete it or write `- None`
   - Apply it with `kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"`

### Step 3: Commit

Before committing, follow [_shared/project-procedures.md § Before every commit](../_shared/project-procedures.md#before-every-commit):
after the worktree preparation, run the gate commands of the `commit` procedure in `[worktree_dir]` unless the
repository's documents explicitly exempt this kind of commit (quote the exemption and its source in the report).
If a gate command fails, do not commit. If `commit` is missing, stop before committing and return `ABORT` with the
missing-procedure report.

```bash
cd [worktree_dir] && git add [design_dir]/ && git commit -m "docs: add design for [issue_ref]"
```

### Step 4: Comment on the Issue

Always attach the verdict marker (`--verdict-step` / `--verdict-status`): later steps read it. Refer to findings as
`Finding N`, never as a closing keyword followed by `#N`
([shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md) § auto-close keyword avoidance convention).

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step design --verdict-status PASS \
  --body-file - <<'EOF'
## Design document created

- **File**: `[design_path]` (commit)

### Key points of the design

(What it achieves, why this design, and the main constraints)

### Key decision provenance

(Sources of human decisions, AI assumptions and where they are checked, refinements made in the design)

### Staged check of the Completion criteria

- [ ] (Criterion): (the section of the design document that covers it, or the later step that checks it)

### Next step

`/kaji-issue-review-design [issue_id]`
EOF
```

## Verdict output

Print the verdict to stdout, in addition to the Issue comment. Print this block for an `ABORT` too, wherever it stops:

```
---VERDICT---
status: PASS
reason: |
  Design document created and committed
evidence: |
  Created [design_path] (commit)
suggestion: |
---END_VERDICT---
```

| status | Condition |
|--------|-----------|
| PASS | The design document is created and committed, or the recheck of Step 1.7 is complete |
| ABORT | A stop condition of Step 1 to 1.7, 2, 2.5 or 3 applies, or the requirements contradict each other and cannot be realized in a design |
