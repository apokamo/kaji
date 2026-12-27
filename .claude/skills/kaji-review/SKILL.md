---
description: Performs the initial code review of a PR and posts Approve / Changes Requested. For new reviews only (use /kaji-pr-verify to confirm fixes). In the `dev` / `dev-small` / `docs` workflows it is called as the fallback step after `review-poll` returns `BACK_FALLBACK`.
name: kaji-review
---

# Review

A skill that performs the **initial code review** of a PR.
It evaluates design document consistency / code quality / test evidence / docs updates, and posts a formal
Approve / Changes Requested with `kaji pr review`. The version it approves is merged without another check.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

> **Important**: This skill is for **new reviews** only. To confirm fixes (convergence check after `/kaji-pr-fix`),
> use `/kaji-pr-verify`. Mixing the two up keeps the review cycle from converging.

## When to use

| Timing | This skill |
|--------|-----------|
| Initial review right after PR creation (standalone / fallback after `BACK_FALLBACK` from `review-poll`) | ✅ Required |
| Fix confirmation after `/kaji-pr-fix` | ❌ Use `/kaji-pr-verify` |
| `provider.type='github'` in an environment where codex auto-review runs | ⚠️ From workflows, only as a fallback via `review-poll` |
| `provider.type='github'` in an environment where codex auto-review does not run (out of credits, etc.) | ✅ `review-poll` → `BACK_FALLBACK` → this skill |

**Position in the workflow**: kaji-i-pr → [PR creation] → **review** → (pr-fix → pr-verify) → close

## Input

### Via the harness (context variables)

| Variable | Type | Description |
|------|-----|------|
| `issue_id` | str | Normalized Issue ID |
| `issue_ref` | str | Human-readable Issue reference |
| `provider_type` | str | `github` (currently the only provider). Used for the Step 0 guard |
| `step_id` | str | Current step ID |
| `pr_id` / `pr_ref` | str | The PR under review (`42` / `gh:42`). Not there in a manual run, or when kaji could not decide the PR. See Step 1 |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rules

If the context variable `issue_id` exists, use it. Otherwise use the first argument of `$ARGUMENTS` as
`issue_id`.

`[design_dir]` is the directory part of `design_path`; in a manual run, it is the output of `kaji config design-dir`.

## Load prerequisite knowledge

Before starting work, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) and read only the linked sections
(coding conventions, test conventions).

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — format of the Remaining items included in a `RETRY` report (§ 1.2)
- [_shared/verify-gate.md](../_shared/verify-gate.md) — running the tests and the gate, the pass condition, sorting the failures

## Required sources

Read all of these before the initial review decision (Approve / Changes Requested):

| Step | Source |
|------|--------|
| Step 2 | `kaji pr view [pr_id] --json headRefOid,baseRefName,url` and the compare API of GitHub — the head of the PR and the start of its diff |
| Step 3a | `kaji pr view [pr_id]` — PR title / description / state / linked Issue |
| Step 3b | `git diff <M> <P>` — the diff under review itself |
| Step 3c | `kaji pr review-comments [pr_id]` — existing inline findings |
| Step 3d | `kaji pr reviews [pr_id]` — bodies of the past reviews |
| Step 3e | `kaji pr view [pr_id] --json comments` — conversation outside the inline comments |
| Step 4 | `kaji issue read-verdicts [issue_id] --for review`, and the tests and the gate unless that record covers the head of the PR |

If one of these fetches fails, return `ABORT`; do not treat it as "none".

## Steps

### Step 0: provider check

This skill is for forge providers only. First resolve `provider_type`; if it is not `github`,
**do not proceed to the following steps; output an ABORT verdict and end**.

1. **Resolve `provider_type`** (priority: harness injection → manual fallback):

   ```bash
   PROVIDER_TYPE="${provider_type:-$(kaji config provider-type 2>/dev/null || true)}"
   ```

2. **Decide and output the verdict**:

   - `PROVIDER_TYPE` is `github` → proceed to Step 1
   - `PROVIDER_TYPE` is anything else → output an ABORT verdict (reason: `review could not resolve
     provider_type`, suggestion: `Add [provider] to .kaji/config.toml.`) and end

### Step 1: Resolve the PR

**Identify the PR**: use `[pr_id]` and `[pr_ref]` from the context variables. If they are not there, run
`kaji issue resolve-pr [issue_id]` and take both from its JSON. If the command fails, return `ABORT` with its stderr in
`evidence`. Do not look for a PR in any other way.

### Step 2: Resolve the worktree path and fix the version under review

