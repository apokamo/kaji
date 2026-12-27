---
description: Performs the initial code review of a PR and posts Approve / Changes Requested. For new reviews only (use /kaji-pr-verify to confirm fixes). In the `dev` / `dev-small` / `docs` workflows it is called as the fallback step after `review-poll` returns `BACK_FALLBACK`.
name: kaji-review
---

# Review

Performs the **first review** of a PR and posts a formal Approve / Changes Requested. The version it approves is merged without
another check. Use it only for the first review: `/kaji-pr-verify` confirms the fixes that `/kaji-pr-fix` made.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## Input

In a workflow, use the context variables; `[design_dir]` is the directory part of `design_path`. In a manual run, `issue_id` is the
first argument of `$ARGUMENTS`, `[design_dir]` is the output of `kaji config design-dir`, and Step 1 gets the PR.

## Load prerequisite knowledge

Before starting work, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) and read only the linked sections
(coding conventions, test conventions).

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — format of the Remaining items included in a `RETRY` report (§ 1.2)
- [_shared/verify-gate.md](../_shared/verify-gate.md) — running the tests and the gate, the pass condition, sorting the failures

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

### Step 3: Read the PR, the diff, and the existing findings

Do not decide before you have read all of these and the contract of Step 5. If one of these commands fails (the diff, for example, in
a shallow clone without M), return `ABORT`; do not treat it as "none".

```bash
# The purpose and the scope of the PR
kaji pr view [pr_id]
# The whole diff under review
cd [worktree_dir] && git diff <M> <P>
# The existing findings: inline comments, reviews, conversation
kaji pr review-comments [pr_id] --jq '.[] | {id, in_reply_to_id, path, line, body, user: .user.login}'
kaji pr reviews [pr_id] --jq '.[] | {html_url, user: .user.login, state, submitted_at, body}'
kaji pr view [pr_id] --json comments --jq '.comments[] | {url, author: .author.login, createdAt, body}'
```

- The root comment ID of a thread is `in_reply_to_id`, or `id` when that is null.
- Follow any policy already settled in the conversation.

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

### Step 5: Review the diff and sort the existing findings

#### Contract to compare with

Use the design document `[design_dir]/issue-[issue_id]-*.md` when the version under review has one. Otherwise use the
Decisions and Completion criteria of the Issue body, without the Post-workflow checks. The choice does not depend on the workflow
or on a verdict marker. A missing design document alone is not a reason to send the PR back.

#### What to look at

1. **Contract**: does the diff do everything the contract asks for, as the contract says?
2. **Code**: is it correct, including errors (nothing swallowed), boundary values, and null? Are the names, the separation of
   responsibilities, and the duplication acceptable, and does it follow the conventions of the `develop` procedure?
3. **Tests**: was the verification that the contract defines done, except what the design review approved leaving out? Do the tests
   cover the behavior that the diff adds or changes? When no permanent test was added, does the reason agree with the conventions of
   the `test` procedure?
4. **Documents**: search the documents of the repository for what the diff changes. Is every document that needs an update updated?
   The list in the contract is a forecast: a document that it does not list can need an update, and one that it marks as not affected
   needs none unless the change requires it. Does any document contradict the change? Do the permanent documents that the contract
   decided on exist, and do they stand on their own?
5. **Scope**: is there a change that the contract does not cover?

Report every problem you find, as `Must Fix` (it has to be fixed before the merge: one row of the Remaining items) or `Should Fix`
(it does not send the PR back). Do not grade the points above one by one.

#### Existing findings

Sort every existing finding of Step 3, whoever wrote it, by whether it applies to P. `kaji pr review-comments` does not tell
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

#### For Approve and Changes Requested

Replace `<OPTION>` with `--approve` or `--request-changes`. For Approve, leave out "Findings (Must Fix)" and "Remaining items".

```bash
kaji pr review [pr_id] <OPTION> --body-file - <<'EOF'
## Initial code review result

- Decision: (Approve / Changes Requested)
- Reviewed diff: <full SHA of M>..<full SHA of P> (base: <base name>)
- Contract: (path of the design document / Issue body)

### What was compared

- (what was compared with what, and the result: the parts of the contract, the code, the tests, the documents, your own
  reproductions. Name the places and the commands, also when nothing was found)

### Tests and gate

<!-- When Step 4 used the record -->
- Not run again: used the PASS of `<step>` (<created_at>, head <full SHA>)
  - Recorded commands: `<command>` → exit code <N>, (result)

<!-- When Step 4 ran them -->
| Command | Exit code | Result |
|---------|-----------|--------|
| (each command that ran) | (exit code) | (summary of the output. For a comparison, its `verdict` and `regressions`. For a failure, the row it went to) |

### Findings (Must Fix)

- [ ] **Finding 1**: (the specific fix) — basis: (primary source)

### Remaining items

<!-- Make each Must Fix item, each existing finding that still applies, and each failure of the tests or the gate one `Finding N` row. For items raised as an inline comment, put the root comment ID in the basis. `/kaji-pr-fix` takes only this table as input (_shared/rebuttal.md § 1.2) -->

| ID | Summary | Basis | Origin |
|----|------|------|------|
| Finding 1 | (the fix requested) | (path:line and commit SHA; root comment ID of an inline comment) | `Initial` |

### Suggestions (Should Fix)

- (the specific fix)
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

(the form of the template above that applies. Write "not run" for a command that did not run)

### Findings so far

- (each finding: the problem, path:line and version, or the root comment ID / URL of an existing one. "None" if there is none)
EOF
```

In every body, refer to a finding as `Finding N`, and never write a closing keyword directly followed by `#N`: the convention of
[docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md#auto-close-keyword-avoidance) § Auto-close keyword
avoidance also applies to the body of a review.

## Verdict output

After finishing, output the verdict in the following format **to stdout**.

```
---VERDICT---
status: PASS
reason: |
  Posted the initial review of the PR as Approve
evidence: |
  Compared the diff with the contract, no remaining item, the tests and the gate passed on <SHA>, the head of the PR
  (record of <step> / run here), kaji pr review --approve posted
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
