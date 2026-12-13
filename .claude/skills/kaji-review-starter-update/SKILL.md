---
name: kaji-review-starter-update
description: "In a separate session, independently verifies a starter follow-up candidate and judges what is missing or excess and the verification evidence."
---

# Review Starter Update

In a session separate from `kaji-update-starter`, review the starter candidate independently without taking the updater's conclusions as correct.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

`/kaji-review-starter-update <tracking_issue_id>`. Fix the tracking Issue, the target kaji tag, the base SHA of the starter remote main,
and the candidate SHA of the starter local main. The target must match the `active_target` (the largest target in the batch)
derived deterministically from the current `syncing` batch of the tracking Issue body (v1 schema).
The `meta.target` of the `update-starter` verdict marker is reported as exactly matching the `active_target` of that batch,
so a mismatch between the marker meta and the `active_target` derived from the body fails closed with
ABORT.

## Order of execution

1. Read the tracking Issue and the [starter sync runbook](../../../docs/operations/release/starter-sync-runbook.md), and
   check the target (= the `active_target` of the body) / base / candidate and the checkout identity.
2. Without looking at the updater's classification table, rebuild what to examine independently from the target tag, CHANGELOG, and upstream diff.
   Rebuild the starter-fix Issues independently with the same discovery procedure:
   among `kaji issue list --label starter-fix --state open --limit 1000 --json number,body`,
   those whose `starter_repo: owner/repo` line in the body exactly matches the `starter_repo` of the tracking Issue
   (no string search on the title).
3. Only at this point, read the [review rubric](references/review-rubric.md), and check the 3 categories for every item, completeness of the port,
   excess copying, dependency / lock / docs, template cleanliness, and quality gate evidence.
4. Do not modify starter files during the review. If the candidate SHA changes, stop the review and ABORT.
5. Post a review report that includes the target tag, base SHA, and candidate SHA in the evidence to the tracking Issue.

## Judgment

- `PASS`: every rubric item is met, and the candidate is fixed.
- `RETRY`: it can converge with a fix or a reconsidered classification. After `/kaji-update-starter` is rerun, the candidate changes, so review again.
- `ABORT`: the primary sources, the identity, or the fixed SHAs cannot be established safely.

## Verdict

`PASS | RETRY | ABORT`. Regardless of the status, add the following to the comment command.

```text
--verdict-step review-starter-update --verdict-status <STATUS> \
--verdict-meta target=<tag> --verdict-meta base=<SHA> --verdict-meta candidate=<SHA>
```

Do not change the common schema; leave target / base / candidate both in the marker meta and in the human-readable evidence.
Leave the same verdict at the end of the comment and on stdout, and when injected, finally publish it to `verdict_path` with the prompt's `kaji verdict publish` (do not write `verdict_path` directly).
