# Managed Starter Sync Runbook

[日本語版](starter-sync-runbook.ja.md)

The source of truth for the operations that, after a kaji Release, make the managed starters follow it, review them independently, and publish snapshots.
A starter repository is a distribution repository owned by kaji, and its work and defects are managed in kaji Issues.

## Managed starters

| repository | default local path | quality gate source |
|---|---|---|
| `apokamo/kaji-starter-python` | sibling of the kaji main worktree, `../kaji-starter-python` | the contents of the starter repository |
| `apokamo/kaji-starter-typescript` | sibling of the kaji main worktree, `../kaji-starter-typescript` | the contents of the starter repository |

Add starters for new languages to this table. The skill takes `starter_repo` of the tracking Issue as input and
resolves the manifest / lockfile / quality gate from the repository.

## Tracking Issue

Unfinished follow-up work for the same starter is collected into **one** open tracking Issue **per open period**
(not one per kaji Release). Issues on the starter side are not used. The discovery key is the `starter-sync` label
(no search for the owner/repo string in the title, to prevent under-collection caused by title edits and the
creation of duplicate Issues).

GitHub Issue title: `[starter-sync]: kaji follow-up for owner/repo` (without the version).
Body (**the first line is the schema marker** — `parse_tracking_issue_body` requires the marker to be on the
first line of the body, so the title H1 must not be put on top of it here):

```markdown
<!-- kaji-starter-sync: v1 -->
starter_repo: owner/repo
starter_path: /optional/non-standard/path

## Sync tasks

| target_kaji_release | status | batch | result |
|---|---|---|---|
| vX.Y.Z | open | - | - |
```

The `## Sync tasks` table is the source of truth for the state. Vocabulary for each row:

| Column | Vocabulary | Meaning |
|---|---|---|
| `target_kaji_release` | `vX.Y.Z` | The kaji Release this row follows. Duplicates are forbidden; managed in version order |
| `status` | `open` / `syncing` / `done` | Not started / belongs to the batch in progress / finished (published or merged into another row) |
| `batch` | `-` or `bN` | The persistent representation of the set of Releases bundled by one follow-up task. Always `-` for `open` rows; required for `syncing` / `done` rows. Numbered as the existing maximum + 1 and never reused |
| `result` | `-` / `N/A` / starter tag | Always `-` for `open` / `syncing` rows. For `done` rows, the published starter tag, or `N/A` with a reason when the row was merged into another bundled row |

Whether work is in progress is decided only from `status` in the body (whether a `syncing` row exists). The verdict markers
(the SHA-level evidence of `target=` / `base=` / `candidate=`) stay in the Issue comments permanently even after completion,
so they are not used to decide progress (they remain the source of truth as SHA evidence for target/base/candidate).

The old schema (the single-key `target_kaji_release:` form, with no schema marker) is not read for compatibility;
the CLI rejects it fail-loud (BREAKING, ADR 008). Rewriting existing tracking Issues that use the old schema is done
individually by the operators.

The per-repository status table in the kaji GitHub Release body is the source of truth for the state.

| repository | status | tracking Issue | starter Release / N/A reason |
|---|---|---|---|
| owner/repo | PENDING | #123 | - |

There is no single aggregated status. Each row moves independently `PENDING -> PASS` or to `N/A`. Before a successful
publish, the row stays `PENDING`; only after a successful publish is it updated to `PASS` (+ starter Release) or to `N/A`
with a reason.

### Decision CLI

Decisions live in a deterministic CLI, not in skill prose (ADR 008 decision 3). The skill only applies the decision results.

- `kaji starter tracking-plan` (at release time, `/kaji-release` Step 8): if the same starter has 0 open tracking
  Issues, it creates a new one (`CREATE`); if it has 1, it appends an `open` row at the end without breaking the existing
  rows (`APPEND`); if the row was already added, nothing changes (`IDEMPOTENT`); if 2 or more are found, it does not select
  or merge automatically and stops (`ABORT`. A human specifies `selected_issue_id` explicitly and then reruns it).
- `kaji starter task-plan` (at sync time, at the start of `/kaji-update-starter` and in the completion
  bookkeeping of `/kaji-release-starter`): decides continuing the batch in progress (`SYNC`, body unchanged), starting a new
  batch that bundles all not-started `open` rows (`SYNC`, `covered_targets` = all `open`), reporting that all tasks are
  done (`CLOSABLE`), and applying the bookkeeping after a successful publish (`COMPLETED`). `completion` (`batch` +
  `completed_targets` + `published_tag`) is accepted only when it exactly matches the target set of the fixed batch;
  a subset, a superset, a target outside the batch, or a batch id mismatch results in `ABORT`.

### Bundling rule

