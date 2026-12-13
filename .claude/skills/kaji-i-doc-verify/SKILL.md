---
description: Checks whether the docs review findings were fixed properly. New findings are limited to regressions caused by the fix.
name: kaji-i-doc-verify
---

# I Doc Verify

> **Important**: We recommend running this skill in a session separate from the one that made the update/fix.

Checks the docs after the fix.
**It judges only the previous findings (Remaining items) and regressions caused by the fix.** Findings unrelated to both the previous findings and the fix are not included in the verdict.

The source of truth for judging rebuttals, result categories, and handling regressions is [_shared/rebuttal.md](../_shared/rebuttal.md). In this skill,
**regressions caused by the fix are included in the verdict** (`RETRY`). Unrelated findings are only reported, following
[_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) § Use on the verifying side.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| Check after `kaji-i-doc-fix` | ✅ Required |

**Position in the workflow**: review-doc → fix-doc → **verify-doc** → kaji-i-doc-final-check → kaji-i-pr

## Input

### Via the harness (context variables)

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |
| `cycle_count` | int | Current iteration |
| `max_iterations` | int | Maximum number of iterations |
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
3. [_shared/rebuttal.md](../_shared/rebuttal.md)

## Procedure

1. Read the **Disposition table** of the latest `step=doc-fix` fix report and the input comment named in its header (the Remaining items of the latest
   `step=doc-review` or `step=doc-verify` `RETRY` comment) ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2).
   Look at the fix diff with `git -C [worktree_dir] diff <pre-fix SHA>..<post-fix SHA>`, taken from the versions line of the Disposition table. If the post-fix SHA differs from HEAD,
   treat it as "report does not match the actual state". If the Disposition table or the versions are missing, mark the affected rows `Unresolved / remains` following § 1.4
2. Judge each row of the Disposition table from the three viewpoints of [_shared/rebuttal.md](../_shared/rebuttal.md) § 4 (logic, technical, trade-off),
   and record a result category (`Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted`).
   Do not ignore the `Rebuttal` rows (formerly "deferred"); judge them too. Judge child IDs (`Finding N.1` etc.) one child at a time
3. Recheck, as minimally as needed, the implementation / docs / workflows / AGENTS.md that serve as the basis, and record any
   Must Fix-level defect newly introduced by the fix diff as a **regression caused by the fix** (`Regression N`). Regressions are **included in the verdict**
4. Run the repository's docs check limited to the changed files (resolved as [_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change) describes; if none is defined, write
   `docs check: not defined` and check the links of the changed files by hand):
   ```bash
   cd [worktree_dir] && <resolved docs check command> [changed-markdown-files...]
   ```
5. Do not include findings unrelated to both the previous findings and the fix in this verdict; only report them under "Observations outside the verdict"
6. Comment the result on the Issue

   **Always add the verdict marker (required)**: **always** add `--verdict-step doc-verify --verdict-status <STATUS>` to the verdict comment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `RETRY` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=doc-verify status=<STATUS> -->` as the first line of the body, and `kaji issue resolve-verdict --step doc-verify` and the runner's comment fallback use this marker to identify the step that posted it. Do not omit it even on PASS (adding it conditionally is prohibited. [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Decide the verdict before posting, then choose the status. Use the same value as `<STATUS>` for the status of the `---VERDICT---` block at the end.

   ```bash
   kaji issue comment [issue_id] --commit \
     --verdict-step doc-verify --verdict-status <STATUS> \
     --body-file - <<'EOF'
   # Docs fix verification result

   ## Judgment of the Disposition table

   - Input: <URL of the fix report> (input Remaining items: <URL>)
   - Versions: pre-fix <SHA> → post-fix <SHA>

   | Finding | Result | Reason |
   |---------|--------|--------|
   | Finding 1 | `Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted` | (basis you checked) |
   | Regression 1 | (included in the verdict) | (which Disposition table row's fix introduced it) |

   ## Remaining items (for RETRY)

   | ID | Summary | Basis | Origin |
   |----|---------|-------|--------|
   | Finding N / Regression N | (the minimal fix requested) | (path and version) | (result category / `Regression`) |

   ## Link check result

   (Output of the docs check from step 4, or `docs check: not defined` and the manual check result)

   ## Observations outside the verdict (for reference; not included in the verdict)

   - (Write "None" if there are none)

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
  The previous docs review findings have been fixed properly
evidence: |
  Every row of the Disposition table is Fixed or Rebuttal accepted / finding withdrawn, and there is no regression caused by the fix
suggestion: |
---END_VERDICT---
```

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | Every row is `Fixed` or `Rebuttal accepted / finding withdrawn`, and there is no regression caused by the fix |
| RETRY | At least one `Unresolved / remains` / `Rebuttal rejected / remains` / remainder of `Partially accepted`, or at least one regression caused by the fix |
| ABORT | Continuing is dangerous |
