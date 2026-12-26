# `Must Fix`, required outcomes, and proportionate fixes in design and code reviews (shared)

How the design and code review, fix, and verify skills decide whether a finding is `Must Fix`, state what it requires,
keep an agreed fix proportionate to it, and verify a fix that solves it differently from its example.

Write human-readable output in the output language: follow [output-language.md](output-language.md).
The headings and terms below are the English names; write them in the output language as that file says.

## 1. Scope

- This file applies only to these six skills: `kaji-issue-review-design`, `kaji-issue-review-code`,
  `kaji-issue-fix-design`, `kaji-issue-fix-code`, `kaji-issue-verify-design`, `kaji-issue-verify-code`.
  Other reviews, fixes, and verifications do not apply this file.
- This file does not replace [rebuttal.md](rebuttal.md). Its definitions stay in force as they are: the Disposition
  table and its two values, the conditions for a Rebuttal and the three items of a `Rebuttal` row, the result
  categories, the handoff rules, and the handling of regressions from the fix. Apart from the definition of `Must Fix`
  (§ 2), this file only makes concrete how the six skills apply them.
- It does not change the verdict values, the columns of the Remaining items and the Disposition table, or the stop
  rules for findings that need a human decision.

## 2. `Must Fix`: definition and required outcome (review side)

Report everything you find, then sort it. A finding is `Must Fix` only when at least one of these holds:

1. **Violation**: it breaks the Issue's Completion criteria, a human decision, a required convention, or a quality gate;
   it lacks a test that the design or the conventions require; or the design leaves the central behavior undecided, so
   implementation cannot start.
2. **Real harm**: on a path that occurs in supported use, it causes harm such as a wrong result, a stop, or data loss.
   Write in the Basis whose operation, or input from where, leads to it.
3. **Irreversible loss or safety**: it can lead to a loss that cannot be undone or to a safety problem, even rarely.
   Write in the Basis what is lost or exposed, and how.

Every other finding is `Should Fix`: keep it in the report, but not in the Remaining items or as a reason for a
send-back.

- Condition 1 needs neither proof of harm nor an input that the requirement names one by one: a general requirement
  covers every case in its scope. It needs a basis that the case is in that scope. Without one (for example, a value
  that no known source sends, in a response field the code does not use), judge by 2 and 3.
- Judge by 2 and 3 a deviation only from a detail of the design document.
- The weight or result of a review viewpoint shows where to look closely; it does not make a finding `Must Fix`.
- Send-backs a skill states directly (missing sources, provenance, labels, tests, evidence; failed gates) stay as is.

Write the Remaining items row of each `Must Fix` as follows.

- In the Summary, write the **required outcome** and the **reason**. The required outcome is the state that must hold
  after the fix, on every path the finding concerns. The reason is the contract or condition that is violated, or who
  is harmed and how.
- Make a specific means required only when the governing contract (the Issue's decisions and Completion criteria, the
  approved design, the source-of-truth documents) specifies that means. Then include the means in the Summary.
- A counterexample or a reproduction is one piece of evidence of the violation. Add it to the Summary or the Basis,
  but do not limit the pass condition to removing that one example.
- Optional implementation examples go in the body (the explanation under Findings, or Should Fix), not in the
  Remaining items.
- Keep the Basis path and version, the ID, the Origin, and the handoff rules exactly as
  [rebuttal.md](rebuttal.md) § 1.2 says.
- When `kaji-issue-review-design` finds primary sources or provenance missing, write that row the same way: name the
  decision or design claim whose basis cannot be verified (required outcome: the reviewer can verify it) and the
  reason (which decision is made without a source), not only a generic list of missing items.
- When a verify skill writes the minimum fix required for a row with `Unresolved / remains`,
  `Rebuttal rejected / remains`, or `Partially accepted`, write it the same way, as the outcome that is not met yet.

Example of a Remaining items row:

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | On every update and recovery path, keep the user's edits and write nothing outside the repository (reason: the contract of the update feature). A recovery copy that writes outside when a parent directory is a link to an outside location is one example of the violation | (section of the design document, commit SHA) | `Initial` |

The optional idea "if automatic recovery stays, check every ancestor and add error-path tests; if it goes, show where
the edits are kept and when the run stops" goes in the body under Findings, not in this row.

