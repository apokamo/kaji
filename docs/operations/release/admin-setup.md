# Release-Please Admin Initial Setup Procedure (historical)

[日本語版](admin-setup.ja.md)

> **⚠️ Current status: not in operation (historical)**
>
> kaji's release operation has moved to a **`/kaji-release` skill-based process (CI-independent / run locally by the maintainer)**. The GitHub release-please flow this document covers is **not currently used**.
>
> **`.github/workflows/release-please.yml` / `release-please-lock.yml` / `.github/release-please-config.json` / `.release-please-manifest.json` were deleted in #195**. This document is kept as reference material in case release-please-based operation is resumed in the future.
>
> - Current release operation: [`runbook.md`](./runbook.md) (`/kaji-release` skill-based) and [`.claude/skills/kaji-release/SKILL.md`](../../../.claude/skills/kaji-release/SKILL.md)
> - Role of this document: reference material in case release-please-based operation is resumed in the future / historical background
>
> The steps below are kept **exactly as the release-please operating procedure of that time**, and the references to old sections in `runbook.md` (regular release operation / pre-first-release checklist, etc.) do not exist in the current runbook. Read them with that in mind and interpret accordingly.

This document covers the **one-time GitHub-side initial setup** needed to get Release-Please running.

- **Performed by**: a holder of the Admin role on `apokamo/kaji`
- **Prerequisite**: logged in with the `gh` CLI (check with `gh auth status`)
- **Basis**: design document `draft/design/issue-153-release-please.md`, the official Release-Please README [token / permissions requirements](https://github.com/googleapis/release-please-action#github-credentials)

## Overview

1. Issue `RELEASE_PLEASE_TOKEN` (GitHub App recommended / fine-grained PAT as an interim option)
2. Register it as a repo secret
3. Enable Actions permissions ("Allow Actions to create and approve PRs" + "Read and write")
4. **(post-merge / before the first release)** Run the dry-run and collect evidence
5. cleanup (tidy up the verification artifacts)

> **Important**: Steps 1-3 do **not** need to be completed before the PR of this Issue (#153) is merged. Because Steps 1-3 require admin permissions, they are not included in the AI-phase completion criteria; the operation is to complete them together with Step 4 (dry-run) **between post-merge and the first release**. For the reason, see [`docs/dev/workflow_completion_criteria.md`](../../dev/workflow_completion_criteria.md) § "Handling verification that requires admin rights".

## Step 1: Issuing `RELEASE_PLEASE_TOKEN`

When release-please-action is run with the built-in `GITHUB_TOKEN`, pushes to the Release PR created with that token are treated as "events originating from GITHUB_TOKEN", and subsequent workflows (`release-please-lock.yml`, etc.) are not triggered ([GitHub Docs: Triggering a workflow from a workflow](https://docs.github.com/en/actions/using-workflows/triggering-a-workflow#triggering-a-workflow-from-a-workflow)). A separate token is therefore required.

### Criteria for choosing an Option

| Condition | Recommended Option |
|------|-------------|
| Multi-person operation / organization operation / audit requirements | **Option A: GitHub App** |
| single-dev / personal account operation / want to proceed with a minimal setup | **Option B: fine-grained PAT** |

> **Note**: The official release-please-action README **recommends a PAT** (as of 2026-01; making App the recommendation was rejected as "Out of scope" in [#1144](https://github.com/googleapis/release-please-action/issues/1144)). Option A is a choice based on general better practice across GitHub / the community. kaji makes Option A the first candidate with future org migration and auditability in mind (the same approach as kamo2 Issue #958).

> **⚠️ Constraint of the current workflows**: `.github/workflows/release-please.yml` and `.github/workflows/release-please-lock.yml` are **implemented assuming Option A (GitHub App)** (they issue an installation token with `actions/create-github-app-token@v1` and require `RELEASE_PLEASE_APP_ID` / `RELEASE_PLEASE_APP_PRIVATE_KEY`). To use Option B (PAT), you must remove the `Generate GitHub App installation token` step from these 2 workflows and rewrite them to reference `token: ${{ secrets.RELEASE_PLEASE_TOKEN }}` directly. The docs describe both Options, but switching the workflows is separate work.

### Option A: GitHub App

Auditable, easy to rotate, and also suited to organization management.

1. GitHub → **user Settings** (top-right avatar → Settings) → Developer settings → GitHub Apps → **New GitHub App**
2. Fields:
   - App name: `kaji-release-please` (any name)
   - Homepage URL: the repository URL
   - Webhook: OFF (uncheck Active)
3. Repository permissions:
   - **Contents: Read and write**
   - **Pull requests: Read and write**
   - **Issues: Read and write**
4. After creation, on the App page:
   - **Generate a private key** → download the `.pem`
   - **Install App** on the target repository (`apokamo/kaji`)
5. To obtain the token inside Actions, register 2 values as secrets (done in Step 2):
   - `RELEASE_PLEASE_APP_ID` (App ID)
   - `RELEASE_PLEASE_APP_PRIVATE_KEY` (the contents of the `.pem`)
6. In the workflow, issue an installation token with `actions/create-github-app-token@v1` and pass it to release-please-action (for the implementation, see `.github/workflows/release-please.yml`)

### Option B: fine-grained PAT

Officially recommended by release-please-action. Simple, with single-user permissions. 90-day rotation required.

1. GitHub → **user Settings** (top-right avatar → Settings) → Developer settings → Personal access tokens → **Fine-grained tokens** → **Generate new token**
2. Fields:
   - Token name: `kaji-release-please`
   - Expiration: within 90 days (recommended. Rotate before it expires)
   - Resource owner: `apokamo`
   - Repository access: **Only select repositories** → `apokamo/kaji`
3. Repository permissions:
   - **Contents: Read and write**
   - **Pull requests: Read and write**
   - **Issues: Read and write**
   - **Metadata: Read-only** (granted automatically)
4. Generate → copy the displayed `github_pat_...` (it cannot be shown again)

## Step 2: Registering the repository secret

```bash
# For Option A (GitHub App)
gh secret set RELEASE_PLEASE_APP_ID -R apokamo/kaji -b "<App ID>"
gh secret set RELEASE_PLEASE_APP_PRIVATE_KEY -R apokamo/kaji < path/to/private-key.pem

# For Option B (PAT)
gh secret set RELEASE_PLEASE_TOKEN -R apokamo/kaji -b "<github_pat_...>"

# Check the registration (values are not visible, but names can be checked)
gh secret list -R apokamo/kaji
```

## Step 3: Enabling Actions permissions

Configure this from the GitHub UI (not supported by the `gh` CLI):

1. **Repository Settings** (the Settings tab at the top of the `apokamo/kaji` page) → Actions → **General**
2. **Workflow permissions**:
   - Select `Read and write permissions`
   - Check **Allow GitHub Actions to create and approve pull requests**

Both are required for release-please-action to create the Release PR ([release-please-action README](https://github.com/googleapis/release-please-action#github-credentials)).

## Step 4: Running the dry-run (post-merge / before the first release)

Do the real-environment verification before the production Release PR is generated, without polluting main. **This assumes the workflow is available on main after the PR of this Issue (#153) is merged**; launch it with `workflow_dispatch`, targeting a dedicated branch (`chore/release-please-dryrun`).

> **Why this launch method (post-merge)**: after this Issue is merged, `release-please.yml` exists on main, so it can be launched with `workflow_dispatch` with the `target-branch` input set to `chore/release-please-dryrun` ([GitHub Docs: Manually run a workflow](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)). A pre-merge dry-run is outside the completion criteria of this Issue (because it requires admin permissions / secret registration), and the AI-phase completion criteria have already been substituted by static verification (JSON schema validation + actionlint + review of the diff against the porting source) ([`docs/dev/workflow_completion_criteria.md`](../../dev/workflow_completion_criteria.md) § "Handling verification that requires admin rights").

> **Timing**: run it after Steps 1-3 are complete and **before** the first Release PR is merged.
>
> **historical note**: the operation of that time said "if the first Release PR is merged without running the dry-run, see runbook.md § 'Pre-first-release checklist'", but the current runbook.md has been replaced with the `/kaji-release` skill-based process and that section does not exist. If GitHub-based operation is resumed, rebuild the relevant checklist from the content of this document.

### 4-1. Preparing the verification branch

```bash
# Update main to the latest
git fetch origin main
git checkout main && git pull --ff-only origin main

# Cut the verification branch from main (main already has the full #153 workflow / config set)
git checkout -b chore/release-please-dryrun
git push -u origin chore/release-please-dryrun
```

### 4-2. Launching the workflow with target-branch

```bash
# Launch release-please.yml on main with chore/release-please-dryrun as the target
gh workflow run release-please.yml -R apokamo/kaji \
  -f target-branch=chore/release-please-dryrun

# Check the launched run
gh run list -R apokamo/kaji -w release-please.yml --limit 3
gh run watch <run-id> -R apokamo/kaji --exit-status
```

### 4-3. Expected results (keep all of them as evidence in the Issue / release preparation record)

| Item to check | Expected value | How to obtain |
|---------|--------|---------|
| Release PR generated | A PR is created on a prefix-matching branch such as `release-please--branches--chore-release-please-dryrun--components--kaji` | `gh pr list -R apokamo/kaji --head 'release-please--branches--chore-release-please-dryrun'` URL |
| Proposed version | **0.10.0** is proposed as a minor bump caused by feat (starting from the v0.9.1 manifest) | Release PR title / the updated `pyproject.toml` |
| CHANGELOG.md generated | The commits in `v0.9.1..HEAD` are shown classified into the sections defined in `changelog-sections` (✨ Features / 🐛 Bug Fixes / 📝 Documentation, etc.) (the number of commits follows the measured value of `git rev-list --count v0.9.1..HEAD` at dry-run time) | Diff excerpt from the Files changed tab of the Release PR |
| `uv.lock` follow-up | The `release-please-lock.yml` run starts, verifies with `uv sync --locked` → pushes an additional `uv lock` commit only when needed, or skips with `in_sync=true` | `gh run list -R apokamo/kaji -w release-please-lock.yml` run log link |

> **Note**: the kaji repository currently has no CI workflow such as `verify-backend`, so checking for additional CI green on the Release PR is out of scope. The responsibility of the dry-run ends at "confirming that the release-please mechanism works".

If even one piece of evidence is missing, identify the cause (secret not registered / insufficient Actions permissions / workflow misconfiguration), fix it, and run the dry-run again. If a defect in the workflow / config itself is found, file a separate Issue to address it (because this Issue is already merged).

## Step 5: Cleanup

After the dry-run is complete, **always do the following** (if left as is, the Release PR risks being merged by mistake / leftover branches remain):

```bash
# 5-1. Only close the verification Release PR (never merge it — a tag would be created)
PR_NUMBER=$(gh pr list -R apokamo/kaji --head 'release-please--branches--chore-release-please-dryrun' --json number -q '.[0].number')
gh pr close "$PR_NUMBER" -R apokamo/kaji -c "dry-run verification complete. Closing per #153 admin-setup.md §Step 5"

# 5-2. Delete the branch generated by Release-Please
RELEASE_BRANCH=$(gh pr view "$PR_NUMBER" -R apokamo/kaji --json headRefName -q .headRefName)
gh api -X DELETE "repos/apokamo/kaji/git/refs/heads/${RELEASE_BRANCH}"

# 5-3. Delete the verification branch
git push origin --delete chore/release-please-dryrun

# 5-4. Clean up the local branch too
git branch -D chore/release-please-dryrun
```

> **What to keep**: do not delete the release-please run and release-please-lock run launched by the dry-run (Actions history). Keep them as reference material for later release operation / audits.

## Step 6: Completion report

When the admin setup, including the dry-run, is complete, record it as release preparation complete (for the operations record / handover):

- The `gh secret list` output from Step 2 (token names only)
- A confirmation statement of the Actions permissions from Step 3
- The full evidence set from Step 4-3 (Release PR URL / proposed version / CHANGELOG / lock workflow run URL)
- Confirmation that the Step 5 cleanup is complete

It does not matter if Issue #153 is already closed.

> **historical note**: at the time, the operation was to cross-check against runbook.md § "Pre-first-release checklist", but the current runbook is `/kaji-release` skill-based and that section does not exist. If GitHub-based operation is resumed, use the expected results table in Step 4-3 of this document as the checklist.

## Troubleshooting

| Symptom | Cause | Remedy |
|------|------|------|
| The Release PR is not created | `RELEASE_PLEASE_APP_ID` / `RELEASE_PLEASE_APP_PRIVATE_KEY` (or the PAT) not set / insufficient Actions permissions | Recheck Steps 2 and 3 |
| Subsequent workflows on the Release PR do not run | The Release PR was created with the built-in `GITHUB_TOKEN` | Check that the workflow passes the App token (`.github/workflows/release-please.yml`) |
| `release-please-lock.yml` does not start | Mistake in the head_ref prefix-match condition / token missing | Check the workflow's `if: startsWith(github.event.pull_request.head.ref, 'release-please--branches--')` |
| `uv sync --locked` fails on the Release PR | `uv.lock` has not followed the version change in `pyproject.toml` | The follow-up workflow runs `uv lock` and commits automatically. Wait about 2 minutes |

## PAT rotation

If Option B is adopted, do the following every 90 days:

```bash
# Issue a new PAT (re-run Step 1 Option B)
# Overwrite the old value
gh secret set RELEASE_PLEASE_TOKEN -R apokamo/kaji -b "<new github_pat_...>"
# Revoke the old PAT from user Settings → Developer settings
```

With Option A (GitHub App), only rotating the private key is needed (the App ID does not change).