Follow the procedure in [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get the absolute worktree path.
If the worktree does not exist, return `ABORT` and point to `/kaji-issue-start [issue_id]`.

Get the three versions that the review uses:

| Symbol | Version |
|--------|---------|
| P | The head of the PR (`headRefOid`) |
| M | The start of the diff of the PR: the merge base of P and the current tip of the PR's base |
| H | The HEAD of the worktree |

```bash
kaji pr view [pr_id] --json headRefOid,baseRefName,url
# <owner>/<repo> comes from url
base="$(kaji pr view [pr_id] --json baseRefName --jq '.baseRefName | @uri')" &&
gh api "repos/<owner>/<repo>/compare/$base...<P>" --jq .merge_base_commit.sha
cd [worktree_dir] && git rev-parse HEAD
cd [worktree_dir] && git status --porcelain --untracked-files=normal
```

**First comparison**: H = P, `git status` prints nothing, and M was obtained. Otherwise return `ABORT` with "How to resume" and
do not start the review. A failed compare command also prints JSON: only the output of exit code 0 is M. Do not take M from a
local tracking ref or from `baseRefOid`: both can be old.

Never write the base name itself into a command: a branch name can contain `$(...)`, which the shell would run. Keep the
variable and `@uri` as above. In the result of Step 6 the name is safe, because the quoted `'EOF'` stops the shell from
reading it.

### Step 3: Collect the review input

#### 3a. Get the PR overview (required)

```bash
kaji pr view [pr_id]
```

Read the title / description / state / linked Issue and understand the purpose and scope of the PR.

#### 3b. Get the diff itself (required)

```bash
cd [worktree_dir] && git diff <M> <P>
```

The whole code diff under review. The main input for the decision. If the diff is large, check the main files
individually. If the command fails (for example, a shallow clone without M), return `ABORT`.

#### 3c. Get existing inline findings (required)

```bash
kaji pr review-comments [pr_id] --jq '.[] | {id, in_reply_to_id, path, line, body, user: .user.login}'
```

The root comment ID of a thread is `in_reply_to_id`, or `id` when that is null.

#### 3d. Get the bodies of the past reviews (required)

```bash
kaji pr reviews [pr_id] --jq '.[] | {html_url, user: .user.login, state, submitted_at, body}'
```

#### 3e. Get the conversation (required)

```bash
kaji pr view [pr_id] --json comments --jq '.comments[] | {url, author: .author.login, createdAt, body}'
```

Follow any policy already settled in the discussion. Step 5 sorts the findings of 3c to 3e.

### Step 4: Tests and gate

Read the version that the code review passed:

```bash
kaji issue read-verdicts [issue_id] --for review
```

If the exit code is not 0, the decision is `ABORT`, and nothing runs. `passed: null` is a normal result (docs, dev-small, a PR
made by hand, a later `RETRY`); `reason` tells why.

| Result | Handling |
|--------|----------|
| `passed` is there and `passed.head` is P | Do not run the tests and the gate again. The basis is that verdict: its step, `created_at`, `head`, and the commands and results written in its `body` |
| Anything else | Run them following [_shared/verify-gate.md](../_shared/verify-gate.md) § 1, decide by [_shared/verify-gate.md](../_shared/verify-gate.md) § 2 whether they pass, and sort each failure by [_shared/verify-gate.md](../_shared/verify-gate.md) § 3 |

- For § 1, there is also no baseline step when no workflow created the PR (it was made by hand).
- The tests and reproductions that you need to check a finding are free in both cases. A defect found that way is an
  ordinary finding.
- An `ABORT` decided here does not end the review: go on to Step 5, so that the findings stay in the comment of Step 6.

### Step 5: Evaluate the review aspects and the existing findings

#### Contract to compare with

Use the design document `[design_dir]/issue-[issue_id]-*.md` when the version under review has one. Otherwise use the
Decisions and Completion criteria of the Issue body, without the Post-workflow checks. The choice does not depend on the workflow
or on a verdict marker. A missing design document alone is neither ❌ nor a reason to send the PR back.

#### Aspects

Inherit the review aspects of `kaji-issue-review-code`. Read "design document" in aspects 1 / 3 / 4 / 5 as the contract above:

1. **Design document consistency**: does the diff match `[design_dir]/issue-[issue_id]-*.md`?
2. **Code quality**: naming / separation of responsibilities / removal of duplication / error handling
3. **Test evidence**: was the verification defined in the design document's "Test strategy" performed?
4. **Docs updates**: were the items marked "yes" in the design document's "Affected documents" updated?
5. **Scope mixing**: are there changes beyond the scope boundary of the design document?

Judge each aspect as ✅ / ⚠️ / ❌, and list the items with ❌ or ⚠️ as Must Fix / Should Fix.

#### Existing findings

Sort every finding of Step 3c to 3e, whoever wrote it, by whether it applies to P. `kaji pr review-comments` does not tell
whether a thread is resolved: decide from the replies and the current code.

| State | Handling |
|-------|----------|
| It still applies and must be fixed | One row of the Remaining items with the Origin `Initial`. Basis: the root comment ID for an inline comment, otherwise the URL of the review or the comment |
| It was fixed, withdrawn, or closed by an accepted rebuttal | Leave it out ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, § 4) |
| An optional suggestion or a question | It is not a remaining item |

