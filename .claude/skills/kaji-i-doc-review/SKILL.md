---
description: Reviews docs-only changes and decides from the viewpoints of factual consistency, implementation consistency, and operational consistency.
name: kaji-i-doc-review
---

# I Doc Review

> **Important**: We recommend running this skill in a session separate from the one that made the update.

> **CRITICAL**: The purpose of this review is not to polish the writing. It is to find differences from the current implementation, outdated procedures, and statements that mislead readers.

Reviews docs-only changes. New findings are allowed.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After `kaji-i-doc-update` completes | ✅ Required |

**Position in the workflow**: update-doc → **review-doc** → (fix-doc → verify-doc) → kaji-i-doc-final-check → kaji-i-pr

## Input

### Via the harness (context variables)

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |
| `git_remote` | str | git remote name (resolved from the `provider.<type>.git_remote` config). Used for the diff base `[git_remote]/[default_branch]` |
| `default_branch` | str | Default branch name (resolved from the `provider.<type>.default_branch` config). Used for the diff base |
| `cycle_count` | int | Current iteration |
| `max_iterations` | int | Maximum number of cycles |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise, use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

`[design_dir]` is the directory part of `design_path`; in a manual run, it is the output of `kaji config design-dir`.

## Background reading

1. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
2. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)

## Procedure

### Step 1: Get the context

1. Follow [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get the absolute path of the worktree
2. Read the latest docs-only update report in the Issue comments
3. Check the design document:
   ```bash
   cat [worktree_dir]/[design_dir]/issue-[issue_id]-*.md
   ```
4. Check the diff:
   ```bash
   cd [worktree_dir] && git diff [git_remote]/[default_branch]...HEAD
   ```

### Step 2: Review

Review strictly from the three viewpoints (factual consistency, implementation consistency, operational consistency) of
[docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md).

1. Does it match the current implementation?
2. Do the CLI command examples match the current specification?
3. Does it contradict the operating policy in `AGENTS.md`?
4. Are workflows / skills / docs free of contradictions with each other?
5. Are there broken links, outdated paths, or broken reader navigation?

### Step 3: Link check limited to changed files

Run the repository's docs check only on the changed Markdown files, resolved as [_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change) describes.
If none is defined, write `docs check: not defined` and check the links of the changed files by hand.

```bash
cd [worktree_dir] && <resolved docs check command> [changed-markdown-files...]
```

### Step 4: Comment the result on the Issue

Organize Must Fix / Should Fix and comment on the Issue. For `RETRY`, always include Remaining items
([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2) with one `Finding N` row per Must Fix. The next `kaji-i-doc-fix` takes only this table as input.

**Always add the verdict marker (required)**: **always** add `--verdict-step doc-review --verdict-status <STATUS>` to the verdict comment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `RETRY` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=doc-review status=<STATUS> -->` as the first line of the body, and `kaji issue resolve-verdict --step doc-review` and the runner's comment fallback use this marker to identify the step that posted it. Do not omit it even on PASS (adding it conditionally is prohibited. [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Decide the verdict before posting, then choose the status. Use the same value as `<STATUS>` for the status of the `---VERDICT---` block at the end.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step doc-review --verdict-status <STATUS> \
  --body-file - <<'EOF'
# Docs review result

## Summary

(What was the result, in one sentence)

## Findings (Must Fix)

- [ ] **Finding 1 — [target file:line]**: (the finding and its basis)

## Remaining items

<!-- Always include for Changes Requested (RETRY). Make each Must Fix item one `Finding N` row; the next fixing side takes only this table as input (_shared/rebuttal.md § 1.2) -->

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | (the fix requested) | (path:line and commit SHA) | `Initial` |

## Suggestions (Should Fix)

- (Optional suggestions. Write "None" if there are none)

## Link check result

(Output of the docs check from Step 3, or `docs check: not defined` and the manual check result)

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
status: RETRY
reason: |
  The docs consistency review found items to fix
evidence: |
  Found differences from the implementation, mismatches with the operating policy, or statements that mislead readers
suggestion: |
  Fix them with `kaji-i-doc-fix` following the findings in the Issue comment
---END_VERDICT---
```

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | No fix needed; can go on to `kaji-i-doc-final-check` |
| RETRY | Can be resolved by fixing the docs |
| ABORT | A serious problem beyond the docs-only scope |
