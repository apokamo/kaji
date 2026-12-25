# Handling rebuttals to review findings (shared)

The source of truth for how a "Rebuttal" to findings from a review, a verification, or a final check is handled.
It is referenced by the fixing side (fix skills), the verifying side (verify skills and re-reviews), the final check
(final-check), and the sides that receive its send-backs (design / implement / doc-update).
Skills do not copy the definitions in this file; they point to it. The **terms** such as the result categories are used
in each skill's report templates and judgment conditions.

Write human-readable output in the output language: follow [_shared/output-language.md](output-language.md).
The table headings and terms below are the English names; write them in the output language as that file says.

## 1. Disposition table

The fixing side decides a disposition for each row of the input Remaining items (§ 1.2) and always includes a
**Disposition table** in its report.

### 1.1 Disposition table format

Always write the following in its header.

- Input: the comment URL of the Remaining items used as input
- Versions (pre-fix and post-fix):
  - Things tracked by git (design document, code, docs, PR): pre-fix SHA = HEAD when the fix started, post-fix SHA =
    HEAD at report time. If no commit was made (for example, every row is a Rebuttal), write the same SHA for both
  - Issue body and labels (fix-ready): for each changed line, the text before the change and the text after the
    change, and the labels that were changed
  - incident artifact (kaji-incident-fix): the artifact path, the pre-fix and post-fix `sha256sum`, and the path of the copy
    of the pre-fix body (`versions/report.<pre-fix sha256>.md`, because hashes alone cannot compare old and new)

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: <summary> | Agree | <why it is fixed> | <changed place and version> |
| Finding 2: <summary> | Rebuttal | Condition N (§ 2) | Evidence: … Alternative: … Remaining risk: … (§ 3) |

- `Disposition` takes only two values: `Agree` or `Rebuttal`.
- The evidence for `Agree` is the changed place and version (for tracked files, the path and commit SHA; for an Issue,
  the changed items of the body and labels; for an incident, the artifact path; for a PR, the comment ID of the thread
  that was replied to).
- If every row is `Rebuttal` and there is no diff, do not make a commit (if the target is the Issue body, do not edit
  the body).
- A finding that cannot go into the Disposition table (it needs a human decision, it needs a change in another phase,
  or it is an undecided one-way door) is not turned into a Rebuttal; return it under that skill's `ABORT` conditions
  (`_shared/critical-decision-checklist.md`).

### 1.2 Remaining items and handoff

A report that returns `RETRY` / a `BACK` variant (initial reviews = `kaji-issue-review-ready` / `kaji-issue-review-design`
(including the early `RETRY` for missing primary sources) / `kaji-issue-review-code` / `kaji-i-doc-review` / `kaji-incident-review` /
`review` (PR) / `review-change`, verifications, and final-check) always has **Remaining items**: the list of items the
next fixing side reads. An item not listed in Remaining items is closed. Closed items are not listed in later
Remaining items (closed findings are not reopened).

| Column | What to write |
|--------|---------------|
| ID | `Finding N` in an initial review. An original finding that remains after a verification keeps its original ID. A regression from the fix is `Regression N` (numbered sequentially within that cycle; numbers assigned in the previous verification are carried over) |
| Summary | The content of the finding. For rows with `Unresolved / remains` / `Rebuttal rejected / remains` / `Partially accepted`, the minimum fix required |
| Basis | The path and version, or the comparison base and the current version. For a regression, which Disposition table row (fix) introduced it |
| Origin | `Initial` / a result category (`Unresolved / remains`, etc.) / `Regression` |

Remaining items format:

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | <minimum fix required> | <path and version> | `Unresolved / remains` |
| Regression 1 | <defect introduced> | <which Disposition table row's fix> | `Regression` |

Handoff rules:

- **Fixing side input**: read only the Remaining items of **the single latest** marker-tagged `RETRY` comment from that
  cycle's review step or verify step. Do not read earlier reports (so closed items do not creep in).
- **Fixing side output**: Disposition table rows = rows of the input Remaining items (keep the IDs). Do not drop IDs
  and do not add new IDs.
- **Child IDs**: only when agreeing with part of one item and rebutting another part, split that row into child IDs
  (`Finding N.1`, `Finding N.2` … / `Regression N.1` …) and write one row of `Agree` or `Rebuttal` per child (common to
  all skills).
