# Git Worktree Guide

[日本語版](git-worktree.ja.md)

A guide to building and operating a parallel development environment with the Bare Repository + Worktree pattern.

> **Structure of this document**: The first half describes the general-purpose Bare Repository pattern; the second half ("[Usage in the kaji project](#usage-in-the-kaji-project)") describes the kaji-specific regular repository + worktree pattern.

## Overview

With Git Worktree, one repository can have several branches checked out at the same time as working directories. This gives:

- **Parallel development**: work on several branches at the same time
- **No context switching**: just move between directories, with no `git checkout`
- **AI parallel development**: run an independent Claude Code session in each worktree

## Recommended layout: Bare Repository pattern

```
/home/user/dev/project-name/        # project container
├── .bare/                          # bare git repository (actual data)
├── .git                            # pointer file → refers to .bare
├── main/                           # worktree (main branch)
├── feature-xxx/                    # worktree (feature-xxx branch)
└── issue-42/                       # worktree (issue-42 branch)
```

### Benefits of the layout

| Aspect | Benefit |
|------|----------|
| Organization | 1 repository = 1 directory; does not mix with other repositories |
| Separation | The bare repo holds pure Git data; the worktrees handle file operations |
| AI parallel development | Run an independent Claude Code session in each worktree |
| Context retention | Conversation history and state are kept per branch |

## Setup steps

### For a new repository

```bash
# 1. Create the project container
mkdir -p /home/user/dev/project-name
cd /home/user/dev/project-name

# 2. Create the GitHub repository (with a README, to create an initial commit)
gh repo create username/project-name --public \
  --description "Project description" \
  --add-readme

# 3. Initialize as a bare repository
git clone --bare git@github.com:username/project-name.git .bare

# 4. Create the .git pointer file
echo "gitdir: ./.bare" > .git

# 5. Add the fetch setting
git config remote.origin.fetch "+refs/heads/*:refs/remotes/origin/*"

# 6. Create the main worktree
git worktree add main main
```

> **Note**: The `--add-readme` option creates an initial commit.
> Without it the repository is empty and `git worktree add main main` fails.

### Migrating an existing repository

```bash
# 1. Clone the existing repository in bare form
cd /home/user/dev
mkdir project-name
cd project-name
git clone --bare git@github.com:username/project-name.git .bare

# 2. Create the .git pointer file
echo "gitdir: ./.bare" > .git

# 3. Add the fetch setting
git config remote.origin.fetch "+refs/heads/*:refs/remotes/origin/*"

# 4. Create the main worktree
git worktree add main main
```

## Day-to-day operation

### Creating a worktree

```bash
# Run from the project root
cd /home/user/dev/project-name

# Create a worktree on a new branch
git worktree add -b feature/new-feature ./feature-new-feature main

# Create a worktree on an existing branch
git worktree add ./hotfix-123 hotfix/123
```

### Listing worktrees

```bash
git worktree list
```

### Removing a worktree

```bash
# Remove the worktree directory
git worktree remove ./feature-new-feature

# To delete the branch as well (merged)
git branch -d feature/new-feature

# To delete the branch as well (forced)
git branch -D feature/new-feature
```

### Switching branches

```bash
# Do not use git checkout
# Move to the directory instead
cd ../feature-xxx
```

## Usage in the kaji project

kaji does not use the Bare Repository pattern; it uses the **regular repository + worktree** pattern.
A worktree is created per Issue to enable parallel development.

### Directory layout

```
/home/user/dev/
├── kaji/                           # main repository (main branch)
├── kaji-feat-42/                   # worktree (feat/42 branch)
├── kaji-fix-73/                    # worktree (fix/73 branch)
└── kaji-docs-79/                   # worktree (docs/79 branch)
```

### Naming conventions

| Item | Pattern | Example |
|------|----------|-----|
| Branch name | `[prefix]/[issue-number]` | `feat/42` |
| Directory | `../kaji-[prefix]-[issue-number]` | `../kaji-feat-42` |

### Automation by skills

The worktree lifecycle is managed by skills:

