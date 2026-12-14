# Adopting kaji in an existing GitHub repository

How to add kaji to a GitHub repository you already have with `kaji init`: the official workflows and skills,
the shared configuration, your personal profile, and the GitHub labels the skills attach.

`kaji init` is one command for every case. It looks at the repository and decides what to do:

| Repository state | What `kaji init` does |
|---|---|
| Not adopted (no kaji files) | Installs the shared files, then sets your personal profile (first-time install) |
| Adopted (by `kaji init`, or created from a kaji starter) | Leaves every shared file as it is and sets only your personal profile (joining a team) |
| Anything else (a partial install, or files in the way) | Stops before writing anything and lists the paths (see [When `kaji init` stops](#when-kaji-init-stops)) |

kaji never commits or pushes for you. To bring the copied workflows and skills up to a newer kaji later, use
`kaji update` (see [Updating kaji's assets](#updating-kajis-assets)).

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
prints the result with the next steps. Workflows are read only as regular files inside the repository: a workflow
that is a symbolic link is reported as a validation error and not read.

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
| `manifest` | the files and links recorded in `.kaji/manifest.json` are in place; edited files and another kaji version are `WARN`; no manifest (starter) is `OK` | restore from Git; for another kaji version, `kaji update --dry-run` |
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
`kaji init` writes `.kaji/manifest.json` only on the first install; later runs read it and never rewrite it.
Only a successful `kaji update` rewrites it.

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

## Updating kaji's assets

`uv tool upgrade kaji` updates only the CLI. The workflows, skills, agent definitions, kaji docs, and Codex skill links
that `kaji init` copied into the repository stay at the old version until you run `kaji update`:

```bash
uv tool upgrade kaji          # the CLI
cd my-repo
git status                    # commit the managed files first, so Git can undo anything
kaji update --dry-run         # additions, updates, removals, and conflicts; writes nothing
kaji update                   # shows the same plan and asks [y/N] on a terminal
kaji update --yes             # AI agents and scripts: the only way to apply without a terminal (in full; --y is rejected)
git diff                      # review, then commit
git add .kaji .claude .agents && git commit -m "chore: update kaji assets"
kaji doctor                   # the manifest line no longer reports another kaji version
```

`kaji update` compares three things for every managed path: what `.kaji/manifest.json` recorded (the previous
distribution), what is in the working tree, and what the installed kaji bundles. It changes only what you have not
edited:

| Recorded | Bundled now | In the working tree | Result |
|---|---|---|---|
| yes | yes | same as bundled now | unchanged (nothing is written) |
| yes | yes | same as recorded | update |
| yes | no | same as recorded | remove (the asset was retired); directories left empty are removed too |
| yes | no | missing | unchanged |
| no | yes | missing | add |
| no | yes | same as bundled now | unchanged |
| yes | yes | missing | conflict: deleted |
| yes | yes or no | different from both | conflict: edited |
| no | yes | something else is there | conflict: occupied |
| any | any | a directory or link where a file belongs (or the reverse) | conflict: wrong kind |
| any | any | a parent such as `.claude/skills` is a file or a link | conflict: invalid parent |

Managed paths are only under `.kaji/wf/official/`, `.claude/skills/`, `.claude/agents/`, and `.kaji/docs/`, plus the
`.agents/skills/<name>` links. `kaji update` never writes `.kaji/config.toml`, `.kaji/config.local.toml`, the
`.gitignore` files, your own skills and documents, or GitHub labels. It does not migrate settings, merge edits, or
overwrite by force. New skills may use new labels: run `kaji init --setup-labels` to create the missing ones.

If there is even one conflict, `kaji update` writes nothing and exits 1 (also with `--dry-run`). After a successful
update, `.kaji/manifest.json` is rewritten last; running `kaji update` again prints "already up to date" and writes
nothing. A repository without `.kaji/manifest.json` (for example one made from the starter) is not updated by
`kaji update`.

### Resolving update conflicts

`kaji update` lists each conflict with its category and path on stderr. Resolve them, then run it again:

- **deleted**: restore the file (`git checkout -- <path>`).
- **occupied**: move your own file away; kaji adds its file there.
- **wrong kind** / **invalid parent**: put back what kaji installed (a regular file, the skill link, or a real
  directory inside the repository).
- **edited** (a link): you re-pointed an `.agents/skills/<name>` link. The listing shows where it links now and the
  target kaji installed (`kaji installed a link to <target>`). A link has no content to merge, so put the installed
  link back:
  1. Note where your link points now if you still need it (`readlink <path>`).
  2. Check that `<path>` is a symbolic link (`test -L <path>`), then replace it with the link kaji installed:
     `rm <path> && ln -s <installed target> <path>`. `rm` removes only the link, not the directory it points to.
  3. Run `kaji update --dry-run` to confirm there is no conflict, then `kaji update`.
  4. If you still need your own link, create it again afterwards. For a skill that kaji still ships, give it another
     name under `.agents/skills/`, so the next update does not stop on it.
- **edited** (a file): you changed a file that kaji wants to update or retire. The listing shows the SHA-256 that the
  manifest recorded. Keep your edits in Git and go back to the distributed version by hand:
  1. Commit your edits and note the commit ID. Do not go on while the path has uncommitted changes.
  2. Run `kaji update --dry-run` to see the conflicts. For each `edited` path, find the distributed version with
     `git log -- <path>`: the revision `<rev>` whose `git show <rev>:<path>` has the recorded SHA-256. Do not restore
     anything until you have found every one.
  3. Check that the path is a regular file and that every parent inside the repository is a regular directory. If you
     are not sure, or there is a link, stop. Restore each path with `git restore --source=<rev> --worktree -- <path>`.
  4. Run `kaji update --dry-run` again to confirm there is no conflict, then `kaji update`. If you decline or it fails,
     stop there and check the working tree with the recovery steps below. Your edits stay in the commit of step 1.
  5. After the update, compare the distributed version with your commit
     (`git diff <rev> <saved-commit> -- <path>`) and re-apply only the changes you still need on top of the new
     version. Files that kaji retired are not brought back.

### When `kaji update` stops partway

If a write fails (for example a full disk), a file changes between the plan and the write, or `.kaji` or
`.kaji/manifest.json` stops being a regular directory or file inside the repository (for example `.kaji` is replaced
by a link while you answer the prompt), `kaji update` exits 3. It prints the path that failed, the cause, and the
paths applied before the failure, also when the repository cannot be inspected after the writes, or the validation
or the manifest write fails. `.kaji/manifest.json` keeps the previous version, so the update does not count as done.
`kaji update` never reads or writes the manifest through a link.

1. Fix the cause and run `kaji update` again. Applied paths now count as unchanged ("same as bundled now", or
   retired and already gone), so only the rest is applied and the manifest is written at the end. A file you changed
   in the meantime is reported as a conflict instead of being overwritten.
2. To undo with Git instead, compare the list of applied paths with `git status` and the diff. If a parent is a link
   or you cannot tell kaji's changes from other edits, stop and do not touch them. Restore only the updated or removed
   tracked paths with `git restore -- <paths>`, and delete only the untracked files you confirmed this run added. If
   you restored paths to the distributed version while resolving conflicts, check the difference against your saved
   commit and restore them one by one.

If an added file was published but its temporary file (`.<name>.<random>.tmp`) could not be removed, `kaji update`
does not fail; it prints a warning and `rm <tmp>` to run before committing. If the updated workflows do not validate
with your configuration (including a `.kaji/config.toml` that cannot be read, for example because it is not UTF-8),
`kaji update` exits 3 and keeps the old manifest: fix `.kaji/config.toml` and run it again (only the manifest is left
to write), or undo the update with Git.

The validation reads every `.kaji/wf/official/*.yaml`, including workflows that kaji does not ship, and reads them only
as regular files inside the repository. If one of them (or `.kaji/wf/official` itself) is a symbolic link,
`kaji update` stops before writing anything and exits 1 (also with `--dry-run`): replace it with a regular file or move
it out of `.kaji/wf/official`, then run it again. If a workflow becomes a link or cannot be read (for example it is not
UTF-8) after you approve, the validation reports its path and `kaji update` exits 3 as above. If the installed kaji
changes while you answer the prompt, so a bundled file no longer has the SHA-256 in the plan, `kaji update` writes
nothing for it and exits 3; run it again.

### Exit codes of `kaji update`

| Code | When | Written |
|---|---|---|
| 0 | Updated; already up to date; declined at the prompt; a dry run without conflicts | only when updated |
| 1 | One or more conflicts (also with `--dry-run`); `.kaji` is not a directory; `.kaji/manifest.json` is missing, not a regular file, invalid (including a path with a NUL character), lists a path twice, or lists a path outside the managed areas; `.kaji/config.toml` is not a regular file; a `.kaji/wf/official/*.yaml` that kaji does not manage, or `.kaji/wf/official` itself, is a symbolic link (or not a regular file or directory) | nothing |
| 2 | Not inside a git repository; no terminal and no `--yes` (the plan is still printed) | nothing |
| 3 | Missing or damaged bundled assets (an editable install has none; the bundled index lists a path twice or does not make a valid manifest); the repository cannot be inspected, or `.kaji` or the manifest stopped being a regular directory or file, before anything was written | nothing |
| 3 | A write failed partway, the repository cannot be inspected after the writes, a file, `.kaji`, the manifest, or a bundled file changed after the plan, or the updated workflows do not validate (including a workflow that is a link or not UTF-8) | applied paths remain; the manifest keeps the previous version |

## Related documents

- [Configuration reference](../reference/configuration.md): `.kaji/config.toml`, `.kaji/config.local.toml`,
  `.kaji/manifest.json`
- [Distribution of official assets](../dev/distribution.md): what the kaji package ships
- [GitHub Mode CLI Guide](../cli-guides/github-mode.md): `gh` requirements and authentication
- [Python Starter Guide](python-starter.md): `uv run kaji doctor` in a repository made from the starter
- [Git Worktree guide](git-worktree.md#config-overlay-kajiconfiglocaltoml-is-not-carried-over-to-a-new-worktree):
  the personal overlay in new worktrees
