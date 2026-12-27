# Running the tests and the gate (shared procedure)

What to run, when the run passes, and how to sort a failure.
Used by `kaji-issue-verify-code` and `kaji-pr-verify` to confirm a fix, and by `kaji-review` for the first review of a PR.
The skills point to the sections here and do not copy them.

## 1. What to run

Check the baseline artifact at the fixed path following [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md).
A missing artifact means a workflow without a baseline step only when you can confirm that. When the artifact is missing
otherwise, unreadable, or stale, the required comparison is impossible (§ 3). For a PR, it is confirmed only when one of
these holds. Do not decide it from the workflow that runs now: `/kaji-review-cycle` uses `dev.yaml` also for a PR that `docs`
created.

- The Issue has the label `type:docs`
- The definition of the workflow that created the PR has no step with the skill `kaji-baseline-precheck`

Do not search Issue comments as the source of truth.

Resolve the `test` and `commit` procedures with [project-procedures.md](project-procedures.md) and run them from
`[worktree_dir]`. If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and
return `ABORT` with the missing-procedure report of [project-procedures.md](project-procedures.md).

Run all of these:

- The `commit` gate. How the artifact changes it:
  [project-procedures.md § Baseline artifact](project-procedures.md#baseline-artifact)
- Every `test` command that the gate does not run
- The checks for each kind of change in the branch diff
  ([project-procedures.md § Checks for a kind of change](project-procedures.md#checks-for-a-kind-of-change))

Before the runs, record `git rev-parse HEAD` and the output of `git status --porcelain --untracked-files=normal`: a
change that disappears during the runs cannot be seen afterwards.

## 2. Pass condition

Every command to run exits 0, after the runs HEAD is still the recorded one, and both before and after the runs,
`git status --porcelain --untracked-files=normal` prints nothing.

When the comparison procedure replaces the plain test run (`known_failures`), it must also return `verdict: ok` and
`regressions: []`; the known failures that remain do not fail it. Read the `verdict` too: a missing or stale baseline also
gives exit code 0 and `regressions: []`.

## 3. When the condition is not met

Then never return `PASS`, whatever the cause. Sort each failure by its cause:

| Cause | Handling |
|-------|----------|
| It comes from an input finding | Use the failure as evidence for that row. Choose the result category by [rebuttal.md](rebuttal.md) § 4 and keep the original ID (including a child ID). Do not add a row |
| The fix diff brought it in | `Regression N` ([rebuttal.md](rebuttal.md) § 5) |
| It cannot be confirmed as either of the above, but changing this branch fixes it | A new row `Finding N` (the next number not used in this cycle) with the Origin `Initial` |
| Changing this branch does not fix it (a broken environment, an external service that is down) | No row. `ABORT` |
| The required comparison is impossible | No row. `ABORT`: the baseline cannot be measured again after the implementation |

In the row, write the failed command and its result in the Basis, and the required outcome and the reason in the Summary.

The first review of a PR has no input finding and no fix diff, so only the last three rows can apply to it.
