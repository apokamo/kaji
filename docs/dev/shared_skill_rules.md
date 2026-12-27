# Shared Skill Rules

[日本語版](shared_skill_rules.ja.md)

Defines the responsibility boundaries of skills used across workflows.

## Responsibilities of `/kaji-i-pr`

- Resolving the worktree / branch
- Checking for uncommitted changes
- Writing the title and body of the PR
- `kaji issue create-pr`: push and creation of the PR (calling `gh pr create` directly is forbidden. Placeholders in Skill markdown use `[issue_id]` / `[issue_ref]`)

## Responsibilities `/kaji-i-pr` does not have

- Judging workflow-specific completion criteria
- Judging the individual dev / docs-only rules
- Judging whether new permanent docs or bundled docs are appropriate
- Judging the review again on another skill's behalf. For the dev workflow `kaji issue create-pr` only confirms that the passed version and criteria are unchanged

The workflow-specific final judgment belongs to `kaji-issue-review-code` (after a fix, `kaji-issue-verify-code`) or `kaji-i-doc-final-check` (`kaji-issue-small-change-review` in custom `dev-small`).

## Responsibility boundaries of the review cycle

| Responsibility | Skill in charge |
|------|-----------|
| New findings | `kaji-issue-review-design`, `kaji-issue-review-code`, `kaji-i-doc-review` |
| Fix confirmation (new findings are limited to regressions caused by the fix, which count toward the verdict) | `kaji-issue-verify-design`, `kaji-issue-verify-code`, `kaji-i-doc-verify`, `kaji-pr-verify`, `kaji-incident-verify` |
| Independent review and final check for dev-small | `kaji-issue-small-change-review` (`review-change` makes new findings, `verify-change` confirms fixes; new findings are still allowed for the parts the full review has not yet covered) |

To guarantee that the review cycle converges, the `fix/verify` family (`kaji-issue-fix-*` / `kaji-issue-verify-*` / `kaji-pr-fix` / `kaji-pr-verify` / `kaji-i-doc-fix` / `kaji-i-doc-verify` / `kaji-incident-fix` / `kaji-incident-verify`)
aligns its handling of rebuttals with [`_shared/rebuttal.md`](../../.claude/skills/_shared/rebuttal.md).
The fixing side answers with a disposition table (`同意` (agree) / `反論` (rebut)), and the verifying side decides acceptance per row of the disposition table using the shared result categories.
New findings on the verifying side are limited to regressions caused by the fix, and they always count toward the verdict (`rebuttal.md` § 5). Discoveries unrelated to both the previous findings and the fix do not count toward the verdict and are only reported.
However, the checks listed in `rebuttal.md` § 5 do not narrow their scope: the full review and the HEAD-time checks of `verify-change`, the tests and the gate that `kaji-issue-verify-code` and `kaji-pr-verify` run (when they fail, the verdict is never `PASS`), and the re-review by `kaji-issue-review-ready` after fix-ready.
For the final check of the docs workflow (`kaji-i-doc-final-check`), a `BACK` verdict from the second run on must have one of the 3 reasons in `rebuttal.md` § 6.
The six design and code skills (`kaji-issue-review-*` / `kaji-issue-fix-*` / `kaji-issue-verify-*` for design and code) also follow [`_shared/review-proportionality.md`](../../.claude/skills/_shared/review-proportionality.md). Its § 2 is the only definition of `Must Fix` for these skills: a violation, real harm on a path that occurs in supported use, or an irreversible loss or safety problem. The review reports every other finding as `Should Fix`, which is not a reason for a send-back, and writes the required outcome and its reason for each Must Fix item. The fix keeps an agreed fix proportionate, and can rebut a finding that meets none of the definition as `Not a Must Fix`. The verify judges that rebuttal by the same definition, and accepts an alternative fix that meets the outcome. Other skills do not use this file; in their reviews only the four conditions of `rebuttal.md` § 2 allow a rebuttal.

## Shared reference documents

