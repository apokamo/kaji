---
name: kaji-release-starter
description: "After an approval gate, atomically pushes a starter candidate that passed independent review, and publishes it as a verified snapshot."
---

# Release Starter

`/kaji-release-starter <tracking_issue_id>` publishes the verified template snapshot of a managed starter.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Pre-flight

1. From the tracking Issue and the [starter sync runbook](../../../docs/operations/release/starter-sync-runbook.md),
   resolve the target (= the `active_target` derived from the current `syncing` batch of the body), `covered_targets` (the
   set of targets in the same batch), the starter identity, and the local path. From the same reading of the body, also derive
   `tracking_issue_has_pending_tasks` (whether any `open` rows remain outside the current batch).
2. Run `kaji issue resolve-verdict <id> --step review-starter-update --require-meta target
   --require-meta base --require-meta candidate`, and confirm that the latest verdict is an independent review PASS,
   meta.target == active_target, and meta.candidate == the local main HEAD. Not found,
   an invalid marker, missing meta, or a mismatch → fail closed with ABORT.
3. Check that local main is clean, the target kaji Release is published, the dependency / lockfile versions are consistent, and the quality gate passes.
4. Branch on N/A (`meta.base == meta.candidate`) before release-plan; on N/A,
   do not call release-plan. Even on N/A, however, remote main == meta.base
   (== meta.candidate) is required before close; if remote main has moved on after the review PASS,
   ABORT as stale review evidence. Only for a changed candidate, read
   [pre-flight and recovery](references/preflight-and-recovery.md) for the first time at this point, and pass release-plan an observation JSON
   that includes the `tracking_issue_has_pending_tasks` derived in step 1. The unpublished path
   requires remote main == meta.base; the path with published leftover work requires remote main == meta.candidate.

## Publish

- N/A (`meta.base == meta.candidate`): in the early branch above, run the completion bookkeeping (below) only after confirming
  the independent review PASS and remote main == meta.base (== meta.candidate).
  If remote main has moved on, ABORT as stale review evidence. Do not create a starter tag / Release.
- ref push path: show the candidate SHA and `kaji-vX.Y.Z` or `kaji-vX.Y.Z-rN`, get
  **a person's explicit approval** outside the workflow, then `git push --atomic` the annotated tag and main.
- After the push, run `gh release create` from the [Release notes template](templates/release-notes.md), and
  then do the completion bookkeeping.
- A rerun after partial success on route 2 runs only `create_release` among the release-plan `remaining_actions`
  (if it is missing, retry `gh release create`. No new tag, ref push, or re-approval is needed).
  `update_state_table` / `close_tracking_issue` / `promote_next_task` are only reference information showing that the state table update / Issue
  close are not done; do not run them directly. Always run them through the completion
  bookkeeping below (`kaji starter task-plan`) (to avoid deciding twice. Details:
  [pre-flight and recovery](references/preflight-and-recovery.md)).

### Completion bookkeeping (`completion` of `kaji starter task-plan`)

The kaji Release state table update and the tracking Issue close are decided by passing `completion` to
`kaji starter task-plan`. `completion.batch` is the batch id that contains `active_target`, `completed_targets` is a set that
**exactly matches** `covered_targets` (a subset or superset is ABORT), and `published_tag` is
the published tag name on the ref push path, or `null` on the N/A path.

```bash
kaji starter task-plan <<EOF
{
  "issue_id": <tracking_issue_id>,
  "issue_state": "open",
  "body": "<current body of the tracking Issue>",
  "completion": {
    "batch": "<active batch id>",
    "completed_targets": <covered_targets>,
    "published_tag": "kaji-vX.Y.Z"
  }
}
EOF
```

Apply the returned `TaskPlan` as follows:

1. Apply each row of `state_table_updates` (`kaji_release` / `status` / `starter_release` / `reason`) to
   the per-repository state table of the kaji Release (the `active_target` row becomes `PASS`, the other bundled rows become
   `N/A` with a reason. On the N/A path, every row is `N/A` with a reason).
2. If `next_body` is not `null`, put it into the tracking Issue body (this sets the target batch rows to `done`).
3. Close the tracking Issue only when `close_allowed` is true. When it is false (other batches or `open`
   follow-up tasks remain), do not close it; keep the Issue open. The next `/kaji-update-starter`
   starts a new batch from the remaining `open` rows as `promote_next_task`.
4. If the state table update, body update, or close partly fails, rerun
   `kaji starter task-plan` with the same `completion` (an idempotent reapply of `route: 5`. `state_table_updates` gets
   the same values as the first time, so reapplying does not change the values).

## Guardrails

Force push, overwriting a tag, lightweight tags, and publishing before review are forbidden. Do not increase
`kaji-vX.Y.Z-rN` when retrying the GitHub Release creation. Do not roll back the published kaji tag / Release / PyPI
because a starter failed. ABORT on contradictory observations, and show the values to a person.

## Verdict

`PASS | ABORT`. Add `--verdict-step release-starter --verdict-status <STATUS>` to the report comment, and
print the common verdict block at the end of the comment and on stdout. When injected, after all external side effects, finally
publish it to `verdict_path` with the prompt's `kaji verdict publish` (do not write it directly). ABORT requires a recovery suggestion.
