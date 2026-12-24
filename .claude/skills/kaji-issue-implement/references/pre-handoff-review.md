# Pre-Handoff Review

> Read this after the commit of Step 8, not at the start.

Compare the approved design document with the committed result, item by item, and close the gaps before the handoff.
`/kaji-issue-review-code` reviews everything else independently; do not repeat its review here.

## Compare

Go through every item of the design document's interface, error handling, and test strategy, and check it against
`git diff [git_remote]/[default_branch]...HEAD` and the code it touches.

- Behavior, messages, and exit codes: does the code do what the design states on that path?
- Required tests, including each listed case: which test fails if that behavior breaks? If there is none, it is a gap.

Judge the outcome, not the wording. An item met under a different name, file, structure, or means is not a gap.
Do not add anything the design does not require.

## Close the gaps

Correct the gaps, pass the quality check of Step 7 again, add the correction to the implementation commit
(`git add <files>`, then `git commit --amend --no-edit`), and confirm that those gaps are closed.
A gap may stay only when one of the four conditions of [_shared/rebuttal.md](../../_shared/rebuttal.md) § 2 applies.
Record the condition, the evidence, and the remaining risk; `/kaji-issue-review-code` judges whether they hold.

## Record

Post one comment with `kaji issue comment [issue_id] --commit`, in the output language
([_shared/output-language.md](../../_shared/output-language.md)), without a verdict marker. Keep the heading and the
`- **Route**:` line exactly as shown: `/kaji-issue-review-code` Step 1.4 matches them.
Do not write a closing keyword directly before an Issue number
([rule](../../../../docs/dev/shared_skill_rules.md#auto-close-keyword-avoidance)).

```markdown
## Pre-Handoff Review

- **Route**: self-check
- **Target commit**: <git-sha>

### Gaps

| Design item | Gap | Result |
|---|---|---|
| (item and where the design states it) | (what is missing) | corrected: (where) / left: (condition, evidence, remaining risk) |

### Items met

- (design item): (file:line or test name)
```

When there is no gap, write "None" instead of the table.
