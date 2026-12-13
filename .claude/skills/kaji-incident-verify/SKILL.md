---
description: Layer 2. Checks only whether the findings raised in the review were resolved and whether the fix introduced regressions. Raises no other new findings (to make the review converge). PASS (to report) when every finding is closed and there is no regression; RETRY (to fix) when anything remains.
name: kaji-incident-verify
---

# Incident Verify (check)

For the investigation artifact after the fix, check only **whether the earlier findings (Remaining items) were closed
and whether the fix introduced regressions**.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

> **Important**: new findings unrelated to both the earlier findings and the fix are not part of the verdict. This
> guarantees that the review cycle converges.
> The source of truth for judging rebuttals, the result categories, and the handling of regressions is
> [_shared/rebuttal.md](../_shared/rebuttal.md). In this skill, **regressions caused by the fix are included in the verdict**
> (`RETRY`).

**Position in the workflow**: fix → **verify** → (PASS: report / RETRY: fix)

## Input

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | ID of the target incident issue |
| `issue_ref` | str | Human-readable Issue reference |
| `step_id` | str | Current step ID |
| `cycle_count` / `max_iterations` | int | Injected because this is a step inside a cycle |

In a manual run, use the first token of `$ARGUMENTS` as `issue_id`.

## Common rules

Follow `.claude/skills/kaji-incident-investigate/SKILL.md` § Common rules for all kaji-incident-* skills.

## How verify differs from review

| Item | review | verify |
|------|--------|--------|
| Purpose | Full review with refutation and independent verification | Check the earlier findings and regressions caused by the fix |
| New findings | Yes | **Only regressions caused by the fix** (included in the verdict) |
| Scope | The whole investigation artifact | The rows of the Disposition table and the places the fix changed |

## Steps

### Step 1: Get the findings and the responses

Resolve the artifact root (see the common rules; every path below is based on this absolute root):

```bash
ART="$(kaji config artifacts-dir)"
kaji issue view [issue_id] --comments
```

Match the **Disposition table** of the latest `step=fix` fix report against the input comment named in its header
(the Remaining items table of the latest `RETRY` comment of `step=review` or `step=verify`; every ID including
`Finding N` / `Regression N` / child IDs) ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2). Compare the
artifact's post-fix `sha256sum` in the version line of the Disposition table with the current
`sha256sum "$ART/[issue_id]/investigation/report.md"`; if they differ, treat it as "report does not match the
actual state". Next, compare the `sha256sum` of the "Copy of the pre-fix text" in the Disposition table
(`$ART/[issue_id]/investigation/versions/report.<pre-fix sha256>.md`) with the pre-fix value; if they match, compare
the copy with the current text (used to identify the places the fix changed and to judge regressions caused by the fix):

```bash
diff -u "$ART/[issue_id]/investigation/versions/report.<pre-fix sha256>.md" "$ART/[issue_id]/investigation/report.md"
```

If the Disposition table has no record of the copy, treat it as **Not recorded** of § 1.4 and mark the row
`Unresolved / remains`. If the record exists but the copy does not, or the copy's sha256 differs from the pre-fix value,
treat it as **Unreachable** of § 1.4 (do not judge regressions by comparison; record "the pre-fix version cannot be
referenced: regression check not applicable" in the report).
If the Disposition table or the version is missing, mark the row `Unresolved / remains` following § 1.4.

**In addition, always re-read the investigation artifact itself (`$ART/[issue_id]/investigation/report.md`).**
Do not judge a finding resolved from the fix comment's claim alone. Even if fix reports "added a citation / revisited
the conclusion", check in the text that the change is actually in the artifact itself (if it goes on to report without
being applied, a stale report is published as the final proposal).

### Step 2: Judge each row of the Disposition table

For each row of the Disposition table (each ID; each child for child IDs), judge from the three viewpoints of
[_shared/rebuttal.md](../_shared/rebuttal.md) § 4 (logic, technical, trade-off), and record it with a result category
(`Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` /
`Partially accepted`).

- Mark an `Agree` row `Fixed` only when the fix meets the intent of the finding (the added citation or reproduction
  result meets the acceptance criteria, etc.) **and** the fix actually exists in the artifact itself (`report.md`).
  When the fix comment's claim and the artifact text differ, mark it `Unresolved / remains`.
- For a `Rebuttal` row, check the claimed condition, the evidence, the alternative, and the remaining risk.

Record a defect at the `Must Fix` level newly introduced in the places the fix changed as a **regression caused by the
fix** (`Regression N`), separately from the original findings, and **include it in the verdict**. Discoveries unrelated
to both the earlier findings and the fix are not part of the verdict; only report them following
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side.

### Step 3: Post the check result as a comment

Post a comment with the table of result categories per row of the Disposition table and, for `RETRY`, the Remaining
items table (`| ID | Summary | Basis | Origin |`; the rows not closed and the regressions caused by the fix). Always add
the verdict marker.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step verify --verdict-status <STATUS> \
  --body-file <check result markdown>
```

## Verdict output

---VERDICT---
status: PASS
reason: |
  Every finding is Fixed or Rebuttal accepted / finding withdrawn, and there is no regression caused by the fix
evidence: |
  Judged Finding 1..N per row of the Disposition table. 0 remaining, 0 regressions
suggestion: |
---END_VERDICT---

### How to choose the status

| status | Condition |
|--------|-----------|
| PASS | Every row is `Fixed` or `Rebuttal accepted / finding withdrawn`, and there is no regression caused by the fix (to report) |
| RETRY | One or more rows remain as `Unresolved / remains` / `Rebuttal rejected / remains` / `Partially accepted`, or one or more regressions caused by the fix (back to fix) |
| ABORT | Broken prerequisite (the target is not an incident, etc.) |
