---
description: Responds to docs review findings and fixes documentation only. Does not change code or tests.
name: kaji-i-doc-fix
---

# I Doc Fix

Responds to the findings of a docs review. This skill also **does not change code, configuration, or tests**.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| When `kaji-i-doc-review` or `kaji-i-doc-verify` returns RETRY | ✅ Required |

**Position in the workflow**: update-doc → review-doc → **fix-doc** → verify-doc

## Input

### Via the harness (context variables)

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |
| `previous_verdict` | str | Verdict of the previous step |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise, use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Background reading

1. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
2. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
3. [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a Rebuttal, handing over Remaining items (source of truth for handling rebuttals)

## Procedure

1. Get the input (Remaining items): following [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, take as input only the Remaining items of
   **the latest one** of the `RETRY` comments whose body has a first-line marker of `step=doc-review` or `step=doc-verify`
   (do not read earlier reports. Use `previous_verdict` only as a reference). Note the HEAD at the start of the fix as the pre-fix SHA
2. For each row of the Remaining items, decide `Agree` or `Rebuttal` one at a time, and build a Disposition table following [_shared/rebuttal.md](../_shared/rebuttal.md)
   (format, versions, and child IDs: § 1.1 / § 1.2; conditions for a Rebuttal: § 2; what to write in a `Rebuttal` row: § 3).
   For a finding that needs a human decision (including an undecided one-way door), do not rebut it; return `ABORT`
3. Fix the docs only for the `Agree` rows (do not fix the `Rebuttal` rows)
4. Recheck consistency with the implementation / CLI / AGENTS.md / related docs
5. Run the repository's docs check only on the fixed files (resolved as [_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change) describes; if none is defined, write
   `docs check: not defined` and check the links of the fixed files by hand):
   ```bash
   cd [worktree_dir] && <resolved docs check command> [changed-markdown-files...]
   ```
6. Commit docs only, after the pre-commit check of [_shared/project-procedures.md § Before every commit](../_shared/project-procedures.md#before-every-commit) (run the `commit` gate unless the repository explicitly exempts docs-only commits; if `commit` is missing, stop before committing and return `ABORT` with the missing-procedure report). If every row is `Rebuttal` and there is no diff, do not create a commit. Write the same SHA for both versions in the Disposition table)
7. Comment the Disposition table on the Issue

   **Always add the verdict marker (required)**: **always** add `--verdict-step doc-fix --verdict-status <STATUS>` to the verdict comment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=doc-fix status=<STATUS> -->` as the first line of the body, and `kaji issue resolve-verdict --step doc-fix` and the runner's comment fallback use this marker to identify the step that posted it. Do not omit it even on PASS (adding it conditionally is prohibited. [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Decide the verdict before posting, then choose the status. Use the same value as `<STATUS>` for the status of the `---VERDICT---` block at the end.

   ```bash
   kaji issue comment [issue_id] --commit \
     --verdict-step doc-fix --verdict-status <STATUS> \
     --body-file - <<'EOF'
   # Response to docs review findings

   ### Disposition table

   - Input: <URL of the comment with the Remaining items used as input>
   - Versions: pre-fix <SHA> → post-fix <SHA>

   | Finding | Disposition | Reason | Evidence |
   |---------|-------------|--------|----------|
   | Finding 1: (summary) | Agree | (why it is fixed) | (target file, commit SHA) |
   | Finding 2: (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

   ## Link check result

   (Output of the docs check from step 5, or `docs check: not defined` and the manual check result)

   ## Next step

   Please check the fix with `/kaji-i-doc-verify [issue_id]`.

   ---VERDICT---
   status: <STATUS>
   reason: |
     (reason for the verdict)
   evidence: |
     (concrete basis)
   suggestion: |
     (next action)
   ---END_VERDICT---
   EOF
   ```

## Verdict output

```text
---VERDICT---
status: PASS
reason: |
  Responded to the docs review findings
evidence: |
  Fixed the Agree rows of the Disposition table and rechecked consistency between the related docs and the implementation
suggestion: |
---END_VERDICT---
```

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | Fix complete |
| ABORT | Cannot be resolved by fixing the docs alone |
