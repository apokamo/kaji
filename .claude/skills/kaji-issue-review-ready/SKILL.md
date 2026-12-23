---
description: Readiness review of the Issue body. A gate shared by all workflows that checks whether the body is written well enough to start the work.
name: kaji-issue-review-ready
---

# Issue Review Ready

A gate skill **shared by all workflows** that reviews whether the Issue body is written well enough to start the work.
Run it after `kaji-issue-create` and before `kaji-issue-start`, and point out contradictions, gaps, and unfounded guesses.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After the Issue is created, before work starts | ✅ Required |
| An Issue already in the work phase | ❌ Not needed |

**Position in the workflow**:

- dev workflow: create → **review-ready** → start → design → ...
- docs-only workflow: create → **review-ready** → start → kaji-i-doc-update → ...

No worktree needed (can run from the main repository).

## Input

### Through the harness (context variables)

**Always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Through the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Common rules

- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, judging rebuttals, result categories, handling regressions introduced by the fix (source of truth; used in the re-review after fix-ready)
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) — source of truth for classifying human key decisions, AI assumptions, and one-way doors, and for the stop conditions. Always load it before the review

## Check aspects

### Common aspects (all types)

| # | Aspect | What to point out |
|---|--------|-------------------|
| 1 | **Complete structure** | The three sections Summary, Purpose, and Completion criteria exist and are not empty |
| 2 | **Concrete summary** | Vague statements where "what" and "where" cannot be identified (target module / feature unclear) |
| 3 | **Grounded purpose** | Only "I want to ..." without background or motivation, or reasons based on imagination or guesses |
| 4 | **Verifiable completion criteria** | Conditions that cannot be judged objectively (subjective words such as "improve" or "optimize") |
| 5 | **Explicit primary sources** | Statements given as facts have no evidence. Imagination or arbitrary predictions are written as if they were facts |
| 6 | **Contradictions between statements** | Summary and Completion criteria do not match, Purpose and Completion criteria diverge, the scope silently grows |
| 7 | **Inferable work scope** | The body has no material to judge what the work targets |
| 14 | **Judgeable within the workflow** | The normal completion criteria mix in checks that cannot be reproduced independent of the environment by retrying the workflow (RETRY), such as after merge, after real-environment rollout, or after an external response; or the post-workflow checks are not the final subsection of `## Completion criteria` |
| 15 | **Key decisions ready to start** | A one-way door is not decided by a human, the designation or priority of the source of truth is contradictory, or the work scope or public contract cannot be fixed unless the AI makes a human's decision |

For aspect 4, judge whether the outcome is clear, and ask for a concrete one when it is not. Do not return `RETRY` only because
the completion criteria do not list the common steps or checks (a review step giving PASS, the pre-commit gate, the link check, etc.);
the workflow and skills require them anyway. A fixed checkbox from an earlier template is not a reason for `RETRY` either. The source of truth is
[`workflow_completion_criteria.md` § What to write in the completion criteria](../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria).

