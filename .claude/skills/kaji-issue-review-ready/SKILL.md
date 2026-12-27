---
description: Readiness review of the Issue body. A gate shared by all workflows that checks whether the body is written well enough to start the work.
name: kaji-issue-review-ready
---

# Issue Review Ready

Reviews, in every workflow, whether the work can start from the Issue body. Runs before `kaji-issue-start`; no worktree is needed.
Send the Issue back only for a problem that causes trouble if the work starts as is. Keep every other finding in the report and let the work start.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).
Read headings by its § 3.

## Input

In a workflow, use the context variables `issue_id` and `issue_ref`. In a manual run, `issue_id` is the first argument of
`$ARGUMENTS`, and `issue_ref` is `#<issue_id>`.

## Common rules

- [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) — source of truth for classifying human key decisions, AI assumptions, and one-way doors, and for the stop conditions. Always load it before the review
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Remaining items, Disposition table, judging rebuttals, regressions introduced by the fix
- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work

## Readiness criteria

The only definition of what the Issue body and labels need before the work starts, and of what sends the Issue back.
Other skills, templates, and documents link to this section and use the names below.

A finding from the body or the labels is a reason for `RETRY` only when one of these criteria is not met.

| Criterion | What must hold | Not met, for example |
|-----------|----------------|----------------------|
| **Target decided** | The body says why, what, and how far to change, and only one result follows from it | The purpose, the target, or the scope cannot be read. A statement contradicts another one, the current behavior, or a source of truth, and different readings build different things |
| **Completion judgeable** | It can be decided objectively whether each normal completion criterion is met. Later steps can read all normal criteria and all post-workflow checks, each as what it is | The boundary of success is unclear. A condition that can be checked only after the merge or in a real environment is a normal criterion. A condition to meet within the workflow is a post-workflow check. A post-workflow check is not a checkbox, so it is not transferred. The name of a heading keeps `kaji issue criteria` from reading the criteria |
| **Premises grounded** | The facts that the policy depends on have evidence and match reality | There is no evidence, or a check shows that the fact is different |
| **Human decisions traceable** | Each human decision is in the body, and its source can be followed ([critical-decision-checklist.md](../_shared/critical-decision-checklist.md)) | A human decision exists, but the body lacks it or its source, and another record must be searched for to supply it |
| **Type fits** | There is exactly one `type:` label, and the procedures of that type can meet the request | There is no such label, there are two or more, or the label does not match the content |

