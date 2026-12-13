# Starter release pre-flight and recovery

Read this reference after the latest review verdict has been resolved in structured form.

## Observation input

N/A (`meta.base == meta.candidate`) branches off before this helper is called. Only a changed candidate passes
target, candidate, the tag name / SHA / annotated flag of the target version, the GitHub Release tag name,
the kaji Release state table row, the tracking Issue state, and
`tracking_issue_has_pending_tasks` as JSON on the stdin of `kaji starter release-plan`.

`tracking_issue_has_pending_tasks` is decided by whether even one `open` row remains in the tracking Issue body outside the current batch
(`active_target` / `covered_targets`) (it can be decided when the body is read in Pre-flight step 1).
If even one row remains, it is `true`; if every row of the body is in the current batch
(no follow-up `open` rows), it is `false`. If it is omitted and the default `false` is used, `close_tracking_issue` is returned
even when pending tasks exist (Issue #423 review finding), so always pass the value derived from the body
explicitly.

Output routes:

1. No tag: publish `kaji-vX.Y.Z` as new
2. latest tag SHA == candidate: reuse the same tag and run only the missing bookkeeping
3. latest SHA != candidate: publish `kaji-vX.Y.Z-r(maxN+1)` as new
4. An old revision SHA == candidate: ABORT
5. Contradictory observations of tag / Release / annotated / state table / `tracking_issue_has_pending_tasks`: ABORT

Routes 1 / 3 run `git push --atomic <remote> main <tag>` after a person's approval. Route 2 does no new tag and no ref push,
and runs, in order, only the missing suffix of (a) Release creation and (b) completion bookkeeping (below).

`update_state_table` / `close_tracking_issue` / `promote_next_task` in `remaining_actions`
are only reference information showing that the state table update / Issue close are not done.
The values actually written to the kaji Release state table, the tracking Issue body update, and running close
are applied using only the output of `kaji starter task-plan` in "Completion bookkeeping" below (`state_table_updates` /
`next_body` / `close_allowed`) as the source of truth. Do not run close or the state table update directly by looking at the values of
`release-plan` `remaining_actions` (this avoids deciding twice).
Only `create_release` runs `gh release create` as the `release-plan` output says.

## Completion bookkeeping (`completion` of `kaji starter task-plan`)

The per-repository state table update of the kaji Release and the tracking Issue close are decided not by `release-plan` but by
passing `completion` to `kaji starter task-plan` (Issue #423). `completion.batch` is
the batch id that contains this `active_target`, `completed_targets` is a set that **exactly matches** `covered_targets` (the set of targets
in the same batch) (a subset, a superset, or targets outside the batch are the route 6 ABORT), and
`published_tag` is the published tag name on the ref push path, or `null` on the N/A path (`meta.base == meta.candidate`).

Order in which the returned `TaskPlan` is applied:

1. Apply each row of `state_table_updates` to the per-repository state table of the kaji Release
   (the `active_target` row becomes `PASS` + `starter_release`, the other bundled rows become `N/A` with a reason. On the N/A path,
   every row of the batch is `N/A` with a reason).
2. If `next_body` is not `null`, put it into the tracking Issue body (this sets the target batch rows to `done`).
3. Close the tracking Issue only when `close_allowed` is true. If it is false, do not close it; keep it
   (other batches or follow-up `open` tasks remain. The next `/kaji-update-starter` starts a new batch as
   `promote_next_task`).

## Failure recovery

- atomic push reject: the remote is unchanged. Do not force push; resync, and if the candidate changes, redo the review.
- Release failure after a successful push: do not delete the tag; retry only the Release creation with the same tag.
- State table / body update / close failure after a successful Release: rerun `kaji starter task-plan`
  with the same `completion` (an idempotent reapply of `route: 5`. `state_table_updates` gets the same values as the first time,
  so the values do not change no matter how many times it is retried). Treat it as a rerun after partial success on route 2.
- Everything already done: an idempotent PASS with no external changes.

The kaji release itself is a separate transaction and is not rolled back because of a partial starter success.
