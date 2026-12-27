---
description: Fixes the Issue body and labels based on the RETRY findings of review-ready.
name: kaji-issue-fix-ready
---

# Issue Fix Ready

Fix the Issue body and labels based on the findings for which `kaji-issue-review-ready` returned RETRY. No worktree is needed.
Do not accept the findings blindly: consider whether each is valid, and choose between fixing and rebuttal.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).
Read headings by its § 3.

## Input

In a workflow, use the context variables `issue_id` and `issue_ref`. In a manual run, `issue_id` is the first argument of
`$ARGUMENTS`, and `issue_ref` is `#<issue_id>`.

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a rebuttal, handing over the Remaining items (source of truth for handling rebuttals)
- [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) — human decisions, AI assumptions, and one-way doors (source of truth for telling them apart and for stopping)

## Steps

### Step 1: Get the context

1. **Get the Issue body**:
   ```bash
   kaji issue view [issue_id] --json title,body,labels --jq '{title: .title, body: .body, labels: [.labels[].name]}'
   ```

2. **Get the review findings (identify them by the `step=review-ready` marker)**:

   Identify the review-ready verdict comment only by the `<!-- kaji-verdict: step=review-ready status=<STATUS> -->`
   marker on its first line. Do not search by the heading text (the heading is the same for PASS / RETRY / ABORT,
   and it cannot be told apart from a comment quoted in a body).

   ```bash
   kaji issue read-verdicts [issue_id] --for fix-ready
   ```

   The command looks only at the single latest review-ready comment and never goes back to an older `RETRY`.
   Handle the result as follows. For ABORT, do not go on to fix the Issue body or post a comment; print a verdict block
   with `status: ABORT` and the reason (exit code and stderr) to stdout and stop (fail-loud).

   | Result | Handling |
   |--------|----------|
   | Exit code 0, and the second and later lines of `inputs[0].body` have rows of the Remaining items | Extract these rows as input, and go to Step 2 |
   | Exit code 0, but there are no such rows (no table, or an empty one) | ABORT. Do not make rows from the text of the findings, do not look for them in earlier reports, and do not return `PASS` as if there were nothing to handle. Give the `created_at` of `inputs[0]`, and point to running `/kaji-issue-review-ready [issue_id]` again |
   | Exit code 4 | ABORT. There is no RETRY to fix: either no comment has the `step=review-ready` marker (old-format readiness review comments without a marker are not used as input), or the latest verdict is PASS / ABORT, etc. If there is no marker, point to running `/kaji-issue-review-ready [issue_id]` again |
   | Exit code 5 | ABORT. The latest review-ready marker is invalid (stderr shows its first line). Point to running review-ready again |
   | Any other exit code | ABORT. The comment list cannot be fetched or parsed |

   The input is only the Remaining items of that comment ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2).

### Step 2: Decide how to respond

