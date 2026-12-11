---
name: run-watched
description: Entry point that starts the Issues named by the maintainer as a series, one after another, and has kaji watch monitor them. Use it for an explicit request such as "run #101, #102 in sequence with dev". The skill makes the judgments (which workflow, which order); a deterministic script (run_watched plan / execute) does the YAML generation, commit, push, labels, tabs, and start.
---

# Run Watched

From the maintainer's request, create a series, start it, and start `kaji watch`.
The source of truth of the CLI and the JSON is the "`/run-watched`" section of
[`docs/cli-guides/watch.md`](../../../docs/cli-guides/watch.md).

## Prerequisites

- Run it inside a Herdr pane, in the **main checkout** of the kaji repo (not a worktree).
- The tracked `.kaji/config.toml` declares `[watch]`, and the `state:*` labels of the contract exist on GitHub.
- If the prerequisites are not met, `execute` stops with exit 2 and writes nothing.

## Absolute rules

1. **Do not write the series YAML or the draft by hand**. `.kaji/series/*.yaml` and
   `<artifacts>/_watch/run-watched/*.json` are created only by `run_watched plan` / `execute`.
2. **Do not start `kaji run` / `kaji run-series` directly**. `run_watched execute` starts it in the Herdr tab
   `kaji-series-<id>`.
3. Do not make git commits / pushes, add labels, or create tabs yourself (the stages of `execute` do all of them,
   with checks).
4. Treat an explicit request (the maintainer named the Issues and the workflow) as the approval itself.
   Only when `plan` returns `approval_required: true`, show the table to the maintainer and get approval.

## Steps

### Step 1: plan

```bash
python -m kaji_harness.scripts.run_watched plan --issues 101,102 --workflow dev
# When the workflow differs per Issue
python -m kaji_harness.scripts.run_watched plan --issues 101,102 --member 101=dev --member 102=docs
# When a profile is asked for per Issue (e.g. "#102 with dev, thorough")
python -m kaji_harness.scripts.run_watched plan --issues 101,102 --member 101=dev --member 102=dev:thorough
```

- A profile (such as `thorough`, `claude-only`) is chosen with a `:<profile>` suffix on `--member` /
  `--workflow` (Issue #638). It is not a workflow: never look for a variant such as `dev-thorough`, and
  never edit `.kaji/config.local.toml` to switch the profile for a series. A member without a suffix
  uses the configured selection. A `wf:*` label chooses only the workflow, never the profile.
  When re-running `plan` for `needs_selection`, keep the profiles that were asked for.

- Put the Issues in `--issues` in the order of the maintainer's request. If the order cannot be decided from the request
  and the skill chose the order, add `--order-ambiguous`.
- If `needs_selection` in the output is not empty, the skill chooses the workflow for those Issues (judging from the
  Issue type and the workflow descriptions), and re-runs `plan` with `--member <issue>=<workflow>` and
  `--chosen-by-skill`.
- On exit 2 (0 Issues go into the series), report the reasons in `excluded` to the maintainer and stop.
  Exit 2 is also returned, without a draft, for an undefined profile (`error` names the Issue and the
  profile) and for a malformed `:<profile>` suffix (stderr). Report it and stop; do not drop the
  profile on your own.

### Step 2: Approval (only when `approval_required: true`)

Show the maintainer the table of `members` (Issue, workflow, `effective_profile` and `profile_origin`:
`specified` or `config`) and `excluded` (Issue and reason), and get approval.
If it is not approved, stop (the draft may be left).

### Step 3: execute

```bash
python -m kaji_harness.scripts.run_watched execute --draft <draft-id>
```

- exit 0: report `series_id`, `commit`, `series_pane`, and `watch` from the output to the maintainer.
- exit 2: a prerequisite violation or a difference in external state (an Issue was closed, `state:hold` was added, an
  unrelated commit is on main, an existing YAML has different content, a check failed, etc.). Report stderr and the
  stages already done, and stop. Once the cause is resolved, **re-run `execute` with the same draft** (stages already
  done are skipped by the external checks).
- exit 3: a person must resolve it, for example the remote moved ahead. Report the guidance in stderr
  (`git reset --soft <parent>` etc.) to the maintainer; do not rebase or force push.

If it fails part way, re-run `execute` with the same draft (no empty commit, double push, double labels,
double tabs, or double start happens).
