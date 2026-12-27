# Workflow Completion Criteria

[日本語版](workflow_completion_criteria.ja.md)

A table of what each phase checks and where the overall result is settled.

## Check items per phase

| Item | review-ready | design | review-design | implement | review-code | kaji-i-pr (`prepare-pr`) | kaji-i-doc-final-check |
|------|-------------|--------|---------------|-----------|-------------|-------------------|-------------------|
| Writing quality of the Issue body | ✅ | - | - | - | - | - | - |
| Description of test classification and execution surface | - | ✅ | ✅ | - | - | - | - |
| docs impact assessment | - | ✅ | ✅ | ✅ | ✅ (final) | - | ✅ |
| Implementation and reflection of the diff | - | - | - | ✅ | ✅ | - | - |
| Quality gate (`make check`) | - | - | - | ✅ | ✅ | - | - |
| docs-only final consistency check (`make verify-docs`) | - | - | - | - | - | - | ✅ |
| Staged check of in-workflow completion criteria | - | ✅ | ✅ | ✅ | ✅ (all) | - | ✅ (aggregated) |
| Version and criteria unchanged since the review | - | - | - | - | - | ✅ | - |
| Issue body update | - | - | - | - | - | ✅ | ✅ |
| Final decision to proceed to the PR | - | - | - | - | ✅ (verify-code after a fix) | - | ✅ |

## Decision principles

- Do not defer to a later step an item that an earlier step can check
- dev: `review-code` compares every in-workflow completion criterion with its evidence. An unmet criterion is a Must Fix. No later step checks the criteria again, so `verify-code` also returns `RETRY` for a criterion that it finds unmet
- docs-only: `kaji-i-doc-final-check` aggregates the evidence of earlier steps and returns `RETRY` or `BACK` if anything is unmet. Its `RETRY` is limited to minor fixes that close within its own context (self-loop)
- `BACK` sends the work back to an earlier step (design / implement / docs) depending on the cause
  - The skill at the destination must not immediately return `ABORT`. The skill-side behavior when sent back to `design` follows the rule in [`.claude/skills/kaji-issue-design/SKILL.md`](../../.claude/skills/kaji-issue-design/SKILL.md) Step 1.6 / 1.7 (detecting a restart via BACK and branching / the design recheck flow), which brings it back to `PASS`

## Roles of the Issue body, workflow, skills, and AGENTS.md

Each element decides one thing. Do not copy what another element decides into the Issue body.

| Element | Role |
|---------|------|
| Issue body | States the purpose, the expected outcomes, and the constraints and additional requests specific to this Issue |
| Workflow | Defines the steps, their order, and the approval route |
| Skill | Defines what each step does and how it judges |
| `AGENTS.md` | Gives the development and verification procedures specific to the project |

### What to write in the completion criteria

Decide with the following question.

> Would this outcome still be required if a different workflow ran the Issue?

- **Yes**: write it as a completion criterion. Say what the reader or user can decide or do, or what can be observed.
  Examples: "From the procedure, the reader can decide whether to go on to the initial setup or the reconfiguration",
  "Given a broken link, the checker fails" (in an Issue that changes the checker itself)
- **No**: do not write it. A review step giving PASS, the pre-commit gate, and the regular link check are required by the
  workflow, the skills, and `AGENTS.md` even when the Issue does not mention them

The question is about the outcome, not the words. A criterion is not wrong only because it contains a command name or `PASS`.

- **Additional requests**: a check that the requester explicitly asked for in addition to the common steps is specific to
  the Issue. Keep it in the completion criteria and check it as written
- **Readiness review and fix**: ask for a concrete outcome when it is unclear what must be true to be done. Do not send the
  Issue back, and do not add items, only because the common steps or checks are not listed
- **Step that decides whether to go on to the PR**: check the outcomes in the Issue and the common verification the workflow requires separately. Never skip the
  common verification because the Issue has no checkbox for it

### Review approval in the docs workflow

`kaji-i-doc-final-check` requires an approval of the change, whether or not the Issue body has a checkbox for it.
The approval route is defined by `.kaji/wf/official/docs.yaml`: a PASS of the initial review (`doc-review`) and a PASS of
the re-check after a fix (`doc-verify`) both lead to the final check.