What belongs to the completion criteria, and how they are separated from the post-workflow checks, is defined in `workflow_completion_criteria.md`:
[§ What to write in the completion criteria](../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)
(do not report that the common steps or checks are not listed) and
[§ Separating in-workflow completion criteria from post-workflow checks](../../../docs/dev/workflow_completion_criteria.md#separating-in-workflow-completion-criteria-from-post-workflow-checks).

### Reading the criteria by type

These are not additional criteria. They say what to look at for each type.

- **bug**: Premises grounded — a log or output that shows the broken behavior (OB), a primary source for the expected
  behavior (EB), and reproduction steps (preconditions, operation, observed result). When a real failure log meets the
  conditions of the escape clause in
  [`workflow_completion_criteria.md` § Items to check additionally per type](../../../docs/dev/workflow_completion_criteria.md#items-to-check-additionally-per-type),
  do not ask for the failing log of a synthetic reproduction test
- **refactor**: Premises grounded — the current problem is shown by observed values. Completion judgeable — whether the
  improvement target is reached can be observed (a qualitative target is fine)
- **docs**: Target decided — the target documents or their area can be identified
- **feature and every other type** (`type:chore`, `type:test`, ...): Target decided — it can be read who uses the result, in what
  situation, and for what. The form does not matter: it is enough when this follows from the problem that the body describes

### Unclear cases

- **Can later steps read the criteria?** Compare the `text` of `kaji issue criteria` with the normal completion criteria that
  you read in the body. Completion judgeable is not met when a normal criterion is missing from `text`, when a
  post-workflow check is mixed into it, or when the body makes the command fail. Do not decide from the heading or the exit code alone
- **`type:docs`, but code must change**: when `pr_requires_code_review` is `true`, or in a manual run with no workflow
  running, correcting the label is enough: `RETRY`. When it is `false`, return `RETRY` only if you can confirm that the running
  workflow handles code changes; otherwise `ABORT`, and ask to choose the workflow and the label again

### Improvement suggestions

A finding that leaves all five criteria met is an improvement suggestion. It stays in the report and does not change the
status. For each one, write what is missing and what happens if it stays. For example:

- A section or a declaration is missing, but its content can be read elsewhere in the body
- `When it can be checked` is missing or not in the standard form. At close it becomes an `その他:` line, and the time can no longer be decided by machine
- What a post-workflow check should compare is not specific enough, and this does not affect the start or the normal completion criteria
- A reference is wrong, but the references in the body still lead to one decision and its scope
- A statement that the policy does not depend on has no evidence

### Stop conditions (`ABORT`)

- A one-way door is not decided by a human, or sources of truth contradict each other and a human has not set their
  priority ([critical-decision-checklist.md](../_shared/critical-decision-checklist.md) § Choosing the verdict). When one
  source of truth applies and correcting the body to match it is enough, it is `RETRY`
- A bug has no evidence at all of the OB, or a regression test cannot check the OB even though there is a real log.
  Recommend an investigation Issue
- The Issue itself is unsuitable (a duplicate, or a purpose that cannot be fixed)
- The workflow must be chosen again, or a human must decide the scope
- The material for the judgment cannot be fetched

## Steps

### Step 1: Get the Issue

```bash
kaji issue view [issue_id] --json title,body,labels,comments \
  --jq '{title: .title, body: .body, labels: [.labels[].name], comments: [.comments[] | {author: (.author.login? // .author), body: .body}]}'
kaji issue criteria [issue_id]
```

Analyze the body and the human comments in the following steps. If you cannot tell whether a comment is output of an
AI / bot or a human decision, do not use that comment alone as the basis of a human decision.

When a fetch fails, run the command once more; if it fails again, `ABORT`. `kaji issue criteria` exits with the same code for
a failed fetch and for a body that it cannot read: stderr says `run the same command again` only for the fetch.

### Step 1.5: Decide whether this is the re-review after fix-ready

```bash
kaji issue read-verdicts [issue_id] --for review-ready
```

| Result | Handling |
|--------|----------|
| `state` is `rereview` | The re-review after fix-ready: in addition to re-reviewing the whole body, judge the rows of the Disposition table |
| `state` is `normal` | Normal review |
| Exit code other than 0 | Do not go on. Print a `---VERDICT---` block with `status: ABORT`, with the exit code and stderr in the evidence (a normal review without this decision would drop the judgment of the fix-ready Disposition table) |

For `rereview`, in addition to re-reviewing the whole body in Step 2 (new findings allowed; do not narrow the scope):

- Judge the **Disposition table** of the latest `step=fix-ready` report row by row against the Remaining items it took as input
  (the comment of the latest `step=review-ready status=RETRY`), by [_shared/rebuttal.md](../_shared/rebuttal.md) § 4, and record
  the result category of each row. If a row, the whole table, or the text before and after the change is missing, mark the row
  `Unresolved / remains` (§ 1.4)
- Record a contradiction that the fix-ready change brought in as `Regression N`, separately from the original findings, and
  include it in the verdict (`RETRY`). Something that the change left missing is a `Regression N` only when a readiness criterion is
  not met because of it; otherwise it is an improvement suggestion

### Step 2: List everything you find, then sort it

Compare the body with the human comments, with what the body designates as the source of truth, and with the current
behavior that the body describes. Open these sources and check them; do not judge from the body alone.

List everything you find first. Then sort each item by [Readiness criteria](#readiness-criteria): a stop condition, a
criterion that is not met (`Finding N`), or an improvement suggestion.

Do not point out detailed-design-level issues: what the design decides is the role of `kaji-issue-review-design`. Say what is
unclear or contradictory, not how it should be written.

### Step 3: Decide the status

Take the first row that applies.

| status | Condition |
|--------|-----------|
| `ABORT` | A [stop condition](#stop-conditions-abort) applies |
| `RETRY` | At least one of the [Readiness criteria](#readiness-criteria) is not met. In a re-review, also when a row of the Disposition table is not closed or there is a regression introduced by the fix |
| `PASS` | Neither applies. Improvement suggestions may remain |

### Step 4: Post the Issue comment

Use the template of the status you decided, without changing its flags
([verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)).
Leave out a section that has no content.

**For PASS:**

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-ready --verdict-status PASS \
  --body-file - <<'EOF'
## Readiness review

The work can start.

### Judgment of the Disposition table

<!-- Only for a re-review (rereview in Step 1.5) -->

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` / `Rebuttal accepted / finding withdrawn` | (basis of the judgment) |

### Improvement suggestions

- (what is missing, and what happens if it stays)
EOF
```

**For RETRY:**

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-ready --verdict-status RETRY \
  --body-file - <<'EOF'
## Readiness review

### Findings

- **Finding 1: [Criterion name]**: (why the criterion is not met)
- **Finding 2: [Criterion name]**: (why the criterion is not met)

### Judgment of the Disposition table

<!-- Only for a re-review (rereview in Step 1.5) -->

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted` | (basis of the judgment) |
| Regression 1 | (included in the verdict) | (which row of the fix-ready Disposition table brought it in with its fix) |

### Remaining items

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding N / Regression N | (the smallest fix required) | (the relevant place in the body) | `Initial` / result category / `Regression` |

### Improvement suggestions

- (what is missing, and what happens if it stays. Not a target of the fix)

### Verdict

RETRY — Fix the remaining items with `/kaji-issue-fix-ready [issue_id]`, then run `/kaji-issue-review-ready [issue_id]` again.
EOF
```

**For ABORT:**

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-ready --verdict-status ABORT \
  --body-file - <<'EOF'
## Readiness review

### Reason

(The stop condition that applies and its basis, such as the number of the duplicate Issue. Then the other findings, if any)

### Items for a human to decide

- (List concretely the open decisions, the competing options and sources, and the conditions to resume)

### Verdict

ABORT — This Issue is not a target for starting work.
EOF
```

## Verdict output

After posting the comment, print the verdict **as is to stdout**:

```
---VERDICT---
status: PASS
reason: |
  No stop condition applies, and all readiness criteria are met
evidence: |
  (what was compared with what, and the result; in a re-review, also the judgment of each row)
suggestion: |
  Set up the worktree with `/kaji-issue-start [issue_id]`
---END_VERDICT---
```

In `suggestion`, write the next step. For `RETRY`, it is `/kaji-issue-fix-ready [issue_id]`. For `ABORT`, list concretely the items for a human to
decide, the competing options and sources, and the conditions to resume. Do not send a one-way door down `RETRY` for
`/kaji-issue-fix-ready` to fill in.