## 3. Scope of an agreed fix (fix side)

For each `Agree` row, before changing anything:

- Among the options that keep the contract, safety, and the required tests, choose the one that meets the required
  outcome and leaves the whole simplest. Do not choose by the size of the change.
- Before adding a responsibility, such as a new write target, persistent state, a dependency, or retries, check whether
  deletion or reuse of existing handling is enough. When the fix adds one, state briefly in the existing Reason column
  the requirement that cannot be met without it, or the risk that remains. When the fix removes an unneeded mechanism,
  state where the requirement is met after the removal.
- A structural change that the required outcome needs is part of the fix. Do not mix in refactoring unrelated to it.
- Do not list alternatives for every row, and do not add a new column or a new report section.
- Resolving a real problem with a means different from the example in the finding is `Agree`, not `Rebuttal`.

Example of Disposition table rows:

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: writes outside the repository | Agree | Removed the automatic recovery and replaced it with a procedure that keeps the edits under version control and stops. After the removal, the recovery procedure section keeps the edits | (section of the design document, commit SHA) |
| Finding 2: read failures are not reported | Agree | Reused the existing report handling. The added retry keeps a transient read failure from dropping the report (without it, the report requirement of the contract cannot be met) | (path:line, commit SHA) |

## 4. Rejecting the request itself

Use the Rebuttal procedure of [rebuttal.md](rebuttal.md) § 2 and § 3 only when you reject the request itself, that is,
when you claim that the finding needs no change. Any of the four conditions of [rebuttal.md](rebuttal.md) § 2 can
support this claim, and it does not require claiming that the required outcome itself is unneeded. For example, a
required protection is still needed, but the finding missed existing handling that already meets it on every path the
finding concerns (condition 1 or condition 2), so no change is made. Resolving a real problem with a means different
from the example stays `Agree` (§ 3). `Not a Must Fix` also supports this claim, even when none of the four conditions
applies: write it in the Reason, with why each of the three conditions of § 2 does not apply.

For condition 4 (the cost or side effects of the fix outweigh the benefit), compare these three in the `Rebuttal` row:

- **Benefit**: what the requested fix additionally prevents
- **Maintenance cost and new failures**: what must be maintained in addition, and which failures the fix adds
- **Remaining risk and its acceptable range**: the risk that remains without the fix, and the contract-based reason
  that it is acceptable

The following are not accepted as a Rebuttal:

- One that rests only on complexity, working time, or a feeling that the request is excessive
- One that drops a required protection or a required test

A finding that needs a human decision (including an undecided one-way door) is not rebutted; stop under the skill's
`ABORT` conditions ([critical-decision-checklist.md](critical-decision-checklist.md)), as before.

## 5. Verifying the fix (verify side)

- The comparison base stays the pre-fix and post-fix SHA of the Disposition table
  (`git diff <pre-fix SHA>..<post-fix SHA>`, [rebuttal.md](rebuttal.md) § 1.3).
- `Agree` rows: judge whether the required outcome is met. A fix whose means is different from the example in the
  finding is `Fixed` when it meets the outcome. Do not require tests for a mechanism the fix removed.
- Within the target finding and the diff, check whether another path with the same cause remains. If one remains, the
  outcome of the original finding is not met: the row is `Unresolved / remains`, not a new `Regression N`.
- Check that each responsibility the diff adds has its reason in the Disposition table. When the reason is missing or a
  simpler option merely exists, do not change the result (`Fixed` when the outcome is met); write it outside the
  verdict only when it is useful.
- Write observations outside the verdict in the existing section "Observations outside the verdict" and separate
  three kinds:
  - `Regression caused by the fix`: `Regression N`, a defect equivalent to `Must Fix` that the diff newly introduced
  - `Suggestion on the fix`: an optional suggestion on a fix that meets the required outcome; not a reason for a
    send-back
  - `Unrelated discovery`: unrelated to both the previous findings and the fix
    ([report-unrelated-issues.md](report-unrelated-issues.md) § Use on the verifying side)

  A `Suggestion on the fix` is not a regression and is not handed to `kaji-i-dev-final-check` as a regression. Keep the
  columns and the verdict values: `kaji-issue-verify-code` writes the kind in its existing Kind column, and
  `kaji-issue-verify-design` writes it at the start of its existing Discovery column. `kaji-issue-verify-design`
  includes regressions in the verdict, so its section lists only the other two kinds.
