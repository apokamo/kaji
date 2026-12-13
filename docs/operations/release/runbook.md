# Release Runbook (`/kaji-release` skill)

[日本語版](runbook.ja.md)

The release operations runbook for kaji. It covers the local run by the maintainer with the `/kaji-release` skill and
the PyPI publish flow through GitHub Actions + PyPI Trusted Publisher.

- **Audience**: the person in charge of the release (maintainer)
- **Prerequisites**: the kaji development environment is set up (`uv sync` / `.venv` can be activated). The `gh` CLI is authenticated (`gh auth status`)
- **Policy**: the maintainer starts the `/kaji-release` skill locally to create the version / tag / GitHub Release, and hands the PyPI publish over to `publish-pypi.yml`

## Release flow overview

```
[Day to day]
Merge releasable PRs into main
  * Follow Conventional Commits strictly (feat: -> minor, fix: -> patch, BREAKING CHANGE -> major)

[At release time]
The maintainer starts `/kaji-release` in the main worktree
    ↓
The skill runs pre-flight check -> version proposal -> CHANGELOG -> version bump -> make check
    ↓ user approval
The skill runs commit + tag -> push (main / tag) -> gh release create
    ↓
GitHub Actions `publish-pypi.yml` starts on the release published event
    ↓
GitHub environment `pypi` approval
    ↓
Published to PyPI with Trusted Publisher + uv publish
    ↓
Each managed starter row of the GitHub Release is tracked as PENDING
    ↓
tracking-plan reflects the follow-up task in the tracking Issue (new, or APPEND to the one Issue per open period)
    ↓
update -> review in a separate session -> starter snapshot release / N/A -> task-plan updates the status table and decides on close
    ↓
Consumers (kamo2 etc.) get the new version with `uv lock --upgrade-package kaji`
```

## Operations for the person in charge of the release

```bash
# Start the skill in the main worktree
cd /path/to/kaji  # main worktree (not a feature branch)
# The skill resolves the name of the remote that points to GitHub dynamically in Step 1 from the `git remote -v` URLs
# (usually `origin`. It must be a remote name consistent with the
#  `provider.github.git_remote` value in `.kaji/config.toml`)
git checkout main && git pull --ff-only "$GITHUB_REMOTE" main

# Normal run
/kaji-release

# dry-run (checks everything up to just before push and Release page creation)
/kaji-release --dry-run
```

The skill guides through the following:

1. pre-flight check (GitHub remote resolution / main / clean / sync / gh authentication)
2. Interpret the commits since the latest tag as Conventional Commits -> propose the next version (**user approval**)
3. Turn `[Unreleased]` in CHANGELOG.md into the new version section (**user approval**)
4. Rewrite the version in `pyproject.toml` -> `uv lock` -> `make check`
5. Commit with `chore(release): vX.Y.Z` + annotated tag
6. `git push --atomic "$GITHUB_REMOTE" main vX.Y.Z` (push main and the tag in one transaction)
7. `gh release create vX.Y.Z --notes "<CHANGELOG excerpt>"`
8. Confirm that GitHub Actions `publish-pypi.yml` started and the `pypi` environment approval
9. After the PyPI publish, run `uvx kaji@X.Y.Z --version` with the published version specified and confirm that the output is
   `kaji X.Y.Z` (this does not depend on an existing kaji installation. If the version cannot be found right after the
   publish because of index caching, check again with `uvx --refresh kaji@X.Y.Z --version`). Do not use
   `uv tool install kaji` for the check, because in an environment where it is already installed it succeeds while keeping the old version
10. For each managed starter, run `kaji starter tracking-plan`; if there is no unfinished open tracking Issue,
    create a new one (`CREATE`), otherwise add the follow-up task to the same Issue (`APPEND`), link it from the Release
    status table, and hand off to `/kaji-update-starter <tracking_issue_id>` (if several unfinished Issues are
    found, it returns `ABORT`; a human specifies one explicitly and then reruns it)

For details, see [`.claude/skills/kaji-release/SKILL.md`](../../../.claude/skills/kaji-release/SKILL.md).
The source of truth for starter follow-up, independent review, and snapshot publishing is the
[Managed Starter Sync Runbook](starter-sync-runbook.md).

## Version-managed files