The source of truth for the classification in aspect 14 is
[`docs/dev/workflow_completion_criteria.md`](../../../docs/dev/workflow_completion_criteria.md)
§ [Separating in-workflow completion criteria from post-workflow checks](../../../docs/dev/workflow_completion_criteria.md#separating-in-workflow-completion-criteria-from-post-workflow-checks).
A misclassification can be fixed by editing the body, so return `RETRY`, not `ABORT`.

For aspect 15, with
[`_shared/critical-decision-checklist.md`](../_shared/critical-decision-checklist.md)
as the source of truth, check not only the Issue body but also human Issue comments and the references the body
designates as the source of truth. Classify into three groups by whether a mistake can be fixed cheaply later,
not by whether it looks important.

- A decided policy is ready to start if its source and the scope of the decision can be traced later
- An open two-way door is ready to start if it can be checked later as an AI assumption
- A truly open one-way door, or an unresolved contradiction between sources of truth, is `ABORT`
- If a human decision exists but the body only lacks a reference to it or a statement of it, `RETRY`

For the typical axes that tend to be one-way doors, see "Decision axes that tend to be one-way doors" in the same
source of truth. Do not copy individual items into this skill; judge by reversibility.

### Additional aspects by type

Depending on the Issue label (`type:feature` / `type:bug` / `type:refactor` / `type:docs`), check the following in addition to the common aspects above.

Getting the labels (get all `type:` labels, one per line):

```bash
kaji issue view [issue_id] --json labels --jq '[.labels[].name] | map(select(startswith("type:"))) | .[]'
```

**Order of judgment (distinguish "not set", "set more than once", and "non-canonical")**:

`type:` labels are single-select (one label per Issue). Apply the following cardinality checks from the top:

1. **Output has 0 lines (empty)** → no type label. Return **RETRY** and ask the filer to add a label (point it out as observation 13). Do not apply the additional aspects below.
2. **Output has 2 or more lines** → more than one type label. Which type axis to review on cannot be fixed. Return **RETRY** and ask the filer to clean up the labels (narrow them to one). Do not apply the additional aspects below.
3. **Output has 1 line and it is canonical (`type:feature` / `type:bug` / `type:refactor` / `type:docs`)** → apply the matching additional aspects.
4. **Output has 1 line and it is non-canonical (`type:test` / `type:chore` / `type:perf` / `type:security`, etc.)** → apply the same additional aspects as `type:feature` (the feat column) (fallback rule of the dispatch method).

| # | Aspect | feat | bug | refactor | docs |
|---|--------|:----:|:---:|:--------:|:----:|
| 8 | **Use case / user story** | ✅ At least one use case or "As a [Role], I want to [Action] so that [Goal]" | — | — | — |
| 9 | **Explicit scope boundary** | ✅ Whether it is closed within feat (whether there is a no-mixing declaration) | — | ✅ No mixing of feat / fix is stated | — |
| 10 | **OB / EB / reproduction steps** | — | ✅ Broken behavior (OB), expected behavior (EB), and reproduction steps are written separately | — | — |
| 11 | **Measurable improvement metrics** | — | — | ✅ The current problem is reduced to observed values, and the improvement metrics are fixed quantitatively or qualitatively | — |
| 12 | **Target document paths** | — | — | — | ✅ The paths or area of the target documents are named |
| 13 | **Declaration that no code changes mix in** | — | — | — | ✅ There is a declaration that it is docs-only and no code changes mix in |

> **Weighting policy**: the additional aspects above detect "missing information specific to the type". Even if common aspects 1-7, 14, 15 pass, return RETRY if an additional aspect finds a gap.

#### Aspect 8 (feat): acceptable use case descriptions

- The user story form "As a [Role], I want to [Action] so that [Goal]"
- Or bullets for "who / in what situation / wants to do what / how it helps"
- An abstract "add a new feature" alone does not meet aspect 8

#### Aspect 10 (bug): minimum requirements for OB / EB

- **OB**: a log or command output is included as evidence
- **EB**: there is primary-source evidence such as a specification path / existing test name / Issue / document path
- **Reproduction steps**: preconditions + operation + observed result are written as a numbered list
- Judge the admissibility of a bug in two groups:
  - **(a) No evidence at all** (the body says it cannot be reproduced / there is no log or output showing the OB at all) → ABORT in this skill (recommend downgrading to an investigation Issue)
  - **(b) Proven by a real-world failure log** (the body or a linked page has a real log that directly shows the OB = failed command, error message, exit code, API response, execution log of a related Issue/PR, etc., **and a permanent regression test that verifies the EB for that OB can be built**) → **admissible** even without a Red→Green log of a synthetic reproduction test in the body (do not ABORT). The real log may stand in for the pre-implementation Red evidence
- This substitute is **an exception only for the pre-implementation Red log**; it does not waive reproducibility itself (that a regression test verifying the EB for the OB can be written). A genuinely non-reproducible bug whose OB cannot be verified by a regression test even with a real log is ABORT as (a). Do not loosen the downstream requirements of design (numbered reproduction steps) / implement (regression test for the OB). The Green regression test after the fix, the quality gates over the impact area, and the check for defects with the same root cause are not waived either. If the real log does not match the OB, or if the reason is just saving effort, shortening run time, or convenience after the fact, the substitute is not allowed

#### Aspect 11 (refactor): examples of measurability

- Observable: number of circular dependencies, number of duplicate code places, coverage %, execution time, line count, complexity
- Not acceptable: subjective words such as "messy", "hard to understand", "low maintainability"

### Aspect 5: acceptable evidence

Evidence exists if any of the following is in the Issue body or a linked page:

- A URL in the Issue body (external documentation, API specification, etc.)
- An existing docs path (a file path under `docs/`)
- A related Issue / PR number (`#123` form)
- Data provided by the user (log output, error messages, etc.)
- A quote of CLI output

### Aspect 7: acceptable material for judgment

OK if the work scope can be inferred. The material differs by workflow:

**dev workflow (Issues with code changes):**
- Mention of target file paths or directories
- Mention of the names of the modules to change
- Mention of existing component or module names

**docs-only workflow:**
- Mention of the paths or area of the target documents (e.g. `docs/dev/`, `AGENTS.md`, skill definitions)
- Description of the document category to change (tutorials, reference, howto, adr, etc.)

## Review policy

- **Do not point out detailed-design-level issues** (that is the role of `kaji-issue-review-design`)
- **Focus on contradictions, gaps, and unclear evidence**
- Point out "this is unclear / contradictory", not "it should be written like this"

## Steps

### Step 1: Get the Issue body and comments

```bash
kaji issue view [issue_id] --json title,body,labels,comments \
  --jq '{title: .title, body: .body, labels: [.labels[].name], comments: [.comments[] | {author: (.author.login? // .author), body: .body}]}'
```

Analyze the body and the human comments in the following steps. If you cannot tell whether a comment is output of an
AI / bot or a human decision, do not use that comment alone as the basis of a human decision.

### Step 1.5: Decide whether this is the re-review after fix-ready

If the latest `step=review-ready status=RETRY` is followed by `step=fix-ready status=PASS`, with no `step=review-ready`
marker after it, this is "the re-review after fix-ready". An already processed `RETRY → fix-ready PASS → review-ready PASS`
is not a re-review (normal review). Match only the verdict marker on the first line of the body, per comment, and
`ABORT` if fetching fails.

```bash
# rebuttal: review-ready-rereview
# Match the whole first line of the body with the CLI marker grammar (kaji_harness.providers.markers) (a line followed by more characters is not a marker).
# A line with duplicate metadata keys is not a marker either, the same as the CLI's parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, REREVIEW stays empty (ABORT below)
REREVIEW=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    REREVIEW=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[].body | marker]
      | to_entries
      | (map(select(.value.step == "review-ready" and .value.status == "RETRY")) | last | .key // -1) as $r
      | (map(select(.key > $r and .value.step == "fix-ready" and .value.status == "PASS")) | length) as $fixed
      | (map(select(.key > $r and .value.step == "review-ready")) | length) as $later
      | if $r >= 0 and $fixed > 0 and $later == 0 then "rereview" else "normal" end
') || REREVIEW=""
fi
if [ -z "$REREVIEW" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot decide whether this is the re-review after fix-ready (kaji issue view / jq failed).
evidence: |
  Evaluating kaji issue view [issue_id] --json comments | jq ... failed and REREVIEW is an empty string.
  Treating it as a normal review without deciding would drop the judgment of the fix-ready Disposition table.
suggestion: |
  Check the connection of the kaji CLI and the GitHub API, then run /kaji-issue-review-ready [issue_id] again.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# rereview → the re-review after fix-ready (in addition to re-reviewing the whole body, judge the rows of the Disposition table)
# normal   → normal review
```

For `rereview`, in addition to re-reviewing the whole body in Step 2 (the existing steps as they are; new findings allowed; do not narrow the scope),
judge the **Disposition table** of the latest `step=fix-ready` report row by row against the Remaining items it took as input
(the comment of the latest `step=review-ready status=RETRY`) on the three points of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4
(logic, technical, trade-off), and record the result category in the report
(`Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted`).
If the Disposition table or the versions (the text before and after the change) are missing, mark the row `Unresolved / remains` following § 1.4.
Record new contradictions or gaps that the fix-ready body change brought in as **regressions introduced by the fix**
(`Regression N`), separately from the original findings, and **include them in the verdict** (`RETRY`).
Treat findings from re-reviewing the whole body as normal `Finding N`.

### Step 2: Review along the check aspects

#### Step 2a: Check common aspects 1-7, 14, 15

1. **Complete structure**: check that the three sections `## Summary`, `## Purpose`, and `## Completion criteria` exist and are not empty
2. **Concrete summary**: check that "what" and "where" can be identified
3. **Grounded purpose**: check that the background and motivation are written concretely
4. **Verifiable completion criteria**: check that each condition can be judged objectively (missing common steps or checks alone is not a finding)
5. **Explicit primary sources**: check that statements given as facts have evidence (see above for acceptable evidence)
6. **Contradictions between statements**: check the consistency between sections
7. **Inferable work scope**: check that there is material to judge what the work targets (see above for acceptable material)
8. **Judgeable within the workflow**: check that the normal items of `## Completion criteria` give the same result independent of the environment when the workflow is retried (RETRY). Check that items that do not are separated into the final `### Post-workflow checks`, and that if there are no post-workflow checks, there is no such section or it is `- None`
9. **Key decisions ready to start**: compare the body, human comments, and the designated source of truth, and classify the key decisions into three groups. Distinguish sources of decided policies, open items that can be checked later as two-way doors, truly open one-way doors, and contradictions between sources of truth

Read headings by the reading rules of [_shared/output-language.md](../_shared/output-language.md) § 3 (the Japanese headings of existing Issues are the same headings).

#### Step 2b: Check the additional aspects by type

Decide the type from the labels obtained in Step 1 (following the order in "Getting the labels" above) and check the matching additional aspects:

- **0 (not set)** → do not evaluate additional aspects; return RETRY pointing out "no type label"
- **2 or more (set more than once)** → do not evaluate additional aspects; return RETRY pointing out "more than one type label (must be narrowed to one)"
- `type:feature` (1) → aspects 8, 9
- `type:bug` (1) → aspect 10
- `type:refactor` (1) → aspects 9, 11
- `type:docs` (1) → aspects 12, 13
- **1 non-canonical** (`type:test` / `type:chore` / `type:perf` / `type:security`, etc.) → aspects 8, 9 (same as feat)

### Step 3: Decide the verdict

| status | Condition |
|--------|-----------|
| PASS | Common aspects 1-7, 14, 15 and the applicable type-specific aspects are cleared (in a re-review, additionally every row of the Disposition table is `Fixed` or `Rebuttal accepted / finding withdrawn`, and there is no regression introduced by the fix) → the work can start |
| RETRY | A human decision exists but its statement or reference is missing, or there are other fixable contradictions, gaps, or unclear evidence → give concrete findings; re-review after the fix |
| ABORT | A one-way door is not decided by a human, the priority between sources of truth is not decided, or the Issue itself is unsuitable (duplicate, unclear purpose that cannot be fixed, etc.) |

### Step 4: Post the Issue comment

Post an Issue comment in the following format, depending on the verdict.

**Always add the verdict marker (required)**: each of the three templates has `--verdict-step review-ready --verdict-status <STATUS>`, with the status fixed per template to `PASS` / `RETRY` / `ABORT`. Use the template for the status you decided as is; do not remove the flags or rewrite them to another status. The CLI adds `<!-- kaji-verdict: step=review-ready status=<STATUS> -->` to the first line of the body, and `kaji-issue-fix-ready` gets the review-ready verdict from this marker alone ([docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)).

**For PASS:**

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-ready --verdict-status PASS \
  --body-file - <<'EOF'
## Readiness review

All aspects cleared. The work can start.

<!-- Include the next table only for a re-review (rereview in Step 1.5) -->
### Judgment of the Disposition table

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` / `Rebuttal accepted / finding withdrawn` | (basis of the judgment) |
EOF
```

**For RETRY:**

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-ready --verdict-status RETRY \
  --body-file - <<'EOF'
## Readiness review

### Findings

1. **[Aspect name]**: the concrete finding
2. **[Aspect name]**: the concrete finding

<!-- Include the next table only for a re-review (rereview in Step 1.5) -->
### Judgment of the Disposition table

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted` | (basis of the judgment) |
| Regression 1 | (included in the verdict) | (which row of the fix-ready Disposition table brought it in with its fix) |

### Remaining items

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding N / Regression N | (the smallest fix required) | (the relevant place in the body) | `Initial` / result category / `Regression` |

### Verdict

RETRY — Fix the above, then run `/kaji-issue-review-ready [issue_id]` again.
EOF
```

**For ABORT:**

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-ready --verdict-status ABORT \
  --body-file - <<'EOF'
## Readiness review

### Reason

The concrete reason for ABORT (the number of the duplicate Issue, the basis for judging it cannot be fixed, etc.).

### Items for a human to decide

- (List concretely the open decisions, the competing options and sources, and the conditions to resume)

### Verdict

ABORT — This Issue is not a target for starting work.
EOF
```

### Step 5: Completion report

Report in the following format:

```
## Readiness review complete

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Verdict | PASS / RETRY / ABORT |

### Next steps

- PASS: set up the worktree with `/kaji-issue-start [issue_id]`
- RETRY: fix the Issue body, then run `/kaji-issue-review-ready [issue_id]` again
- ABORT: close the Issue or rethink its content from the ground up
```

## Verdict output

When done, output the verdict in the following format:

```
---VERDICT---
status: PASS
reason: |
  All check aspects cleared
evidence: |
  For common aspects 1-7, 14, 15 and the applicable type-specific aspects, no problems in structure, concreteness, evidence, verifiability, primary sources, consistency, scope inference, judgeability within the workflow, or readiness of key decisions
suggestion: |
---END_VERDICT---
```

**Important**: print the verdict **as is to stdout**. Apart from Issue comments and Issue body updates, the final verdict block must remain on stdout.

### Choosing the status

| status | Condition |
|--------|-----------|
| PASS | All aspects cleared |
| RETRY | There are findings |
| ABORT | A one-way door is not decided by a human, the sources of truth contradict each other without resolution, or the Issue itself is unsuitable |

For `ABORT`, list concretely in `suggestion` the items for a human to decide, the competing options and sources, and
the conditions to resume. Do not send a one-way door down `RETRY` for `/kaji-issue-fix-ready` to fill in.