| Latest review result | Review requirement |
|----------------------|--------------------|
| `doc-review` PASS | Met |
| `doc-review` RETRY → `doc-fix` → `doc-verify` PASS | Met. The initial RETRY stays in the history: do not rewrite it as PASS, and do not ask for the initial review again |
| Fixed, but the re-check has not been run | Not met |
| The latest `doc-review` / `doc-verify` is not PASS | Not met |
| No approval can be tied to the current change (no record of the approval or of the version the review read, or the documents changed after that version, even if before the PASS was posted) | Not met |

Issues filed from earlier templates may have a fixed checkbox that names only the initial review:

- `The review in the docs-only workflow (...) gives PASS`
- `docs-only workflow 内のレビュー（...）で PASS を得ている`

where `...` is `/kaji-i-doc-review` or its former name without the `kaji-` prefix. Read this checkbox as the review requirement above and check it off
with the approval that the change actually got. This reading applies only to that fixed checkbox. If the requester
explicitly asked for something more, such as another initial review of the final version, treat it as an additional request.

## Separating in-workflow completion criteria from post-workflow checks

### Decision criterion

Classify each item of `## Completion criteria` with the following question.

> When the workflow is RETRYed and re-run from the same input, does it get the same result regardless of the environment?

- **Yes**: treat it as a completion criterion reproducible within the workflow, and include it in the PASS
  decision before the PR and the checkbox update
- **No**: move it to `### Post-workflow checks`, placed at the end of `## Completion criteria`,
  and exclude it from the PASS decision before the PR and
  the checkbox update

The latter includes checks that require the state after the PR is merged, the state after applying to a real host or
restarting a service, production / staging specific environments, asynchronous responses of external services, admin
rights, or unregistered secrets. Do not move an item to post-workflow checks only because it takes a long time to run,
is hard to verify, or has not been done by the agent. If it is reproducible within the workflow, keep it as a normal completion criterion.

### Issue body format

When there are post-workflow checks, use the following name for the **last subsection** inside `## Completion criteria`.

```markdown
## Completion criteria

- [ ] A condition checked within the workflow

### Post-workflow checks

- [ ] A concrete state to check after the merge

#### When it can be checked

- release: v0.25.0 の後
```

When there are no post-workflow checks, either omit the subsection or put `- None`, which is not a checkbox.
Do not mix normal completion criteria and post-workflow checks in the same bullet list.

