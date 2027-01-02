# Configuration Reference (`.kaji/config.toml`)

> 日本語版: [configuration.ja.md](configuration.ja.md)

The authoritative **Source of Truth** for every section / key of kaji's config file
`.kaji/config.toml` and its overlay `.kaji/config.local.toml`. Each key's type / default /
validation rule / behavior is taken directly from `kaji_harness/config.py`.

For minimal, in-context setup examples, see the CLI guides
([GitHub Mode](../cli-guides/github-mode.md) /
[Interactive Terminal Runner](../cli-guides/interactive-terminal-runner.md)). This document is
scoped to the exhaustive key specification only.

## Overview

- `.kaji/config.toml` also acts as the **marker that identifies the repository root**. kaji walks
  upward from `--workdir` (or the cwd) looking for `.kaji/config.toml`, and treats the directory
  containing `.kaji/` as the repository root.
- This file is the Source of Truth for the config spec. When updating a key's type / default /
  validation, update this document first and keep the how-to / CLI guides limited to minimal
  examples and links.

## File roles

| File | git | Role |
|------|-----|------|
| `.kaji/config.toml` | tracked | Repository default. Holds the repository-standard settings |
| `.kaji/config.local.toml` | gitignored | Per-user overlay. Overrides tracked values per key in `[execution]` / `[provider]` only (see [Overlay merge rule](#overlay-merge-rule)) |

- [`kaji init`](../guides/adopting-kaji.md) creates the overlay with `[execution] profile` only (see
  [Files written by `kaji init`](#files-written-by-kaji-init)). Add other per-machine values (for example other
  `[execution]` settings) by hand.
- `git worktree add` only **checks out tracked files**, so the gitignored overlay is **not carried
  over to new worktrees**. See
  [Git Worktree guide](../guides/git-worktree.md#config-overlay-kajiconfiglocaltoml-is-not-carried-over-to-a-new-worktree)
  for details and the workaround.

## Files written by `kaji init`

[`kaji init`](../guides/adopting-kaji.md) (Issue #584) writes these files on the first install in a repository
that has no kaji files. Every file is newly created (nothing is overwritten), and `.kaji/config.toml` is
written last. In an already adopted repository it writes only `.kaji/config.local.toml`.

| File | git | Content |
|------|-----|---------|
| `.kaji/config.toml` | tracked | A configuration that `kaji validate` accepts as written. `kaji init` decides `[paths]` `artifacts_dir = ".kaji-artifacts"` and `skill_dir = ".claude/skills"`; `[execution]` `default_timeout = 2400` (required by the loader); `[provider]` `type = "github"`; `[provider.github]` `repo` / `default_branch` / `git_remote`; and the bundled profile template (`default`, `claude-only`, `codex-only`; see [`[profiles]`](#profiles)) |
| `.kaji/config.local.toml` | gitignored | `[execution] profile` only |
| `.kaji/.gitignore` | tracked | `config.local.toml` |
| `.kaji-artifacts/.gitignore` | tracked | `*` and `!.gitignore`: hides run artifacts and the `.kaji-artifacts/baseline/` that the baseline check writes inside a worktree, without editing the repository's root `.gitignore` |
| `.kaji/manifest.json` | tracked | The distributed files and links (below) |

`[provider.github]` comes from the chosen `github.com` remote: `repo` is its `owner/name`, `git_remote` is its
name, and `default_branch` is read from `refs/remotes/<remote>/HEAD` (else the current branch, else `main`).

`.kaji/config.local.toml`:

- Only `[execution] profile` is written, as a minimal text edit: in an existing `profile` line only the quoted value
  is replaced (its indentation, key spelling, trailing comment, and line ending stay), a missing `profile` line is
  added, or an `[execution]` table is appended. Other lines, comments, keys, and the file's line endings (LF or
  CRLF) are kept, and the result is re-read to check it. A value that is not a one-line string is left alone and
  `kaji init` asks you to edit it by hand.
- An existing file is replaced through a new temporary file with a unique name next to it, and keeps its permission
  bits (a `0600` file stays `0600`). Other files next to it, such as a `config.local.toml.tmp`, are not touched.
- An existing `profile` is kept unless `--profile` is given. A `profile` that `[profiles]` does not define counts as
  unset.
- `kaji init` refuses (exit 2, nothing written) when the file is tracked by Git, is a symbolic link, is not valid
  TOML, defines `[profiles]`, or (in an adopted repository) is not ignored by Git.

`.kaji/manifest.json` records what kaji distributed, so that a later update can tell the official assets from the
repository's own files:

```json
{
  "schema": 1,
  "kaji_version": "<kaji_version of the bundled data>",
  "files": [{"path": ".kaji/wf/official/dev.yaml", "sha256": "<64 hex digits>"}],
  "links": [{"path": ".agents/skills/kaji-issue-design", "target": "../../.claude/skills/kaji-issue-design"}]
}
```

- `files` lists every bundled file (official workflows, skills, agent definitions, `.kaji/docs/`) with the path and
  sha256 of the bundled index. `links` lists the `.agents/skills/<name>` symbolic links and their targets.
- Configuration (`config.toml`, `config.local.toml`, the two `.gitignore` files) and the repository's own documents
  (`README.md`, `AGENTS.md`, `docs/`, ...) are not recorded.
- It is tracked in Git. `kaji init` writes it only on the first install; later runs of `kaji init` read it to
  recognize an adopted repository and never rewrite it, so editing a managed file does not change it. `kaji update`
  rewrites it (same `schema: 1`, new `kaji_version`, `files`, and `links`) only after it has applied the bundled
  assets of the installed kaji and validated the workflows
  ([Updating kaji's assets](../guides/adopting-kaji.md#updating-kajis-assets)). `kaji update` also refuses a manifest
  that lists a path twice or a path outside the managed areas (`.kaji/wf/official/`, `.claude/skills/`,
  `.claude/agents/`, `.kaji/docs/`, and the `.agents/skills/<name>` links). Unknown keys are rejected,
  and so are an empty `files` or `links` list and a `files` list without an official workflow
  (`.kaji/wf/official/*.yaml`): `kaji init` stops (exit 1) and asks you to restore the file from Git.
- `kaji init` reads it only when `.kaji` is a real directory. If `.kaji` is a regular file or a symbolic link,
  `kaji init` does not read anything through it and stops (exit 1) with `.kaji` listed as an invalid parent.
- A repository created from a kaji starter has no manifest; `kaji init` treats it as adopted when
  `.kaji/config.toml` and every bundled file are present (local edits allowed) and every `.agents/skills/<name>`
  link points at its expected target.

## Discovery rule

`KajiConfig.discover()` (`kaji_harness/config.py`) resolves the repository root as follows:

1. Start from `--workdir` (or the cwd if unspecified).
2. Walk upward and take the first directory that contains `.kaji/config.toml` as the repository root.
3. If the filesystem root is reached without a hit, stop with `ConfigNotFoundError`.

`kaji run`'s config discovery start directory can be set with `--workdir` (distinct from the
workflow YAML `workdir`; see [Workflow authoring](../dev/workflow-authoring.md) § run commands).
`kaji validate` starts from `--project-root` (or the directory of each workflow file if unspecified), and
checks the skills under the repository root that it finds, the same place as `kaji run`.

## Overlay merge rule

The overlay (`.kaji/config.local.toml`) can override tracked values in **only the `[execution]` and
`[provider]` sections**, both merged **per key within the top-level section**.

- `[execution]`: a key in the overlay overrides the same key in tracked. Keys not present in the
  overlay keep their tracked values.
- `[provider]`: `type` / `[provider.github]` can be **deep-1 merged**; the `[provider.github]`
  subtable is merged per key. `type = "local"` is rejected even when it comes from the overlay (see
  [`[provider]`](#provider)).
- Only when neither tracked nor overlay defines `[provider]` does the loader return the provider as `None`.
- `[incident]` is **not** overlaid either: it is read from tracked `.kaji/config.toml` only, and an
  `[incident]` table in the overlay is ignored (label names are a per-repository convention).
- `[output]` is **not** overlaid either: the output language is a per-repository decision, so an
  `[output]` table in the overlay is not read.
- `[paths]` (`artifacts_dir` / `skill_dir` / `worktree_prefix` / `design_dir`) is **not** overlaid. `PathsConfig` is
  built solely from tracked `.kaji/config.toml`; the overlay is passed only to `[execution]` /
  `[provider]` parsing (`config.py` `KajiConfig._load`). A `[paths]` table in the overlay is ignored.

Validation error messages point at the file that actually defined the key (tracked / overlay) only
for each `[execution]` key (`source()` in `_parse_execution`) and for the removed
`provider.type = "local"` value. For the rest of `[provider]` (e.g. other `type` values /
`[provider.github]` type errors), the message uses `ConfigLoadError(path, ...)` and therefore points
at the tracked `.kaji/config.toml` even when the value came from the overlay (`_parse_provider`).

## Section / key specification

A key's "Default" column is the value the config loader adopts at parse time. For keys where the
loader default differs from the **effective fallback** applied by the provider layer at path
computation (`worktree_prefix`, `design_dir`), both are described separately.

### `[paths]`

| key | Required/Optional | Type | Default | Validation | Source |
|-----|-------------------|------|---------|------------|--------|
| `artifacts_dir` | Required | str | — (unset is an error) | Relative paths must not contain `..` (prevents repo-root escape). Absolute paths / `~` expansion are allowed | `config.py` `KajiConfig._load` (`artifacts_raw`) / `KajiConfig._validate_artifacts_dir` |
| `skill_dir` | Required | str | — (unset is an error) | Relative only. No absolute paths, no `..` | `config.py` `KajiConfig._load` (`skill_dir_raw`) / `KajiConfig._validate_skill_dir` |
| `worktree_prefix` | Optional | str | `""` (unset) | When non-empty, a single safe segment (`[A-Za-z0-9._-]+`; no separators / whitespace / `..` / absolute) | `config.py` `KajiConfig._load` (`wt_prefix_raw`) / `KajiConfig._validate_worktree_prefix` |
| `design_dir` | Optional | str | `""` (unset) | Repository-relative POSIX directory. See the `design_dir` subsection below for rules V1–V7 | `design_dir.py` `validate_design_dir` / `config.py` `_DesignDirInput` / `KajiConfig._parse_design_dir` |

> **`worktree_prefix`: "config default" vs "effective fallback"**:
>
> - **Config default (loader layer)**: when unset, `config.paths.worktree_prefix` is the **empty
>   string `""`** (`config.py` `KajiConfig._load`, `paths_data.get("worktree_prefix", "")`).
> - **Effective fallback (provider layer)**: the worktree dir name is computed with
>   `worktree_prefix or "kaji"` (`kaji_harness/providers/context.py:94` /
>   `kaji_harness/worktree_discovery.py:92`), so the empty string falls back to `"kaji"` at path computation.
> - As a result, the worktree dir name is `kaji-<branch_prefix>-<id>`. Whether you set
>   `worktree_prefix = "kaji"` explicitly in `.kaji/config.toml` or leave it unset, the **generated
>   worktree path is identical**. Only the field value (`config.paths.worktree_prefix`) changes from
>   `"" → "kaji"`.

#### `design_dir`: design document directory

`[paths] design_dir` sets the directory where design documents live. Kaji injects
`design_path = <design_dir>/issue-<id>-<slug>.md` (the `design_path` context variable and the
`design_path` field of `kaji issue context <id>`) through the GitHub provider.
Kaji only computes, validates and injects the path; creating and committing the design document is
the skill's responsibility.

- **Config default (loader layer)**: when unset (or `design_dir = ""`), `config.paths.design_dir`
  is the empty string `""`.
- **Effective fallback**: `build_design_path` resolves `design_dir or "draft/design"`
  (`LEGACY_DESIGN_DIR`). Unset therefore keeps the legacy `draft/design/issue-<id>-<slug>.md`.
  `kaji config design-dir` prints the effective directory (`draft/design` or the configured value;
  exit 2 with a stderr diagnostic when the config is missing or invalid).
- Only the directory is configurable; the `issue-<id>-<slug>.md` file name is fixed.
- Like the rest of `[paths]`, it is read from tracked `.kaji/config.toml` only (not overlaid).

**Security boundary** (violations raise `ConfigLoadError` at config load, exit 2 on the CLI).
`design_path` is expanded unquoted into skill shell commands (e.g. `git add [design_path]`), so the
value is restricted syntactically:

| # | Rule | Rejected examples |
|---|------|-------------------|
| V1 | Must be a string (strict; no int / bool / list / table coercion) | `design_dir = 1` |
| V2 | Not absolute (leading `/`, Windows drive / UNC) | `/srv/designs`, `C:/designs`, `//host/share` |
| V3 | Each segment matches `[A-Za-z0-9._][A-Za-z0-9._-]*` (no whitespace / shell metacharacters / leading `-` / `~`) | `~/designs`, `my designs`, `-x/designs`, `designs/$(id)` |
| V4 | No empty segments (canonical form) | `designs//issues`, `designs/issues/` |
| V5 | No `.` / `..` segments | `../designs`, `./designs`, `.` |
| V6 | No `.git` segment (case-insensitive) | `.git/designs` |
| V7 | The existing prefix, symlinks resolved, stays inside the repository and resolution succeeds | `designs -> /tmp/outside`, symlink loop, broken symlink |

**Migration** (adopting a non-default directory in an existing repository):

1. Add `design_dir = "designs/issues"` to `.kaji/config.toml`.
2. Decide whether to `git mv` existing `draft/design/issue-*.md` files; Kaji does not move them.
3. In-flight Issues: a design document already written under the old directory is not found at the
   new `design_path`; move it (or finish the Issue under the old setting) before continuing.
4. Remove any repository-side adapter (legacy path resolver) that translated the fixed
   `draft/design/...` value.
5. Skills should reference `[design_path]` (or `kaji config design-dir`) instead of hard-coding
   `draft/design`.

A relative `artifacts_dir` is resolved against the main worktree (the worktree that has
`provider.<type>.default_branch` checked out) — Issue #177, see
[Workflow authoring](../dev/workflow-authoring.md) § prerequisites.

`kaji config artifacts-dir` prints the effective artifacts directory as an absolute path, using the
same resolution as `kaji run` (`artifacts.py` `resolve_artifacts_dir`). It has no side effects and
does not create the directory.

- An absolute `artifacts_dir` (including one that is absolute after `~` expansion) is printed as is.
- A relative `artifacts_dir` is printed as `<main worktree>/<artifacts_dir>`, so the value is the same
  from the main worktree and from any feature worktree.
- When the main worktree cannot be resolved (not a git repository, the git CLI is missing,
  `default_branch` is not checked out in any worktree, or `[provider]` is unset), it falls back to
  `<repository root>/<artifacts_dir>`, where the repository root is the directory found by the
  [Discovery rule](#discovery-rule). `[provider]` is not required.
- Exits 2 with a stderr diagnostic when the config is missing or invalid, or when `--workdir` is not a
  directory.
- The `kaji-incident-*` skills (`kaji-incident-investigate` / `kaji-incident-review` / `kaji-incident-fix` /
  `kaji-incident-verify` / `kaji-incident-report`) use it to read run artifacts independently of the current
  worktree (`ART="$(kaji config artifacts-dir)"`).

`kaji run-series` uses the same resolution and stores orchestration state under
`<artifacts_dir>/_series/<series-id>/state.json`; the sibling `lock` file provides process-level
exclusion. These runtime files are separate from the tracked `.kaji/series/<series-id>.yaml`
definition. `validate-series` and `run-series --dry-run` do not create the directory.

`kaji run` also writes `<artifacts_dir>/<issue>/runs/<run_id>/process.json` (the run's pid, process
start ticks, boot id, and hostname) and a launch record under `<artifacts_dir>/<issue>/launches/`
while it is running (Issue #540). `kaji status` reads them to tell a live run from a killed one; see
[Run Status](../cli-guides/run-status.md).

### `[execution]`

| key | Required/Optional | Type | Default | Validation | Source |
|-----|-------------------|------|---------|------------|--------|
| `default_timeout` | Required | int | — (unset is an error) | Integer `> 0` (bool not allowed) | `config.py` `KajiConfig._parse_execution` (`raw_timeout`) |
| `agent_runner` | Optional | `"headless"` \| `"interactive_terminal"` | `"headless"` | Out-of-enum is `ConfigLoadError` | `config.py` `KajiConfig._parse_execution` (`raw_agent_runner`) |
| `interactive_terminal_backend` | Optional | `"herdr"` | `"herdr"` | `"tmux"` (removed) is a migration `ConfigLoadError`; other values / non-string are `ConfigLoadError` | `config.py` `KajiConfig._parse_execution` (`raw_interactive_terminal_backend`) |
| `interactive_terminal_close_on_verdict` | Optional | bool | `true` | Non-bool is `ConfigLoadError` | `config.py` `KajiConfig._parse_execution` (`raw_close`) |
| `failure_triage` | Optional | bool | `true` | Non-bool is `ConfigLoadError` | `config.py` `KajiConfig._parse_execution` (`parse_bool`) |
| `auto_recover` | Optional | bool | `false` | Non-bool is `ConfigLoadError` | `config.py` `KajiConfig._parse_execution` (`parse_bool`) |
| `profile` | Optional | str | unset (→ the profile named `default`) | Non-empty string; the name must be defined in `[profiles]` when it is used | `config.py` `KajiConfig._parse_execution` (`raw_profile`) |
| `herdr_workspace` | Optional (required to start a series or monitoring) | str | unset | Non-empty string (blank only is an error), kept as written. An invalid value is `ConfigLoadError` | `config.py` `KajiConfig._parse_execution` (`raw_workspace`) |

- `agent_runner` selects whether agent steps launch via a headless CLI or an interactive CLI inside a
  Herdr pane. `interactive_terminal_backend` accepts only `herdr` (the default); it is inert for the
  headless runner, and there is no environment-based auto-detection or fallback. For behavior, CLI
  options, and precedence, see the
  [Interactive Terminal Runner guide](../cli-guides/interactive-terminal-runner.md).
  Headless and interactive terminal modes support Claude, Codex, and Antigravity. Antigravity is
  single-run only and rejects workflow `resume:`.
- **The `tmux` backend was removed** (Issue #515; deprecated in 0.23.0). `interactive_terminal_backend
  = "tmux"` in `.kaji/config.toml` or `.kaji/config.local.toml` fails config loading for every
  `kaji run`, **including headless runs**, and the error names the file that defines the value.
  `--agent-runner` / `--interactive-terminal-backend` cannot override it. Change it to `"herdr"` or
  remove it (and use `agent_runner = "headless"` if you do not run inside Herdr) in **both** files.
  See [Migrating from tmux](../cli-guides/interactive-terminal-runner.md#migrating-from-tmux).
- `interactive_terminal_close_on_verdict` takes effect only when
  `agent_runner = "interactive_terminal"` (whether to close the pane after a verdict is detected). It
  is inert under headless operation.
- `failure_triage` enables failure classification, the machine-generated triage comment,
  `recovery.json` / `run.log` records, and the stderr summary when a `kaji run` ends in `ERROR` or a
  triage-eligible `ABORT`. It is **enabled by default** because triage only records evidence and
  performs no destructive operation.
- `auto_recover` allows the handler to start **one** child run per recovery chain after a fixed
  10-minute wait when the decision is `resume`. It is **disabled by default** because starting a
  child run is a strong side effect. Setting `failure_triage = false` forces `auto_recover` to
  `false` as well (the handler that would start the child run never runs).
- `auto_recover` also governs interactive-terminal transient provider errors (Issue #296): when a
  Herdr agent pane exits with a known transient pattern (e.g. `"at capacity"`) buried in its transcript,
  the failure is classified as a `dispatch_failure` candidate the same as any other transient
  dispatch failure. With `auto_recover = true` and safety gates clear, a resume is scheduled after
  the fixed 10-minute wait; with `auto_recover = false` (default), the triage comment and
  `recovery.json` record the candidate classification with auto recovery disabled, and no child
  run starts. See [Failure Triage / Recovery CLI](../cli-guides/failure-recovery.md) § Interactive
  terminal.
- The recovery budget (1 per chain) and the recovery wait (600s) are **not configurable**. They are
  module constants (`RECOVERY_BUDGET` / `RECOVERY_WAIT_SECONDS` in `kaji_harness/recovery/models.py`)
  so that "unlimited auto retry" cannot be reached through configuration.

The `timeout` resolution order is step.timeout → workflow.default_timeout →
`config.execution.default_timeout` (see [Workflow authoring](../dev/workflow-authoring.md) § step fields).

- `profile` selects the profile that resolves workflow step `tier:` values (Issue #612). It is the
  usual way for a developer to choose a profile in `.kaji/config.local.toml`. See `[profiles]` below.
- `herdr_workspace` is the display name (`label` in `herdr workspace list`) of the Herdr workspace
  where `run_watched execute`, `kaji watch start` and `kaji watch once` (without `--dry-run`) start
  (Issue #705). Set it per user in `.kaji/config.local.toml`, which wins over `.kaji/config.toml`; an
  invalid local value is an error and does not fall back to the tracked one. Those commands need
  exactly one workspace with the same label, including case and spaces; an ID, a number or part of a
  name does not match. When the setting is missing or does not resolve to one workspace they exit 2
  before any side effect. `HERDR_WORKSPACE_ID` and the focused workspace are never used instead. An
  unset key does not affect any other command; an invalid value fails config loading for every
  command, like the other `[execution]` keys. See
  [Tab workspace](../cli-guides/watch.md#tab-workspace).

### `[profiles]`

Maps the `tier` that a workflow step declares to the agent, model, and effort that run it
(Issue #612, [ADR 014](../adr/014-workflow-step-tier-profiles.md)). Define profiles only in the
tracked `.kaji/config.toml`; `[profiles]` in `.kaji/config.local.toml` is a `ConfigLoadError`
(the overlay can only select a profile with `[execution] profile`).

```toml
[profiles.default.tiers]
create-strong   = { agent = "claude", model = "opus",        effort = "high" }
check-strong    = { agent = "codex",  model = "gpt-6.3-astra", effort = "medium" }
routine         = { agent = "codex",  model = "gpt-6.1-terra", effort = "medium" }

[profiles.claude-only.tiers]
create-strong   = { agent = "claude", model = "opus",   effort = "high" }
check-strong    = { agent = "claude", model = "opus",   effort = "high" }
routine         = { agent = "claude", model = "sonnet", effort = "medium" }
```

| Item | Rule |
|------|------|
| Profile and tier names | `^[a-z][a-z0-9-]*$`. A repository may add any tier name; kaji has no built-in tier names, mapping, or model names |
| Tier entry | Exactly `agent`, `model`, `effort` (`extra="forbid"`). `agent` is a known agent, `model` is non-empty, `effort` is allowed for that agent |
| Empty profile | A profile without tiers is a `ConfigLoadError` |
| No `[profiles]` | Zero profiles. Workflows whose steps all set `agent` / `model` / `effort` directly keep working |

Selection precedence: `kaji run --profile` (also passed by automatic resumes) >
`[execution] profile` in `config.local.toml` > `[execution] profile` in `config.toml` > the profile
named `default`. A name selected by one of the first three that is not defined is an error even for
workflows without tiers. With no selection and no `default` profile, a workflow that uses tiers fails
at `kaji validate` / `kaji run` start.

`kaji validate` checks every profile (or only `--profile <name>`) and `--show-resolved` prints the
resolved table. `kaji run` prints the same table at start and writes `runs/<run_id>/profile.json`
(`schema_version`, `profile`, `source`, `workflow`, and every step's `tier` / `agent` / `model` /
`effort`). `kaji recover`, `kaji watch retry`, and `kaji run-series --resume` pass the recorded
profile **name** on with `--profile`; the mapping itself is read from the config at resume time.

A series member may set `profile` in the series YAML (Issue #638). It takes precedence over
`[execution] profile`: at start, `kaji run-series` decides each member's name in the order member
`profile` > `config.local.toml` > `config.toml` > `default`, records it in
`_series/<series-id>/state.json`, and passes it to every child `kaji run` with `--profile`. On
`--resume` the order is the parent run's `profile.json` > the recorded name > the same order as at
start. Only the name is fixed; the mapping is read when each member starts.

kaji's wheel and sdist also ship an **initialization-only** profile template (the `default`,
`claude-only`, and `codex-only` tables of kaji's own `.kaji/config.toml`, generated at build time;
[ADR 014](../adr/014-workflow-step-tier-profiles.md) revision, Issue #670). Only `kaji init` reads it,
copying it into a new repository's `.kaji/config.toml` on the first install (see
[Files written by `kaji init`](#files-written-by-kaji-init)); `kaji validate`, `kaji run`, and resumes never
fall back to it, so a repository without `[profiles]` still fails as described above. See
[distribution.md](../dev/distribution.md).

### `[execution]` CLI overrides for `kaji run`

`kaji run` accepts per-run overrides with the same precedence as `--agent-runner`
(CLI flag > `.kaji/config.local.toml` > `.kaji/config.toml`, applied by `_apply_execution_overrides`).

| flag | Overrides |
|------|-----------|
| `--failure-triage` / `--no-failure-triage` | `execution.failure_triage` |
| `--auto-recover` / `--no-auto-recover` | `execution.auto_recover` |
| `--profile <name>` | `execution.profile` (see `[profiles]`) |

`--recovery-root <run_id>` / `--recovery-parent <run_id>` propagate the recovery chain identity and
are normally added by the handler itself when it starts a child run. `--recovery-parent` without
`--recovery-root` exits with `EXIT_DEFINITION_ERROR (2)`. See
[Workflow guide](../dev/workflow_guide.md) § Failure triage / auto recovery.

### `[incident]`

Optional. Controls the label names and the guide path that the failure-triage first layer
(`kaji_harness/recovery/`) uses when it files, searches, and transitions incident Issues
(GitHub provider only). If the section is absent, every key takes its default. If a key is omitted,
only that key takes its default.

| key | Required/Optional | Type | Default | Purpose |
|-----|-------------------|------|---------|---------|
| `kind_label` | Optional | str | `"kaji:incident"` | Kind label. Attached when filing; the search key for duplicate detection |
| `initial_status_label` | Optional | str | `"kaji:incident:investigating"` | Initial status label. Attached when filing; removed on transient close |
| `transient_label` | Optional | str | `"kaji:incident:cause:transient"` | Attached on transient close; also decides whether a closed match is transient |
| `labels_guide_path` | Optional | str | `"docs/dev/incident-labels.md"` | Target of the "label operation guide" link at the end of an incident body |

Validation (every violation is a `ConfigLoadError` at load time; the input boundary is a Pydantic
model with `extra="forbid"` / `strict=True`):

- Unknown keys are rejected (a typo such as `kind_lable` must not silently fall back to a default).
- Every value must be a string (no type coercion).
- The three labels must not be empty or whitespace-only, must not have leading/trailing whitespace,
  and must not contain `,`, `"`, or control characters (`gh --label` splits on commas and parses
  values as CSV, and the REST `labels` query is comma-separated).
- The three labels must be distinct from each other, compared case-insensitively.
- `labels_guide_path` must not be empty, and must not contain whitespace, control characters,
  `` ` ``, `(`, or `)` (the value is embedded in a Markdown link). File existence is not checked.

The section is **not overlaid**: it is read from tracked `.kaji/config.toml` only, and an
`[incident]` table in `config.local.toml` is ignored. `kaji run` and failure triage never create labels
at runtime; the configured labels must already exist in the repository. `kaji init` creates the missing
ones (by these configured names, together with the `type:*` labels) only after approval (an interactive
Yes or `--setup-labels`), and never changes existing labels; see
[Adopting kaji](../guides/adopting-kaji.md#github-labels). There is no compatibility lookup for old names:
the duplicate search uses `kind_label` only.

To keep the pre-`kaji:` label names (the default changed in Issue #434):

```toml
[incident]
kind_label = "incident"
initial_status_label = "incident:investigating"
transient_label = "incident:cause:transient"
```

To migrate existing labels to the default names instead, see the
[migration guide](../dev/incident-labels.md#migrating-from-the-old-names).

See [incident label guide](../dev/incident-labels.md) for the meaning of each label.

### `[watch]`

Optional, **opt-in** (Issue #543). Declaring the table — even empty — enables
[`kaji watch`](../cli-guides/watch.md) and the `state:*` label operations of `kaji-issue-close`.
Without it, `kaji watch` exits 2 and `kaji-issue-close` skips the label operations. [`kaji close`](../cli-guides/issue-close.md)
reads only whether the table exists, from the main checkout after it was updated.

| key | Required/Optional | Type | Default | Purpose |
|-----|-------------------|------|---------|---------|
| `notify_command` | Optional | list[str] | unset (no notification) | argv of the notification command; the JSON payload is written to its standard input |

Validation (`ConfigLoadError` at load time; Pydantic model with `extra="forbid"` / `strict=True`):
`watch` must be a table, unknown keys are rejected, and `notify_command` must be a non-empty list of
non-empty strings.

The section is **not overlaid**: only tracked `.kaji/config.toml` is read. A `[watch]` table in
`config.local.toml` neither enables nor disables monitoring; it is ignored with a one-line warning.
`kaji watch` never creates labels at runtime, and `kaji init` does not create the `state:*` labels (it
creates only the missing `type:*` and incident labels): when `[watch]` is declared, the six `state:*`
contract labels must exist on GitHub (sync them from `.github/labels.yml`), otherwise `kaji watch`,
`kaji close mark-done`, and `watch_labels` exit 2, and `kaji close finish` stops with exit 1.
Poll periods and thresholds are fixed constants, not configuration.

### `[output]`

Optional (Issue #582). The language of the artifacts that agents write for people: Issue comments,
Issue and PR titles and bodies, design documents, and the verdict `reason` / `evidence` / `suggestion`.

| key | Required/Optional | Type | Default | Purpose |
|-----|-------------------|------|---------|---------|
| `language` | Optional | str | `"en"` | Output language as a BCP 47 style language tag (`en`, `ja`, `pt-BR`, `zh-Hant`, ...) |

Validation (`ConfigLoadError` at load time; Pydantic model with `extra="forbid"` / `strict=True`):
`output` must be a table, unknown keys are rejected, and `language` must be a string that fully matches
`[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*` (no surrounding whitespace). Any language that matches the form is
accepted; the value is not checked against a list of language names. Case is kept.

Behavior:

- The harness adds the context variable `output_language` and an `## Output language` section to every
  agent step prompt (`prompt.txt`). The section also gives the absolute path of the heading
  rules, `<project root>/<paths.skill_dir>/_shared/output-language.md`, whatever the step's `workdir` is.
  When that file does not exist, only this line is left out; the language is still given.
  `exec` / `exec_script` steps have no prompt and are not affected.
- Skills started by hand read the value with `kaji config output-language` (prints the effective value;
  `en` when unset; exit 2 when the config is missing or invalid).
- Reports the harness writes itself (start report, failure triage, incident Issues, baseline check, and so
  on) are always in English and do not follow this setting.

The section is **not overlaid**: only tracked `.kaji/config.toml` is read.

### `[provider]`

The `[provider]` section is optional at the config loader layer: when neither tracked nor overlay
defines it, the loader returns the provider as `None` (`config.py` `KajiConfig._parse_provider`).
However, the provider resolution path of `kaji issue` / `kaji pr` / `kaji run` requires `[provider]` (unset exits 2; see
[GitHub Mode CLI Guide](../cli-guides/github-mode.md)).

| key | Required/Optional | Type | Default | Validation | Source |
|-----|-------------------|------|---------|------------|--------|
| `type` | Required if `[provider]` is present | `"github"` | — (required when `[provider]` is written) | Out-of-enum is `ConfigLoadError` | `config.py` `_parse_provider` |

`provider.type = "local"` (including from the overlay) is a configuration error that exits 2: the
local provider was removed after its deprecation in kaji v0.21.0. Set `provider.type = "github"` and
`[provider.github] repo` instead. A leftover `[provider.local]` table is ignored.

`kaji config provider-type` prints the effective `provider.type` (overlay applied). Since `github` is
the only accepted value, a successful run always prints `github` (exit 0). It goes through the same
provider validation as `kaji issue` / `kaji pr` / `kaji run` (`get_provider`), so it exits 2 with a
stderr diagnostic when the config is missing or invalid, when `[provider]` is unset, when
`[provider.github] repo` is empty, or when `--workdir` is not a directory.
`kaji-series-create` stops unless it prints `github`.

### `[provider.github]`

| key | Required/Optional | Type | Default | Validation | Source |
|-----|-------------------|------|---------|------------|--------|
| `repo` | Optional | str (`owner/name`) | `""` | Non-str is `ConfigLoadError`. Do not add an `https://` prefix or `.git` suffix | `config.py` `KajiConfig._parse_provider` (`repo_raw`) |
| `default_branch` | Optional | str | `"main"` | Non-str is `ConfigLoadError` | `config.py` `KajiConfig._parse_provider` (`gh_default_branch_raw`) |
| `git_remote` | Optional | str | `"origin"` | Non-str is `ConfigLoadError` | `config.py` `KajiConfig._parse_provider` (`gh_git_remote_raw`) |

- `repo` is passed to `gh --repo <owner>/<name>` / `gh api repos/<owner>/<name>/...`. Setting it keeps
  the write target stable even when the worktree's git remote points at a fork. It also decides the repository of the PR that
  the workflow steps use, and `review-poll` reads the reviews from it
  ([which PR](../cli-guides/github-mode.md#213-which-pr-a-workflow-uses-kaji-issue-resolve-pr)).
- `kaji config default-branch` prints the effective `default_branch` (overlay applied; `main` when unset).
  Use it in a skill of your own that is run by hand and so does not receive the harness-injected `[default_branch]`.
- `git_remote` is the git remote name targeted by `git push` / `git fetch` inside skills. Together with
  `default_branch`, `<git_remote>/<default_branch>` (after `git fetch`) is the base of `kaji-issue-start` worktrees
  and of feature-branch diff ranges in review skills and the baseline check. `default_branch` is also the
  base branch of the PR that `/kaji-i-pr` creates. In release
  operation, `provider.github.git_remote` is used to verify the remote name pointing at GitHub (see
  [Release Runbook](../operations/release/runbook.md)).

## Example

A minimal configuration for GitHub-standard operation (`type = "github"` / headless). The
behavior-relevant primary values are made explicit instead of relying on implicit defaults. For each
key's detailed spec, see the corresponding section above.

```toml
# .kaji/config.toml (tracked, repository default)
# Source of Truth for the config spec: docs/reference/configuration.md

[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"
worktree_prefix = "kaji"            # leading segment of the worktree dir name (<prefix>-<branch_prefix>-<id>)
# design_dir = "designs/issues"     # optional: design document directory (unset = legacy default "draft/design")

[execution]
default_timeout = 2400
agent_runner = "headless"           # "headless" (default) | "interactive_terminal"
# interactive_terminal_backend = "herdr"  # "herdr" only (default); "tmux" is an error
# interactive_terminal_close_on_verdict = true   # only takes effect under interactive_terminal
# failure_triage = true             # classify failures and post a triage comment (default: true)
# auto_recover = false              # opt-in: resume once per recovery chain after a 10-minute wait
# herdr_workspace = "<label>"       # where series and watch start; usually in config.local.toml

# [incident]                        # optional: incident label names / guide path (defaults use the `kaji:` prefix)
# kind_label = "kaji:incident"

# [output]                          # optional: language of agent artifacts (default "en")
# language = "ja"

[provider]
type = "github"

[provider.github]
repo = "apokamo/kaji"
default_branch = "main"
git_remote = "origin"
```

## Related documents

- [GitHub Mode CLI Guide](../cli-guides/github-mode.md) — GitHub provider setup / operation
- [Interactive Terminal Runner guide](../cli-guides/interactive-terminal-runner.md) — `[execution] agent_runner`
- [Failure Triage / Recovery CLI](../cli-guides/failure-recovery.md) — `[execution] failure_triage` / `auto_recover`
- [Workflow authoring](../dev/workflow-authoring.md) — workflow definitions that assume `.kaji/config.toml`
- [Git Worktree guide](../guides/git-worktree.md) — the overlay is not carried over to new worktrees
- [Release Runbook](../operations/release/runbook.md) — reference to `provider.github.git_remote`
