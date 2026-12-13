# Install kaji in an existing repository (for AI agents)

This file is for an AI agent (Claude Code, Codex, ...) that a developer asked to install
[kaji](https://github.com/apokamo/kaji) in the repository the agent is working in. It is
self-contained: it needs no plugin and no kaji skill in the repository yet. The details behind each
step are in [Adopting kaji in an existing GitHub repository](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md).

A request from the developer looks like this:

```text
Install kaji in this repository by following https://github.com/apokamo/kaji/blob/main/INSTALL.md
```

## 1. How to use this file (for AI agents)

- Start only when the developer asks for it. Work from the root of the target repository.
- Follow the steps in order. Where a step says "stop", report to the developer and wait.
- **Get the developer's approval before every external change** listed in section 11 (Approval
  points): GitHub labels, document changes, commit, push, Issue creation, and `kaji run`.
- `kaji run` starts AI agents and may cost money (API or subscription usage). Nothing before
  section 10 starts an agent.
- Respect the repository: keep its `AGENTS.md`, `CLAUDE.md`, README, development documents, and
  custom skills. Do not create documents that duplicate existing ones. Do not change its build, CI,
  or quality gate settings.
- Never invent a procedure. When a command fails, follow its output (section 13).

## 2. Survey (read-only)

Read these and write nothing:

- `git remote -v`: kaji needs a remote on `github.com`
- `AGENTS.md`, `CLAUDE.md`, README, CONTRIBUTING, and development documents under `docs/`
- Makefile, `package.json`, `pyproject.toml`, and CI (`.github/workflows/`)
- `.claude/skills/` (custom skills to keep) and `.kaji/`

kaji skills read four procedure categories from `AGENTS.md` (or `CLAUDE.md` when there is no
`AGENTS.md`): `develop`, `test`, `commit`, and `worktree`. Note whether `test` (how to run the
tests) and `commit` (the gate to pass before every commit) can be read there with an executable
command. You need this in sections 6 and 7.

**Uncommitted changes?** Section 8 stages whole kaji directories, so changes that were there before
the install would end up in the install commit. Check before anything is written:

```bash
git diff --cached --name-only                                           # staged changes
git status --porcelain -- .kaji .claude .agents .kaji-artifacts AGENTS.md CLAUDE.md
```

If either command prints anything (for example an edited custom skill in `.claude/skills/`, or a
file already staged), stop. Show the list to the developer and ask them to commit, stash, or remove
those changes first; do not do it yourself. Start again from this check when both print nothing.