- **Carrying over child IDs**: the verifying side assigns a result category per child ID. A child ID that is not closed
  goes into the next Remaining items as the child ID (do not revert to the parent ID).
  The parent ID closes when all its child IDs are closed. To split a child ID further, use `Finding N.1.1`.
- **IDs of inline PR findings**: in the Remaining items of a PR (`review` / `pr-verify`), the Basis of a row tied to an
  inline comment contains that comment ID (the root comment ID of the thread). `kaji-pr-verify` carries over the IDs of rows
  that are not closed unchanged. The targets of `kaji-pr-fix` thread replies are only the IDs tied to rows of the input
  (Remaining items, or the mapping of an external review); do not reply to other comments fetched from the PR (old
  reviews, other reviews, replies, closed findings).
- **Verifying side input**: the Disposition table of the latest fix report, and the Remaining items that fix used as
  input (the URL in the Disposition table header).
- **Verifying side output**: a result category per row (§ 4). If `RETRY`, make Remaining items from the rows that are
  not closed and the regressions included in the verdict (§ 5).

Input source per fixing side (the single latest):

| Fixing side | Marker-tagged `RETRY` comment used as input |
|-------------|---------------------------------------------|
| `kaji-issue-fix-ready` | `step=review-ready` |
| `kaji-issue-fix-design` | `step=review-design` or `step=verify-design` |
| `kaji-issue-fix-code` | `step=review-code` or `step=verify-code` (regressions found by verify-code are outside the verdict, so they are not in Remaining items) |
| `kaji-i-doc-fix` | `step=doc-review` or `step=doc-verify` |
| `kaji-pr-fix` | The latest Changes Requested on the PR. If the result comment of `kaji-pr-verify` is the latest, its Remaining items. Regressions that do not belong to a thread are answered in the Disposition table of the overall summary (no thread reply). For an external review without Remaining items (a person or an external bot), fetch all pages of the reviews and inline comments (`ABORT` if fetching fails), identify the review ID of the latest Changes Requested, assign `Finding N` in order to the findings in its body and to the inline comments (thread root comments) whose `pull_request_review_id` matches that review ID, include that mapping in the Disposition table, and use it as input |
| `kaji-incident-fix` | `step=review` or `step=verify`. Extract every ID of the Remaining items (including `Regression N`) |
| `kaji-issue-small-change-execute` (fix-change) | The most recent review-type `RETRY` report (`review-change` / `verify-change`) |

### 1.3 Versions to verify

The verifying side does not use `HEAD~1` as the diff base; it looks at `git diff <pre-fix SHA>..<post-fix SHA>` (no
diff if the SHAs are the same).
How the post-fix SHA is checked against HEAD depends on where the verification happens.

- **Verification right after the fix** (verify skills and re-reviews; the step that runs right after the fix report):
  if the post-fix SHA differs from HEAD, treat it as "report does not match the actual state".
- **When final-check judges the response to its previous send-back** (§ 6): after the `PASS` of the send-back target
  step, review, implementation, and fix steps adding commits is the normal flow, so a match with HEAD is not required.
  Check that the post-fix SHA is an ancestor of HEAD (`git merge-base --is-ancestor <post-fix SHA> HEAD`); if it is not
  an ancestor, treat it as "report does not match the actual state". Check the resolution with
  `git diff <pre-fix SHA>..<post-fix SHA>`, then look at the changes in `git diff <post-fix SHA>..HEAD` that touch the
  same places and judge whether the resolution still holds at HEAD (if a later change reverted it, `Unresolved / remains`).

For the Issue body, check that the current body has the text after the change and that the text before the change is
gone. For an incident artifact, check the current `sha256sum` against the post-fix value and the `sha256sum` of the
copy of the pre-fix body against the pre-fix value, then compare the copy with the current body.
For `kaji-issue-small-change-review` (verify-change), the diff base is the "fully reviewed SHA", and the versions in the
fix-change Disposition table are used to check the report against the actual state.

### 1.4 When the Disposition table or versions are missing

There is no fallback to the old format (ADR 008 decision 1).

