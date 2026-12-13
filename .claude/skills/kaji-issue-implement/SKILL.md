---
description: Implements a feature with a TDD (test-driven development) approach, based on the design document (draft/design/).
name: kaji-issue-implement
---

# Issue Implement

Implements with Red → Green → Refactor, treating the approved design document as the contract.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After the design review is complete and approved | ✅ Required |
| Design review not yet complete | ❌ Wait |

**Position in the workflow**: design → review-design → **implement** → review-code → kaji-i-dev-final-check → kaji-i-pr → close

## Input

### Via the harness (context variables)

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it; otherwise use the first argument of `$ARGUMENTS`.
On a manual run, `issue_ref` is `#<issue_id>`.

## Loading policy (progressive disclosure)

At the start, Read **only** [implement-quickref.md](../../../docs/dev/implement-quickref.md).
Read the source-of-truth docs, references, and templates when they become necessary, following the quickref's mapping table and the instructions of each Step.

- Do not re-Read the whole of a file you have already read. Locate the needed part with `rg -n '^##? '` or similar, and read only the target section.
- Re-Reading a whole file is allowed only when (a) its content is not in the current session, (b) the file has changed since the last Read, or (c) the target range alone is not enough to decide. Record the reason in your working notes.
- Do not get the same content through both shell `cat` and the Read tool.
- For rule text, the source-of-truth docs take precedence. The quickref and this skill hold only rule summaries, loading timing, and procedures.

## Prerequisites

- `/kaji-issue-start` has been run
- The design document has been created with `/kaji-issue-design`
- The design review has approved it

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated issues

## Procedure

### Step 1: Get the worktree information

Resolve the absolute path following [_shared/worktree-resolve.md](../_shared/worktree-resolve.md), and use that path from here on.

### Step 1.5: Check the execution deadline