- When the diff newly introduces a contract violation or a failure path equivalent to `Must Fix`, it is
  `Regression N`, handled as [rebuttal.md](rebuttal.md) § 5 says: `kaji-issue-verify-design` includes it in the verdict
  (`RETRY`); `kaji-issue-verify-code` only records and reports it outside the verdict, for `kaji-i-dev-final-check`.
- Do not send a fix back only because of its line count, the number of rounds, or a short explanation.
- `Rebuttal` rows under condition 4: check independently whether the three-item comparison of § 4 holds, and whether
  the evidence, the alternative, and the remaining risk can be verified (a concrete form of the three viewpoints of
  [rebuttal.md](rebuttal.md) § 4).
- `Rebuttal` rows that claim `Not a Must Fix`: judge the finding by § 2 yourself, and accept the row only when none of
  the three conditions applies.
- **Cumulative comparison (conditional)**: only when the Basis of a `Regression N` row in the input Remaining items
  shows that a fix for a regression introduced the next regression in the same place. If you can identify the
  initially reviewed version (the version in the Basis of the initial review of the `Finding N` that started the
  chain), compare it with the current place as a reference, and check what each added piece of handling protects. If
  you cannot identify it, skip the comparison and write "initial version cannot be identified, cumulative comparison
  skipped" in the report. The judgment stays based on the current diff. Closed items are not reopened.
  In code verification, regressions do not enter the Remaining items, so this rarely applies, but the rule is the same.

## 6. Examples

| Example | Disposition | Expected result |
|---------|-------------|-----------------|
| Alternative fix accepted: an automatic copy on failure can write outside the repository. The fix removes the automatic copy and replaces it with a procedure that keeps the edits under version control and stops | `Agree` | `Fixed`. No path writes outside, and a way to recover the edits remains. No test dedicated to the removed mechanism is required |
| Rebuttal accepted: a finding requires reporting every error at once from a CLI that is specified to show the position and reason of the first error and stop when the input is invalid. The input is small and given interactively | `Rebuttal`, condition 4. **Evidence**: the part of the specification that stops at the first syntax error, and an input where a missing closing quote makes the next record boundary undecidable. **Alternative**: the existing procedure of fixing the shown first position and running again. **Remaining risk**: one rerun is needed per independent error | `Rebuttal accepted / finding withdrawn`. **Benefit**: only fewer reruns. **Maintenance cost and new failures**: wrong follow-up diagnoses when the guessed boundary is wrong, and added handling to recover from them. **Acceptable because** the input is small, and a rerun has no side effects and does not change the result. This judgment does not apply when reporting every error is part of the contract, or when a rerun has side effects |
| Rebuttal rejected: a file whose content changed after the confirmation is still overwritten. The contract requires checking again and protecting the change | `Rebuttal`, condition 4. **Evidence**: checking again adds one read. **Alternative**: warn the user not to edit during the run. **Remaining risk**: an edit that another process saved after the confirmation is lost | `Rebuttal rejected / remains`. The remaining risk is the very loss the contract requires protection from, so it is not acceptable, and a warning does not meet the protection requirement. Saving one read does not justify the loss. Remaining item: "when the second check detects a change, do not write" |
| Same cause not resolved: the fix checks only the direct parent, so a link at a higher ancestor still lets it write outside | `Agree` | `Unresolved / remains`. The original outcome is not met; this is not a new regression |
| Simplification suggestion: to show one kind of failure reason, the fix adds an option for future use and a registration step per format. No contract violation or malfunction | `Agree` | `Fixed`. The maintenance cost of keeping two places in sync goes outside the verdict with the kind `Suggestion on the fix` (neither a regression nor an unrelated discovery; not a reason for a send-back) |
| Regression: to report read failures, the fix adds local persistent storage that was not requested, and it records even input that must not be stored | `Agree` | Judge whether the original finding is `Fixed` separately. The storage violation is `Regression N` (design verification: in the verdict, `RETRY`; code verification: recorded outside the verdict for the final check) |
