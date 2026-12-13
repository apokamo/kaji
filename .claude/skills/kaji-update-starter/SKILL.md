---
name: kaji-update-starter
description: "Makes a managed starter follow a published kaji Release, and creates an unpushed candidate for independent review."
---

# Update Starter

A maintainer-only skill that uses the starter-sync tracking Issue on the kaji side as the source of truth, sorts every change between the target releases into the 3 categories,
and creates a pre-review candidate on the local main of the managed starter.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

`/kaji-update-starter <tracking_issue_id>`. Read `starter_repo` and the optional `starter_path` from the Issue body (v1 schema).
The target to follow this time is not read from the Issue body directly; it is derived deterministically from
the `active_target` of `kaji starter task-plan` (the largest target in the batch)
([starter sync runbook](../../../docs/operations/release/starter-sync-runbook.md)).
The normal path is the sibling `../<repo-name>` of the kaji main worktree. If the remote identity does not match
`starter_repo`, ABORT.

## Order of execution

1. Check the runbook prerequisites and the managed starters table. Verify that the tracking Issue body is the v1 schema
   (`<!-- kaji-starter-sync: v1 -->`), and verify the target starter checkout and the remote identity.
2. Run `kaji starter task-plan`, passing the Issue number, state, and body (do not pass `completion`) as
   the observation. Use the `active_target` of `decision: SYNC` as this target, and `covered_targets` as
   the set of targets bundled and followed this time.
   - On route 2 (start a new batch), apply `next_body` (the body with the target rows set to `syncing` + the new batch id)
     to the Issue body **before creating the candidate** (keep the order body update → candidate creation →
     report with marker, so that the same batch can be resumed safely after a partial failure).
   - On route 1 (continue an existing batch), do not change the Issue body (this protects the evidence of the work in progress).
   - `decision: ABORT` stops without a fallback (no automatic selection, no automatic merging).
   Use the latest published starter GitHub Release tag as the starting point. If the starting point Release does not exist,
   or the tag / Release / dependency pin contradict each other, ABORT.
3. Only at this point, read the [classification guide](references/classification-guide.md), and sort into the 3 categories every item of the CHANGELOG, commits, and changed assets
   from the starting point to `active_target`, and the starter-fix Issues.
   List the starter-fix Issues with `kaji issue list --label starter-fix --state open --limit 1000 --json number,body`,
   and keep only those whose `starter_repo: owner/repo` line in the body exactly matches the `starter_repo` of the tracking Issue
   (no string search on the title). Do not decide it is done from dependency / lockfile updates alone.
4. Commit only category (1) directly to the local main synced with the starter's remote main.
   Do not use a feature branch / worktree / PR / merge, and do not push before review.
5. Resolve the manifest, lockfile, and quality gate from the repository itself and run them. Do not assume
   Python-specific names. Do not copy `kaji-update-starter` / `kaji-review-starter-update` / `kaji-release-starter` themselves into
   the starter.
6. Report the 3-category table, the basis, the target (= `active_target`), the base SHA, the candidate SHA, and the quality gate to the same
   tracking Issue. If category (1) is empty, do not create a commit; report `base == candidate` and the basis for N/A.

## Guardrails

- `AGENTS.md` inside the starter is consumer payload. Read its quality gate, but do not use it for the maintainer's Git operation.
- If local main cannot be fast-forward synced to remote main, ABORT. Force push, tags, and creating a Release are forbidden.
- Do not PASS until every item has one of the 3 categories. Pushing before review is forbidden.

## Verdict

`PASS | ABORT`. When posting the report comment, add the following regardless of the status.

```text
--verdict-step update-starter --verdict-status <STATUS> \
--verdict-meta target=<tag> --verdict-meta base=<SHA> --verdict-meta candidate=<SHA>
```

Print the common `---VERDICT---` block at the end of the comment and on stdout; when `verdict_path` is injected,
after the external side effects are done, finally publish the same content with the prompt's `kaji verdict publish` (do not write it directly). ABORT requires a suggestion.

Next, run `/kaji-review-starter-update <tracking_issue_id>` in a session separate from the update.