The hard deadline of an agent step is not extended; if `verdict_path` has not been published when it is reached, the harness
force-terminates the session (source of truth: [workflow-authoring.md § timeout and attempt deadline](../../../docs/dev/workflow-authoring.md#timeout-and-attempt-deadline)).
So that progress is not lost to a deadline even while work moves forward normally, manage the remaining time with the following rules.

1. **At the start**: record the context variables `attempt_deadline_utc` / `step_timeout_seconds`.
   If the variables are absent (manual run, etc.), do not apply the rules of this Step.
2. **Taking over the checkpoint of the previous attempt**: treat the most recent comment that meets all of the following conditions
   as the checkpoint comment, and resume from its "remaining work" (implement's self-RETRY has no `resume:` and is a fresh session,
   so the Issue comments and the worktree are the only path for handing over information).
   - Line 1 of the body is `<!-- kaji-verdict: step=implement status=(RETRY|ABORT) -->`
   - Line 2 or later has the heading `## Pre-deadline checkpoint (implement)` (added in item 7. It is the identifier that prevents
     mistaking an ABORT comment unrelated to the deadline for a takeover source). Match this heading by meaning, following the reading
     rules of [_shared/output-language.md](../_shared/output-language.md) § 3 (existing comments use the Japanese heading of the
     `ja` column of the heading table)
   - There is no later `PASS` / `BACK` marker comment of `step=implement`

   When a human resumes a checkpoint that ended with ABORT via `kaji run … --from implement`, it is taken over by the same rule.
3. **Reserve time R** (spent on commit, Issue comment, and saving the verdict):
   `R = min(max(300 seconds, 0.1 × T), 0.25 × T)` (T = `step_timeout_seconds`). R is always at most 25% of T, so
   working time remains even with a short timeout. Examples: T=120 → R=30 seconds, T=300 → R=75 seconds, T=1800 → R=300 seconds,
   T=3600 → R=360 seconds, T=6000 → R=600 seconds.
4. **Check points**: (i) before starting a long-running task such as the full test run / the `commit` gate (Step 7) / a nested workflow / calling an external agent,
   (ii) each boundary of Steps 3–8.5. Compute the remaining time (`attempt_deadline_utc` − current time) with `date -u +%Y-%m-%dT%H:%M:%SZ`,
   and if "estimated duration + R > remaining time", do not start a new long-running task; move to the checkpoint of item 7.
   For the estimate, prefer measurements from the same session / Issue comments; otherwise estimate conservatively. If the remaining time is
   already < R at a boundary, do no new commit or verification and move immediately to a minimal checkpoint. The displayed deadline is an
   estimate based on the wall clock at the start; if the wall clock runs faster than the monotonic clock during the run, it looks shorter than
   the real remaining time (the safe side), and if it runs slower, it looks longer. The error on the late side is meant to be absorbed by R,
   but arbitrary clock corrections are not guaranteed. So wrap up before eating into R.
5. **Stopping when completion is impossible or there is no progress** (do not spend cycles repeating the same checkpoint):
   - If the estimate of one required task + R exceeds **the whole of T** (it fits in no attempt), do not repeat the checkpoint, and
     do not choose RETRY in the status decision of item 6. If it is caused by the design, use BACK; otherwise use ABORT, and in the
     suggestion write "review the step timeout, or separate the acceptance" as a matter for human judgment.
   - If this attempt reaches a checkpoint again without progress (any of: a new commit, a completed verification, a reduction of the
     remaining work) since the taken-over checkpoint (item 2), do not choose RETRY; use ABORT (same suggestion as above).
   - If the design document places a long-running acceptance in implement without a bounded rationale, treat it as caused by the design: BACK.
6. **Deciding the status (before posting the comment)**: decide the desired status from the situation, check whether it is among the
   prompt's status candidates (the keys of `step.on`), and fix **the actual status S**.
   - Pre-deadline checkpoint (with progress): if RETRY is a candidate, `S = RETRY`; otherwise `S = ABORT`
   - Completion impossible / no progress in item 5: `S = ABORT`
   - Caused by the design: if BACK is a candidate, `S = BACK`; otherwise `S = ABORT`
   - If ABORT is not a candidate either, do not checkpoint and keep working (do not output a status that does not exist)
7. **Checkpoint procedure** (keep verdict-last. Make S match in four places: the marker, the block at the end of the comment, stdout,
   and `verdict_path`):
   - Commit changes that pass the `commit` gate of Step 7 as usual. Do not commit WIP that does not pass; leave it in the worktree
     (do not break the repository's rule that the `commit` gate passes before every commit).
   - Post the checkpoint comment with `kaji issue comment [issue_id] --commit --verdict-step implement --verdict-status S`.
     Start the body with the heading `## Pre-deadline checkpoint (implement)`, and write the completed work (commit SHAs),
     a summary of the uncommitted diff, the verification that was running and its result, the remaining work and how the next attempt
     should start, and the remaining time at the check; at the end, add a `---VERDICT---` block with `status: S`.
   - Then output the verdict with the same `status: S` to stdout, and finally publish it to `verdict_path` with the prompt's
     `kaji verdict publish` (do not write `verdict_path` directly. Even if the session stops before the artifact is published and the
     comment fallback is read, the allowed status S is resolved).
   - If `S = ABORT`, write in the suggestion how to resume with `kaji run <workflow> [issue_id] --from implement` (with
     `--reset-cycle` if needed) and the matters for human judgment from item 5.
8. **Cycle limit**: the checkpoint's `RETRY` also counts toward the `implementation` cycle, and when the limit is reached the runner
   stops with `on_exhaust: ABORT`. Do not fake the status as `PASS` or similar to avoid the limit. Even on the attempt where
   `cycle_count` == `max_iterations`, return `RETRY` with the same procedure (a human decides whether to resume with `--reset-cycle`).

### Step 2: Resolve the design document and read it only once

1. If the context has `design_path`, use `[worktree_dir]/[design_path]`.
2. Otherwise, list only the file names of `draft/design/issue-[issue_id]-*.md` and resolve the candidate. Do not `cat` the content.
3. If there are 0 candidates or several and one cannot be determined uniquely, do not start implementing; send it back to the design phase.
4. Read the resolved design document **only once** with Read, and take "Interface", "Test strategy", and "Affected documents" as the working contract.

When re-entering through BACK or similar and the design document has changed since the last Read, first read only the diff and the changed sections. Re-Read the whole only when the changed range is not enough to decide.

### Step 2.5: Baseline Check

Only at this point, Read [docs/dev/baseline-check.md § At the start of implement](../../../docs/dev/baseline-check.md#at-the-start-of-implement) and
[§ artifact schema](../../../docs/dev/baseline-check.md#artifact-schema),
and check `[worktree_dir]/.kaji-artifacts/baseline/baseline.json`. Do not search comments as the source of truth.

- If the artifact is missing, fails Pydantic validation, or `measured_commit` is not an ancestor of HEAD, stop and
  advise re-running the baseline step
- `clean`: continue
- `not_applicable`: continue like `clean`, with no known-failure allowance (Step 7 runs the full `commit` gate as is)
- `known_failures`: pass the paths of "Change scope" in the design document to `--evaluate --scope <path>`.
  Stop if `stop: true`, or if it affects the semantically same feature
- `blocked` / `invalid`: stop, as a broken precondition that must never reach implement

### Step 2.6: Type decision and type-specific guide

```bash
kaji issue view [issue_id] --json labels --jq '[.labels[].name] | map(select(startswith("type:")))'
```

| Decision | Action |
|----------|--------|
| 0 or several type labels | Do not implement; send back to `/kaji-issue-review-ready` and return `ABORT` |
| `type:docs` | Direct to `/kaji-i-doc-update` and return `ABORT` |
| `type:feature` | Read `_shared/implement-by-type/feat.md` at this point |
| `type:bug` | Read `_shared/implement-by-type/bug.md` at this point |
| `type:refactor` | Read `_shared/implement-by-type/refactor.md` at this point |
| Any other `type:*` | Read the feat guide as the fallback |

The type-specific guide makes Steps 3–5 concrete; the text of this skill is the common framework.

### Step 2.7: Read the source of truth needed just before implementing

Following the quickref's "situation → source of truth" table, first locate the needed sections and Read them partially.

- Before implementing tests: resolve the `test` procedure with [_shared/project-procedures.md](../_shared/project-procedures.md) and read only the linked sections (the repository's test size definitions and test strategy conventions), and the sections that apply to the design
- **Before writing code**: resolve the `develop` procedure with [_shared/project-procedures.md](../_shared/project-procedures.md) and read the linked conventions (only the linked sections) before you write code. If it is not defined, write `develop: not defined` in the report and continue. Do not re-Read files whose identical content you have already read
- When deciding on docs updates: the relevant section of `docs/dev/documentation_update_criteria.md`
- When checking the Completion criteria: the relevant section of `docs/dev/workflow_completion_criteria.md`
- Only when the whole workflow or the return destination is unclear: the relevant section of `docs/dev/workflow_guide.md`

### Step 2.8: Re-entry from a final-check send-back

When re-entering from `kaji-i-dev-final-check`'s `BACK_IMPLEMENT`, answer the send-back's findings with a Disposition table
(source of truth: [_shared/rebuttal.md](../_shared/rebuttal.md) § 1 and § 6). Decide whether the send-back is open
(whether there is no `step=implement status=PASS` marker after the latest `step=final-check status=BACK_IMPLEMENT` marker).

```bash
# rebuttal: implement-reentry
# Match the whole of body line 1 against the CLI's marker grammar (kaji_harness.providers.markers) (a line followed by more characters is not a marker).
# A line with a duplicated metadata key is not a marker either, the same as the CLI's parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, REENTRY stays empty (ABORT below)
REENTRY=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    REENTRY=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[].body | marker]
      | to_entries
      | (map(select(.value.step == "final-check" and .value.status == "BACK_IMPLEMENT")) | last | .key // -1) as $back
      | (map(select(.value.step == "implement" and .value.status == "PASS")) | last | .key // -1) as $done
      | if $back < 0 then "none" elif $back > $done then "open" else "closed" end
') || REENTRY=""
fi
if [ -z "$REENTRY" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot decide whether this is a re-entry from a final-check send-back (kaji issue view / jq failed).
evidence: |
  Evaluating kaji issue view [issue_id] --json comments | jq ... failed, and REENTRY became an empty string.
  Going on with the normal flow without knowing whether the send-back is open would skip the Disposition table (_shared/rebuttal.md § 1).
suggestion: |
  Check the connection of the kaji CLI and the GitHub API, and re-run /kaji-issue-implement.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# open → a final-check send-back is open (build a Disposition table). none / closed → normal implementation
```

- **`open`**: build a Disposition table from the Remaining items of the latest `step=final-check status=BACK_IMPLEMENT` comment.
  Do not implement the `Rebuttal` rows. Put the Disposition table in the completion report of Step 9.
- **`none` / `closed`**: proceed as a normal implementation (no Disposition table needed).
- **When a pre-deadline checkpoint comes in between**: the checkpoint of Step 1.5 (`step=implement status=RETRY|ABORT`) is not a consuming marker;
  the send-back stays open as long as there is no `implement PASS`. Put the Disposition table as of that moment (including rows not yet started) in the checkpoint comment.
  The next attempt takes over the Disposition table of the latest checkpoint together with the checkpoint takeover of Step 1.5 item 2, and continues without rebuilding it.
  Put all rows of the final Disposition table in the completion report (`implement PASS`) (final-check reads this report).

### Step 3: Implement the tests (Red)

> At each boundary of Steps 3–8.5, check the remaining time as in Step 1.5 (when `attempt_deadline_utc` exists).

Follow "Test strategy" in the design document and the type-specific guide.

- For runtime code changes, write the designed tests first and confirm that they fail as expected.
- For docs-only / metadata-only / packaging-only changes, do not mechanically add permanent tests when the designed change-specific verification is enough.
- Decide the test size by resource constraints, and mark it `small` / `medium` / `large` the way the repository's `test` conventions say.
- Omitting tests the design requires, adding tests on your own that the design marked unnecessary, and skipping because of environment problems are forbidden.

Run the `test` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) in `[worktree_dir]` (`cd [worktree_dir] && <resolved test command>`).
If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).

### Step 4: Implement the feature (Green)

Follow the interface of the design document and make the tests pass with a minimal implementation.

Run the resolved `test` procedure again (same command as Step 3).

If the baseline is `known_failures`, keep fixing at the Green check too until the comparison procedure of Step 7b
finally reports no regressions.

### Step 5: Refactor

Improve readability and structure, and confirm that the tests still pass. Keep the additional measurements and safety-net contract of the type-specific guide.

### Step 6: Update docs

Update the documents marked as needing an update in "Affected documents" of the design document. Read the relevant section of `documentation_update_criteria.md` only when you need the decision boundary.

### Step 7: Quality check (required before committing)

Pass the repository's pre-commit gate, and keep the output so that it can be used both in Step 8.5 (input of the Pre-Handoff Review) and in Step 9 (evidence).

Run the `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) in `[worktree_dir]` (`cd [worktree_dir] && <resolved gate command>`), and quote the resolved commands and their sources in the evidence.
If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).
A failing gate command is a failed gate, never a success.

If the baseline artifact is `clean` or `not_applicable`, run every resolved gate command as is and record exit 0 and the full output (`not_applicable` gives no known-failure allowance). 7a / 7b below are its breakdown; do not run the same commands twice. The test output and the output of the other gate commands that Step 8.5 / Step 9 require are cut out of this output (do not re-run to get evidence).

Only when the artifact is `known_failures`, split into 7a / 7b. Even in this exception, do not omit any command or target of the resolved gate.

#### 7a. Non-test gate commands (exit 0 required)

Run every resolved gate command other than the plain test run, as is, on the same targets.

All items are required. If a command only checks (for example a format check), fix with the command the repository documents and run it again.

#### 7b. Test regression comparison

Replace the plain test run with the comparison procedure the repository documents, reached from the `commit` procedure
(see [_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact)). If no comparison procedure is documented, stop with `ABORT` as a missing required procedure (`no_entry`).

The comparison must report no regressions; do not treat an empty result or the exit code alone as success. A result saying that the comparison is impossible (for example a missing or stale baseline) means: stop.

7a / 7b above are the resolved gate, run separately on the same targets, only when there are baseline failures. If any of them does not meet the criteria, do not commit.

### Step 7.5: Staged check of the Completion criteria

Of the `## Completion criteria` in the Issue body, check the conditions that can be confirmed by the implementation, tests, and docs. Only when needed for the decision, partially Read the part around [workflow_completion_criteria.md § Evidence duties of each step](../../../docs/dev/workflow_completion_criteria.md#evidence-duties-of-each-step), and include the result in Step 9.

### Step 8: Commit

```bash
cd [worktree_dir] && git add <issue-scope-files> && git commit -m "<type-prefix>: implement <feature> for [issue_ref]"
```

Match the prefix to the Issue type, and do not stage unrelated changes.

### Step 8.5: Pre-Handoff Review (MANDATORY)

After the commit, Read [references/pre-handoff-review.md](references/pre-handoff-review.md) for the first time at this point, and carry out the capability branching, input, rubric, verdict loop, Issue comment posting, and iteration limit exactly as written.

This self-assessment returns only `Yes` / `No` / `With fixes` and does not issue the workflow's formal verdict. Removing or skipping its duties, or skipping the Issue comment evidence, is forbidden.

### Step 9: Implementation completion report

After the Pre-Handoff Review is complete, Read [templates/implement-report.md](templates/implement-report.md) for the first time at this point. Fill in the kept output of the resolved `test` / `commit` gate commands, the changed files, the Pre-Handoff Review, and the Completion criteria, and post it.
If the send-back was `open` in Step 2.8, also include the Disposition table (all rows).

**Always** add `--verdict-step implement --verdict-status <STATUS>` to the implementation completion report. Do not add them to the Baseline / Pre-Handoff evidence comments.

### Step 10: Completion report

Briefly report the Issue, the number of tests, the quality check result, and the next step `/kaji-issue-review-code [issue_id]`.

## Verdict output

Leave the same content at the end of the work report Issue comment and on stdout, and finally publish it to `verdict_path` with the prompt's `kaji verdict publish` (do not write `verdict_path` directly).

```text
---VERDICT---
status: PASS
reason: |
  Implementation, tests, and quality checks all pass
evidence: |
  All tests pass, the resolved `commit` gate commands exit 0, Pre-Handoff Review complete
suggestion: |
---END_VERDICT---
```

| status | Condition |
|--------|-----------|
| PASS | Implementation, tests, and quality checks all pass |
| RETRY | Test failures and the like, or a pre-deadline checkpoint (Step 1.5. Only when `RETRY` is a status candidate and there is progress) |
| BACK | Problem in the design |
| ABORT | Serious precondition violation such as an invalid type label, `type:docs`, or a missing required procedure (`test` / `commit`) |