| Situation | Handling |
|-----------|----------|
| The fix report has no Disposition table, or rows of the Remaining items are missing from the Disposition table | Do not infer the disposition from the diff; mark the missing rows `Unresolved / remains` (reason "no row in the Disposition table"). If there is no Disposition table at all, every row falls under this |
| **Not recorded**: the Disposition table does not state the pre-fix and post-fix versions, or the comparison base (the text before the change in the Issue body; for an incident artifact, the pre-fix sha256 and the path of the copy of the pre-fix body) | Mark that row `Unresolved / remains` (reason "no record of versions"). Do not fill in the diff base with `HEAD~1` |
| **Unreachable**: versions are recorded, but the recorded pre-fix version can no longer be referenced (rebase, force-push, GC, deletion of the input comment, a missing incident copy or a sha256 mismatch) | Do not judge regressions by comparison. Judge the findings on the current version only, and record in the report "pre-fix version cannot be referenced: regression check not applicable". If the post-fix version does not pass the check in § 1.3, mark it `Unresolved / remains` separately as "report does not match the actual state" |

## 2. When a rebuttal is allowed

A Rebuttal is allowed only when one of the following four conditions applies or, in the design and code review cycles
only, when the finding is `Not a Must Fix` (last paragraph).

1. **Factual error**: a fact the finding relies on (code, documents, behavior) differs from the actual state
2. **Already satisfies the governing contract**: the state the finding asks for is already satisfied, measured against
   the governing contract
3. **Fixing as the finding says would conflict with the governing contract**
4. **The cost or side effects of the fix outweigh the benefit**

Governing contract = the Issue's decisions and Completion criteria, the approved design (`draft/design/`), and the
source-of-truth documents.
Preference or lack of time is not a rebuttal.

In the design and code review cycles (review, fix, verify), [review-proportionality.md](review-proportionality.md) § 2
defines `Must Fix`; `Not a Must Fix` means that a finding meets none of it. Other reviews follow their own skill.

## 3. What a rebuttal must contain

A `Rebuttal` row always contains the following three.

- **Evidence**: a reproducible path / command / result / the relevant part of the contract
- **Alternative**: a proposal that answers the concern of the finding in another way. If none, "none"
- **Remaining risk**: the risk that remains if the Rebuttal is accepted. If none, "none"

## 4. Judging a rebuttal

The verifying side judges each row of the Disposition table from the following three viewpoints.

- **Logic**: whether the claimed condition (§ 2) applies, and whether the reason leads to the conclusion
- **Technical**: whether you can check and reproduce the evidence yourself, and whether the relevant part of the
  contract exists and says what is claimed
- **Trade-off**: for condition 4, whether the comparison of cost and side effects against benefit is sound, and whether
  the remaining risk is acceptable

Result categories (one per row):

| Result category | When used | Closed? |
|-----------------|-----------|---------|
| `Fixed` | The fix made under `Agree` resolved the finding | Closed |
| `Unresolved / remains` | `Agree` but not resolved; the Disposition table or versions are missing (§ 1.4) | Remains |
| `Rebuttal accepted / finding withdrawn` | The `Rebuttal` satisfied all three viewpoints | Closed |
| `Rebuttal rejected / remains` | The `Rebuttal` is outside the conditions, or fails one of the three viewpoints | Remains |
| `Partially accepted` | Only part of the `Rebuttal` was accepted (write the minimum remaining fix in Remaining items) | The rest remains |

Closed findings are not reopened.

## 5. Regressions from the fix and new findings

New findings during verification are split into the following two.

- **Regression from the fix**: a defect equivalent to `Must Fix` newly introduced by the fixed part. Record it,
  distinct from the original findings, with a `Regression N` number
- **Unrelated new finding**: a finding unrelated to both the previous findings and the fix. Do not include it in the
  verdict; only report it, following [report-unrelated-issues.md](report-unrelated-issues.md) § Use on the verifying side

A `Should Fix`-level issue in the parts changed by the fix stays in the report and is not a reason for a send-back.
An undecided one-way door is `ABORT` whenever it is found, per `critical-decision-checklist.md`.

How the verifying side handles regressions (each skill also states the same handling in its body):