Do not post the same finding as a new comment. If you found the same problem yourself, write one row with both bases.

If a finding needs a human decision, including an undecided one-way door, the decision is `ABORT`.

### Step 6: Compare the versions again and post the result

**Second comparison**: after everything else is finished and just before posting, also when Step 4 did not run anything, get the
versions again. The command also gets the base name again.

```bash
cd [worktree_dir] && git rev-parse HEAD
kaji pr view [pr_id] --json headRefOid,baseRefName,url
base="$(kaji pr view [pr_id] --json baseRefName --jq '.baseRefName | @uri')" &&
gh api "repos/<owner>/<repo>/compare/$base...<P>" --jq .merge_base_commit.sha
```

- HEAD is not H, the head of the PR is not P, or the start of the diff is not M: `ABORT`. With another base, the PR can have
  changes that nobody reviewed, even when its head is the same
- The head or M cannot be obtained: `ABORT`; do not treat the versions as equal
- The base only moved forward or has another name, and M is the same: the diff is the same, so continue

Then choose the status by "Status selection criteria", and post the result for that decision. In "Tests and gate", write only the
form that applies.

#### For Approve

```bash
kaji pr review [pr_id] --approve --body-file - <<'EOF'
## Initial code review result

- Reviewed diff: <full SHA of M>..<full SHA of P> (base: <base name>)
- Contract: (path of the design document / Issue body)

### Primary sources consulted

| Source | Result |
|--------|----------|
| `kaji pr view [pr_id]` | ✅ PR purpose / scope checked |
| `git diff <M> <P>` | ✅ Full diff checked |
| Existing findings (inline, reviews, conversation) | ✅ None that still applies and must be fixed |

### Tests and gate

<!-- When Step 4 used the record -->
- Not run again: used the PASS of `<step>` (<created_at>, head <full SHA>)
  - Recorded commands: `<command>` → exit code <N>, (result)

<!-- When Step 4 ran them -->
| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output. For a comparison, its `verdict` and `regressions`) |

### Aspect evaluation

| Aspect | Result | Basis |
|------|------|------|
| Design document consistency | ✅ | (quote) |
| Code quality | ✅ | (quote) |
| Test evidence | ✅ | (quote) |
| Docs updates | ✅ | (quote) |
| Scope mixing | ✅ | (quote) |

### Decision

[x] Approve
[ ] Changes Requested

### Next step

Merge the PR and clean up with `/kaji-issue-close [issue_id]`.
EOF
```

#### For Changes Requested

```bash
kaji pr review [pr_id] --request-changes --body-file - <<'EOF'
## Initial code review result

- Reviewed diff: <full SHA of M>..<full SHA of P> (base: <base name>)
- Contract: (path of the design document / Issue body)

### Primary sources consulted

| Source | Result |
|--------|----------|
| `kaji pr view [pr_id]` | ✅ |
| `git diff <M> <P>` | ✅ |
| Existing findings (inline, reviews, conversation) | ✅ / ❌ (IDs of the rows below) |

### Tests and gate

<!-- When Step 4 used the record -->
- Not run again: used the PASS of `<step>` (<created_at>, head <full SHA>)
  - Recorded commands: `<command>` → exit code <N>, (result)

<!-- When Step 4 ran them -->
| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output. For a comparison, its `verdict` and `regressions`. For a failure, the row it went to) |

### Aspect evaluation

| Aspect | Result | Basis |
|------|------|------|
| Design document consistency | ✅ / ⚠️ / ❌ | (quote) |
| Code quality | ✅ / ⚠️ / ❌ | (quote) |
| Test evidence | ✅ / ⚠️ / ❌ | (quote) |
| Docs updates | ✅ / ⚠️ / ❌ | (quote) |
| Scope mixing | ✅ / ⚠️ / ❌ | (quote) |

### Findings (Must Fix)

- [ ] **Finding 1**: (the specific fix) — basis: (primary source)

### Remaining items

<!-- Make each Must Fix item, each existing finding that still applies, and each failure of the tests or the gate one `Finding N` row. For items raised as an inline comment, put the root comment ID in the basis. `/kaji-pr-fix` takes only this table as input (_shared/rebuttal.md § 1.2) -->

| ID | Summary | Basis | Origin |
|----|------|------|------|
| Finding 1 | (the fix requested) | (path:line and commit SHA; inline comment ID) | `Initial` |

### Suggestions (Should Fix)

- (the specific fix)

### Decision

[ ] Approve
[x] Changes Requested

### Next step

Please address the findings with `/kaji-pr-fix [issue_id]`.
EOF
```

