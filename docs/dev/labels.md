# GitHub Label Operations Guide

[日本語版](labels.ja.md)

kaji's GitHub Issue / PR labels are managed declaratively in [`.github/labels.yml`](../../.github/labels.yml) and synced to the repo by [`.github/workflows/labels-sync.yml`](../../.github/workflows/labels-sync.yml). This guide collects the procedures for day-to-day operation and troubleshooting.

Design rationale: [RFC: GitHub label standardization](../rfc/github-labels-standardization.md)

## Label list

### type:* (11) — Conventional Commits compliant

The primary classification of an Issue / PR. **Only one label per Issue / PR (single-select)**. The dev workflow and the `kaji-issue-create` / `kaji-issue-review-ready` / `kaji-issue-review-code` skills branch on the assumption of single-select, so attaching more than one is forbidden.

**Operational handling of `type:release` / `type:build` / `type:ci`**: They are defined as labels, but they are not currently included in the type argument of `/kaji-issue-create` or in the skill branching table of [development_workflow.md](./development_workflow.md). To file an Issue of one of these types, file it in `kaji-issue-create` as `type:chore` or similar, as non-canonical (the feat-equivalent fallback), and after filing, relabel it by hand to `type:release` / `type:build` / `type:ci`. Formal integration into the skills is handled in a separate Issue.

| Label | Conventional Commits | Purpose |
|--------|----------------------|------|
| `type:feature` | `feat` | Adding a new feature |
| `type:bug` | `fix` | Fixing a defect or regression |
| `type:refactor` | `refactor` | Improving the internal implementation (no spec change) |
| `type:docs` | `docs` | Documentation |
| `type:test` | `test` | Adding or improving tests |
| `type:chore` | `chore` | Chores, dependency cleanup |
| `type:perf` | `perf` | Performance improvement |
| `type:security` | — | Security fix (published CVEs only) |
| `type:release` | — | Release work (filed by humans) |
| `type:build` | `build` | Build system, packaging |
| `type:ci` | `ci` | CI/CD |

### meta (11) — orthogonal to type:*