| skill | Regression from the fix |
|-------|-------------------------|
| `kaji-issue-review-ready` (re-review after fix-ready) | Included in the verdict (`RETRY`) |
| `kaji-issue-verify-design` | Included in the verdict (`RETRY`) |
| `kaji-issue-verify-code` | Only recorded and reported (not included in the verdict; kept in "Observations outside the verdict" of the report, which `kaji-i-dev-final-check` reads) |
| `kaji-i-doc-verify` | Included in the verdict (`RETRY`) |
| `kaji-pr-verify` | Included in the verdict (`RETRY`). Regressions do not belong to an existing thread, so they are not part of the population for thread aggregation |
| `kaji-incident-verify` | Included in the verdict (`RETRY`) |
| `kaji-issue-small-change-review` (verify-change) | Included in the verdict (`RETRY`) |

The following checks are not subject to the "unrelated findings are only reported" limit; they keep each skill's
current scope.

- The full review of `kaji-issue-small-change-review` (verify-change) (when there is no record of the fully reviewed SHA, or
  it is not an ancestor of HEAD; new findings allowed)
- The `RETRY` from verify-change's checks at HEAD (verification failure at HEAD, Completion criteria not met at HEAD,
  report does not match the actual state, a dirty working tree) and the `ABORT` from the check for "Completion criteria
  that the lightweight path cannot satisfy"
- The re-review by `kaji-issue-review-ready` after fix-ready (it judges the readiness of the whole Issue body again)

## 6. Send-backs from the final check

Applies to `kaji-i-dev-final-check` / `kaji-i-doc-final-check`.

- **Transitions counted**: count only the `BACK` variants that return to an earlier phase (`BACK_DESIGN` /
  `BACK_IMPLEMENT` / `BACK`). A `RETRY` that reruns final-check itself is not counted. To count, use the marker-tagged
  comments on that Issue whose body's first line is `<!-- kaji-verdict: step=final-check status=BACK... -->` (`BACK` /
  `BACK_DESIGN` / `BACK_IMPLEMENT`). Count those from past workflow runs too. If fetching fails, do not treat it as the
  first time with an unknown count; `ABORT`.
- **When the limit applies**: if final-check has never returned a `BACK` variant yet, the next `BACK` variant is the
  first, whether this is the first run or a rerun after `RETRY`, and its reasons are not limited. If it has already
  returned one or more (including a run after returning from an earlier phase and a later rerun after `RETRY`), a
  `BACK` variant it returns is the second or later, and its reasons are limited to the following three.
  1. Completion criteria not yet met
  2. Previous findings that are not closed (`Unresolved / remains`, `Rebuttal rejected / remains`, the remainder of
     `Partially accepted`)
  3. Regressions from the immediately preceding fix

  Other findings stay in the report as `Should Fix` or as observations outside the verdict and are not a reason for a
  `BACK` variant.
- **Judgment on the previous send-back**: in the second and later runs, read your own most recent `BACK`-variant
  comment and the Disposition table of the later `PASS` marker comment of the send-back target step (the response
  report that consumed the send-back), judge each row by § 4, and record it in the report section "Judgment on the
  previous send-back". If there is no Disposition table, do not judge by diff; treat all previous findings as not
  closed (reason 2).
- **Handling of `RETRY`**: a `RETRY` for a fix that closes within final-check is not counted, and its reasons are not
  limited.
- A final-check `BACK`-variant report has Remaining items (§ 1.2). Numbers are `Finding N` (from the second run on,
  rows carried over from the previous run keep their previous numbers).

When the receiving side of a send-back (`kaji-issue-design` / `kaji-issue-implement` / `kaji-i-doc-update`) re-enters from a
final-check `BACK` variant, it builds a Disposition table (§ 1) using those Remaining items as input, and does not fix
`Rebuttal` rows. An open send-back is one where "there is no `PASS` marker of the send-back target step after the
latest send-back marker".

| Receiving side | Original send-back | Condition for consumed (processed) |
|----------------|--------------------|------------------------------------|
| `kaji-issue-design` | The latest `step=final-check status=BACK_DESIGN` | A later `step=design status=PASS` |
| `kaji-issue-implement` | The latest `step=final-check status=BACK_IMPLEMENT` | A later `step=implement status=PASS` (a `RETRY` / `ABORT` of the Pre-deadline checkpoint does not count as consuming) |
| `kaji-i-doc-update` | The latest `step=final-check status=BACK` | A later `step=doc-update status=PASS` |
