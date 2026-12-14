---
description: Considers the technical validity of review findings, then fixes them (or rebuts them).
name: kaji-issue-fix-code
---

# Issue Fix Code

Fixes the implementation based on the review findings.
Rather than accepting the findings blindly, it considers their technical validity and uses fixes and rebuttals as appropriate.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After Changes Requested from `/kaji-issue-review-code` | ✅ Required |
| Responding to review comments from a human | ✅ Can be used |

**Position in the workflow**: implement → review-code → (**fix** → verify) → kaji-i-dev-final-check → kaji-i-pr → close

## Input

### Via the harness (context variables)

**Always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

**Injected conditionally:**

| Variable | Type | Condition | Description |
|----------|------|-----------|-------------|
| `previous_verdict` | str | Steps with `resume` | The verdict of the previous step |
| `cycle_count` | int | Steps inside a cycle only | Current iteration number |
| `max_iterations` | int | Steps inside a cycle only | Upper limit of the cycle |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise, use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). On a manual run, derive `#<issue_id>` from `issue_id`.

## Loading background knowledge

Before starting work, resolve the `develop` and `test` procedures of the repository with
[_shared/project-procedures.md](../_shared/project-procedures.md) and read only the linked sections
(coding conventions, test conventions).

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated issues found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a Rebuttal, handing over the Remaining items (source of truth for handling rebuttals)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — how far an `Agree` fix goes and how a Rebuttal under condition 4 compares benefit, cost, and remaining risk (§ 3, § 4)

## Procedure

### Step 1: Get the context

1. Get the absolute path of the worktree following [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).

2. **Get the input (Remaining items)**: following [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, take as input only the
   Remaining items of **the latest one** of the marker-carrying `RETRY` comments whose body line 1 is
   `step=review-code` or `step=verify-code` (do not read earlier reports. Regressions found by verify-code are outside the verdict, so they are not in the Remaining items).
   `previous_verdict` (via the harness) is for reference only; the source of truth for the input is this comment.

```bash
# rebuttal: fix-input
# Match the whole of body line 1 against the CLI's marker grammar (kaji_harness.providers.markers) (a line followed by more characters is not a marker).
# A line with a duplicated metadata key is not a marker either, the same as the CLI's parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, INPUT stays empty (ABORT below)
INPUT=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    INPUT=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[] | select(.body | marker | (.step == "review-code" or .step == "verify-code") and .status == "RETRY")]
      | if length == 0 then "NONE" else (last | .body) end
') || INPUT=""
fi
if [ -z "$INPUT" ] || [ "$INPUT" = "NONE" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot identify the input of the fix (the RETRY comment of review-code / verify-code).
evidence: |
  kaji issue view [issue_id] --json comments | jq ... failed, or there is no matching marker-carrying RETRY comment.
suggestion: |
  Check the connection of the kaji CLI and the GitHub API, and whether a RETRY comment of review-code / verify-code exists, then re-run.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
```

   Note the HEAD at the start of the fix as the pre-fix SHA (the version in the Disposition table. § 1.1).

3. **Understand the current state**:

   Check the code around what the findings point at.

### Step 2: Decide how to respond

Decide `Agree` or `Rebuttal` **one at a time** for each row of the Remaining items, and build the Disposition table following [_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, splitting into child IDs: § 1.1 / § 1.2
- When a Rebuttal is allowed: § 2 (do not rebut when no condition applies)
- What to write in a `Rebuttal` row: § 3
- For each `Agree` row, check first whether deletion, reuse of existing handling, or a local fix is enough, and state in the Reason the requirement or remaining risk behind any added responsibility: [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 3
- Resolving the finding with a means different from its example is `Agree`, not a `Rebuttal`. Rebut only to reject the request itself; for condition 4, compare the three items of [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 4
- For findings that need a human decision (including an undecided one-way door), do not rebut; return `ABORT`

### Step 3: Make the fixes

1. **Fix the code**:
   Fix the code only for `Agree` rows. Do not fix `Rebuttal` rows. For each `Agree` row, choose the smallest change that meets the required outcome
   while keeping the contract, safety, and the required tests ([_shared/review-proportionality.md](../_shared/review-proportionality.md) § 3)

2. **Quality check (required before committing)**:

   Run the `commit` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md)
   in `[worktree_dir]`, and **do not commit until all criteria are met**. If something fails, fix the cause and run it again.
   If a required procedure (`test` / `commit`) is missing, stop before running the tests or committing and return `ABORT` with the missing-procedure report of [_shared/project-procedures.md](../_shared/project-procedures.md).

   #### 3.1 Run the resolved `commit` gate (exit 0 required)

   When the baseline artifact (`[worktree_dir]/.kaji-artifacts/baseline/baseline.json`) is `clean` or
   `not_applicable`, run every resolved gate command as is (`not_applicable` gives no known-failure allowance).
   Every command must exit 0.

   > If a non-destructive format check of the gate FAILs on formatting differences, format with the formatter
   > that the repository's procedures name, include the resulting diff in the commit, and check again.

   #### 3.2 Run the tests

   Only when the artifact is `known_failures`, run the non-test part of the gate as is, and replace the plain
   test run with the comparison procedure that the repository documents
   ([_shared/project-procedures.md § Baseline artifact](../_shared/project-procedures.md#baseline-artifact)).
   The comparison must report 0 regressions (a stale or missing baseline is a failure, not a pass).
   The source of truth for the artifact / stale decisions is [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md).

### Step 4: Commit

```bash
cd [worktree_dir] && git add . && git commit -m "fix: address review feedback for [issue_ref]"
```

If every row is `Rebuttal` and there is no diff, do not create a commit (write the same SHA as the pre-fix and post-fix versions of the Disposition table).

### Step 5: Report the result

Comment on the Issue:

**Unconditionally add the verdict marker (required)**: **always** add `--verdict-step fix-code --verdict-status <STATUS>` to the decision comment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=fix-code status=<STATUS> -->` to line 1 of the body, and `kaji issue resolve-verdict --step fix-code` and the runner's comment fallback identify the issuing step by this marker. Do not omit it even for PASS (conditional adding is forbidden. [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Fix the decision before posting, then decide the status.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-code --verdict-status <STATUS> \
  --body "$(cat <<'EOF'
# Response to review findings

Thank you for the review. We considered and handled the findings as follows.

### Disposition table

- Input: <URL of the comment with the Remaining items used as input>
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: (summary) | Agree | (why it is fixed; for an added responsibility, the requirement it meets or the risk that remains) | (path:line, commit SHA) |
| Finding 2: (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

## Quality check results

```
(paste the output of the resolved gate commands as is, with the commands and their sources)
```

## Next step

Please confirm the fixes with `/kaji-issue-verify-code [issue_id]`.
EOF
)"
```

### Step 6: Completion report

```
## Code fix complete

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Agree | N |
| Rebuttal | M |

### Next step

Confirm the fixes with `/kaji-issue-verify-code [issue_id]`.
```

## Verdict output

After finishing, output the verdict in the following format:

---VERDICT---
status: PASS
reason: |
  Fixes complete
evidence: |
  Put every row of the Remaining items in the Disposition table (Agree rows fixed, Rebuttal rows follow _shared/rebuttal.md)
suggestion: |
---END_VERDICT---

**Important**: output the verdict **to stdout as is**. Separately from the Issue comment and Issue body updates, leave the final verdict block on stdout.

### Choosing the status

| status | Condition |
|--------|-----------|
| PASS | Fixes complete |
| ABORT | Cannot be fixed |