When there are several not-started `open` Releases, the next batch **bundles all `open` rows into one follow-up**
(it makes the whole diff from the latest published snapshot to the newest target explicit). The bundled set is
persisted in the `batch` column, so it does not shrink through candidate fixing, independent review, or later Releases
being added. After publishing, only the newest version among the bundled Releases that was actually published becomes
`PASS`; the others become `N/A` with a reason (for example: "merged into the `kaji-v0.20.1` snapshot. No individual
snapshot").

### Close condition

A tracking Issue is closed only when no `open` or `syncing` rows remain (all rows `done`)
(`close_allowed` of `task-plan`). If a new kaji Release comes after close, a new tracking Issue is
created. If a new Release comes before close, it is added to the same Issue as an `open` row
(`APPEND` of `tracking-plan`).

### Fail-closed on multiple candidates

If 2 or more unfinished open tracking Issues are found for the same starter, `tracking-plan` does not
select or merge automatically and returns `ABORT`. A human specifies which one to use explicitly with
`selected_issue_id` and then reruns it.

### Checking the starter's official assets against the release

The kaji wheel and sdist of the target release ship the official assets (Issue #670), so the starter's copies can be
compared with the published package instead of a repository checkout. In a temporary venv, install the target
version and list the bundled files with their hashes:

```bash
uv venv /tmp/kaji-target && uv pip install --python /tmp/kaji-target/bin/python "kaji==X.Y.Z"
/tmp/kaji-target/bin/python -I -c "
from kaji_harness.distribution import load_bundle
for f in load_bundle().files(): print(f.sha256, f.path)"
```

Compare the starter's `.kaji/wf/official/`, `.claude/skills/`, and `.claude/agents/` with that list (`sha256sum`).
Kaji documents are installed under `.kaji/docs/`. Differences that the starter makes on purpose (for example its
own quality gate) belong to the starter, not to the bundle. The allowlist is the one source of truth for what kaji
ships; do not keep a second list in the starter. Procedure: [distribution.md](../../dev/distribution.md).

## Starter-fix Issue

A starter-specific fix with no originating change on the kaji side (for example: a fix to CI settings that exist only in the
starter repository) is requested with a kaji Issue labeled `starter-fix` (a starter-fix Issue). Issues on the starter side are not used.
Put one line in the body that names the target starter (this is separate from the tracking Issue v1 schema; no schema marker is needed):

```markdown
starter_repo: owner/repo
```

- Discovery: `kaji-update-starter` and `kaji-review-starter-update` each independently add to the investigation set the
  open Issues with the `starter-fix` label whose `starter_repo:` line in the body exactly matches the `starter_repo` of the
  tracking Issue. There is no string search on the title (for the same reason the `starter-sync` label was made the
  discovery key).
- When it becomes a target: the next `kaji-update-starter` after the Issue is created. It is classified as category (1) and
  published through the same path as the diff between Releases: candidate -> independent review -> atomic push after approval.
  If it is already included in the starting point, it goes into category (3) (already reflected) with a reason.
- Responsibility for close: a human closes it after the publish and the post-workflow check (confirming the Issue's
  completion criteria on the published snapshot). `kaji-update-starter` / `kaji-review-starter-update` / `kaji-release-starter` do not close it.
- Starter-only fixes without a kaji Release: do not publish a standalone `-rN` by hand; put the fix on the follow-up batch of
  the next kaji Release (including a patch release. Bump the version if needed).

### Why this is not a CLI decision

Discovery and classification of starter-fix Issues are done on the skill side, not in the `kaji starter` CLI. The rule in § Decision CLI,
"Decisions live in a deterministic CLI, not in skill prose" (ADR 008 decision 3), targets producer / consumer
contracts in which one skill's output is consumed mechanically by another skill (verdict markers, the tracking Issue v1 schema,
the state decision of `task-plan`), and the CLI remains the source of truth for those. The discovery condition for starter-fix
Issues is not one of them.

- The reviewer does not read the updater's classification table; it reconstructs it independently from the primary
  information, the GitHub Issue list. What the two skills share is the condition for reading the primary information,
  not the other side's output format.
- The existing investigation set between Releases (CHANGELOG / commits / changed paths) is likewise defined in the
  prose of the skills' references. A starter-fix Issue only adds one more kind of element to that set.
- A drift on only one side is detected by the reviewer's Completeness / Excess cross-check. In case both sides drift the
  same way, `tests/test_starter_skills.py` statically checks that the SKILL.md / references of both skills and this
  runbook contain `starter-fix` and `starter_repo:`.

## Workflow

1. After confirming the PyPI publish, `/kaji-release` runs `kaji starter tracking-plan` for each starter,
   applies `CREATE` (create a new tracking Issue) or `APPEND` (add the follow-up task to the existing open tracking
   Issue), and links it from the kaji Release status table.
2. `/kaji-update-starter <id>` takes `active_target` (the maximum target in the batch) / `covered_targets` of
   `kaji starter task-plan` as its scope, sorts all changes into 3 categories, and commits directly to the local main
   synced with the remote main. It does not use a feature branch / worktree / PR / merge, and does not push before review.
3. `/kaji-review-starter-update <id>` in a separate session performs an independent review fixed to target (= `active_target`) /
   base / candidate.
4. `/kaji-release-starter <id>` checks the latest PASS and the SHA, the quality gate, and the release-plan, and when there is a
   ref push, atomically pushes the annotated tag and main after human approval outside the workflow. After publishing,
   it updates the status table with `completion` of `kaji starter task-plan` and (only when `close_allowed` is true)
   closes the tracking Issue.

The first tag is `kaji-vX.Y.Z`. Only a fixed version whose candidate differs from the published snapshot of the same kaji version
uses `kaji-vX.Y.Z-rN` (maximum N + 1). Force push / tag overwrite is forbidden. A retry of Release creation uses the same
tag. For N/A, the completion bookkeeping (status table update, and Issue close if `close_allowed` is true) is done only
after confirming an independent review PASS and remote main == the verified base/candidate; if the remote main has
advanced, it is treated as stale review evidence and returns ABORT. No starter Release is created.

Even if an unfinished open tracking Issue exists, a new kaji Release itself is not blocked; the follow-up task is stacked
on the same Issue with `APPEND` of `tracking-plan` (Issues are not added per release). A starter failure does not roll
back the kaji tag / Release / PyPI.

### Starting through the workflow

The 3 skills above are connected in `.kaji/wf/custom/operations/starter-sync.yaml`.
It declares the normal transition `update-starter` -> `review-starter-update`, the send-back to `update-starter` on RETRY
(`on_exhaust: ABORT` with `max_iterations: 3`), and the transition up to `release-starter`.

Publishing requires human approval outside the workflow, so it is normally started in 2 runs.

```bash
# Phase 1: create the candidate -> independent review (stops just before release-starter)
kaji run .kaji/wf/custom/operations/starter-sync.yaml <tracking_issue_id> --before release-starter

# --- Outside the workflow, a human checks the candidate SHA and tag, and approves explicitly ---

# Phase 2: publish after approval
kaji run .kaji/wf/custom/operations/starter-sync.yaml <tracking_issue_id> --from release-starter
```

`--before release-starter` stops at the exclusive barrier right before `release-starter` is dispatched.
After approval, resume for the same tracking Issue with `--from release-starter`, which runs from `release-starter`.

> **Warning**: if you start it without `--before release-starter`, under `execution_policy: auto` it moves
> automatically to `release-starter` right after review PASS. Human approval before publishing depends only on the
> instruction inside the `kaji-release-starter` skill (the Publish section); the workflow itself has no machine-readable
> approval gate. Always start runs for a tracking Issue in 2 phases (`--before` -> human approval -> `--from`).

## Release-specific follow-up items

Items that must be checked when following up in a starter, so they are not missed when examining the diff between Releases.

- **Issue #582 (English translation of skills and the output language)**:
  - Remove the Claude Code-only root instruction file (`CLAUDE.md`) from each starter (the python starter did so in `kaji-v0.29.0`;
    see [Python Starter distribution contents](../../guides/python-starter.md#6-bundled-documentation)), and merge its instructions into the English `AGENTS.md`. For the conditions under which Claude Code reads `AGENTS.md`, see
    [Prerequisites in the README](../../../README.md#prerequisites).
  - The default of `[output] language` in `.kaji/config.toml` is English (`en`). In starters without `[output]`, follow up
    on the assumption that agent deliverables and harness reports are in English.

## One-time bootstrap after Issue 341

After Issue 341 is merged / closed, a separate kaji tracking Issue and a manual procedure pin the current starter main as
the `kaji-v0.12.1` annotated tag + GitHub Release. Check the remote identity, dependency pin, quality gate, and human
approval, then push atomically. Do not add a first-time fallback to the normal skill; `kaji-update-starter` before the
bootstrap is complete returns ABORT because the Release does not exist. GitHub Issues of the managed starters are disabled,
and the reporting destination is the kaji Issue tracker.

## Verification boundary and follow-up Issue

Issue 341 performs only static / deterministic tests of the skills / docs / CLI and does not change the real starters.
After the bootstrap, a separate follow-up Issue is created, and the forward test of the 3 skills is performed with the real
follow-up `v0.12.1 -> v0.15.0`. Branch / push / tag / Release on the real repositories are not performed without that
Issue's explicit scope.