**Already adopted?** If `.kaji/manifest.json` or `.kaji/config.toml` exists, kaji is already in the
repository (installed with `kaji init` or created from a kaji starter). Install kaji (section 3),
choose a profile (section 4), run `kaji init --profile <profile>` (it only writes your personal
`.kaji/config.local.toml`; see [Joining a team](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md#joining-a-team)),
then continue from section 7. In an adopted repository `kaji init` changes only your personal,
ignored overlay, so there is usually nothing to commit: after the procedure gate, skip section 8
unless you changed documents with approval, and go on to section 9.

## 3. Install kaji

```bash
uv tool install kaji
kaji --version
```

If kaji is already installed, update it with `uv tool upgrade kaji`
([Update kaji](https://github.com/apokamo/kaji/blob/main/README.md#update-kaji)). If `uv` is
missing, stop and ask the developer to install it
([uv](https://docs.astral.sh/uv/getting-started/installation/)).

## 4. Choose a profile

Check which agent CLIs are on `PATH` (`command -v claude`, `command -v codex`):

| Found | Profile |
|---|---|
| `claude` and `codex` | `default` (recommended), `claude-only`, or `codex-only` |
| `claude` only | `claude-only` |
| `codex` only | `codex-only` |
| neither | stop: ask the developer to install Claude Code or Codex |

Confirm the profile with the developer.

## 5. Preview and initialize

Preview first. `--dry-run` writes nothing, creates nothing on GitHub, and asks nothing:

```bash
kaji init --dry-run
```

Show the plan to the developer, including the GitHub labels it would create, and ask whether to
create them. Then initialize:

```bash
kaji init --profile <profile> --setup-labels   # labels approved: creates the missing labels on GitHub
kaji init --profile <profile>                  # labels declined: local files only
```

`kaji init` writes `.kaji/`, `.claude/skills/`, `.claude/agents/`, `.agents/skills/`,
`.kaji-artifacts/.gitignore`, and your personal `.kaji/config.local.toml` (ignored by git). It
commits nothing and does not touch `AGENTS.md`, `CLAUDE.md`, or your other files.

## 6. Development procedures (only when needed)

Run `kaji doctor` and look at the `agents-md` line. Recommend the `kaji-onboard` skill to the
developer only when one of these holds:

- `agents-md` is `WARN` and your survey found no `test` / `commit` command in `CLAUDE.md`
- the survey could not read `test` or `commit` from `AGENTS.md` (or from `CLAUDE.md` when there is
  no `AGENTS.md`)

Otherwise skip this section: the procedures are already readable, and nothing is changed.

`kaji-onboard` was installed by `kaji init`. Start it in the repository root: `/kaji-onboard` in
Claude Code, or the `kaji-onboard` skill (`.agents/skills/kaji-onboard`) in Codex. If your session
does not see skills added after it started, ask the developer to start it in a new session. It
surveys the repository, proposes the smallest `AGENTS.md` lines with sources and diffs, asks before
writing, and never commits. Keep its end report: the final state of `test` / `commit` and the list
of changed files.

A repository adopted with a kaji version that has no `kaji-onboard`: write the missing procedure
lines with the developer, following the four categories in
[Adopting kaji](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md#adopting-kaji-with-an-ai-agent).

## 7. Check with `kaji doctor`, then the procedure gate

```bash
kaji doctor
```

- Exit status 1 (`NG` lines): follow the `next:` lines, fix, and run `kaji doctor` again. Do not go
  on while anything is `NG`.
- Exit status 0 (`OK` and `WARN` only): go on to the procedure gate below. A successful
  `kaji doctor` does not prove that the procedures resolve: `agents-md` only checks that
  `AGENTS.md` exists.

### Procedure gate

Decide whether `test` and `commit` resolve. Use the end report of `kaji-onboard` if you ran it in
section 6; otherwise use your survey from section 2.

| `test` and `commit` | Next |
|---|---|
| Both resolve from `AGENTS.md` (or from `CLAUDE.md` when there is no `AGENTS.md`) | Note the `commit` command: section 8 runs it before the commit. Go on to section 8. When they resolve from `CLAUDE.md`, a `WARN` on `agents-md` alone does not stop you; tell the developer what it means |
| Either is unresolved (no answer, no choice, a declined proposal, or onboarding declined) | Stop |

If `test` or `commit` is unresolved, stop here: do not commit, push, create an Issue, or start
`kaji run`. Tell the developer which category is missing, which documents you searched, and how to
resume. To resume, add a line with the command for the category to `AGENTS.md`, or run
`/kaji-onboard` again, and pass this gate. The files written by `kaji init` stay in the working
tree uncommitted; continue from section 8 after the gate passes.

## 8. Review and commit the changes

Show `git status` and the diff to the developer. Stage two groups, and nothing else:

- The shared files that `kaji init` wrote: `.kaji`, `.claude`, `.agents`, `.kaji-artifacts/.gitignore`
- The documents that `kaji-onboard` reported as changed with approval (for example a new
  `AGENTS.md`). Add each one only if it exists and `git status --porcelain` lists it. If the list is
  empty (no changes, everything declined, or onboarding not needed), add nothing.

Never use `git add -A` or `git add .`, and do not list file names that may not exist.
Before staging, check again that nothing else is mixed in: the index must be empty, and the files
already tracked in kaji's directories must be unchanged (`kaji init` only adds new files there). If
either check exits non-zero, stop and show the developer `git status`; do not stage.
If nothing is staged (`git diff --cached --stat` prints nothing, for example after joining an
adopted repository), skip the commit and the push and go on to section 9.

After staging, run the `commit` gate: the command you noted at the procedure gate (section 7), in
the repository root, as the repository requires before every commit. If it exits non-zero or changes
any file, stop: show its output and `git status` to the developer, and do not commit. Skip the gate
only when the repository's documents explicitly exempt this kind of commit (for example "may be
skipped for commits that contain only markdown"); tell the developer the exemption and its source.

```bash
git diff --cached --quiet                                 # exit 1: the index is not empty; stop
git diff --quiet -- .kaji .claude .agents .kaji-artifacts # exit 1: changes kaji did not make; stop
git add .kaji .claude .agents .kaji-artifacts/.gitignore
for f in $CHANGED_USER_DOCS; do                  # files kaji-onboard reported as written (may be empty)
  [ -n "$(git status --porcelain -- "$f")" ] && git add -- "$f"
done
git diff --cached --stat                         # show to the developer
<commit gate>                                    # the resolved commit command; non-zero or files changed: stop
git commit -m "chore: adopt kaji"                # approval: commit
git push                                         # approval: push
```

Push to the default branch before the first run: workflows create worktrees from the remote branch
([Commit and push the shared files](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md#commit-and-push-the-shared-files-before-the-first-run)).

## 9. Create the first Issue

Draft the Issue with the developer and show the body before creating it. Use `/kaji-issue-create`
(installed by `kaji init`; it adds the label itself), or create it with exactly one `type:` label
that matches the content: `type:feature`, `type:bug`, `type:refactor`, `type:docs`, `type:test`,
`type:chore`, `type:perf`, or `type:security` (the `labels` check of section 7 confirmed they
exist). The first step of the workflow (`review-ready`) sends an Issue back when it has no `type:`
label or more than one.

```bash
kaji issue create --title "<title>" --body-file <file> --label "type:<type>"   # approval: creates an Issue on GitHub
```

Note the number of the new Issue for section 10.

## 10. Run the first workflow

With the developer's approval (agents start and may cost money):

```bash
kaji run .kaji/wf/official/dev.yaml <issue-id>
```

`<issue-id>` is the number from section 9.

## 11. Approval points

Ask the developer before each of these, and do nothing the developer declines:

| External change | Where |
|---|---|
| Create GitHub labels | `kaji init --setup-labels` (section 5) |
| Change `AGENTS.md`, `CLAUDE.md`, or other documents | proposals of `kaji-onboard` (section 6) |
| Commit | `git commit` (section 8) |
| Push | `git push` (section 8) |
| Create an Issue | `/kaji-issue-create` or `kaji issue create` (section 9) |
| Start `kaji run` (agents, may cost money) | `kaji run` (section 10) |

## 12. Non-interactive example

The whole path as one sequence of commands (an agent without a terminal). The comments mark where
the developer's approval is needed:

```bash
git diff --cached --name-only                      # survey: must print nothing, or stop (section 2)
git status --porcelain -- .kaji .claude .agents .kaji-artifacts AGENTS.md CLAUDE.md   # same
uv tool install kaji
kaji init --dry-run                                # show the plan to the developer
kaji init --profile claude-only --setup-labels     # approval: labels are created on GitHub
kaji doctor                                        # agents-md WARN -> recommend /kaji-onboard
# /kaji-onboard: proposals with sources and diffs; approved lines only
# procedure gate: stop here unless test / commit resolve (end report of /kaji-onboard or the survey)
git diff --cached --quiet                                 # exit 1: the index is not empty; stop
git diff --quiet -- .kaji .claude .agents .kaji-artifacts # exit 1: changes kaji did not make; stop
git add .kaji .claude .agents .kaji-artifacts/.gitignore
for f in $CHANGED_USER_DOCS; do                    # files kaji-onboard reported as written (may be empty)
  [ -n "$(git status --porcelain -- "$f")" ] && git add -- "$f"
done
git diff --cached --stat                           # show to the developer
<commit gate>                                      # the resolved commit command; non-zero or files changed: stop
git commit -m "chore: adopt kaji"                  # approval: commit
git push                                           # approval: push
kaji issue create --title "<title>" --body-file issue.md --label "type:feature"   # approval: creates an Issue; note its number
kaji run .kaji/wf/official/dev.yaml <issue-id>     # approval: starts agents (may cost money)
```

## 13. If something fails

- A command exits non-zero: show its output to the developer and follow the next command it prints
  (`next:` lines of `kaji doctor`, the suggested `kaji init` options). Do not invent a workaround.
- `kaji init` stops before writing (name conflict with an existing file or skill, ambiguous remote,
  no profile): see [When `kaji init` stops](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md#when-kaji-init-stops)
  and [Exit codes](https://github.com/apokamo/kaji/blob/main/docs/guides/adopting-kaji.md#exit-codes).
- Anything this file does not cover: stop and ask the developer.