#### For ABORT

Only for an `ABORT` decided in Step 4 or later, after the evaluation of Step 5. For an earlier `ABORT`, post nothing: the
verdict has the reason. Post an ordinary comment, because `/kaji-pr-fix` takes a posted Approve or Changes Requested as its
input. If posting fails, the status stays `ABORT`; add to the verdict that the comment was not posted.

```bash
kaji pr comment [pr_id] --body-file - <<'EOF'
## Initial code review result

ABORT: neither approved nor sent back.

- Reason: (the condition of "Status selection criteria" that applies)
- How to resume: (the same content as the `suggestion` of the verdict)
- Reviewed diff: <full SHA of M>..<full SHA of P> (base: <base name>)
- Contract: (path of the design document / Issue body)
- Versions just before posting: HEAD <full SHA>, head of the PR <full SHA>, start of the diff <full SHA> (base: <base name>). Write
  "not obtained" for one that could not be obtained

### Tests and gate

<!-- When Step 4 used the record -->
- Not run again: used the PASS of `<step>` (<created_at>, head <full SHA>)
  - Recorded commands: `<command>` → exit code <N>, (result)

<!-- When Step 4 ran them -->
| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output. For a comparison, its `verdict` and `regressions`. Write "not run" for a command that did not run) |

### Findings so far

- (each finding: the problem, path:line and version, or the root comment ID / URL of an existing one. "None" if there is none)
EOF
```

> **Rule compliance**: Do not write an auto-close hazard pattern (`Clos(e[sd]?|ing)` / `Fix(e[sd]|ing)?` /
> `Resolv(e[sd]?|ing)` / `Implement(s|ing|ed)?` directly followed by `#[0-9]`) in the body.
> Refer to findings uniformly as `Finding N` / `point N` / `Must Fix item N`
> ([`docs/dev/shared_skill_rules.md`](../../../docs/dev/shared_skill_rules.md) § auto close keyword avoidance rule).

### Step 7: Completion report

```
## Initial code review complete

| Item | Value |
|------|-----|
| PR | [pr_ref] |
| Issue | [issue_ref] |
| Decision | Approve / Changes Requested / ABORT |

### Next step

- Approve: merge the PR and clean up with `/kaji-issue-close [issue_id]`
- Changes Requested: address the findings with `/kaji-pr-fix [issue_id]`
- ABORT: (how to resume)
```

## Verdict output

After finishing, output the verdict in the following format **to stdout**.

```
---VERDICT---
status: PASS
reason: |
  Posted the initial review of the PR as Approve
evidence: |
  All aspects ✅, no remaining item, the tests and the gate passed on <SHA>, the head of the PR (record of <step> / run here),
  kaji pr review --approve posted
suggestion: |
  Proceed to merge with /kaji-issue-close [issue_id]
---END_VERDICT---
```

### Status selection criteria

`ABORT` takes priority over `RETRY`: with an `ABORT` condition, sending the work back to pr-fix alone cannot move it forward.

| status | Condition |
|--------|------|
| PASS | Approve posted. No remaining item, the record or the runs confirm that the tests and the gate pass, and both comparisons of the versions hold |
| RETRY | Changes Requested posted (the signal to proceed to pr-fix). One or more rows in the Remaining items: your own findings, existing findings that still apply, or failures of the tests or the gate |
| ABORT | A comparison of the versions does not hold, a missing required procedure (`test` / `commit`, only when Step 4 runs them), the required comparison with the baseline is impossible, a failure that changing this branch does not fix, a finding that needs a human decision (including an undecided one-way door), the PR or the worktree is not found, the PR cannot be narrowed down to one, fetching the reviews, the head of the PR, the start of the diff, or the verdicts failed, provider mismatch in Step 0, or another serious problem |

### How to resume

For an `ABORT` by a comparison of the versions, write both versions (H and P, or the old and the new M) in the `evidence`, and how to
resume in the `suggestion`. Do not push or merge here.

| State | What to do before resuming |
|-------|----------------------------|
| P is an ancestor of H (`git merge-base --is-ancestor <P> <H>` exits 0): the commits were not pushed | Push from the worktree |
| H is an ancestor of P: the worktree is old | Fast-forward the worktree to P. The review then covers the added commits |
| Neither | A person decides which commits to keep and makes H and P the same |
| The worktree has uncommitted changes | Commit and push them, or remove them |
| Only M differs: the base of the PR changed | A person checks that the base of the PR is right. The whole new diff is reviewed again |

Then run `kaji run <workflow> [issue_id] --from review`. If the original run stopped before `close` (`--before close`), add the same
option. For another `ABORT`, write what removes its cause; the same command resumes it.