| File | Purpose | Updated by |
|---------|------|----------|
| `pyproject.toml` | Python package version (**source of truth**) | Rewritten by the `/kaji-release` skill after user approval |
| `CHANGELOG.md` | Release notes | Appended by the `/kaji-release` skill after user approval |
| `uv.lock` | Python dependency lockfile | Synced by the `/kaji-release` skill with `uv lock` |
| git tag `vX.Y.Z` | release marker | The `/kaji-release` skill creates an annotated tag |
| GitHub Release page | Distribution point for consumers | Published by the `/kaji-release` skill with `gh release create` |
| `.github/workflows/publish-pypi.yml` | PyPI publish workflow | Started by the GitHub Release published event |
| PyPI project `kaji` | PyPI distribution point | Published with `uv publish` through Trusted Publisher |

> **Note**: There is no `__version__` in `kaji_harness/__init__.py`. `kaji --version` reads the value in `pyproject.toml` through `importlib.metadata.version("kaji")`. Manual editing is not recommended.

## Conventional Commits and version decision

The skill interprets the commits from the latest tag (`git describe --tags --abbrev=0`) to HEAD.

| Detection condition | bump |
|---------|------|
| `BREAKING CHANGE:` in a commit body, or the `<type>!:` form | major |
| Contains at least one `feat:` / `feat(...)` | minor |
| Only `fix:` / `docs:` / `chore:` / `refactor:` / `test:` etc. | patch |
| 0 commits | ABORT (nothing to release) |

The skill shows the user the basis for the decision (which commit is decisive), and the final decision is made by user approval. Commits that violate Conventional Commits are excluded from the decision, so enforce the commit message convention when merging to main.

> **Checking whether a release is needed**: when the candidate commits are only `docs:` / `test:` / `chore:` (with no `feat:` / `fix:` / BREAKING CHANGE), a patch bump is redundant in SemVer terms and makes consumers update their lockfiles for no reason. At the user approval in Step 2, the skill explicitly asks "do you really want to release?". If you skip the release, the preferred practice is to choose ABORT and wait for the next `feat:` / `fix:`.

## Dry-run procedure

When you want to check the behavior locally before the real push:

```bash
/kaji-release --dry-run
```

The skill runs Steps 1-5 and **skips** Step 6 (push), Step 7 (Release page), and the PyPI publish workflow check.
A dry-run does not push the tag or create the GitHub Release, so the PyPI publish workflow does not start either.
At the end, the skill shows the following:

- How to check the created commit and tag (`git show vX.Y.Z --stat`)
- The rollback procedure (dry-run only. Not used on the real path)
- How to proceed to the real run (if the dry-run result has no problems, push by hand, or roll back and rerun `/kaji-release`)

## Checking the bundled assets before a release

