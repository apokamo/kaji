---
description: Performs docs-only updates. Does not change code or tests; fixes docs while checking consistency with the current implementation, CLI, and operating policy.
name: kaji-i-doc-update
---

# I Doc Update

A skill dedicated to documentation changes.
The purpose of this skill is **to update documentation only**. It does not change code, configuration, or tests.
However, it strictly checks that the docs do not contradict the current implementation or operating policy.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| Main work of a docs-only Issue | ✅ Required |
| Issue that includes code changes | ❌ Use `kaji-issue-implement` / `kaji-i-dev-final-check` |

**Position in the workflow**: review-ready → start → **update-doc** → review-doc → (fix-doc → verify-doc) → kaji-i-doc-final-check → kaji-i-pr → close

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

If the context variable `issue_id` exists, use it.
Otherwise, use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Background reading

1. The `develop` procedure resolved with [_shared/project-procedures.md](../_shared/project-procedures.md) (read only the linked sections)
2. [docs/dev/docs_maintenance_workflow.md](../../../docs/dev/docs_maintenance_workflow.md)
3. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
4. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
5. `docs/README.md`
6. `README.md`
7. The target docs and the related implementation, workflows, design documents, and operations documents

## Guardrails

- Do not change code, configuration, or tests
- Reads, searches, and minimal command checks for fact-checking are allowed
- A full run of the repository's docs check (see Step 5) is allowed
- If you find an inconsistency that docs alone cannot resolve, return `ABORT`

## Procedure

### Step 1: Get the worktree information

Follow [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get the absolute path of the worktree.
Use this path in the following steps.

### Step 2: Check the design document and the Issue

1. Read the Issue body and comments
2. Check the design document (in docs-only work the design document is optional; read it only if it exists):
   ```bash
   # Show the design document only if it exists. Does not fail when nothing matches
   shopt -s nullglob
   files=([worktree_dir]/draft/design/issue-[issue_id]-*.md)
   if (( ${#files[@]} > 0 )); then
     cat "${files[@]}"
   else
     echo "[kaji-i-doc-update] no draft design file for issue [issue_id] (skipping)"
   fi
   ```
3. List the target docs and the expected outcome

4. Decide whether this run re-enters from a final-check send-back (source of truth: [_shared/rebuttal.md](../_shared/rebuttal.md) § 1 and § 6).
   If there is no `step=doc-update status=PASS` marker after the latest `step=final-check status=BACK` marker, the send-back is open.

```bash
# rebuttal: doc-update-reentry
# Match the whole first line of the body against the CLI marker grammar (kaji_harness.providers.markers) (a line with trailing characters is not a marker).
# A line with duplicated metadata keys is not a marker either, the same as the CLI's parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, REENTRY stays empty (ABORT below)
REENTRY=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    REENTRY=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[].body | marker]
      | to_entries
      | (map(select(.value.step == "final-check" and .value.status == "BACK")) | last | .key // -1) as $back
      | (map(select(.value.step == "doc-update" and .value.status == "PASS")) | last | .key // -1) as $done
      | if $back < 0 then "none" elif $back > $done then "open" else "closed" end
') || REENTRY=""
fi
if [ -z "$REENTRY" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot decide whether this run re-enters from a final-check send-back (kaji issue view / jq failed).
evidence: |
  Evaluating kaji issue view [issue_id] --json comments | jq ... failed and REENTRY became an empty string.
  Going on to the normal flow without knowing whether a send-back is open would skip the Disposition table (_shared/rebuttal.md § 1).
suggestion: |
  Check the connection between the kaji CLI and the GitHub API, then run /kaji-i-doc-update again.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# open → a final-check send-back is open (build a Disposition table). none / closed → normal docs update
```

   - **`open`**: Build a Disposition table from the Remaining items of the latest `step=final-check status=BACK` comment. Do not fix the `Rebuttal` rows.
     Put the Disposition table in the Step 7 comment.
   - **`none` / `closed`**: Proceed as a normal docs update (no Disposition table needed).

### Step 3: Consistency audit

Following the three viewpoints (factual consistency, implementation consistency, operational consistency) of
[docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md),
check at least the following.

- The content of `docs/` does not contradict the current code
- It does not contradict the commands, prohibitions, and operating rules in `AGENTS.md`
- The repository's development-workflow documents match the workflow/skill structure
- Links, referenced paths, and command examples are not broken

### Step 4: Update the docs

Update only the documents that need it.

### Step 5: Full link check

Run the repository's docs check first to see the state of all existing docs. Take the command from the `test`
procedure or the design / Issue test strategy, as
[_shared/project-procedures.md § Checks for a kind of change](../_shared/project-procedures.md#checks-for-a-kind-of-change)
describes (if the `develop` procedure describes how to activate the development environment, do that first).

```bash
cd [worktree_dir] && <resolved docs check command>
```

If the repository defines no docs check, write `docs check: not defined` in the report and check the links and
reference paths of the changed documents by hand.

- Do not force a fix in this Issue for existing errors unrelated to this change
- Create a separate Issue to track unrelated existing errors
- If the full check produces so many errors that the result hurts reviewability, switch to checking mainly the changed files after you understand the result

### Step 6: Commit

Before committing, follow [_shared/project-procedures.md § Before every commit](../_shared/project-procedures.md#before-every-commit):
resolve the `commit` procedure in `[worktree_dir]` and, after the worktree preparation, run its gate commands unless the
repository's documents explicitly exempt this kind of commit (quote the exemption and its source in the report).
A failing gate command means do not commit. If `commit` is missing, stop before committing and return `ABORT`
with the missing-procedure report (reason, documents searched, and an example line to add to AGENTS.md).

```bash
cd [worktree_dir] && git add docs/ README.md .kaji/wf/ .claude/skills/ .agents/skills/ && git commit -m "docs: update for [issue_ref]"
```

You may narrow the paths to the changed ones as needed.

### Step 7: Issue comment

**Always add the verdict marker (required)**: **always** add `--verdict-step doc-update --verdict-status <STATUS>` to the verdict comment. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=doc-update status=<STATUS> -->` as the first line of the body, and `kaji issue resolve-verdict --step doc-update` and the runner's comment fallback use this marker to identify the step that posted it. Do not omit it even on PASS (adding it conditionally is prohibited. [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Decide the verdict before posting, then choose the status.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step doc-update --verdict-status <STATUS> \
  --body-file - <<'EOF'
## Docs-only update complete

### Changes

- (updated documents)
- (related workflows / skills)

### Consistency check

- Checked consistency with the implementation / workflows / existing docs / AGENTS.md
- Ran the initial full docs check with `<resolved docs check command>` (or `docs check: not defined` and the manual link check)

### Disposition table (only when re-entering from a final-check send-back)

(When Step 2 returned `open`. Format: `_shared/rebuttal.md` § 1.1. Delete this section if it does not apply)

- Input: <URL of the final-check BACK comment>
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: (summary) | Agree / Rebuttal | (reason) | (changed location and version / evidence, alternative, remaining risk) |

### Next step

Run the review with `/kaji-i-doc-review [issue_id]`.
EOF
```

## Verdict output

```text
---VERDICT---
status: PASS
reason: |
  Completed the docs-only update
evidence: |
  Updated the target documents and the related workflows/skills, and checked consistency with the current implementation, CLI, and operating policy
suggestion: |
---END_VERDICT---
```

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | The docs update is complete |
| ABORT | Cannot be handled safely with docs alone |