When writing post-workflow checks, put the subheading `#### When it can be checked` after the check items,
and write when the check can be done in the format of [§ Check timing formats](#check-timing-formats).
`kaji-issue-close` copies this into `## When it can be checked` of the follow-up Issue.

### Existing Issues with Japanese headings

Existing Issues written with the Japanese headings used before skills were translated are still read, and they are
not rewritten. Their headings are:

```markdown
## 完了条件
### ワークフロー完了後の確認項目
#### 確認できる時期
```

### Lifecycle

1. `kaji-issue-create` provides the separation section in the per-type template
2. `kaji-issue-review-ready` checks that normal completion criteria can be decided within the workflow and that the separation section is placed correctly
3. When `kaji-issue-fix-ready` / `kaji-issue-design` finds a misclassification, it moves the item to the correct side
4. `kaji-issue-review-code` and `kaji issue prepare-pr` (dev), and `kaji-i-doc-final-check` (docs-only), match and update only normal completion criteria
5. `kaji close finish`, run by `kaji-issue-close`, transfers unchecked post-workflow checks to a follow-up Issue before closing the parent Issue

Existing open Issues are not migrated in bulk. The rule applies when an Issue is newly created or when each workflow
handles that Issue.

## Handling verification that requires admin rights

### Principle

**Do not include verification that AI cannot achieve alone in the normal completion criteria.** Leave the procedure in docs,
and position it as a user-side operational task under `### Post-workflow checks`.

Specifically, verification that falls under any of the following is not included in the Issue's completion criteria (conditions that block the PR merge), but is organized as an operational task that the user carries out after the merge / before the first release / before first use:

- **Verification that requires admin rights**: behavior checks that involve changing GitHub Repository Settings, organization settings, Branch Protection, and so on
- **Verification that requires external secrets / credentials**: verification that does not work unless a GitHub App secret, an external SaaS API token, or production-equivalent credentials are registered in advance
- **Verification that requires a physical device / dedicated environment**: verification involving a specific OS / GPU / mobile device / production network, etc.

### Alternative verification guaranteed in the AI phase

When behavior verification is postponed for the reasons above, the AI phase guarantees quality with the following **static verification**:

- Schema validation of configuration files (official JSON schema, etc.)
- Lint of workflow / configuration files (`actionlint`, `yamllint`, etc.)
- Diff review against the porting source / existing implementation
- Validity check of syntax / values (`python -c "import json; ..."`, etc.)

### Duty to reflect in docs

- When behavior verification is left to the user, **leaving the procedure in docs is mandatory** (setup procedure for admins + a checklist before first use, etc.)
- State the corresponding task in `### Post-workflow checks` of the Issue body, and make clear that it is not a merge-blocking condition

### Example

- Issue #153 (introducing release-please): the dry-run requires registering a GitHub App secret (requires admin rights). In the AI phase it was replaced by JSON schema validation + actionlint + a diff review against the kamo2 porting source, and the user carries out the dry-run post-merge / before the first release following the "pre-first-release checklist" in `docs/operations/release/admin-setup.md` and `docs/operations/release/runbook.md`.

## Evidence duties of each step

Each step checks the Issue completion criteria that can be checked at its stage, and leaves evidence in a form that later steps can trace.

### Definition of evidence

**Evidence** is a record showing the fact that a step checked an Issue completion criterion. Leave it in one of the following forms.

| Form of evidence | Description | Example |
|-----------|------|-----|
| Issue comment | A structured comment posted when a step completes | Design review result, implementation completion report, code review result |
| Commit content | Artifacts recorded in Git | Design document, test code, docs update |
| Command output / artifact | Execution results and the machine-readable source of truth | pytest output, `make check`, `baseline.json` / `--compare` JSON |

### Check duties and evidence per step

| Step | Scope of the Issue completion criteria it checks | Basis of the check | How evidence is left |
|----------|-------------------------------|-----------|-------------|
| `kaji-issue-review-ready` | Whether the work can start from the Issue body and labels | The skill's [Readiness criteria](../../.claude/skills/kaji-issue-review-ready/SKILL.md#readiness-criteria) are met. Other findings stay in the report as improvement suggestions | Issue comment (readiness review result + PASS/RETRY/ABORT verdict) |
| `kaji-issue-design` | Conditions the design document can address (test policy, docs impact assessment, technical constraints, key decision provenance) | Each section of the design document addresses the conditions, and human decisions are separated from AI assumptions | Design document commit + Issue comment (design completion report) |
| `kaji-issue-review-design` | Whether the design document has a structure that can meet the completion criteria | S/M/L coverage of the design document, consistency of primary sources and key decision provenance, preservation of the source of truth, impact assessment | Issue comment (review result + Approve/CR/ABORT verdict) |
| `kaji-issue-implement` | Conditions implementation and tests can address (implementation complete, tests pass, quality gate, docs update) | baseline artifact, pytest / `--compare` output, `make check` or an equivalent separated gate | Issue comment (implementation completion report + test results + quality check results) + a separate Issue comment with the Step 8.5 Pre-Handoff Review (design document items compared with the implementation and tests) |
| `kaji-issue-review-code` | **All conditions within the workflow**, excluding post-workflow checks. Whether the implementation is consistent with the design and tests and docs are in place | The criteria of `kaji issue criteria`, independent test and gate run, diff review, earlier comments, the reasons for gaps the Pre-Handoff Review left open | Issue comment (review result + verdict). The marker records the reviewed version (`head`) and the digest of the criteria (`criteria`) |
| `kaji-issue-verify-code` | A condition that it finds unmet while checking the fixes | Independent test and gate run, the fix diff | Issue comment (result + verdict). The marker records the checked version (`head`) |
| `kaji-i-pr` | None. `kaji issue prepare-pr` confirms that the version and the conditions are the ones that passed | The markers of review-code / verify-code, HEAD and the state of the worktree, the current Issue body | **Issue body update** + push of the passed version |
| `kaji-i-doc-final-check` | **All conditions within the docs-only workflow** (docs consistency excluding post-workflow checks + Issue state) | docs diff + link check + review approval of the change | Issue comment + **Issue body update** |
| `kaji-issue-small-change-execute` (dev-small) | Conditions implementation, tests, and docs can address (policy, implementation complete, tests pass, quality gate, docs update) | baseline `--evaluate`, `make check` or an equivalent separated gate (`--compare`) | Issue comment (policy or finding disposition table + target commit + verification results) |
| `kaji-issue-small-change-review` (dev-small) | **All conditions within the dev-small workflow** (excluding post-workflow checks; matching the actual diff against the acceptance conditions + its own quality verification + PR prerequisites) | Actual diff, baseline `--evaluate` and `make check` or an equivalent separated gate that it ran itself | Issue comment (review result) + **Issue body update** on PASS |

### Items to check additionally per type

Depending on the Issue's `type:` label, the additional completion-criteria items that the skills check change.

| Step | feat additional check | bug additional check | refactor additional check |
|----------|---------------|--------------|-------------------|
| `kaji-issue-design` | Usage examples and error behavior are included in the design document | OB / EB / steps to reproduce / root cause are included in the design document | Baseline measurement commands and improvement metrics are included in the design document |
| `kaji-issue-implement` | The use cases of the design document are covered by acceptance tests | A log of the reproduction test going from Red → Green is included in an Issue comment (when substituting a real log, see the escape clause below) | The baseline value / post-change value are included in an Issue comment, and the improvement metric is achieved |
| `kaji-issue-review-code` | The IF contract (types, naming, return values, errors) matches the design document | Fixes have been propagated to defects with the same root cause / Red→Green evidence of the reproduction test can be confirmed (when substituting a real log, see the escape clause below) | The tests pass by the decision of Step 1.5 (no behavior change) / safety net tests added, or evidence in the implementation completion report that the existing tests are enough |

**Escape clause for bug Red→Green evidence (substituting a real log for the pre-implementation Red)**: when the bug Issue body or a linked page contains a real-world failure log that directly shows the OB (failed command, error message, exit code, API response, execution log of a related Issue/PR, etc.), and the permanent regression test verifies the EB corresponding to that OB, that real log may be treated as **a substitute for the pre-implementation Red evidence**. In that case, `kaji-issue-review-ready` treats it as admissible without ABORT, and `kaji-issue-review-code` must not send the work back solely because there is no pre-implementation FAIL log of a synthetic reproduction. However, this exception only substitutes for the pre-implementation Red log. It does not exempt the Green of the regression test after the fix, the quality gate of the affected scope, or the check for defects with the same root cause. Substitution is not allowed when the real log does not correspond to the OB, or when the reason is merely saving effort, shortening run time, or after-the-fact convenience.

**Non-canonical types (`type:test` / `type:chore` / `type:perf` / `type:security`)**: apply the additional checks of the feat column above (fallback rule).

**Handling of type:docs**: it is handled by the docs-only workflow (`/kaji-i-doc-*`), not the dev workflow. Each skill of the dev workflow treats it as out of scope, stops processing, and directs the user to `/kaji-i-doc-update`.

**fix/verify skills (`kaji-issue-fix-*` / `kaji-issue-verify-*` / `kaji-pr-fix` / `kaji-pr-verify` / `kaji-i-doc-fix` / `kaji-i-doc-verify`) do not perform per-type additional checks**. To guarantee that the review cycle converges, they follow the rule in [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md) that new findings on the checking side are limited to regressions caused by the fix. The checks listed in its § 5 are separate, such as the tests and the gate that `kaji-issue-verify-code` and `kaji-pr-verify` run: a failure there also counts toward the verdict.

### Additional checks for docs-only / metadata-only / packaging-only

In cases where adding permanent tests can be judged unnecessary based on the 4 conditions of `docs/dev/testing-convention.md` (docs-only / metadata-only / packaging-only), review-code additionally checks the following:

- That the 4 conditions are met is stated explicitly in the design document or an Issue comment
- Execution logs of the alternative verification (`make verify-docs` / `make verify-packaging` / grep verification, etc.) are left

### How to check earlier evidence

`kaji-issue-review-code` and `kaji-i-doc-final-check` compare the completion criteria with the evidence of earlier steps with the following procedure.

1. Get the Issue comments with `gh issue view [number] --comments`
2. Check that the completion report comment of each step exists
3. Check the verdict of each comment (Approve / CR)
4. Match against the completion criteria list of the Issue body, excluding `### Post-workflow checks`, and decide met / unmet. In dev, `kaji issue criteria [number]` prints exactly this list and its digest

## Issue body update protocol

### Division of roles between comments and the body

| Role | Stored in | Description |
|------|--------|------|
| Detailed report of each step | Issue **comment** | Test results, review findings, quality check output, etc. Posted per step |
| Fulfillment state of in-workflow completion criteria | Issue **body** | Expresses "which conditions have been checked" by updating checkboxes, excluding post-workflow checks |
| Post-workflow checks | follow-up Issue | Unfinished items are transferred before the parent Issue is closed; a human records the evidence; the maintainer reviews it and closes the Issue (including a close by `/kaji-maintainer-sweep` after approval) |
| Path of the design document | Issue **body** | The Design line of the NOTE block (`kaji issue prepare-pr`). The document itself is merged with the change |

### Timing and actor of body updates

| Timing | Actor | Update |
|-----------|--------|---------|
| At `/kaji-issue-start` | `kaji-issue-start` | Adds Worktree / Branch to the NOTE block at the top of the body |
| dev: before the PR is created | `kaji issue prepare-pr` (called by `kaji-i-pr`) | Updates the checkboxes of completion criteria, excluding post-workflow checks, to `[x]`, and writes the Design line in the NOTE |
| docs-only: on final-check PASS | `kaji-i-doc-final-check` | Updates the checkboxes of completion criteria, excluding post-workflow checks, to `[x]` |
| On dev-small review-change / verify-change PASS | `kaji-issue-small-change-review` | Updates the checkboxes of checked completion criteria, excluding post-workflow checks, to `[x]` (no design document attachment) |
| Before closing the Issue | `kaji-issue-close` | Transfers unfinished post-workflow checks to a follow-up Issue and appends an idempotency marker to the parent body |
| On review-code / verify-code RETRY or BACK, on docs final-check BACK | - | No body update (the comment states the unmet conditions and the destination) |
| On docs final-check RETRY | - | No body update (because it is re-run after a minor fix) |
| At PR creation | `kaji-i-pr` | Adds `PR: #NNN` to the NOTE block |

### How to update checkboxes

In the dev workflow `kaji issue prepare-pr` does this ([github-mode.md](../cli-guides/github-mode.md) § 2.1.2). Do not edit
the body by hand there: a change of the criteria after the review stops the command. The rest of this section is for the
workflows without that command.

When the Issue body has a `## Completion criteria` section and the conditions are listed as checkboxes (`- [ ]`),
update only the checked conditions that come before `### Post-workflow checks`. Checkboxes inside that subsection
stay `[ ]`.

Create temporary files with `mktemp`, unique each time, instead of a shared fixed path (so that they do not collide with work on another Issue running at the same time).
Inside a skill, use `[skill_tmp_dir]` resolved with [`_shared/skill-tmp-resolve.md`](../../.claude/skills/_shared/skill-tmp-resolve.md).

```bash
# Get the current body
BODY_FILE=$(mktemp "${TMPDIR:-/tmp}/issue-body.XXXXXX")
gh issue view [number] --json body -q '.body' > "$BODY_FILE"

# Update the checkboxes (by hand or with sed)
# - [ ] Condition A → - [x] Condition A

# Apply the update
gh issue edit [number] --body-file "$BODY_FILE"
rm -f -- "$BODY_FILE"
```

### Design line in the NOTE

`kaji issue prepare-pr` writes the repository path of the design document (`draft/design/issue-XXX-*.md`) in the NOTE block.
The document is merged with the change, so it can be reached from the Issue even after the worktree is removed. With several
design documents the line lists all of them in name order.

The PR line is written later by `/kaji-i-pr` with `kaji issue set-pr-note`, which changes nothing else in the body.

```markdown
> [!NOTE]
> **Worktree**: `../kaji-feat-123`
> **Branch**: `feat/123`
> **Design**: `draft/design/issue-123-xxx.md`
> **PR**: gh:456

(original Issue body)
```

### When the body has no checkboxes

When the completion criteria are free text, list the fulfillment state in the comment of the step that decides (`review-code`, or the docs-only final-check). The docs-only final-check also adds a note at the end of the body.

```markdown
> **Final Check**: On YYYY-MM-DD, confirmed that the in-workflow completion criteria are met. Post-workflow checks are not part of the decision. See the final check comment for details.
```

### Body update on BACK

When there are unmet conditions, leave the checkboxes of the Issue body as `[ ]`, and state the reason they are unmet and the destination in a comment.

```markdown
## Result: BACK

### Unmet conditions

- `- [ ] Condition X` — Reason: ○○ is missing. Destination: `kaji-issue-implement`
- `- [ ] Condition Y` — Reason: △△ is not consistent. Destination: `kaji-issue-design`
```

## Transfer to a follow-up Issue

Before closing the parent Issue, `kaji close finish` (run by `kaji-issue-close`) transfers the unchecked items of
`### Post-workflow checks`. This section defines what is transferred and what a marker is. When it transfers, reuses, creates,
or stops, and how to continue, is defined in
[`kaji close` § Transfer of the post-workflow checks](../cli-guides/issue-close.md#transfer-of-the-post-workflow-checks).

- When there is no section, it is `- None`, or all items are `[x]`, no follow-up is created
- Unchecked items below another `###` subheading of the completion criteria are transferred too
- Line 1 of the follow-up body is the `<!-- kaji-follow-up-parent: ... -->` marker
- The follow-up body includes the parent Issue, the unfinished items, when they can be checked, the reference docs, where to record evidence,
  and the close policy (the maintainer reviews the evidence and closes it, including a close by `/kaji-maintainer-sweep` after approval). When they can be checked is copied from the parent's `#### When it can be checked`
  in the format of [§ Check timing formats](#check-timing-formats)
- The reference docs are the `docs/` Markdown files that the completion criteria name and that exist in the updated main.
  Without any, it is this document
- An existing follow-up is found by the `<!-- kaji-follow-up-issue: <issue-id> -->` marker in the parent body, or else by the
  exact title among the open Issues, so a re-run does not create a duplicate
- A marker is **only a line that is the marker and nothing else**. In the parent body only a line that is entirely
  `<!-- kaji-follow-up-issue: <digits> -->`, and in the follow-up body only a line that is entirely
  `<!-- kaji-follow-up-parent: <parent issue_ref> -->`, is a marker. Lines that contain the same string as part of the line
  (tables, inline code, descriptive text), lines whose ID is not digits, and lines containing a CR inside the line are not counted. Before comparing,
  remove only the CR at the end of each line (CRLF bodies are accepted)
- An existing follow-up is used only when it is **open** and its title and parent marker match
- When the Issue a marker refers to is closed, unfinished items remain in the parent but the tracking Issue is closed.
  A human resolves it by updating the parent body, reopening the follow-up, or deleting the marker line

A transfer does not mean the checks are complete. For each item of the follow-up Issue, the person carrying it out records concrete evidence in a comment
and updates it to `[x]`. After all items are complete, the maintainer reviews the evidence and closes the Issue.
`/kaji-maintainer-sweep` reads the follow-ups whose time has come, and only after the maintainer approves the shown plan
writes the evidence comment, checks the items, and closes the Issue (that close counts as the maintainer's close).

## Check timing formats

The source of truth for the format of `## When it can be checked` in a follow-up Issue, or of `#### When it can be checked`
placed inside `### Post-workflow checks` of the parent Issue. The watching skill (`/kaji-maintainer-sweep`) reads this format by machine and checks only the follow-ups
whose time has come. kaji-issue-create does not duplicate the table; it refers to this section. `kaji close finish` decides with the same code as the watching skill.

Right below the heading, write one condition per line as bullets. With several lines, the time has come when all of them are met (AND).
A full-width parenthesis `（…）` at the end of a line is a note on the reason and is not used in the decision. If there is no condition to wait for, write `- 即時`.

| Form | When the time has come |
|---|---|
| `- 即時` | Always |
| `- 日付: YYYY-MM-DD 以降` | Today ≥ the date |
| `- close: #<n> の close の後` | Issue #n is closed |
| `- release: vX.Y.Z の後` | GitHub Release vX.Y.Z is published (not a draft); a tag alone does not count |
| `- その他: <自由記述>` | Not decided by machine (a person or an LLM decides from the body) |

- **Parameters**: replace `YYYY-MM-DD` with a date, `#<n>` with an Issue number, `vX.Y.Z` with a release version,
  and `<自由記述>` with any non-empty free text. Write every other part exactly as in the table
- **How `release:` is decided (reference)**: `gh release view vX.Y.Z --json isDraft --jq .isDraft` succeeds and
  returns `false`. When the Release does not exist (only a tag, or not created yet), the command fails,
  and the time has not come. A prerelease is not a draft, so it counts as published
- **AND and `その他:`**: when `その他:` is included, the machine decision alone does not settle that the time has come.
  When all other lines have come, a person or an LLM decides from the body
- **Non-standard forms**: forms not in the table (for example `営業日:` / `deploy:` in a consuming repo) are not used in kaji's standard.
  If you write one, write it as free text of `その他:`
- **What the transfer writes**: `kaji close finish` copies a line in one of these forms as it is, with its note. A line in
  another form becomes `- その他: 親の記載「<元の行の本文>」は標準の書き方ではない`. When the parent has no entry, it does not
  default to `- 即時`; it writes `- その他: 親 Issue #<n> に確認できる時期の記載がない。` with a note to decide from the items

Example:

```markdown
## When it can be checked

- release: v0.25.0 の後
- close: #546 の close の後（check after the watching skill is introduced）
```