For each row of the Remaining items, decide **one at a time** between `Agree` and `Rebuttal`, and build the Disposition table following [_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, and splitting into child IDs: § 1.1 / § 1.2
- What the body and the labels must meet: [Readiness criteria](../kaji-issue-review-ready/SKILL.md#readiness-criteria)
- Rebut only when § 2 allows it
- What to write in a `Rebuttal` row: § 3
- A finding that needs a human decision (including an open one-way door) is not rebutted; return `ABORT`

#### When a finding asks for a human decision or its source

| State | What to do |
|-------|------------|
| The body lacks the decision or its source | Search the Issue body, the human comments, and the existing contracts first. You may use any other record that can be checked, such as the log of the conversation in which the Issue was filed, but you do not have to look for one every time. When you find it, write what is missing (the decision, its source, or both) in the body, following "Provenance record format" in [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) |
| You cannot find the human decision | Do not write it as a human decision. If it can be changed later, write it as an AI assumption, with its grounds and where later steps check it. If it is hard to change later, if you cannot tell which it is, or if sources of truth contradict each other and a human has not set their priority, return `ABORT` |

- When the body gives a human decision whose source you cannot trace, the second row applies. Keep the policy itself, and
  write in the grounds of the assumption that it was recorded as a human decision and no source was found
- When the source is a record that the reviewer cannot open, quote in the body only the part needed to confirm the decision.
  Do not include secrets or unrelated remarks
- A place to search that cannot be read is not the same as a decision that you cannot find. Try once more; if it fails
  again, return `ABORT`

Fetch the comments only for such a finding, and use them only to look for the decision. Tell human comments from the
output of an AI / bot as in Step 1 of [`kaji-issue-review-ready`](../kaji-issue-review-ready/SKILL.md).

```bash
kaji issue view [issue_id] --json comments \
  --jq '.comments[] | {author: (.author.login? // .author), url: .url, body: .body}'
```

### Step 3: Fix the Issue body and labels

- Keep the existing body structure (Summary, Purpose, Completion criteria)
- Fix only the places and labels that match `Agree` rows. Do not change `Rebuttal` rows or unrelated sections
- If every row is `Rebuttal`, do not edit the body or the labels
- Do not fill in guesses; confirm each fact before you write it in the body
- Write the completion criteria by [`workflow_completion_criteria.md` § What to write in the completion criteria](../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)
- When a finding says that an item is on the wrong side, move it to the right side by
  [§ Separating in-workflow completion criteria from post-workflow checks](../../../docs/dev/workflow_completion_criteria.md#separating-in-workflow-completion-criteria-from-post-workflow-checks).
  Keep the wording and the check state of the item, and do not leave it on both sides

#### Body

Only when an `Agree` row changes the body. Resolve the place for temporary files, `[skill_tmp_dir]`, once with
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) before getting the body.
If the resolution fails (non-zero exit code or empty output), do not edit the body and return `ABORT`.

```bash
kaji issue view [issue_id] --json body -q '.body' > "[skill_tmp_dir]/issue-body.md"
# Change only the places that match the `Agree` rows
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"
```

#### Labels

Only when an `Agree` row is about the `type:` label. Leave exactly one `type:` label, the one that meets "Type fits" of the
[Readiness criteria](../kaji-issue-review-ready/SKILL.md#readiness-criteria), and do not touch the other labels.
Give only the flags that are needed: when one of two labels fits, only remove the other one.

```bash
kaji issue edit [issue_id] --commit --add-label "type:<fits>" --remove-label "type:<does not fit>"
```

When the running workflow cannot handle the label that fits, the finding needs a human decision (Step 2), because the workflow must be chosen
again ([Stop conditions](../kaji-issue-review-ready/SKILL.md#stop-conditions-abort)): do not change the label, and return `ABORT`.

### Step 4: Post the Issue comment

Record the Disposition table in an Issue comment.

**Always** add `--verdict-step fix-ready --verdict-status <STATUS>` to the verdict comment, whatever the verdict. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). Decide the verdict before posting.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-ready --verdict-status <STATUS> \
  --body-file - <<'EOF'
## Response to the readiness findings

### Disposition table

- Input: <URL of the comment with the Remaining items used as input>
- Versions:
  - Body: for each changed line, the text before the change → the text after the change ("no change" if the body was not edited)
  - Labels: the `type:` labels before the change → after the change ("no change" if no label was changed)

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: [Criterion name] (summary) | Agree | (why it is fixed) | (the changed body items / labels) |
| Finding 2: [Criterion name] (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

### Next steps

Run `/kaji-issue-review-ready [issue_id]` for a re-review.
EOF
```

## Verdict output

When done, output the verdict in the following format.

```
---VERDICT---
status: PASS
reason: |
  Findings handled
evidence: |
  Put every row of the Remaining items into the Disposition table (Agree rows are fixed; Rebuttal rows follow _shared/rebuttal.md)
suggestion: |
---END_VERDICT---
```

**Important**: print the verdict **as is to stdout**. Apart from Issue comments and Issue body updates, the final verdict block must remain on stdout.

### Choosing the status

| status | Condition |
|--------|-----------|
| PASS | The fix is done |
| ABORT | The Remaining items used as input cannot be obtained (Step 1) |
| ABORT | A finding needs a human decision (Step 2) |
| ABORT | The Issue itself is unsuitable and cannot be fixed |
| ABORT | `[skill_tmp_dir]` cannot be resolved (Step 3) |

When a human must decide, list in `suggestion` the items to decide, the competing options and sources, and the conditions for resuming
([_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) § Choosing the verdict).
