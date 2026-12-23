---
description: Final check for the docs-only workflow. Checks docs consistency and the Issue state, and decides whether the work can go on to the PR.
name: kaji-i-doc-final-check
---

# I Doc Final Check

The final gate of the docs-only workflow before the PR.
It checks consistency with the current implementation, the CLI, the operating policy, and the workflow definitions,
and decides whether the work can go on to the PR as docs-only.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After Approve in `/kaji-i-doc-review` or `/kaji-i-doc-verify` | ✅ Required |

**Position in the workflow**: kaji-i-doc-update → kaji-i-doc-review → **kaji-i-doc-final-check** → kaji-i-pr → close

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

## Background to load

1. [docs/dev/docs_maintenance_workflow.md](../../../docs/dev/docs_maintenance_workflow.md)
2. [docs/dev/workflow_completion_criteria.md](../../../docs/dev/workflow_completion_criteria.md)
3. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
4. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
5. `docs/README.md`

## What to do

1. Resolve the worktree and branch
1.5. Check the previous send-back and count which `BACK` this would be (see Step 1.5 details below)
2. Check the consistency of docs / workflow / skill references
3. Check the consistency of links, command examples, and navigation (the repository's docs check; see Step 3 details)
4. Check the outcomes in the Issue's completion criteria and the review approval of the change separately, and update the state of the criteria, excluding `### Post-workflow checks` (see Step 4 details)
5. Comment the final check result on the Issue (with the verdict marker; see Step 5 details below)

## Step 1.5 details: check the previous send-back

The source of truth for final-check send-backs is [_shared/rebuttal.md](../_shared/rebuttal.md) § 6.
Before the checks and the judgment (Step 2 on), count how many `BACK`-family verdicts final-check has already returned on this Issue.
Count only comments whose body line 1 is a `BACK`-family marker with `step=final-check`. Reruns caused by `RETRY` are not counted.

```bash
# rebuttal: final-check-back-count
# Match the whole body line 1 with the CLI marker grammar (kaji_harness.providers.markers) (a line with trailing characters is not a marker).
# A line with duplicated metadata keys is not a marker either, the same as the CLI parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, PRIOR stays empty (ABORT below)
PRIOR=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    PRIOR=$(printf '%s\n' "$COMMENTS_JSON" | jq '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[] | select(.body | marker | .step == "final-check" and (.status | IN("BACK", "BACK_DESIGN", "BACK_IMPLEMENT")))]
      | length
') || PRIOR=""
fi
if [ -z "$PRIOR" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot count the final-check BACK verdicts (kaji issue view / jq failed).
evidence: |
  Evaluating kaji issue view [issue_id] --json comments | jq ... failed and PRIOR became an empty string.
  Treating an unknown count as the first time would drop the limit on reasons from the second time on (_shared/rebuttal.md § 6).
suggestion: |
  Check the kaji CLI and the connection to the GitHub API, then rerun final-check.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# PRIOR == 0 → the BACK-family verdict about to be returned is the first (reasons are not limited)
# PRIOR >= 1 → the BACK-family verdict about to be returned is the second or later (reasons are limited to 3)
```

- **`PRIOR == 0`**: the `BACK` about to be returned is the first, and its reasons are not limited (whether this is the first run or a rerun caused by `RETRY`).
- **`PRIOR >= 1`**: do the following.
  1. Read the Remaining items of your latest `BACK` comment (the previous send-back), and the Disposition table of the `step=doc-update status=PASS` marker
     comment after it (the response report that consumed the send-back).
  2. Judge each row of the Disposition table from the 3 viewpoints of `_shared/rebuttal.md` § 4, and record the result category in the report under "Judgment on the previous send-back".
     If there is no Disposition table, do not judge from the diff; treat all previous findings as not closed (`_shared/rebuttal.md` § 1.4).
     Check the versions by the final-check rule of `_shared/rebuttal.md` § 1.3. The review, implementation, and fix commits after
     the send-back target step move HEAD forward, so it is enough that the post-fix SHA is an ancestor of HEAD; matching HEAD is not required.
     Also check with `git diff <post-fix SHA>..HEAD` that the same places were not reverted.
  3. The `BACK` about to be returned is the second or later, and its reasons are limited to these 3.
     1. Completion criteria that are not met yet
     2. Previous findings that are not closed (`Unresolved / remains`, `Rebuttal rejected / remains`, and the rest of `Partially accepted`)
     3. Regressions caused by the latest fix
  4. Report any other finding as `Should Fix` or as an observation outside the verdict, and do not use it as a reason for `BACK`.
- **Handling `RETRY`**: a `RETRY` for a fix that closes inside final-check is not counted, and its reasons are not limited.
- A report that returns `BACK` always has Remaining items (`_shared/rebuttal.md` § 1.2) for the next fixing step (`kaji-i-doc-update`) to read.

## Step 3 details: link consistency

Run the repository's docs check, resolved as
[_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change)
describes (from the `test` procedure or the test strategy). If the `develop` procedure resolved with
[_shared/project-procedures.md](../_shared/project-procedures.md) describes how to activate the development
environment, do that first.

```bash
cd [worktree_dir] && <resolved docs check command>
```

Exit 0 is required, and the check covers the root `AGENTS.md` when the command does. If the repository defines no docs
check, write `docs check: not defined` in the report and check the links, reference paths, and command examples of the
changed documents and the root `AGENTS.md` by hand; a failing manual check is a FAIL.

## Step 4 details: check the outcomes and the approval, and update the Issue body

Check the following two separately. The source of truth is
[workflow_completion_criteria.md § Roles of the Issue body, workflow, skills, and AGENTS.md](../../../docs/dev/workflow_completion_criteria.md#roles-of-the-issue-body-workflow-skills-and-agentsmd).

1. **Outcomes specific to the Issue**: check each in-workflow completion criterion against the documents, including any check the requester explicitly asked for in addition.
2. **Common verification**: the checks of Steps 2 and 3, and the review approval of the change. Check them even when the Issue body has no checkbox for them.

Check the review approval as follows.

- Take the latest comment whose body line 1 is a verdict marker with `step=doc-review` or `step=doc-verify`. It must be `PASS`.
  A `doc-verify` PASS after a `doc-review` RETRY is an approval: do not ask for another `doc-review`.
- Identify the approved version: the commit whose content the review actually read. Take it from the approval comment (for `doc-verify`,
  the post-fix SHA). If the comment names no version, use another existing record that shows the commit the review read, such as the log of
  that review run. The time the comment was posted does not identify it: the documents may have changed after the review read the
  diff and before it posted `PASS`.
- Check that the approval covers the current change: `git diff <approved version>..HEAD` has no change in the documents under review.
- If the approval is missing or is not `PASS`, the approved version cannot be identified, or the documents changed after that version, do not return `PASS`. Return `BACK`.
  An unmet approval requirement counts as a completion criterion that is not met yet (reason 1 of `_shared/rebuttal.md` § 6), also when the Issue body has no checkbox for it.
- If the Issue body has the fixed review checkbox of an earlier template (it names `/kaji-i-doc-review` or its former name without the `kaji-` prefix), check it off with this approval,
  as [§ Review approval in the docs workflow](../../../docs/dev/workflow_completion_criteria.md#review-approval-in-the-docs-workflow) describes.

When the Issue body has a `## Completion criteria` section (checkbox form):

`### Post-workflow checks` is outside the PASS judgment and the body update.

### On PASS

Update to `[x]` only the checkboxes of the in-workflow completion criteria that come before that subsection.
Keep the checkboxes of the post-workflow checks `[ ]`.

Resolve the place for temporary files, `[skill_tmp_dir]`, once with
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) before getting the body.
If the resolution fails (non-zero exit code or empty output), do not edit the body and return `ABORT`.

```bash
kaji issue view [issue_id] --json body -q '.body' > "[skill_tmp_dir]/issue-body.md"
# Change the checked criteria to [x]
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"
```

### On BACK

Leave the checkboxes `[ ]`. State the unmet criteria and the send-back target in the comment, and include the Remaining items (`_shared/rebuttal.md` § 1.2).

### On RETRY

Do not update the body (the check is rerun after a minor fix).

## Step 5 details: comment the final check result

Whatever the status (PASS / RETRY / BACK / ABORT), post a single comment.
Always add `--verdict-step final-check --verdict-status <STATUS>` (make `<STATUS>` match the status returned in
Verdict output below). `kaji issue comment` adds the verdict marker on line 1
([shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md) § verdict marker contract).

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step final-check --verdict-status <STATUS> \
  --body-file - <<'EOF'
## Docs final check result

### Check results

- Consistency of docs / workflow / skill references: (result)
- Docs check (`<resolved docs check command>` and its source): (exit status) / `docs check: not defined` and the manual check result
- Completion criteria: (state of each outcome; `### Post-workflow checks` is excluded)
- Review approval: (`doc-review` or `doc-verify` PASS, the comment URL, and the approved version compared with HEAD)
- Issue body update: (PASS: updated / otherwise: not updated)

### Judgment on the previous send-back

(Only when `PRIOR >= 1` in Step 1.5. When `PRIOR == 0`, write "None (first time)")

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted` | (judgment from the 3 viewpoints) |

### Unmet criteria and send-back target

(Only for BACK / RETRY / ABORT. State the unmet criteria, the send-back target, and the rerun condition. For BACK, write whether it is the first or the second or later)

### Remaining items

(For BACK and RETRY. `_shared/rebuttal.md` § 1.2. RETRY is not counted toward the BACK count)

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | (the minimum fix required) | (path and version) | Initial / (result category) / Regression |

### Observations outside the verdict

(Findings not used as reasons for a second or later BACK, and Should Fix. Write "None" if there are none)

(At the end, add the same verdict block as returned in "Verdict output" below, enclosed in `---VERDICT---` / `---END_VERDICT---`)
EOF
```

## Verdict output

```text
---VERDICT---
status: PASS
reason: |
  Completed the final check of the docs-only workflow and confirmed the work can go on to the PR
evidence: |
  the docs check passed, the change has a review approval, the in-workflow completion criteria excluding the post-workflow checks are met, and the Issue body is updated
suggestion: |
---END_VERDICT---
```

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | Can go on to the PR (all in-workflow completion criteria, excluding the post-workflow checks, are met, the common verification including the review approval passed, and the body is updated) |
| RETRY | Rerun after a minor fix that closes in the final-check context |
| BACK | Return to the docs update phase (state the unmet criteria and the send-back target). From the second time on (`PRIOR >= 1` in Step 1.5), the reasons are limited to the 3 in `_shared/rebuttal.md` § 6 |
| ABORT | Cannot be solved by docs alone, or failure to get the count in Step 1.5 |

> Reruns caused by `RETRY` are not counted toward the `BACK` count, and the reasons for `RETRY` are not limited.