| Shared rule | Path | Purpose |
|-----------|------|------|
| Principles shared by every step | `.claude/skills/_shared/principles.md` | Read in every agent step, through the step prompt, and by the skills that decide a policy outside a workflow (`kaji-issue-create` / `kaji-grill-me` / `kaji-issue-policy-check`). Detailed rules do not go here |
| Worktree path resolution | `.claude/skills/_shared/worktree-resolve.md` | Get the worktree path from the NOTE block in the Issue body |
| Reporting unrelated problems | `.claude/skills/_shared/report-unrelated-issues.md` | Procedure for reporting unrelated problems found during work |
| Rebutting review findings | `.claude/skills/_shared/rebuttal.md` | Rules for the disposition table, when a rebuttal is allowed, result categories, regressions caused by the fix, and send-backs from the final check of the docs workflow |
| Committing a fix | `.claude/skills/_shared/fix-commit.md` | Used by `kaji-issue-fix-code` and `kaji-pr-fix`: checking the changes that are already in the worktree, the pass condition of the gate, and committing only the files of the fix |
| Tests and gate when confirming a fix or reviewing a PR | `.claude/skills/_shared/verify-gate.md` | Used by `kaji-issue-verify-code`, `kaji-pr-verify`, and `kaji-review` (when the code review did not pass the head of the PR): what to run, the pass condition, and sorting the failures |
| `Must Fix`, required outcomes, and proportionate fixes | `.claude/skills/_shared/review-proportionality.md` | Used only by the design and code review / fix / verify skills: the definition of `Must Fix`, the required outcome and reason of a Must Fix item, the scope of an agreed fix, the three-item comparison for rebuttal condition 4, the `Not a Must Fix` rebuttal, and verifying an alternative fix, another path with the same cause, and added responsibilities |
| Critical decisions and provenance | `.claude/skills/_shared/critical-decision-checklist.md` | Classification of human decisions / AI assumptions / one-way doors and the stop conditions |

## Propagating critical decisions (shared)

`kaji-grill-me` / `show-and-grill` / `kaji-issue-review-ready` / `kaji-issue-design` / `kaji-issue-review-design` use
[`critical-decision-checklist.md`](../../.claude/skills/_shared/critical-decision-checklist.md)
as the single source of truth. They propagate the source of truth and critical policies a human specified to later stages,
and distinguish AI assumptions through provenance. A gap that adding text can fix is `RETRY`; a one-way door
with no human decision is `ABORT`, and the decision is not delegated to an AI fix step.

Only `kaji-grill-me` / `show-and-grill` (a human picks one of them) are human front-loading outside the
workflow; they ask about open decisions and fix them in the Issue body. The 3 later skills inspect and propagate those decisions inside the unattended workflow and do not
make new human decisions on a human's behalf.

## Execution deadline and checkpoint (shared)