The wheel and sdist ship the official workflows, skills, agent definitions, kaji documents, and the
initialization-only profile template selected by `kaji_harness/distribution/allowlist.toml` (Issue #670).
Before the release commit, run:

```bash
make verify-packaging
```

It builds an sdist, a wheel from the source tree, and a wheel from the sdist in a temporary directory, installs each
into its own temporary venv, and checks with `scripts/verify_bundle.py` that all three return the same assets as
`plan_bundle(<repo root>)`. The PyPI publish workflow runs the same script on `dist/` after `uv build --no-sources`,
so a mismatch stops the publish. Details: [distribution.md](../../dev/distribution.md).

## Emergency manual fallback

The manual procedure for when the `/kaji-release` skill cannot be used (the claude harness does not start, etc.). **Not used in normal operation**.

Check the name of the remote that points to GitHub with `git remote -v` beforehand (usually `origin`). The following assumes the resolved remote name is in `$GITHUB_REMOTE`.

```bash
# 0. Identify the GitHub remote (usually GITHUB_REMOTE=origin)
GITHUB_REMOTE=$(git remote -v | awk '/github\.com.*\(push\)/{print $1; exit}')

# 1. Update main to the latest
git checkout main && git pull --ff-only "$GITHUB_REMOTE" main

# 2. Edit CHANGELOG.md and the version in pyproject.toml by hand
#    Turn [Unreleased] into [X.Y.Z] - YYYY-MM-DD

# 3. Sync the lockfile + quality check
uv lock
source .venv/bin/activate && make check

# 4. commit + tag
git add pyproject.toml uv.lock CHANGELOG.md
git commit -m "chore(release): vX.Y.Z"
git tag -a vX.Y.Z -m "Release vX.Y.Z"

# 5. push (force push forbidden / push main and the tag atomically)
git push --atomic "$GITHUB_REMOTE" main vX.Y.Z

# 6. GitHub Release page
gh release create vX.Y.Z --title "vX.Y.Z" --notes "<CHANGELOG excerpt>"

# 7. Check the PyPI publish workflow
gh run list --workflow publish-pypi.yml --limit 3
```

> **Strictly forbidden**: `git push --force "$GITHUB_REMOTE" main` / force pushing a tag. Overwriting a tag breaks consumers' lockfiles.

## PyPI publish setup

Before the first PyPI publish, the maintainer sets up the following.

### PyPI account

- Complete email verification for the PyPI account `apokamo`
- Enable 2FA
- Generate recovery codes and store them in a safe place
- Unify the display name of the account profile to `apokamo`

### GitHub environment

In the GitHub repository settings, create the environment `pypi` and set an approval rule.
This keeps the package from being published right after the GitHub Release is created, so the maintainer's approval can come in between.

### PyPI Trusted Publisher

For the first publish, when the PyPI project `kaji` does not exist yet, create a Pending Trusted Publisher from the PyPI account settings.
The values must match the workflow exactly.

| Item | Value |
|------|-----|
| project name | `kaji` |
| owner | `apokamo` |
| repository | `kaji` |
| workflow filename | `publish-pypi.yml` |
| environment | `pypi` |

A Pending Trusted Publisher does not reserve the project name, so after setting it up, proceed to the first release / publish promptly.
After the first publish, it is managed as the Trusted Publisher setting of the project `kaji`.

Normal operation does not use a PyPI API token. `uv publish` with an API token is an emergency fallback only, and
the token must not be left in `.pypirc`, shell history, Issue comments, docs, or files in the repo.

## Troubleshooting

| Symptom | Action |
|------|------|
| `/kaji-release` stops at Step 1 (not on main) | Run `git checkout main && git pull --ff-only "$GITHUB_REMOTE" main` and rerun (`GITHUB_REMOTE` is the remote name the skill resolves dynamically in Step 1) |
| `/kaji-release` stops at Step 1 (GitHub remote not found) | Check `provider.github.git_remote` in `.kaji/config.toml` (for the specification, see the [configuration reference](../../reference/configuration.md#providergithub)) and the `git remote -v` output, and if needed add the remote with `git remote add origin <github-url>` |
| Working tree dirty at Step 1 | Move the changes aside to another branch / stash and rerun (the skill performs no destructive operations at all) |
| ABORT at Step 2 with 0 commits | There are no changes to release since the previous tag. Wait for merges |
| `make check` fails at Step 4 | Stop the release, land a fix commit on main, and rerun |
| `non-fast-forward` rejection at Step 6 | main has advanced because of someone else's push. Because of `--atomic`, the tag is not left on the remote either. Stop `/kaji-release` once -> roll back the tag/commit -> `git pull --ff-only` -> rerun `/kaji-release` (force push is forbidden) |
| Rejected at Step 6 because of a tag name collision / permission denied | Because of `--atomic`, main is not reflected on the remote either. Delete the local tag with `git tag -d vX.Y.Z`, check the cause, and retry |
| `gh release create` fails at Step 7 | The tag is already pushed, so do not roll back. Retry `gh release create`, or create the Release page manually from the GitHub UI |
| `publish-pypi.yml` does not start | Check that the GitHub Release is in the `published` state and that the workflow filename is `.github/workflows/publish-pypi.yml` |
| PyPI publish fails with an OIDC / Trusted Publisher error | Check that the owner / repository / workflow filename / environment on the PyPI side match the workflow. In particular, the workflow filename is `publish-pypi.yml` |
| `twine check --strict dist/*` fails | Fix the README render / metadata and publish again in the next patch release |
| Consumers cannot get the new version | After the PyPI publish, tell consumers to run `uv lock --upgrade-package kaji` |

## Related

- The skill itself: [`.claude/skills/kaji-release/SKILL.md`](../../../.claude/skills/kaji-release/SKILL.md)
- Starter follow-up operations: [Managed Starter Sync Runbook](starter-sync-runbook.md)