| Label | Purpose |
|--------|------|
| `epic` | A parent Issue that bundles multiple Issues / the management unit of sub-issues |
| `breaking-change` | Breaking change (subject to a SemVer major bump) |
| `dependencies` | Dependency update (Dependabot compatible) |
| `good first issue` | For newcomers |
| `help wanted` | External contributions welcome |
| `question` | Question or support request |
| `duplicate` | Duplicate |
| `invalid` | Invalid |
| `wontfix` | Will not be addressed |
| `starter-sync` | Discovery key of the tracking Issue for incomplete managed starter follow-up (Issue #423) |
| `starter-fix` | A kaji Issue that requests a managed-starter-specific fix; investigated by `kaji-update-starter` (Issue #490) |

### incident (8) — the 2 axes of the failure detection and aggregation layer (layer 1)

The labels of incident issues handled by layer 1 of failure triage (Issue #304). They consist of two axes, the status
axis and the classification axis; only `kaji:incident:cause:transient` is attached automatically by layer 1 (humans attach the rest).
The source of truth for the meaning and intended transitions of each label is [incident-labels.md](./incident-labels.md).

| Label | Axis | Attached by |
|--------|-----|--------|
| `kaji:incident` | Kind (search key) | Layer 1 (always, at filing) |
| `kaji:incident:investigating` | status | Layer 1 (initial value at filing) |
| `kaji:incident:mitigated` | status | Human |
| `kaji:incident:resolved` | status | Human |
| `kaji:incident:cause:internal` | classification | Human |
| `kaji:incident:cause:upstream` | classification | Human |
| `kaji:incident:cause:environment` | classification | Human |
| `kaji:incident:cause:transient` | classification | Layer 1 (on auto-resume self-recovery) |

### state:* (6) — execution stage (synced by `kaji watch` in repos that declare `[watch]`. #543)

The execution stage of an Issue queued in a series. Only in repos that declare `[watch]` do `kaji watch` / `/kaji-run-watched` /
`kaji-issue-close` attach and remove them. The source of truth for the contract (meaning, who attaches and who removes, exclusivity, which ones humans may attach) is
[`docs/cli-guides/watch.md` § Label contract](../cli-guides/watch.md#label-contract) and the
[RFC](../rfc/github-labels-standardization.md).

| Label | Attached by |
|--------|--------|
| `state:planned` | `/kaji-run-watched` (when queued), `kaji watch` |
| `state:running` | `kaji watch` |
| `state:aborted` | `kaji watch` |
| `state:done` | `kaji-issue-close`, `kaji watch` |
| `state:hold` | Human |
| `state:needs-maintainer` | Human, `kaji-issue-close` (when filing a follow-up) |

An Issue carries at most one `state:*`. `kaji watch` does not touch an Issue that has `state:hold` / `state:needs-maintainer`.
`state:ready` / `state:needs-verify` / `state:needs-grill` / `prio:*` are not defined.

### wf:* (3) — the default workflow of `/kaji-run-watched` (optionally attached by a human at filing)

The `<name>` in `wf:<name>` is the `name:` of a workflow YAML. It resolves only when exactly one of `.kaji/wf/**/*.yaml`
has a matching `name:`. The kaji repo defines `wf:dev` / `wf:dev-small` / `wf:docs`
(it does not define `incident` / `starter-sync`, which are not specified from an Issue in practice;
the agent / model / effort assignment is chosen by profile, not by workflow). kaji does not write them.

Number of managed labels: type:* (11) + meta (11) + incident (8) + state:* (6) + wf:* (3) = 39.

## Operating Epic parent Issues

Use `epic` as a meta label dedicated to parent Issues that bundle GitHub sub-issues. In principle, do not attach it to sub-issues. A sub-issue is an ordinary unit of work that has exactly one `type:*` and is the target of the dev / docs-only workflow.

Treat an Epic parent Issue as a management Issue that is not run directly by a workflow. In principle, do not run `/kaji-issue-start` on it and do not create an implementation worktree for it. Design, implementation, review, and verification proceed in the ordinary Issues / sub-issues under it; the Epic parent Issue is limited to being the place where scope, dependencies, progress, and completion criteria are aggregated.

In principle, do not attach `type:*` to an Epic parent Issue. An Epic naturally bundles sub-issues of multiple types, and forcing the parent Issue to pick exactly one `type:*` distorts reality. Attaching all the `type:*` of its children to the parent Issue is not adopted either, because it breaks the skill decisions that assume single-select. Express an Epic parent Issue with `epic` only, or with `epic` + non-`type:*` meta labels.

Before closing an Epic parent Issue, confirm that all sub-issues under it are complete, that the completion criteria in the Epic parent Issue body are met, and that remaining tasks have been split out into separate Issues.

## Adding or changing labels

1. Edit `.github/labels.yml` (add / update anything other than `name`)
2. Check mechanical validity locally:

   ```bash
   pytest tests/test_labels_yml.py
   ```

3. Create a PR and merge it into main
4. `labels-sync.yml` runs automatically on the `push` trigger, and the additions and updates are reflected in the repo

> **Changing `name` is destructive**: GitHub identifies a label by its `name`. Changing `name` creates a new label and orphans the old name. A rename involves deleting the old label and relabeling existing Issues/PRs, so carry it out in a planned way in a separate Issue.

## Deleting labels (manual)

`labels-sync.yml` **only adds and updates**. Deletion is not automated because of the risk of deleting by mistake. After removing the label from `labels.yml`:

```bash
gh label list --json name,color,description > labels-backup-$(date +%Y%m%d).json
gh label delete <name>
```

Take a backup before running it, and leave evidence in a PR or similar.

## Emergency manual sync

```bash
# dry-run (only check the diff)
gh workflow run labels-sync.yml -f dry_run=true

# Production run
gh workflow run labels-sync.yml -f dry_run=false
```

## Colors: Catppuccin Mocha palette

[Catppuccin Mocha](https://catppuccin.com/palette) (MIT License, no attribution required for using the hex values) is adopted. Policies to avoid color collisions:

- `type:feature` = Green / `type:bug` = Red, as their meanings suggest. Colorblind accessibility is complemented by the `type:` prefix in the text
- Warning-type labels are differentiated as `type:security` (Maroon) and `breaking-change` (Flamingo)
- `epic` prioritizes making parent Issues recognizable and uses Mauve, which stands out among the meta labels
- The meta grays get darker step by step: `duplicate` (Overlay0) → `invalid` (Surface2) → `wontfix` (Surface1)

## Boundary with bot-owned labels

[release-please](https://github.com/googleapis/release-please) **generates and manages the following labels itself, as a bot**. They are outside the scope of `labels.yml` (do not intervene in their creation or deletion):

- `autorelease: pending`
- `autorelease: tagged`
- `autorelease: snapshot`
- `autorelease: published`
- `release-please: force-run`

These are the bot's state machine; if humans try to manage them in `labels.yml`, a race with the bot occurs.

`type:release` is **dedicated to release-related Issues / PRs filed by humans**. Do not attach `type:release` to the PRs that release-please itself creates.

## Settings when introducing Dependabot

When `.github/dependabot.yml` is introduced in the future, the `dependencies` label is already managed in `labels.yml`, so it does not collide with Dependabot's default auto-generation. On the `dependabot.yml` side:

```yaml
updates:
  - package-ecosystem: "pip"
    directory: "/"
    labels:
      - "dependencies"
      - "type:chore"
```

using both together is recommended (introducing Dependabot itself is a separate Issue).

## Policy on attaching multiple `type:*`

**Forbidden** (single-select). Attach only one `type:*` to an Issue / PR. The dev workflow and the skills (`kaji-issue-create` / `kaji-issue-review-ready` / `kaji-issue-review-code`) branch on the assumption of single-select, so attaching more than one breaks the assumptions the skills operate on.

This rule is kept for ordinary Issues / sub-issues that are run directly by a workflow. Epic parent Issues are treated as management Issues outside the workflow, so they are identified by the `epic` meta label without attaching `type:*`.

Guidelines when in doubt:

- Updating `docs+test` together → choose one by the main purpose. `type:docs` if it is docs-centric, `type:test` if the main purpose is improving tests
- A `feature` that involves a breaking change → choose `type:feature` and use the orthogonal meta `breaking-change` with it (this is not combining `type:*` labels)

## Embargo handling of `type:security`

- Attach it **only to published CVEs**
- Do not attach `type:security` to public Issues / PRs for **vulnerabilities under embargo** (to prevent information leaks)
- Handle them internally in a private security advisory or a separate private repo, and attach `type:security` at disclosure

## Drift detection (weekly cron)

`labels-sync.yml` automatically resyncs every Monday at 09:00 JST (0:00 UTC). If labels are edited by hand in the GitHub UI, they are rolled back to the `labels.yml` definitions at the next cron run. Treat manual edits as drift and avoid them.

## References

- Design RFC: [github-labels-standardization](../rfc/github-labels-standardization.md)
- Ported from (kamo2): the full 66-label scheme + automation/metrics extensions
- Conventional Commits: <https://www.conventionalcommits.org/en/v1.0.0/>