The hard deadline of an agent step is not extended, and can be checked through the prompt context variables `attempt_deadline_utc` /
`step_timeout_seconds` (Issue #421). A skill that does long-running work checks the remaining time, and when it cannot
finish within the deadline, it completes its external side effects and then saves the verdict last. The status must be one of the status candidates in the prompt.
For how to write the rules, see [skill-authoring.md](skill-authoring.md) § Execution deadline and pre-deadline checkpoint.
The placement rules for long-running acceptance at the design stage belong to `kaji-issue-design` / `kaji-issue-review-design`.

## Verdict persistence (shared)

When its work is done, every workflow skill leaves its verdict through 3 paths: **the artifact `verdict.yaml` (primary) + the `---VERDICT---` block at the end of the work-report Issue comment (fallback) + stdout (compatibility)** (Issue #220). The harness injects the absolute path of the attempt to save to through `verdict_path` (env `KAJI_VERDICT_PATH` for exec_script) (an agent step does not write `verdict_path` directly; it atomically publishes validated content with `kaji verdict publish` in the prompt. Issue #568), and the resolution order is artifact → comment → stdout (exec / exec_script steps do not look at comments; artifact → stdout only. Issue #449). Do not add a dedicated verdict comment; appending the block to the end of the existing work-report comment is enough. For details, YAML examples, and the plan to phase out stdout, see [skill-authoring.md](skill-authoring.md) § Verdict output rules.

## Backward compatibility (shared)

Following ADR 008 ([`docs/adr/008-no-backward-compat-layer.md`](../adr/008-no-backward-compat-layer.md)),
kaji **does not write backward-compatibility layers**.

- Do not implement reading of old formats, fallbacks, or version branching in skills / the harness.
  Reviews (by humans and agents alike) do not point out or request the addition of compatibility fallbacks.
- Breaking changes state **3 elements** (the contract that breaks / how to determine the impact / how to apply the change)
  in the BREAKING section of the CHANGELOG / GitHub Release notes. Step 3 of the `/kaji-release` skill
  checks that these 3 elements are covered.
- A fail-safe that does not perform destructive operations in an ambiguous state (e.g. do not overwrite and ABORT when detection is impossible) is
  a permanent safety design, not backward compatibility, and is outside the scope of this rule (still recommended).

## Verdict marker contract (producer / consumer)

Cross-skill contracts (BACK re-entry detection and the like) live in the **CLI / harness layer**,
not in the prose of SKILL.md (ADR 008 decision 3). The verdict marker of `kaji issue comment` is used as the
agreed point for judgment comments. **The source of truth for the contract is the CLI code** (`build_kaji_verdict_marker`
+ vocabulary validation in `kaji_harness/providers/markers.py`); this section is a guide to it.

- **producer (a skill that issues a judgment)**: when posting a judgment comment, it **always adds**
  `--verdict-step <step> --verdict-status <STATUS>`. The CLI deterministically embeds
  `<!-- kaji-verdict: step=<step> status=<STATUS> -->` in line 1 of the body.
  `<STATUS>` must match the status the skill returns in `---VERDICT---`.
  Conditional output such as "add it only on BACK" is **forbidden** (forgetting it silently breaks the contract;
  this is exactly how the bug that led to this marker happened).
  - Current producers: `kaji-issue-review-code` / `kaji-issue-implement` /
    `kaji-issue-review-design` / `kaji-issue-design` / `kaji-update-starter` /
    `kaji-review-starter-update` / `kaji-release-starter` / `kaji-issue-small-change-execute` /
    `kaji-issue-small-change-review` / `kaji-issue-review-ready` / `kaji-issue-fix-ready` /
    `kaji-issue-fix-design` / `kaji-issue-verify-design` / `kaji-issue-fix-code` /
    `kaji-issue-verify-code` / `kaji-i-doc-update` / `kaji-i-doc-review` / `kaji-i-doc-fix` /
    `kaji-i-doc-verify` / `kaji-i-doc-final-check` / `kaji-worktree-prepare` / `kaji-issue-close`
  - `kaji-issue-close` posts its report comment only on PASS, so it always adds
    `--verdict-status PASS` (on ABORT it posts no comment and prints the verdict to stdout)
  - For `kaji-issue-start`, it is not SKILL.md but the exec_script entry (`kaji_harness.issue_start`) that
    posts the report, only on PASS, with the same marker `<!-- kaji-verdict: step=start status=PASS -->`
    (Issue #569. No metadata is added. On ABORT no comment is posted)
  - `kaji-update-starter` / `kaji-review-starter-update` repeat `--verdict-meta key=value` to
    embed target / base / candidate in the marker. `kaji-release-starter` is a consumer of the resolver and
    does not add meta to its own verdict marker. `kaji-issue-review-code` adds `head` (the reviewed 40-character SHA) and
    `criteria` (the `digest` of `kaji issue criteria`), and `kaji-issue-verify-code` adds `head`, whatever the status.
    `kaji issue create-pr` and `kaji issue read-verdicts --for review` read them. Keys are `^[a-z][a-z0-9_]*$`, values are
    `^[A-Za-z0-9][A-Za-z0-9._/-]*$`. Markers without meta remain valid as before
- **read-verdicts consumer (a step that reads past judgments when it starts)**: `kaji issue read-verdicts <issue_id>
  --for <step_id>` selects the past verdicts that the step `<step_id>` reads (Issue #720). A skill contains only the
  call and how it handles the result; it never matches the marker with its own bash / `jq`. The source of truth
  for the rules is `READ_RULES` in `kaji_harness/verdict_history.py`; this table is a guide to it.

  | `--for` | Skill | What it reads |
  |---|---|---|
  | `review-ready` | `kaji-issue-review-ready` | Whether this is the re-review: the latest `review-ready` `RETRY` is followed by a `fix-ready` `PASS` and by no `review-ready` marker (`state`: `rereview` / `normal`) |
  | `design` | `kaji-issue-design` | Open send-backs: `BACK` / `BACK_DESIGN` of any step. Only a `final-check` `BACK_DESIGN` is consumed by a later `design` `PASS`; for the others, `latest_open_after_pass` tells whether the latest one came after the last `design` `PASS` |
  | `implement` | - (for a workflow of your own) | Open send-backs: `final-check` `BACK_IMPLEMENT` without a later `implement` `PASS`. No kaji skill uses it: the dev workflow of kaji has no `final-check` |
  | `doc-update` | `kaji-i-doc-update` | Open send-backs: `final-check` `BACK` without a later `doc-update` `PASS` |
  | `final-check` | `kaji-i-doc-final-check` | The total number of its own `BACK` / `BACK_DESIGN` / `BACK_IMPLEMENT`, including past runs and consumed ones |
  | `fix-ready` | `kaji-issue-fix-ready` | The latest `review-ready` comment, which must be a `RETRY`. An invalid latest marker stops with exit 5; it never goes back to an older `RETRY` |
  | `fix-design` | `kaji-issue-fix-design` | The latest `RETRY` of `review-design` / `verify-design` |
  | `fix-code` | `kaji-issue-fix-code` | The latest `RETRY` of `review-code` / `verify-code` |
  | `change` | `kaji-issue-small-change-execute` | The latest `change` `RETRY`. None on the first run, which is a normal result |
  | `fix-change` | `kaji-issue-small-change-execute` | The latest `RETRY` of `review-change` / `verify-change` |
  | `review-change` | `kaji-issue-small-change-review` | The latest `change` `PASS` |
  | `verify-change` | `kaji-issue-small-change-review` | The latest `fix-change` `PASS`, and the latest `RETRY` of `review-change` / `verify-change` |
  | `review` | `kaji-review` | The version that the code review passed: the latest verdict of `review-code` / `verify-code` when it is a valid `PASS` with `head`. The same selection as `kaji issue create-pr`. None (docs, dev-small, a later `RETRY`) is a normal result with the reason |

  - Output and exit codes: [github-mode.md](../cli-guides/github-mode.md) § 2.1.1. On any exit code other than 0 the
    skill returns `ABORT`. "Zero send-backs" and "first run" appear only as results with exit code 0
  - The two ways of counting send-backs (`design` / `implement` / `doc-update` and `final-check`) follow
    `.claude/skills/_shared/rebuttal.md` § 6
  - It never reads artifacts. To read the latest verdict of one step, with the artifact fallback, use `resolve-verdict` below
- **resolve-verdict consumer**: `kaji issue resolve-verdict <issue_id> --step <step>
  [--require-meta <key>]... [--run <run_id> | --current-verdict-path <path>]` selects the
  single latest comment for the target step and returns `step / status / meta / created_at` JSON. Not found, an invalid latest marker,
  and missing required meta fail closed with distinct non-zero exits. A later RETRY / ABORT structurally
  invalidates an earlier PASS. **As long as a marker exists**, no artifact is read at all (an invalid marker or missing required meta is
  not rescued either)
  - **artifact fallback**: only when no marker exists and there is a run context, it resolves from the `verdict.yaml`
    of the **latest attempt** of that run (if the target step was never run, the recovery source run in
    `recovery-chain.json`). It does not go back to earlier attempts. The run context comes from, in order, an explicit option
    (a harness step passes the injected `[verdict_path]` to `--current-verdict-path`; a human uses
    `--run`) > the environment variable `KAJI_VERDICT_PATH` (injected by the runner into exec / exec_script steps).
    If it cannot be determined, exit 4 as before
  - **Telling outputs apart**: only for artifact resolution does it return `source: "artifact"`, `run_id` / `requested_run_id` /
    `attempt` / `verdict_path` / `ended_at` (`meta` is always `{}`, and there is no `created_at`).
    If there is no `source` key, it was resolved from a marker. If the latest attempt cannot be used (`verdict.yaml` missing or corrupted,
    an abnormal end or status mismatch in `result.json`), exit 7. If `--require-meta` is given
    when resolving from an artifact, exit 6
  - **Time comparison**: newer/older comparisons use `created_at` for markers and `ended_at` for artifacts, compared **as ISO 8601
    times** (not as strings, because `Z` and `+00:00` notations differ). A consumer that needs a newer/older
    comparison when `ended_at` is `null` (time unknown) stops instead of guessing
- **Vocabulary**: `--verdict-step` is `^[a-z][a-z0-9_-]*$`, and `--verdict-status` is
  `PASS` / `RETRY` / `ABORT` / `BACK` / `BACK_<UPPER>` (`BACK_[A-Z0-9_]+`, consistent with
  [`workflow-authoring.md`](workflow-authoring.md) § `BACK_*` grammar). Invalid vocabulary or
  specifying only one of the flags fails loud (exit 2).
- **BREAKING application guide**: if a downstream repo customizes skills that post judgment comments,
  the producer side adds `--verdict-step/--verdict-status` to the posting command
  (replacing one call line), and the consumer side calls `kaji issue read-verdicts` as `kaji-issue-design` Step 1.6 does.

## Skill files

- Real files: `.claude/skills/`
- Compatibility path: symlinks in `.agents/skills/`

When adding or renaming a skill, update `.claude/skills/` first, then add a symlink in `.agents/skills/`. For a skill used by a codex step, a symlink is required somewhere between the step's workdir and the Git repo root (usually `.agents/skills/` at the repo root); if it is missing, preflight reports an error ([skill-authoring.md](./skill-authoring.md)).

## Auto-close keyword avoidance

### GitHub specification (official)

Under `provider.type='github'`, the following patterns (case-insensitive, detected at word boundaries)
in a **PR description** (and in commit messages merged into the default branch)
are interpreted as auto-close keywords, and the issue is closed automatically when the PR is merged into the default
branch (specification:
[Linking a pull request to an issue using a keyword](https://docs.github.com/en/issues/tracking-your-work-with-issues/linking-a-pull-request-to-an-issue#linking-a-pull-request-to-an-issue-using-a-keyword)).

- `Closes #N` / `Closing #N` / `Close #N` / `Closed #N`
- `Fixes #N` / `Fix #N` / `Fixed #N`
- `Resolves #N` / `Resolve #N` / `Resolved #N`

The issue reference forms are `#N` / `owner/repo#N` / issue URL. GitHub's closing
patterns do **not** include the `Implements` family, but this convention includes it as an extra rule that the kaji workflow
suppresses at the source (conservative defense).

Furthermore, per the GitHub specification, **the "link" between a PR and an issue and auto-close on merge are inseparable**.
When a linked PR is merged into the default branch, the linked issue is closed
automatically. This is a property of the link itself, independent of how the link was created (closing keyword / manual link in the sidebar /
`createLinkedBranch`) (specification:
[Linking a pull request to an issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)).
Therefore "showing the linked PR on the Issue while avoiding auto-close" cannot be achieved by
how keywords are written; it can be achieved only through the repository setting described below.

### Prerequisite: auto-close is disabled in the repository settings

This convention assumes that the following repository setting is **disabled**.

| Item | Content |
|------|------|
| Setting name | **Auto-close issues with merged linked pull requests** |
| Location | Settings → General → Features → Issues |
| State in this repository (apokamo/kaji) | **Disabled** (merging a linked PR does not close the issue automatically) |
| Verification through the API | **Not possible**. The field is exposed neither in REST (`gh api repos/<owner>/<repo>`) nor in GraphQL, so it cannot be verified mechanically |

- If this setting is enabled again, merging a PR generated by `/kaji-i-pr` closes the issue
  unintentionally. kaji is operated on the premise of an explicit close through `/kaji-issue-close`, so
  **do not change the setting**.
- When **reusing the skills in another repository**, disabling the same setting is a prerequisite.
  In an environment where it cannot be disabled, you need to switch to an operation that does not use the live closing keyword in the PR description
  (giving up the linked PR icon).

### Closing keyword in the PR description (allowed / required for `/kaji-i-pr` only)

- **The PR description generated by `/kaji-i-pr` includes one line with a live closing keyword (`Closes` +
  `#` + issue number)** (written as `Closes [issue_ref]` in the template).
  This is because it is the only way to automate the PR↔Issue association (the linked PR shown in the Issue sidebar / list)
  (there is no public API to manually link an existing PR to an issue).
- With that one line as the **exception**, the rest of the PR description (the body of Summary / Changes /
  Test Plan and so on) must not contain close keyword + `#N` notation, following the shared convention below.
- **The avoidance convention on the commit body side (including the merge commit message) stays in place** (next section).
  GitHub's auto-close has 2 paths, via a linked PR and via a commit message, and
  the repository setting suppresses only the former. There is no guarantee it covers the commit-message path (where the issue is closed when the commit reaches the default
  branch), so the avoidance convention is kept.

### Shared convention (specification-based / required)

Required for the **commit body** and the **PR description** (except the `Closes [issue_ref]` line of `/kaji-i-pr`)
that a skill generates:

- Do not write text where `#` + digits immediately follows a close keyword (`Clos(e[sd]?|ing)` / `Fix(e[sd]|ing)?` / `Resolv(e[sd]?|ing)` /
  `Implement(s|ing|ed)?`). When you need to write an example sentence:
  - make the number part a `<N>` placeholder (e.g. `Fix #<N>` / `Closes #<N>`)
  - or separate the keyword and `#` as string literals
    (e.g. `` `Clos``es #1` ``)
- To refer to a review item index, use `Must Fix item N` / `Must Fix 指摘 N` / `point N` and the like,
  and avoid `#` notation adjacent to a close keyword such as `Must Fix #N` / `(Fix #N)`
- Refer to issues explicitly in the `gh:N` form or as `Issue N` (avoid a bare `#N`)

#### Choosing a placeholder convention

| Use | Recommended notation | Example | Notes |
|------|---------|-----|------|
| Literal example sentences in specs / APIs | `#<N>` placeholder | `Fix #<N>` / `Closes #<N>` | Making `<N>` explicit distinguishes it from a raw hazard for both the close keyword pattern and grep |
| References to review items / findings | `item N` form | `Must Fix item 3` / `指摘 5` | No `#`, so not subject to auto-close |
| Issue references on the forge | `gh:N` form / `Issue N` notation | `close gh:7` | Avoid a bare `#N` |
| When adjacent through punctuation | A placeholder that does not rely on putting 1 or more whitespace characters between the keyword and `#` | `(closes-pattern: item N)` instead of `(Closes #<N>)` | Matching happens at word boundaries even inside punctuation, so avoid the adjacent placement itself

### kaji's extra operating rules (outside the specification / conservative defense)

Extra rules that are **not** covered by the GitHub specification, but that the kaji workflow suppresses at the source:

- **Do not use square-bracket notation such as `Must Fix [N]` / `Fix [N]` either**. It is not a GitHub closing pattern,
  but to avoid accidents where `[` `]` get rewritten to `#` when review workflow output is later copied
  into a commit / PR description, unify the index itself in the `item N` / `指摘 N` form
- **Do not use the `Implements #N` family either**. It is not a GitHub closing pattern, but
  make it a placeholder in preparation for false detections / external tools following suit
- **Avoid `#N` notation in `kaji issue comment` bodies as well**. An Issue comment alone does not
  close an issue, but this prevents, at the source, carrying the hazard in when comment content is later copied
  into a commit / PR description
- **Design documents under `draft/design/` are out of scope** (GitHub scans only the PR description).
  However, do not quote or summarize their content in a commit body / PR description (write only the path)

### Affected skills

`/kaji-issue-design`, `/kaji-issue-implement` (Step 8.5
pre-handoff review output), `/kaji-issue-review-design`, `/kaji-issue-review-code`,
`/kaji-issue-fix-design`, `/kaji-issue-fix-code`, `/kaji-i-doc-review`, `/kaji-i-doc-fix`, `/kaji-pr-fix`,
`/kaji-pr-verify`, `/kaji-i-pr`, `/kaji-i-doc-final-check`,
`kaji-issue-small-change-execute`, `kaji-issue-small-change-review` (dev-small)

### Push / post-push verification

- **Before push**: grep the commit bodies in the relevant range and confirm there is no hazard pattern:
  ```bash
  git log <range> --format='%B' | \
    grep -iE '\b(clos(e[sd]?|ing)|fix(e[sd]|ing)?|resolv(e[sd]?|ing)|implement(s|ing|ed)?)\s*:?\s*#[0-9]'
  ```
  If even 1 line matches, amend the commit to use a placeholder before pushing.
  In the PR description, the only match must be **the single `Closes <issue_ref>` line of the `/kaji-i-pr` template**
  (turn any other match into a placeholder). `kaji issue create-pr` checks this before it writes anything, also for the
  `owner/repo#N` and issue URL forms, and does not create the PR until it holds. Grep the body passed to `gh pr edit`
  yourself.
- **After push** (also when the PR was not created): confirm that no unintended close happened:
  ```bash
  # List open issues (find the N that disappeared compared with before the push)
  gh issue list --repo <owner>/<repo> --state open

  # Check how that N was closed
  gh issue view <N> --repo <owner>/<repo> --comments

  # reopen
  gh issue reopen <N> --repo <owner>/<repo>
  ```
  Replace the hazard notation in the offending commit with a placeholder by amend / an additional commit,
  and also fix the source that generates it (skill markdown / prompt) so the workflow does not regenerate it

Apply the same convention when adding or changing example sentences in skill SKILL.md files / under docs, and align them to the placeholder
form (`Fix #<N>` / `Closes #<N>` / `Must Fix item N`).
