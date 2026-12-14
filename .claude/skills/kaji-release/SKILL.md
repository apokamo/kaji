---
description: Runs the kaji release work (version bump / CHANGELOG / tag / GitHub Release page) and hands off to the PyPI publish workflow.
name: kaji-release
---

# Release

A skill that runs a kaji release on the maintainer's machine.
It goes through version bump → CHANGELOG → tag → GitHub Release page creation, with user approval at each step.
PyPI publish runs after the GitHub Release is published: `.github/workflows/publish-pypi.yml` runs it with
GitHub Actions + PyPI Trusted Publisher.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | This skill |
|--------|-----------|
| Cutting a kaji release (version bump + tag + Release page) | ✅ Required |
| Dry run (check everything up to just before push / Release page creation) | ✅ `--dry-run` path |
| PyPI publish | ✅ After the GitHub Release is published, hand off to `publish-pypi.yml` |
| Re-enabling `.github/workflows/release-please.yml` | ❌ Out of scope (this skill assumes it is run on the maintainer's machine) |

## Input

```
/kaji-release            # Normal run (goes through push and Release page creation)
/kaji-release --dry-run  # Updates only the local state (skips push / gh release create)
```

Start it without arguments; the skill reads the git / pyproject state and decides.

## Prerequisites

- Where to run: run it in the **main worktree** of kaji itself (no release branch; the practice is to update main directly)
- Use the **`gh`** CLI (GitHub operation)
- There is one git remote that points to GitHub. Step 1 extracts it dynamically from the URLs in `git remote -v`. It is assumed to be a remote name consistent with the `provider.github.git_remote` value in `.kaji/config.toml`
- The maintainer has permission to `git push` to the resolved GitHub remote
- An environment where `uv` / `make check` run (kaji development environment set up)
- For PyPI publish, the GitHub environment `pypi` exists and has an approval rule
- On PyPI, the Trusted Publisher for project `kaji` (the Pending Trusted Publisher the first time) is set up
  - owner: `apokamo`
  - repository: `kaji`
  - workflow filename: `publish-pypi.yml`
  - environment: `pypi`

> **Note**: For now the skill resolves the remote only by grepping the URLs in `git remote -v`, and does not read `provider.github.git_remote` in `.kaji/config.toml` directly. Changing only the config value does not change the behavior. A CLI such as `kaji config git-remote` could be added in the future.

## Procedure

### Step 1: Pre-flight check

Check the following in order. Stop as soon as one fails, and show the user how to recover.

```bash
# 1-0. Resolve the GitHub remote name
#      Dynamically extract from `git remote -v` the push remote whose URL contains github.com.
#      It is assumed to be a remote name consistent with the `provider.github.git_remote`
#      value in `.kaji/config.toml` (the skill does not read the config directly).
GITHUB_REMOTE=$(git remote -v | grep -m 1 'github\.com.*(push)' | cut -f1)
# If none is found above, fall back to `origin` when it points to GitHub
if [ -z "$GITHUB_REMOTE" ]; then
    if git remote get-url origin 2>/dev/null | grep -q github; then
        GITHUB_REMOTE=origin
    else
        echo "ABORT: no git remote pointing to github.com found"
        exit 1
    fi
fi
echo "Resolved GitHub remote: $GITHUB_REMOTE"

# 1-1. main checkout state
git rev-parse --abbrev-ref HEAD   # → must be "main"

# 1-2. working tree clean
git status --porcelain            # → must be empty

# 1-3. in sync with upstream
git fetch "$GITHUB_REMOTE"
git rev-list --left-right --count "$GITHUB_REMOTE/main"...HEAD
# → must be "0\t0" (both ahead and behind are 0)

# 1-4. Check again that the resolved remote points to GitHub
git remote get-url "$GITHUB_REMOTE"   # → must contain github.*

# 1-5. gh CLI is authenticated
gh auth status                        # → shows "Logged in"
```

**Examples of guidance on failure**:

- No GitHub remote found → show the user `provider.github.git_remote` in `.kaji/config.toml` and the `git remote -v` output, and discuss how to add one (`git remote add origin <github-url>`)
- Not on main → `git checkout main && git pull --ff-only "$GITHUB_REMOTE" main`
- Dirty tree → ask the user to commit / stash (the skill touches nothing)
- behind → `git pull --ff-only "$GITHUB_REMOTE" main`
- ahead → tell the user there are unpushed commits, and confirm whether they should be in the release
- Remote mismatch → ask the user whether another remote (`upstream` etc.) should be used

### Step 2: Propose the next version

```bash
# Get the latest tag
LAST_TAG=$(git describe --tags --abbrev=0)

# Get the commits since the tag (including merge commits / full messages)
git log "${LAST_TAG}..HEAD" --pretty=format:'%H%n%B%n---END---'
```

Classify the commit list by Conventional Commits and decide the bump type with the rules below.

| Detected | bump |
|----------|------|
| A `BREAKING CHANGE:` line in the commit message body / footer / the `<type>!:` form | major |
| One or more `feat:` / `feat(...)` | minor |
| Only `fix:` / `fix(...)` / others (`docs:` / `chore:` / `refactor:` / `test:`) | patch |
| 0 commits (no changes since the tag) | **ABORT** — there are no changes to release |

Always show the user the basis of the decision (which commits decided major / minor).

**Wait for user approval**: print the proposed version (for example `v0.9.1 → v0.10.0`) and the basis, and wait for user approval.
If the user wants a different version, use it (in early operation, approval is always required to guard against misreading Conventional Commits).

**Extra check that a release is needed**: when the candidate commits are only `docs:` / `test:` / `chore:` and contain no `feat:` / `fix:` / BREAKING CHANGE at all, they are a patch bump candidate, but such a release makes consumers update their lockfiles for nothing and tends to be redundant in SemVer terms. At the Step 2 user approval, ask explicitly "This bump candidate is docs/test/chore only. Do you really want to release?", and let the user decide to skip or continue the release.

### Step 3: Generate the CHANGELOG

Create the entry for the new version based on the `## [Unreleased]` section of `CHANGELOG.md`.

```markdown
## [X.Y.Z] - YYYY-MM-DD

### BREAKING CHANGE
- **Broken contract**: what stops working, and what it relied on
  - **How to check whether you are affected**: a way for a downstream repo to check whether it is affected (ideally one command such as grep)
  - **How to migrate**: say that re-copying is enough if not customized. For customized repos, explain the contract change and refer to the upstream commit / PR

### Added
- feat: ... entries

### Fixed
- fix: ... entries

### Changed / Docs / Internal
- Other (docs / refactor / chore / test) entries
```

**The 3 elements of a BREAKING entry (ADR 008 decision 2, required)**: every item written under `### BREAKING CHANGE`
must contain the 3 elements **broken contract / how to check whether you are affected / how to migrate**. kaji
provides no backward compatibility layer (ADR 008), so communicating breaking changes is the job of the release notes,
and these 3 elements are the only migration guide for downstream repos. Do not go on with the release while a BREAKING
entry lacks any of the 3 elements (see:
[`docs/adr/008-no-backward-compat-layer.md`](../../../docs/adr/008-no-backward-compat-layer.md) /
[`docs/dev/shared_skill_rules.md` § Backward compatibility (shared)](../../../docs/dev/shared_skill_rules.md#backward-compatibility-shared)).

How to proceed:

1. Move the existing text under `## [Unreleased]` into the new version section
2. If anything is missing (commits not written under Unreleased), add summaries from the commit messages
3. If `### BREAKING CHANGE` has items, check that each item has the 3 elements (broken contract / how to check whether you are affected / how to migrate), and fill in what is missing
4. Update the comparison links at the end (if they exist)
5. **Show the user the diff** of `CHANGELOG.md` and wait for approval

**Wait for user approval**: if the user wants the wording changed, edit again → show again.

### Step 4: Version bump

```bash
# 4-1. Edit the version in pyproject.toml (rewrite only one place, with the Edit tool)
#      version = "X.Y.Z"

# 4-2. Sync the lockfile
uv lock

# 4-3. Quality check
source .venv/bin/activate && make check
```

If `make check` fails, **stop without going on to Step 5**. Show the cause to the user and discuss how to fix it.

#### When the fix needs a code change

When fixing the failure needs a change to code or tests (not only to `CHANGELOG.md`, `pyproject.toml` or
`uv.lock` of this release), fix it **inside the release through a fix PR**, and continue the release after the PR
is reviewed and merged. Do not commit the fix to main, and do not merge a branch into main locally without a PR.
The direct push of the release commit in Step 6 does not change.

On the `--dry-run` path, do not take this route: stop at this point and show the user the failing tests and
that the fix needs a code change. No commit or tag exists yet, so the only state left is the uncommitted release
changes. Do not create the Issue, push, create a PR or merge from the dry run. Starting the fix work needs a separate, explicit instruction from the user (for example a normal
`/kaji-release` run, or the user starting the fix Issue themselves).

1. Leave the release changes (`CHANGELOG.md`, `pyproject.toml`, `uv.lock`) uncommitted in the main checkout
2. Record the failure in a new Issue (`/kaji-issue-create`): the failing tests and their output, the release
   version, and that it was found in this Step 4. This Issue is where the fix is recorded. Below, `<fix Issue>`
   is the number of this Issue (not the PR number); every skill and workflow below takes it
3. Run the fix Issue through an existing dev workflow up to just before close, so that the reviews the PR review
   relies on (a design document, or a dev-small review PASS) exist:
   - standard dev: `kaji run .kaji/wf/official/dev.yaml <fix Issue> --before close`
   - dev-small, only when the fix meets the
     [dev-small applicability conditions](../../../docs/dev/workflow_guide.md) and the user chose it explicitly:
     `kaji run .kaji/wf/custom/dev/dev-small.yaml <fix Issue> --before close`

   The workflow covers the worktree, the implementation and its review, the `commit` gate, the PR (`/kaji-i-pr`)
   and the PR review (`review-poll`, falling back to `/kaji-review <fix Issue>`; findings go through
   `/kaji-pr-fix <fix Issue>` → `/kaji-pr-verify <fix Issue>`). If it stops with ABORT, stop the release and
   discuss it with the user
4. Before merging, check the failing tests with the release changes applied in the fix worktree, then remove them
   again so that the worktree is clean:
   `git -C <main checkout> diff -- CHANGELOG.md pyproject.toml uv.lock | git apply` →
   run the tests → `git -C <main checkout> diff -- CHANGELOG.md pyproject.toml uv.lock | git apply -R`.
   If they still fail, do not merge; stop and discuss it with the user
5. Merge it with `--no-ff` (`/kaji-issue-close <fix Issue>`)
6. In the main checkout, take in the merge with the release changes still uncommitted:
   `git fetch "$GITHUB_REMOTE" && git merge --ff-only "$GITHUB_REMOTE/main"`.
   If the merge touched the release files and git refuses, stop and discuss it with the user
7. The merged commit is part of this release. If it needs a CHANGELOG entry, add it to the version section;
   if it is a `feat` / `fix` / BREAKING change, check the Step 2 bump again. Show the user the changed
   `CHANGELOG.md` diff and wait for approval again
8. Run Step 4 again from `uv lock`, and go on to Step 5 only after `make check` passes

### Step 5: Commit and tag

```bash
# 5-1. Staging
git add pyproject.toml uv.lock CHANGELOG.md

# 5-2. Release commit
git commit -m "chore(release): vX.Y.Z"

# 5-3. Tag (annotated tag recommended)
git tag -a vX.Y.Z -m "Release vX.Y.Z"
```

On the `--dry-run` path, stop here and give the **dry-run wrap-up** described later.

### Step 6: Push

**Atomic push** main and the tag to the `$GITHUB_REMOTE` resolved in Step 1.

```bash
# Push main and the tag in one transaction (if either fails, both are rejected)
git push --atomic "$GITHUB_REMOTE" main vX.Y.Z
```

`--atomic` prevents a **half-done state where only one of them reaches the remote**, such as main pushed / tag push failed.

When the push fails:

- `non-fast-forward` → someone else pushed and main has moved on. Because of `--atomic`, the tag is not left on the remote either. **Force push is forbidden**. Stop, share the situation with the user → if needed, rerun from Step 1 (roll back the commit and tag locally first, see below)
- Rejected for a tag reason (a tag with the same name already exists, etc.) → because the push is atomic, main has not reached the remote either. Delete the local tag with `git tag -d vX.Y.Z`, find the cause, then retry

### Step 7: Create the GitHub Release page

In the published notes, build a per-repository state table from the managed starters table of the
[starter sync runbook](../../../docs/operations/release/starter-sync-runbook.md), and initialize every row to `PENDING`. Each row
moves to `PASS` or `N/A` on its own; there is no single aggregated status.

```markdown
## Starter repositories

| repository | status | tracking Issue | starter Release / N/A reason |
|---|---|---|---|
| apokamo/kaji-starter-python | PENDING | - | - |
| apokamo/kaji-starter-typescript | PENDING | - | - |
```

```bash
# Extract the matching CHANGELOG section and pass it to --notes
gh release create vX.Y.Z \
  --title "vX.Y.Z" \
  --notes "<body of the [X.Y.Z] section of CHANGELOG.md>"
```

When done, get the URL with `gh release view vX.Y.Z` and show it to the user.

The GitHub Release `published` event starts `.github/workflows/publish-pypi.yml`.
After approval in the GitHub environment `pypi`, the workflow runs `uv publish` with Trusted Publisher.
In normal operation, do not store a PyPI API token on the local machine, in `.pypirc`, or in GitHub Secrets.

### Step 7.5: Check the PyPI publish workflow

Do not run this step with `--dry-run`.

```bash
gh run list --workflow publish-pypi.yml --limit 3
```

What to check:

- The workflow started for the target release / tag
- It is waiting for `pypi` environment approval, or running after approval
- `Build distributions` / `Check package metadata` / `Smoke test wheel entry point` / `Publish to PyPI` have not failed

On failure, check that the settings of the PyPI project / Pending Trusted Publisher / GitHub environment `pypi` match
the workflow. In particular, the workflow filename must be `publish-pypi.yml`.

### Step 8: Completion report

Show the user the following and finish:

- The assigned version and the tag URL
- The GitHub Release page URL
- The state or URL of the PyPI publish workflow
- Install check after PyPI publication: run `uvx kaji@X.Y.Z --version` and confirm the output is `kaji X.Y.Z`
  (this does not depend on an existing kaji install. If the version is not found right after publication because of the index cache,
  check again with `uvx --refresh kaji@X.Y.Z --version`. Do not use `uv tool install kaji` for the check: in an environment where kaji is already installed
  it succeeds while keeping the old version)
- One sentence telling consumers to run `uv lock --upgrade-package kaji` (for dependency consumers such as kamo2)

For each managed starter, reflect the published version as a follow-up task in the tracking Issue.
To keep it to one Issue per open period, always go through the decision of `kaji starter tracking-plan`
before creating a new Issue on the starter side
([starter sync runbook](../../../docs/operations/release/starter-sync-runbook.md)):

Pass the observation in a shell variable, not through a file (a shared temporary file can collide with other work running at the same time).
Variables do not survive across Bash calls, so run the next block in a single Bash call:

```bash
# Pass all open Issues with the starter-sync label (including those for other starters) as the observation
OPEN_TRACKING_JSON=$(kaji issue list --label starter-sync --state open --json number,body \
  | jq '[.[] | {issue_id: .number, body: .body}]')

kaji starter tracking-plan <<EOF
{
  "starter_repo": "apokamo/kaji-starter-python",
  "new_target": "vX.Y.Z",
  "open_tracking_issues": ${OPEN_TRACKING_JSON},
  "selected_issue_id": null
}
EOF
```

If the managed starter checkout differs from the default local path in
[the Tracking Issue table](../../../docs/operations/release/starter-sync-runbook.md#managed-starters),
pass its absolute path as `starter_path`
(it goes as is into the body of a newly created tracking Issue. When omitted, it is not written to the body = the default path).

What to do for each `decision`:

| decision | Action |
|---|---|
| `CREATE` | Create a new Issue with `next_body`, adding `required_labels` (`starter-sync`), and put the Issue URL in the `tracking Issue` column of the GitHub Release state table |
| `APPEND` | Update the body of the existing Issue (`issue_id`) to `next_body` (do not create a new Issue). The `tracking Issue` column of the state table keeps the existing Issue URL |
| `IDEMPOTENT` | Do not change the body (this can happen when release-plan is rerun for the same version, or on retry) |
| `ABORT` | Stop and show `reason` to the user. If several open Issues were found, a person specifies which one to use as `selected_issue_id` and reruns. Keep the state table at `PENDING`, and do not roll back the kaji release itself |

After creating or updating the tracking Issue, point the user to `/kaji-update-starter <tracking_issue_id>`.

Updating, reviewing, and publishing a starter are a transaction separate from the kaji release itself.
Even if a starter is `PENDING` or fails, do not roll back the published kaji tag / GitHub Release / PyPI.

## Dry-run path (`--dry-run`)

Run Step 1 → 5, and **skip** Step 6 (push), Step 7 (Release page), and Step 7.5 (PyPI publish workflow check).
A dry run does not push the tag or create the GitHub Release, so the PyPI publish workflow does not start either.
If Step 4 finds a failure whose fix needs a code change, the dry run stops there and does not take the fix PR
route (see "When the fix needs a code change" in Step 4).

At the end of a dry run, the skill must always show:

1. **The commit and tag created**: the key points of `git show vX.Y.Z --stat`
2. **Rollback steps** (dry run only. Not used on the real path):

   > ⚠️ The following includes `git reset --hard`, a destructive operation. The skill must not run it automatically (see also § Guardrails).
   > **Always get the user's explicit approval before running it**. The block is not meant to be pasted and run all at once.

   ```bash
   git tag -d vX.Y.Z
   git reset --hard HEAD~1   # discard the release commit (destructive: only after user approval)
   # After checking the changes to CHANGELOG.md / pyproject.toml / uv.lock, restore them with git restore if needed
   ```
3. **How to go on to the real run**:
   - If the dry-run result has no problems, run `git push --atomic "$GITHUB_REMOTE" main vX.Y.Z` by hand → run Step 7 by hand,
   - or roll back and rerun with `/kaji-release` (without dry run)

## Rollback steps on failure (shared)

The failure → recovery flow for each step is gathered below.

### Failure in the middle of Step 5 (commit/tag)

```bash
# When the commit failed before the tag was created
git restore --staged pyproject.toml uv.lock CHANGELOG.md
git restore pyproject.toml uv.lock CHANGELOG.md

# When the commit succeeded but tagging failed
git tag -d vX.Y.Z   # does not exist if it failed
git reset --hard HEAD~1
```

### The remote rejects the push in Step 6

Because `git push --atomic` is used, on reject **neither main nor the tag has reached the remote**. Only the local side needs to be rolled back.

```bash
# Check the situation
git fetch "$GITHUB_REMOTE"
git log --oneline "$GITHUB_REMOTE/main"..HEAD       # check your local commits
git log --oneline HEAD.."$GITHUB_REMOTE/main"       # check other people's commits

# When other people's commits need to be taken in (force push is forbidden):
# 1. Delete the tag for now
git tag -d vX.Y.Z
# 2. Roll back the release commit for now
git reset --hard "$GITHUB_REMOTE/main"
# 3. Bring main up to date, then rerun /kaji-release
git pull --ff-only "$GITHUB_REMOTE" main
```

> **Never do this**: `git push --force "$GITHUB_REMOTE" main` / `git push --force "$GITHUB_REMOTE" vX.Y.Z`.
> Overwriting a tag with a push (`--force`) breaks the consistency of consumers' lockfiles / caches. Tags are treated as immutable.

### Steps up to 6 succeeded and Step 7 (Release page) failed

The tag and the main commit are already pushed. **Do not roll back; retry only the Release page**:

```bash
gh release view vX.Y.Z 2>/dev/null || \
  gh release create vX.Y.Z --title "vX.Y.Z" --notes "<body>"
```

If it still cannot be created, offer the user the option of creating the Release page by hand in the GitHub UI.

### The PyPI publish workflow fails in Step 7.5

The main commit / tag / GitHub Release already exist, so do not roll back the release commit.
Check the following, then rerun the failed workflow in the GitHub UI:

- The workflow filename of the PyPI Pending Trusted Publisher or the project Trusted Publisher is `publish-pypi.yml`
- The owner / repository / environment of the PyPI Trusted Publisher are `apokamo` / `kaji` / `pypi`
- The GitHub environment `pypi` exists and its approval rule is as intended
- The workflow job has `permissions.id-token: write`
- If `uvx twine check --strict dist/*` fails, fix the README / metadata and publish again in the next patch release

A local `uv publish` with a PyPI API token is an emergency fallback only. Even then, do not leave the token
in `.pypirc`, shell history, Issue comments, docs, or files in the repo.

### The starter post-release handoff fails

The kaji tag / GitHub Release / PyPI are already published, so do not roll back. Keep the target row of the GitHub Release
at `PENDING`, and rerun `kaji starter tracking-plan` with the same observation (`CREATE` / `APPEND` are
recomputed deterministically from the input, so retrying is idempotent). If only the state table link update failed, retry only
that update. Specific recovery for a starter follows the
[starter sync runbook](../../../docs/operations/release/starter-sync-runbook.md).

### Withdrawing a release that is already pushed (emergency)

As a rule, do not withdraw. To withdraw, record the decision in a separate issue, and do the following with the user's explicit consent:

```bash
# Delete the tag from the remote
git push "$GITHUB_REMOTE" --delete vX.Y.Z
# Delete the Release page
gh release delete vX.Y.Z
# If needed, put a revert commit on main (no force push)
git revert <release-commit-sha>
git push "$GITHUB_REMOTE" main
```

## Guardrails

- Do not start on any branch other than main (rejected in Step 1)
- Do not create a commit while the working tree is dirty
- Never run `git push --force` / a force push of a tag from the skill
- Do not go on to Step 5 or later without `make check` passing
- Do not put a code fix on main without a reviewed PR during a release (Step 4 § When the fix needs a code change)
- Do not skip the user approval points (Step 2 version / Step 3 CHANGELOG) on your own
- On failure, stop and guide the user (no automatic retry / automatic rollback; the skill may run the commit/tag rollback after user approval)

## Output (verdict)

```text
---VERDICT---
status: PASS | ABORT
reason: |
  The release was completed (or the dry run was completed)
evidence: |
  - Assigned version: vX.Y.Z
  - commit sha: ...
  - tag URL / Release page URL (real path only)
  - For a dry run: the created commit/tag and the rollback steps were shown
suggestion: |
  Tell consumers to run `uv lock --upgrade-package kaji` (real path only)
---END_VERDICT---
```

Cases that return `ABORT`:

- The Step 1 pre-flight check is hard to repair (remote mismatch / cannot authenticate, etc.)
- In Step 2, there are 0 commits to release
- In Step 4, `make check` fails and the user puts the fix on hold
- In Step 6, the push keeps being rejected and finding the cause goes beyond the release skill's job