- `/kaji-issue-start [issue-number]`: creates the worktree and the `.venv` symbolic link, and appends metadata to the Issue body.
  The workflow's `start` step and the manual `kaji issue start [issue-number]` run the same deterministic script
  (`kaji_harness.scripts.issue_start`) in one process (no agent is started; Issue #569).
  The base is `<git_remote>/<default_branch>` right after a fetch (it checks that `FETCH_HEAD` matches the remote-tracking ref),
  and the branch is created with `--no-track`. If it stops partway, re-running the same command verifies and reuses the worktree
  already registered at the expected path / branch without resetting or deleting it, and performs only the unfinished symlink, NOTE, and report. A path / branch
  mismatch or an existing symlink pointing to a different target is an ABORT (nothing is overwritten or deleted)
- `/kaji-pr-fix [issue-number]`: handles PR review findings in **the same worktree**
- `/kaji-pr-verify [issue-number]`: checks how the earlier findings were addressed, and checks for regressions caused by the fix
- `/kaji-issue-close [issue-number]`: merges the PR, removes the worktree, deletes the local and remote branches, updates main, closes the Issue, and deletes its temporary work directory (`tmp/kaji/<issue_id>/`), in this order. It runs [`kaji close`](../cli-guides/issue-close.md), which stops when a step is not safe

When removing a worktree by hand, the `.venv` symbolic link must be removed first (`git worktree remove` fails if there is an untracked file):

```bash
rm ../kaji-feat-42/.venv
git worktree remove ../kaji-feat-42
git branch -d feat/42
```

### Worktree scope rules

Creating a PR is not the goal of a worktree but an intermediate checkpoint. Keep the worktree until `/kaji-issue-close` is run, and finish handling PR review findings in the same worktree.

- **Keep the worktree after the PR is created**: do not remove the worktree when `/kaji-i-pr` completes. The worktree's scope lasts until `/kaji-issue-close` is run
- **Handle PR review findings in the same worktree**: do not switch to another worktree or to the `main` branch; run `/kaji-pr-fix` **inside the same worktree**. This keeps branch / venv / artifacts consistent
- **Remove only via `/kaji-issue-close`**: going through `/kaji-issue-close` instead of calling `gh pr merge` directly guarantees the order: merge → remove worktree → safely delete branches → update main

### Sharing .venv

Each worktree uses a symbolic link to the main repository's `.venv`:

```bash
ln -s /home/user/dev/kaji/.venv /home/user/dev/kaji-feat-42/.venv
```

> **⚠️ Caution**: Because `.venv` is shared, `uv pip install` inside a worktree also affects the main repository's environment. When changing dependencies in `pyproject.toml`, create a separate venv to verify them.

### Which version of kaji and the skills runs

Because `.venv` is shared, a plain `kaji` runs the code of the main checkout even inside a worktree. kaji's own development therefore follows one principle (Issue #728):

> The `kaji` and the skills that carry the work forward are the version of the checkout that started the step (main). The `kaji` under inspection is the version of the worktree.

If the worktree's version carried the work forward, code that has not been reviewed yet would check its own approval and run its own merge.

| What runs | Version | How it is decided |
|---|---|---|
| `kaji` commands typed in a worktree (`kaji issue`, `kaji pr`, ...) | main | The console script reads the editable install, which points at main |
| Skill files an agent follows (`SKILL.md`, `_shared/`) | The checkout that started the step | The `## Skill source` section of the step prompt gives the absolute path. The worktree's copy is a deliverable: read it to review, check, or edit it |
| `AGENTS.md` and the documents it links | worktree | The skills read `[worktree_dir]/AGENTS.md` |
| `ruff` / `mypy` in `make check` | worktree | They read the files under the current directory |
| `make validate-workflows` (also in `make check`) | worktree | The recipe puts `.`, the checkout root it runs in, first in `PYTHONPATH` |
| `pytest`: the tests themselves | worktree | pytest puts the repository root first in `sys.path` |
| `pytest`: `kaji` started as a child process | worktree | The test passes an environment such as `checkout_env()` ([testing convention](../dev/testing-convention.md#tests-that-start-kaji-as-a-child-process)) |

To run the worktree's `kaji validate` by hand, use the same setting as the recipe, at the root of the worktree:

```bash
cd ../kaji-feat-42 && source .venv/bin/activate
PYTHONPATH=".${PYTHONPATH:+:$PYTHONPATH}" kaji validate .kaji/wf/official/dev.yaml
```

Set it for that one command only. With `PYTHONPATH=$PWD make check`, the tests that inspect an installed distribution read the worktree's code instead and fail.

### Config overlay (.kaji/config.local.toml) is not carried over to a new worktree

`.kaji/config.local.toml` (the machine-local overlay) is listed in `.gitignore`. `git worktree add` **checks out only committed (tracked) files**, so the gitignored overlay is not copied into a new worktree.

As a result, if the overlay selects a value different from the tracked `config.toml` (for example `[execution] agent_runner`), **the overlay does not take effect in the new worktree and the tracked default is used instead**.

To use the overlay after creating a worktree, copy it from the main repository:

```bash
cp /home/user/dev/kaji/.kaji/config.local.toml ../kaji-feat-42/.kaji/config.local.toml
```

For the roles of `.kaji/config.toml` / `.kaji/config.local.toml` and the full key specification, see the
[configuration reference](../reference/configuration.md).

## Operating Serena code intelligence (Codex only, optional)

This section is the **source of truth** for worktree operation that involves Serena (Issue #78).

Serena is treated as an **optional LSP / symbol-navigation tool for Codex**.
It is an interchangeable code intelligence layer without memory, and is not used as a store of team knowledge.
The source of truth for persistent knowledge is consolidated in `AGENTS.md` / `docs/` / skills / Issue comments / design docs.

### Supported agents

| Agent / surface | Serena policy |
|---|---|
| Codex CLI | Optional use only when started fresh from the worktree root |
| Codex App | Optional use only after an absolute-path activate + root check |
| Claude Code | Not used. The official Pyright LSP plugin may be used optionally |
| Claude Agent Teams / worktree-isolated subagent | Not used |
| Antigravity | Not used (out of scope until the root lifecycle is verified) |

Why Claude-based agents are excluded: when Claude Code switches worktrees mid-session (including `EnterWorktree`,
`git worktree add` during a session, and moving from the primary checkout into a worktree), it
does not send an MCP `roots` change notification, and Serena keeps holding the original active root
([serena#1496](https://github.com/oraios/serena/issues/1496)).
If a file with the same name exists in both checkouts, it can read and write the wrong checkout without any error.
For this reason Serena is not registered in Claude Code.

### Available features (Python + Pyright LSP backend)

- symbol search / symbol overview
- listing references
- jumping to declaration / definition
- implementations (depends on language server support)
- diagnostics
- symbol rename, replacing a symbol body, inserting before / after a symbol

**Type hierarchy, symbol / file / directory move, and inline refactoring are exclusive to the JetBrains backend
and are not available in this setup.**

### When to use `rg` / native tools vs. Serena

`rg` + native read/edit is the default; use Serena only when a semantic operation is needed.

| `rg` / native tools first | Use Serena |
|---|---|
| Searching literal strings, log messages, CLI options | Definition / references / implementations of a symbol |
| Markdown / YAML / TOML / JSON | Renames that do not catch identical strings |
| File inventory, small local changes | Understanding structure per class / function |
| Investigations where a regular expression is enough | Semantic refactors spanning several files |
| | Symbol-level insertion / replacement in large files |

The quality gate is `make check`, as before. Serena / LSP diagnostics are auxiliary and
are not the source of truth for judgment.

### Installation and version pin

Pin a stable version explicitly. Running GitHub `main` directly (`uvx --from git+...`) is not done,
for reasons of reproducibility, failure isolation, and supply chain.

```bash
uv tool install -p 3.13 'serena-agent==1.6.1'
```

When updating the version, check the CHANGELOG and the config schema diff, then
re-verify with the migration steps described below (back up → regenerate → re-index → root check). At that time,
also check the diff between the custom context `codex-kaji` (described below) and the new version's built-in `codex` context,
and follow any divergence in excluded_tools.

### Custom context `codex-kaji` (native-first alignment)

**Do not use the built-in `codex` context as is.** In v1.6.1,
[`contexts/codex.yml`](https://github.com/oraios/serena/blob/v1.6.1/src/serena/resources/config/contexts/codex.yml)
instructs the agent to "prefer Serena tools and avoid native reads of whole code files",
which contradicts this section's native-first policy (`rg` / native read-edit by default, Serena only for semantic operations).
`--add-mode no-memories` only excludes the memory / onboarding tools;
it does not override the context's tool-selection prompt.

Therefore, create a custom context whose tool-selection instruction is replaced with a native-first one in
`~/.serena/contexts/codex-kaji.yml`, and refer to it by name
(`--context` accepts a built-in context name or the path of a custom context YAML.
If `SERENA_HOME` is set, the location is `$SERENA_HOME/contexts/`).

```bash
# Create it by copying the template from the built-in codex, then replace the prompt with the content below
serena context create -n codex-kaji --from-internal codex
serena context edit codex-kaji
```

Content of `~/.serena/contexts/codex-kaji.yml`:

```yaml
description: kaji Codex context - native-first (derived from built-in codex)
prompt: |
  You are running in the Codex IDE assistant mode, where file operations, basic (line-based) edits and reads
  as well as shell commands are handled by your own, internal tools.
  Don't attempt to use any excluded tools; instead, rely on your own internal tools for basic file or shell operations.

  Default to your own native tools (ripgrep-based search, file reads and edits) for exploration and editing.
  Use Serena's tools only when the task requires semantic code operations, such as listing symbol
  references, safe renames, symbol-level overviews of large files, or multi-file semantic refactorings.
  Do not use Serena's tools for plain-text, config, or documentation searches.

excluded_tools:
  - create_text_file
  - read_file
  - execute_shell_command
  - replace_content
  - find_file
  - list_dir

tool_description_overrides: {}
```

Keep `excluded_tools` identical to the built-in `codex`. It excludes the Serena tools that duplicate Codex's built-in file / shell
operations, which is consistent with the native-first policy (only the prompt is replaced).

Codex configuration example:

```toml
[mcp_servers.serena]
startup_timeout_sec = 15
command = "serena"
args = [
  "start-mcp-server",
  "--project-from-cwd",
  "--context=codex-kaji",
  "--add-mode", "no-memories",
  "--open-web-dashboard", "false",
]

# Optional. To not send usage statistics
[mcp_servers.serena.env]
SERENA_USAGE_REPORTING = "false"
```

- **Memory / onboarding are disabled with the `no-memories` mode**. This is not to throw knowledge away but
  to consolidate it in the reviewable source of truth (the repository side)
- Hooks are **disabled by default**. Serena's reminder hook is designed to reduce `rg` / native reads and
  encourage Serena use, which conflicts with kaji's limited-use policy (optional use only for semantic tasks).
  If they are enabled in the future, re-verify the hook contract and the effect on
  tool selection with the Codex / Serena combination at that time

#### Re-verifying the startup instruction

After introducing the custom context, and after a version update, check the instruction that is actually injected:

```bash
serena print-system-prompt --context codex-kaji --only-instructions [worktree_root]
```

- The `Context description:` section contains the native-first wording above, and does not contain the built-in `codex`
  instructions "prioritize them" or "avoid reading entire source code files"
- The tool list on the MCP client side shows no file / shell tools (`read_file` / `execute_shell_command`, etc.) and
  no memory / onboarding tools (the effect of `excluded_tools` + `no-memories`)

> **Note**: When given an unregistered path, `print-system-prompt` has the side effects of registering the project and
> generating `.serena/project.yml`. Run it against a worktree after `project.yml` has been regenerated by the migration steps.
> Also, the general-purpose part at the start of the instruction ("You have semantic coding
> tools...") is efficiency guidance for when Serena tools are used; the default for tool selection is
> set by the native-first wording in the `Context description:` section.

### Root confirmation steps

The Serena server is a stateful stdio MCP server that holds exactly one active project.
**Before any symbol read/edit, always check that the active root matches the current worktree by absolute path.**
Checking only the project name (basename) is forbidden (the same basename can be used by several repositories / worktrees).

#### Codex CLI

1. Move to the root of the target worktree
2. Start a new Codex process from that root (reusing a session is forbidden)
3. Confirm Serena's active root before doing any symbol read/edit

#### Codex App

Because Codex App does not start a session from the project directory, do not trust the initial
detection by `--project-from-cwd`; confirm the root with the following steps.

1. At session start, activate the current workspace by **absolute path**
2. Get the active project path with `get_current_config`
3. Confirm that it matches the result of `git rev-parse --show-toplevel` **by absolute path**
4. Do not do any symbol read/edit unless they match

### Process / cache isolation per worktree

```text
worktree A ── Codex session A ── stdio Serena A ── project A / cache A
worktree B ── Codex session B ── stdio Serena B ── project B / cache B
```

- Start an independent stdio Serena process per worktree. A setup in which several sessions / worktrees
  share the same server and switch the active project is forbidden
- The language-server cache contains absolute paths, so **sharing, copying, or symlinking it between worktrees is forbidden**
  ([serena#1455](https://github.com/oraios/serena/issues/1455)). Re-index in each worktree

### Migrating an existing `.serena` (development version → stable version)

The `.serena/project.yml` generated by a development version (for example `1.6.2.dev0`) (`language_servers` format) is
not compatible with the stable v1.6.1 schema, which requires `languages`. Changing the startup arguments alone
cannot switch it over, so do a one-time local cleanup.

1. Move the existing `.serena/` out of the repository as a backup (for restoring. Do not push it to the repository)
2. Install the pinned stable version: `uv tool install -p 3.13 'serena-agent==1.6.1'`
3. Change the Codex configuration from `uvx --from git+...` to starting the pinned `serena` command
   (the configuration example above, including creating the custom context `codex-kaji`)
4. Regenerate `project.yml` with v1.6.1 and re-index. Run at the worktree root:

   ```bash
   serena project index [worktree_root] --language python
   ```

   If `project.yml` does not exist, it is generated automatically. Confirm that the generated `.serena/project.yml` is
   in the `languages: ["python"]` format
5. Do not carry over the cache generated by the development version. Run the same `serena project index` in each worktree
   as well to re-index
6. Do not restore the stale existing memory (only keep it in the backup location)
7. Confirm that `no-memories` is enabled
8. Confirm with `get_current_config` that the active project root matches the absolute path of the current worktree

### Ignore policy for `.serena/`

Serena officially recommends putting `.serena` under version control to share the project config / memories
([Serena and Git Worktrees](https://oraios.github.io/serena/02-usage/999_additional-usage.html#serena-and-git-worktrees)).
kaji, on the other hand, does not use Serena memory and treats Serena itself as an optional tool of the personal environment, so it
**deliberately deviates from the official recommendation and keeps the whole of `.serena/` ignored**.

### Measuring effectiveness (out of scope)

Actually measuring the cost-effectiveness of Serena LSP (A/B pilot) and deciding whether to continue are outside the scope of this doc and
are done in a follow-up Issue. For the experiment design requirements, see
§7 of the [Issue #78 revised policy comment](https://github.com/apokamo/kaji/issues/78#issuecomment-5093775746).

### References

- [Serena and Git Worktrees (official)](https://oraios.github.io/serena/02-usage/999_additional-usage.html#serena-and-git-worktrees)
- [serena#1496 (the active root is not rebound when Claude switches worktrees)](https://github.com/oraios/serena/issues/1496)
- [serena#1455 (the cache cannot be copied between worktrees)](https://github.com/oraios/serena/issues/1455)
- [Issue #78 revised policy comment (source of truth for how the decision was made)](https://github.com/apokamo/kaji/issues/78#issuecomment-5093775746)

## Operating rules

### Do

- Switch branches by moving between directories (`cd ../feature-xxx`)
- Run worktree management from the project root
- Set the upstream in each worktree (`git branch --set-upstream-to=origin/xxx`)

### Don't

- Do not use `git checkout` (move between directories instead)
- Do not run general git commands in the project root (for the Bare Repository pattern. In a regular repository this is not a problem)

## References

- [Official Git `git-worktree` manual](https://git-scm.com/docs/git-worktree)
- [How to use git worktree and in a clean way](https://morgan.cugerone.com/blog/how-to-use-git-worktree-and-in-a-clean-way/)
- [Bare Git Worktrees AGENTS.md](https://gist.github.com/ben-vargas/fd99be9bbce6d485c70442dd939f1a3d)
- [Git Worktree Best Practices and Tools](https://gist.github.com/ChristopherA/4643b2f5e024578606b9cd5d2e6815cc)
- [incident.io: Shipping faster with Claude Code and Git Worktrees](https://incident.io/blog/shipping-faster-with-claude-code-and-git-worktrees)
- [Parallel AI Coding with Git Worktrees](https://docs.agentinterviews.com/blog/parallel-ai-coding-with-gitworktrees/)
