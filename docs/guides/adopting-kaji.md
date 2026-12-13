# Adopting kaji in an existing GitHub repository

How to add kaji to a GitHub repository you already have with `kaji init`: the official workflows and skills,
the shared configuration, your personal profile, and the GitHub labels the skills attach.

`kaji init` is one command for every case. It looks at the repository and decides what to do:

| Repository state | What `kaji init` does |
|---|---|
| Not adopted (no kaji files) | Installs the shared files, then sets your personal profile (first-time install) |
| Adopted (by `kaji init`, or created from a kaji starter) | Leaves every shared file as it is and sets only your personal profile (joining a team) |
| Anything else (a partial install, or files in the way) | Stops before writing anything and lists the paths (see [When `kaji init` stops](#when-kaji-init-stops)) |

kaji never commits or pushes for you.

## Prerequisites

- Linux, macOS, or WSL2 (`kaji init` creates symbolic links; native Windows is not supported)
- kaji installed from a release: `uv tool install kaji`. The official assets come from the installed package; an
  editable install has none (see [Exit codes](#exit-codes))
- A git repository with at least one remote on `github.com`, over SSH (`git@github.com:owner/repo.git`,
  `ssh://git@github.com/owner/repo.git`) or HTTPS (`https://github.com/owner/repo.git`)
- `gh`, only for the labels. Without it (or without `gh auth login`) the local install still works
- `claude` / `codex` on `PATH` are only detected, to suggest a profile. `kaji init` never starts them

## First-time install

Preview first. `--dry-run` writes nothing, creates nothing on GitHub, and asks nothing:

```bash
cd my-repo
kaji init --dry-run
```

It prints the local plan (files and links to create, the main values of `.kaji/config.toml`, and
`.kaji/config.local.toml` before and after) and the GitHub plan (the labels to create, or why the label list could
not be read). Choices that are still open (the remote, the profile) are shown as candidates.

Then run it:

```bash
kaji init
```

In a terminal, `kaji init` asks for what it cannot decide on its own:

- **Remote**: the `github.com` remotes are the candidates. If they point at different repositories, you pick one
  by number. It sets `[provider.github] repo` and `git_remote`. `default_branch` comes from
  `refs/remotes/<remote>/HEAD`, then the current branch, then `main`
- **Profile**: the profiles come from the template bundled with kaji (`default`, `claude-only`, `codex-only`).
  A profile is a candidate only when every agent CLI it uses is on `PATH`: with both `claude` and `codex`, all
  three (`default` is recommended); with only `claude`, `claude-only`; with only `codex`, `codex-only`
- **Labels**: the missing labels are listed and you are asked whether to create them (the default is No). See
  [GitHub labels](#github-labels)

At the end it validates every official workflow against every profile (the same check as `kaji validate`) and
prints the result with the next steps.

### What `kaji init` creates

`kaji init` creates new shared files and leaves your `README.md`, `AGENTS.md`, and root `.gitignore` alone.
If you already have a personal configuration, only the profile setting can change.

| Path | Content | Shared (commit it) |
|---|---|---|
| `.kaji/wf/official/*.yaml` | Official workflows | yes |
| `.claude/skills/**` | Skills | yes |
| `.claude/agents/*.md` | Agent definitions | yes |
| `.kaji/docs/**` | kaji documents the skills tell agents to read | yes |
| `.agents/skills/<name>` | Relative symbolic links to `../../.claude/skills/<name>`, so Codex finds the skills | yes |
| `.kaji/.gitignore` | Ignores `config.local.toml` | yes |
| `.kaji-artifacts/.gitignore` | Ignores everything under `.kaji-artifacts/` except itself (run artifacts, the baseline) | yes |
| `.kaji/manifest.json` | Bundled version, file paths with SHA-256 hashes, and link paths with their targets. Excludes configuration, both ignore files, and your own documents | yes |
| `.kaji/config.toml` | Shared configuration, including `[paths]`, `[provider.github]`, and the bundled profiles. Written after all other shared files | yes |
| `.kaji/config.local.toml` | Your personal setting: only `[execution] profile` | no (ignored) |

`.kaji/config.toml` is the last shared file written. If writing the shared files fails partway through, the
next run detects a partial install. The personal profile is saved afterward. For the content of each file,
see the [configuration reference](../reference/configuration.md#files-written-by-kaji-init).

## Commit and push the shared files before the first run

Commit the shared files and push them to the default branch before your first `kaji run`. Worktrees are created
from `<git_remote>/<default_branch>`, so a workflow cannot find skills that exist only in your working tree, and
your teammates get the files from the remote.

```bash
git add .kaji .claude .agents .kaji-artifacts/.gitignore
git commit -m "chore: adopt kaji"
git push
```

`git add .kaji` does not pick up `.kaji/config.local.toml`; `.kaji/.gitignore` ignores it.

## Check the setup with `kaji doctor` before the first run

`kaji doctor` diagnoses the repository in one pass and shows what is missing and how to fix it. It is
diagnosis only: it writes no files, changes nothing on GitHub, does not refresh `gh` credentials, and starts no
agent, so AI agents and CI can call it as well.

```bash
kaji doctor && kaji run .kaji/wf/official/dev.yaml 123
```

```text
kaji doctor: /path/to/repo
[OK]   git          Git repository at /path/to/repo
[NG]   gh-auth      gh is not logged in to github.com
       next: gh auth login
[NG]   labels       cannot check: prerequisite gh-auth is NG
       next: fix gh-auth, then run kaji doctor again
[WARN] agents-md    AGENTS.md not found
       next: run the kaji-onboard skill (/kaji-onboard) to propose develop / test / commit / worktree procedures from your existing files (see docs/guides/adopting-kaji.md)
...
Summary: 7 OK, 1 WARN, 3 NG
```

Each line starts with `OK`, `WARN`, or `NG`. The exit status is 1 when any item is `NG` and 0 otherwise
(warnings only). The wording of the lines is for people; scripts rely on the exit status and the leading status
word. An item whose prerequisite is `NG` is shown as `NG` too ("cannot check"), and every independent item still
runs. A network failure or a timeout (30 seconds per `gh` call, 10 seconds per `git` call) is `NG`, never success.

| Item | Checks | Typical fix |
|---|---|---|
| `git` | `git` is on `PATH` and the current directory is inside a repository | install Git, `cd` into the repository |
| `config` | `.kaji/config.toml` and `.kaji/config.local.toml` load as `kaji run` loads them; the overlay is not tracked and is ignored (a worktree link to the main overlay is fine; a broken link is `WARN`) | `kaji init`, or fix the reported file (`kaji validate .kaji/wf/official/dev.yaml` shows the details) |
| `remote` | the `git_remote` remote points to GitHub and matches `provider.github.repo` (`WARN` when `.kaji/config.local.toml` overrides the shared repo) | set `[provider.github] repo` |
| `gh` | `gh` 2.50.0 or newer (an unknown version string is `WARN`) | install or upgrade `gh` |
| `gh-auth` | the stored token can be read without a refresh and can read the repository | `gh auth login`; for an expired token run `gh auth refresh` yourself |
| `labels` | the 8 `type:*` labels and the 3 `[incident]` labels exist in the repository kaji uses | `kaji init --setup-labels` |
| `workflows` | every `.kaji/wf/official/*.yaml` passes the `kaji validate` checks for every profile (skills, Codex links, tiers) | `kaji validate <workflow>` |
| `manifest` | the files and links recorded in `.kaji/manifest.json` are in place; edited files and another kaji version are `WARN`; no manifest (starter) is `OK` | restore from Git |
| `agents` | the agent CLIs of the selected profile are on `PATH` (other profiles are not required; steps run by an `exec_script` skill do not need their agent) | install the CLI or `kaji init --profile <name>` |
| `uncommitted` | the shared files are committed (`WARN` otherwise) | `git add` and commit, then push |
| `agents-md` | `AGENTS.md` exists at the repository root (`WARN` otherwise; with only `CLAUDE.md`, skills read `CLAUDE.md` until then). It does not judge the content | run `/kaji-onboard` to propose the develop / test / commit / worktree lines from your existing files, or add them to `AGENTS.md` yourself |

`kaji doctor` never prints secrets: tokens, remote URLs (only `owner/repo`), `gh` output, and the messages of
configuration or validation errors are not shown. Only paths, error class names, TOML line and column, and
profile names appear; run the suggested command (for example `kaji validate`) on your own terminal for details.

## Adopting kaji with an AI agent

Instead of running the steps above yourself, you can ask an AI agent (Claude Code, Codex, ...) in the root of your
repository:

```text
Install kaji in this repository by following https://github.com/apokamo/kaji/blob/main/INSTALL.md
```

[INSTALL.md](https://github.com/apokamo/kaji/blob/main/INSTALL.md) is self-contained (no plugin, no kaji skill needed
beforehand). The agent surveys the repository read-only, installs kaji, previews and runs `kaji init`, checks with
`kaji doctor`, and then commits, pushes, creates the first Issue, and starts the first `kaji run`. It asks for your
approval before each external change: creating labels, changing `AGENTS.md` / `CLAUDE.md` or other documents,
commit, push, Issue creation, and `kaji run` (which starts agents and may cost money).

kaji skills read four procedure categories from `AGENTS.md`, or from `CLAUDE.md` when there is no `AGENTS.md`:

| Category | Required | What it gives |
|---|---|---|
| `develop` | no | conventions to read before writing code, environment activation |
| `test` | yes | an executable command that runs the tests |
| `commit` | yes | the gate command that must pass before every commit |
| `worktree` | no | preparation after a worktree is created (installing dependencies, ...) |

The rules are in `.claude/skills/_shared/project-procedures.md` (installed by `kaji init`).

- **Already documented**: nothing is changed. A repository whose `test` and `commit` resolve from `CLAUDE.md` keeps
  the `agents-md` `WARN` of `kaji doctor`, and that does not block the first run.
- **Not documented**: the agent recommends the bundled `/kaji-onboard` skill. It reads your Makefile,
  `package.json`, `pyproject.toml`, CI, and documents, and proposes the smallest `AGENTS.md` lines with their sources
  and a diff. When the sources disagree or say nothing, it asks you and never invents a command. It writes only what
  you approve, never changes build or CI settings or your custom skills, and never commits. With only `CLAUDE.md`,
  it proposes a short `AGENTS.md` that links to the sections of `CLAUDE.md` instead of copying them.
- **Procedure gate**: if `test` or `commit` is still unresolved (no answer, or you declined), the agent stops before
  the commit, the Issue, and the first run, and tells you how to resume.

A repository adopted with a kaji version that has no `kaji-onboard` can add the lines by hand, one per category, for
example:

```markdown
- test: `make test`
- commit: before every commit run `make check`
```

## Joining a team

In a repository that already uses kaji (adopted with `kaji init`, or created from a kaji starter), clone it and run
`kaji init`:

```bash
git clone git@github.com:owner/repo.git && cd repo
kaji init
```

It does not touch any shared file. It only writes `[execution] profile` to your `.kaji/config.local.toml`, keeping
every other line, comment, and key. If a profile is already set, it is kept unless you pass `--profile`; a different
`--profile` replaces it and the old and new values are printed. A profile name that the repository does not define
counts as unset.

Editing the shared files (for example a skill) does not stop `kaji init` in an adopted repository.
`.kaji/manifest.json` is written only on the first install; later runs read it and never rewrite it.

## Non-interactive use (AI agents, scripts)

When standard input or standard output is not a terminal, `kaji init` asks nothing. Pass the choices as options:

```bash
kaji init --profile claude-only --setup-labels    # first-time install
kaji init --profile codex-only                    # joining a team
kaji init --profile default --remote upstream     # several GitHub remotes point at different repositories
```

| Option | Meaning |
|---|---|
| `--profile NAME` | Your profile. Required when no profile is set yet. Any profile the repository defines is accepted, even when its CLI is not on `PATH` (you get a warning) |
| `--remote NAME` | The git remote that sets `provider.github.repo` and `git_remote` on the first install. Required when the GitHub remotes are ambiguous. In an adopted repository it changes nothing: it is only checked, and `kaji init` exits 2 without writing if the remote does not exist, is not a GitHub remote, or points to a repository other than `provider.github.repo` in `.kaji/config.toml` |
| `--setup-labels` | Approves creating the missing labels. The only way to create labels without a terminal |
| `--dry-run` | Shows the plan; writes nothing, creates nothing, asks nothing |

When a choice cannot be made, `kaji init` writes nothing, exits non-zero, and prints what is missing and the next
command to run (for example `kaji init --profile <candidate>` or `kaji init --remote <candidate>`).

## GitHub labels

The labels `kaji init` checks are the ones the bundled skills attach automatically:

- the 8 `type:*` labels: `type:feature`, `type:bug`, `type:refactor`, `type:docs`, `type:test`, `type:chore`,
  `type:perf`, `type:security`
- the 3 incident labels from `[incident]` `kind_label` / `initial_status_label` / `transient_label` (defaults
  `kaji:incident`, `kaji:incident:investigating`, `kaji:incident:cause:transient`)

Labels are always checked and created in the repository of `provider.github.repo` in the shared
`.kaji/config.toml`: on the first install the one chosen from the remote, and on a retry the same one. A
`provider.github.repo` in your personal `.kaji/config.local.toml` is not used for labels (`kaji init` prints a
warning when it differs). The output, the question, and `--dry-run` name the repository.

A label is missing when the repository has no label with the same name, compared case-insensitively. `kaji init`
reads every existing label (no page limit); if it cannot read the full list, it reports that the labels could not be
checked and creates nothing. It creates only the missing labels and never changes an existing label's name, color,
or description.

| Situation | Labels |
|---|---|
| First-time install in a terminal, no `--setup-labels` | Lists the missing labels and asks (default No) |
| `--setup-labels` (any state, with or without a terminal) | Creates the missing labels |
| First-time install without a terminal, no `--setup-labels` | Lists the missing labels and the retry command only |
| Adopted repository, no `--setup-labels` | Not checked |

A label failure (`gh` missing, not logged in, no permission, network) never undoes the local install.
The `state:*` labels of [`kaji watch`](../cli-guides/watch.md) are not created by `kaji init`.

### Retrying the labels

If you declined, or `gh` was not logged in or lacked permission:

```bash
gh auth login
kaji init --setup-labels
```

In an adopted repository this does not touch the shared files.

## When `kaji init` stops

If the repository is neither "not adopted" nor "adopted", `kaji init` writes nothing and exits 1. This happens after
a first install that failed halfway, or when files are in the way of the official assets. It lists the paths in five
categories:

| Category | Meaning |
|---|---|
| absent | The path does not exist |
| same as bundled | A regular file whose content matches the bundled one |
| different content | A regular file with different content |
| wrong kind | A directory or link where a file belongs, or a non-link or a link to the wrong target where a link belongs |
| invalid parent | A parent inside the repository (for example `.claude/skills`, `.kaji`, `.agents`) is a file or a symbolic link instead of a directory |

`kaji init` never deletes anything. Files left by an interrupted first install are untracked: check them with
`git status`, remove the leftovers (the "same as bundled" paths and the other files `kaji init` creates), and run
`kaji init` again. For other conflicts, move your own files out of the way first.

## Exit codes

| Code | When | Written |
|---|---|---|
| 0 | Success, including declined or skipped labels | as planned |
| 1 | Stopped: partial install or name conflict (including an invalid parent such as a `.kaji` that is a file or a link, or a missing link); `.kaji/manifest.json` is invalid (for example empty `files` / `links`) | nothing |
| 2 | Not inside a git repository; no GitHub remote; invalid `--remote` / `--profile` (in an adopted repository, also a `--remote` that points to another repository than `provider.github.repo`); no terminal and the remote or profile cannot be chosen; `.kaji/config.local.toml` is not valid TOML, defines `[profiles]`, is tracked by Git, is a symbolic link, or (adopted repository) is not ignored | nothing |
| 3 | Missing or damaged bundled assets when the repository has no `.kaji/manifest.json` | nothing |
| 3 | Writing shared files failed | Earlier files remain. Follow the recovery instructions above. No new `.kaji/config.toml` was published |
| 3 | The Git ignore check or personal profile write failed | Shared files remain. Fix the reported problem and rerun `kaji init` |
| 3 | Post-install validation failed | Installed files and any labels already created remain |
| 3 | The approved label creation failed | the local install is kept; retry with `kaji init --setup-labels` |

Every non-zero exit prints what is missing and the next command to run. An adopted repository (one with
`.kaji/manifest.json`) does not read the bundled assets, so setting your profile works even with an editable install.

## Related documents

- [Configuration reference](../reference/configuration.md): `.kaji/config.toml`, `.kaji/config.local.toml`,
  `.kaji/manifest.json`
- [Distribution of official assets](../dev/distribution.md): what the kaji package ships
- [GitHub Mode CLI Guide](../cli-guides/github-mode.md): `gh` requirements and authentication
- [Python Starter Guide](python-starter.md): `uv run kaji doctor` in a repository made from the starter
- [Git Worktree guide](git-worktree.md#config-overlay-kajiconfiglocaltoml-is-not-carried-over-to-a-new-worktree):
  the personal overlay in new worktrees
