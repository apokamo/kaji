---
description: Fixes the Issue body based on the RETRY findings of review-ready.
name: kaji-issue-fix-ready
---

# Issue Fix Ready

Fix the Issue body based on the findings for which `kaji-issue-review-ready` returned RETRY.
Do not accept the findings blindly: consider whether each is valid, and choose between fixing and rebuttal.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After RETRY from `/kaji-issue-review-ready` | ✅ Required |
| An Issue that already passed (PASS) | ❌ Not needed |

**Position in the workflow**: create → review-ready → (**fix-ready** → review-ready) → start → ...

No worktree needed (can run from the main repository).

## Arguments

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Through the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a rebuttal, handing over the Remaining items (source of truth for handling rebuttals)

## Steps

### Step 1: Get the context

1. **Get the Issue body**:
   ```bash
   kaji issue view [issue_id] --json title,body,labels --jq '{title: .title, body: .body, labels: [.labels[].name]}'
   ```

2. **Get the review findings (identify them by the `step=review-ready` marker)**:

   Identify the review-ready verdict comment only by the `<!-- kaji-verdict: step=review-ready status=<STATUS> -->`
   marker on its first line. Do not search by the heading text (the heading is the same for PASS / RETRY / ABORT,
   and it cannot be told apart from a comment quoted in a body). Align the steps with the same stop contract as
   `resolve_latest_verdict` of `kaji issue resolve-verdict`.

   - **Candidates**: comments whose first line starts with `<!-- kaji-verdict: step=review-ready ` (including the trailing space).
     Match only the first line (`split("\n")[0]`); do not pick up markers quoted in the second line or later.
     Do not drop a candidate even if the status is missing, the closing ` -->` is missing, or the meta is invalid
   - **Selection**: look only at the single latest candidate (do not search for the latest RETRY; this avoids picking
     an old RETRY that comes before a later PASS or an invalid marker)
   - **Validation**: validate the whole first line of the latest candidate with the same grammar as `_VERDICT_MARKER_RE`
     in `kaji_harness.providers.markers`, and also treat duplicate meta keys as invalid, the same as
     `parse_kaji_verdict_marker`. If it is invalid, it is `malformed`; do not go back to an older valid marker (fail-closed)

   Do the fetch, selection, validation, and body extraction within the result of a single `kaji issue view` (calling the
   CLI twice could make the validated comment and the body disagree because of comments posted in between).

   ```bash
   REVIEW_READY_JSON=$(set -o pipefail; kaji issue view [issue_id] --json comments | jq -c '
     [ .comments[]
       | select((.body | split("\n")[0]) | startswith("<!-- kaji-verdict: step=review-ready ")) ]
     | last
     | if . == null then {state: "not_found"}
       else (.body | split("\n")[0]) as $l
         | ($l | sub("^<!-- kaji-verdict: step=review-ready status=[A-Z0-9_]+"; "")
               | [scan(" (?<k>[a-z][a-z0-9_]*)=") | .[0]]) as $keys
         | if ($l | test("^<!-- kaji-verdict: step=review-ready status=(PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)( [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)* -->$"))
              and (($keys | length) == ($keys | unique | length))
           then {state: "ok",
                 status: ($l | capture("status=(?<s>[A-Z0-9_]+)").s),
                 body: .body}
           else {state: "malformed", first_line: $l} end
       end
   ')
   REVIEW_READY_RC=$?
   if [ "$REVIEW_READY_RC" -ne 0 ] || [ -z "$REVIEW_READY_JSON" ] \
      || [ "$(printf '%s\n' "$REVIEW_READY_JSON" | wc -l)" -ne 1 ]; then
     REVIEW_READY_JSON="{\"state\":\"fetch_failed\",\"exit_code\":$REVIEW_READY_RC}"
   fi
   echo "$REVIEW_READY_JSON"
   ```

   Judge whether the fetch and parse succeeded by the exit code, not by whether there is output. With `set -o pipefail`,
   `REVIEW_READY_RC` is non-zero if either `kaji` or `jq` ends with non-zero. In that case, discard any partly printed
   JSON (e.g. `kaji` printed valid JSON and then exited 1, or jq processed the first item and then exited 5 on invalid
   input in the second), and replace it with `state: "fetch_failed"`. If the output is empty or is not one line of
   JSON, it is also `fetch_failed`. Do not skip or change this decision block when running it.

   Handle the result as follows. For ABORT, do not go on to fix the Issue body or post a comment; print a verdict block
   with `status: ABORT` and the reason to stdout and stop (fail-loud).

   | Result | Handling |
   |--------|----------|
   | `state: "fetch_failed"` | ABORT. `kaji` / `jq` ended with non-zero, or the output is not one line of JSON. The comment list cannot be fetched or parsed. Put `exit_code` in the reason (do not use partly printed content) |
   | `state: "not_found"` | ABORT. There is no verdict comment with the `step=review-ready` marker (old-format readiness review comments without a marker are not used as input). Point to running `/kaji-issue-review-ready [issue_id]` again |
   | `state: "malformed"` | ABORT. The latest review-ready marker is invalid. Do not use an older RETRY. Put `first_line` in the reason and point to running review-ready again |
   | `state: "ok"` and `status` is not `RETRY` | ABORT. There is no RETRY to fix (the latest verdict is PASS / ABORT, etc.) |
   | `state: "ok"` and `status` is `RETRY` | Extract the Remaining items from the second and later lines of `body` as input, and go to Step 2 |

   As in [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, the input is only the Remaining items of the single latest
   `RETRY` comment with the `step=review-ready` marker (do not read earlier reports).

### Step 2: Decide how to respond

For each row of the Remaining items, decide **one at a time** between `Agree` and `Rebuttal`, and build the Disposition table following [_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, splitting into child IDs: § 1.1 / § 1.2. Write the versions as the text before and after the change for each changed line, and the changed labels
- Conditions under which a rebuttal is allowed: § 2 (do not rebut outside those conditions)
- What to write in a `Rebuttal` row: § 3
- In an `Agree` fix, add the missing primary sources (target file paths, `docs/` paths, related Issue/PR numbers, CLI
  output, logs, etc.) and replace subjective wording with objective, verifiable statements
- A finding that needs a human decision (including an open one-way door) is not rebutted; return `ABORT`

### Step 3: Fix the Issue body

Update the Issue body with `kaji issue edit`.

```bash
kaji issue edit [issue_id] --commit --body "[updated-body]"
```

**Notes**:
- Keep the existing body structure (Summary, Purpose, Completion criteria)
- Fix only the places that match `Agree` rows. Do not change `Rebuttal` rows or unrelated sections
- If every row is `Rebuttal`, do not edit the Issue body
- When adding primary sources, do not fill in guesses; confirm the facts before writing them
- When making the completion criteria concrete, write the outcome specific to the Issue. Do not add the common steps or checks that the
  workflow and skills already require (a review step giving PASS, the pre-commit gate, the link check, etc.), and do not remove a check that the requester
  explicitly asked for. The source of truth is [`workflow_completion_criteria.md` § What to write in the completion criteria](../../../docs/dev/workflow_completion_criteria.md#what-to-write-in-the-completion-criteria)

#### Fixing judgeability within the workflow (aspect 14)

Fix a finding that the normal completion criteria mix in checks outside the workflow with the following steps.

1. Read [`docs/dev/workflow_completion_criteria.md` § Separating in-workflow completion criteria from post-workflow checks](../../../docs/dev/workflow_completion_criteria.md#separating-in-workflow-completion-criteria-from-post-workflow-checks)
2. For each item, judge whether it gives the same result independent of the environment when the workflow is retried (RETRY)
3. Move only the No items to the final subsection of `## Completion criteria`,
   `### Post-workflow checks`
4. If a Yes item was put in the post-workflow checks by mistake, move it back to the normal completion criteria
5. If there are no post-workflow checks, delete the subsection or make it `- None`, which is not a checkbox

Keep the wording and the check state of the items when moving them. Do not duplicate an item in both the normal completion criteria and the post-workflow checks.

Read headings by the reading rules of [_shared/output-language.md](../_shared/output-language.md) § 3: in an existing Issue, the Japanese headings are the same headings.

### Step 4: Post the Issue comment

Record the Disposition table in an Issue comment.

**Always add the verdict marker (required)**: **always** add `--verdict-step fix-ready --verdict-status <STATUS>` to the verdict comment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=fix-ready status=<STATUS> -->` to the first line of the body, and `kaji issue resolve-verdict --step fix-ready` and the runner's comment fallback identify the issuing step by this marker. Do not omit it even for PASS (adding it conditionally is forbidden; [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Decide the verdict before posting, then choose the status.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-ready --verdict-status <STATUS> \
  --body-file - <<'EOF'
## Response to the readiness findings

### Disposition table

- Input: <URL of the comment with the Remaining items used as input>
- Versions: for each changed line, the text before the change → the text after the change, and the changed labels ("no change" if the body was not edited)

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: [Aspect name] (summary) | Agree | (why it is fixed) | (the changed body items / labels) |
| Finding 2: [Aspect name] (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

### Next steps

Run `/kaji-issue-review-ready [issue_id]` for a re-review.
EOF
```

### Step 5: Completion report

Report in the following format.

```
## Readiness findings handled

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Agree | N |
| Rebuttal | M |

### Next steps

Run `/kaji-issue-review-ready [issue_id]` for a re-review.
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
| ABORT | The Issue itself is unsuitable and cannot be fixed |
