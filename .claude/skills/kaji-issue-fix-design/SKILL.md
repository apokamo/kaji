---
description: Revises the design document, or argues against the findings, based on the findings of the design review.
name: kaji-issue-fix-design
---

# Issue Fix Design

Considers whether each finding of the design review is logically valid, then updates the design document.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After Changes Requested in `/kaji-issue-review-design` | ✅ Required |
| After being asked to add primary sources | ✅ Required |

**Position in the workflow**: design → review-design → (**fix** → verify) → implement

## Input

### Through the harness (context variables)

**Always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

**Injected under conditions:**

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
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Through the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Background to load

Read the following documents with the Read tool before starting the work.

1. **Development procedures**: resolve the `test` procedure (test size definitions and strategy) and the `develop`
   procedure (coding conventions) with [_shared/project-procedures.md](../_shared/project-procedures.md), and read only
   the linked sections. This step runs no tests: when a category is missing, write `<category>: not defined` in the
   report and continue

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — Disposition table, conditions for a Rebuttal, and handing over Remaining items (the source of truth for handling Rebuttals)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — how far an `Agree` fix goes and how a Rebuttal under condition 4 compares benefit, cost, and remaining risk (§ 3, § 4)

## Procedure

### Step 1: Get the context

1. Get the absolute path of the worktree by following [_shared/worktree-resolve.md](../_shared/worktree-resolve.md).

2. **Get the input (Remaining items)**: following [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, use as input only the
   Remaining items of **the latest one** of the marker-bearing `RETRY` comments whose body line 1 is
   `step=review-design` or `step=verify-design` (do not read earlier reports). Use `previous_verdict` (through the harness) only as a reference;
   the source of truth for the input is this comment.

```bash
# rebuttal: fix-input
# Match the whole body line 1 with the CLI marker grammar (kaji_harness.providers.markers) (a line with trailing characters is not a marker).
# A line with duplicated metadata keys is not a marker either, the same as the CLI parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, INPUT stays empty (ABORT below)
INPUT=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    INPUT=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[] | select(.body | marker | (.step == "review-design" or .step == "verify-design") and .status == "RETRY")]
      | if length == 0 then "NONE" else (last | .body) end
') || INPUT=""
fi
if [ -z "$INPUT" ] || [ "$INPUT" = "NONE" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot identify the input of the fix (the RETRY comment of review-design / verify-design).
evidence: |
  kaji issue view [issue_id] --json comments | jq ... failed, or there is no matching marker-bearing RETRY comment.
suggestion: |
  Check the kaji CLI, the connection to the GitHub API, and whether a RETRY comment of review-design / verify-design exists, then rerun.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
```

   Record the HEAD at the start of the fix as the pre-fix SHA (the version in the Disposition table; § 1.1).

3. **Check the current design document**:
   ```bash
   cat [worktree_dir]/draft/design/issue-[issue_id]-*.md
   ```

### Step 2: Decide how to respond

Consider each finding.

#### When asked to add primary sources

Add a "References (primary sources)" section to the design document:

```markdown
## References (primary sources)

| Source | URL/path | Basis (quote/summary) |
|--------|----------|-----------------------|
| (name of the official document) | (URL) | (quote or summary that supports the design decision) |
```

**Examples of primary sources:**
- Official documentation (Python, Pydantic, typer, etc.)
- RFCs, specifications
- Library source code (GitHub URL)
- API specifications (OpenAPI, etc.)

**How to write the basis:**
- Quote: "..." (verbatim)
- Summary: ... is recommended (summary)

**Accessibility rule:**

> Primary sources the reviewer (agent) cannot access cannot be used.

| Kind of information | How to handle it |
|---------------------|------------------|
| Public URL | Cite it as is (recommended) |
| Requires login / paid | Download it locally and place it in the repository, or quote the relevant part |
| Internal only / NDA | Cannot be used. Look for a public version of the document, or substitute a screenshot or quote of the relevant part |

#### Build the Disposition table

For each row of the Remaining items, decide `Agree` or `Rebuttal`, and build the Disposition table following [_shared/rebuttal.md](../_shared/rebuttal.md).

- Format of the Disposition table, versions, and splitting into child IDs: § 1.1 / § 1.2
- Conditions under which a Rebuttal is allowed: § 2 (do not rebut when no condition applies)
- What to write in a `Rebuttal` row: § 3
- For each `Agree` row, check first whether deletion, reuse of existing handling, or a local fix is enough, and state in the Reason the requirement or remaining risk behind any added responsibility: [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 3
- Resolving the finding with a means different from its example is `Agree`, not a `Rebuttal`. Rebut only to reject the request itself; for condition 4, compare the three items of [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 4
- A finding that needs a human decision (including an undecided one-way door) is not rebutted; return it as `ABORT`

### Step 3: Update the design document

Change the design document only for `Agree` rows. Do not change anything for `Rebuttal` rows.

### Step 4: Commit

Before committing, follow [_shared/project-procedures.md § Before every commit](../_shared/project-procedures.md#before-every-commit):
resolve the `commit` procedure in `[worktree_dir]` and, after the worktree preparation, run its gate commands unless the
repository's documents explicitly exempt this kind of commit (quote the exemption and its source in the report).
A failing gate command means do not commit. If `commit` is missing, stop before committing and return `ABORT`
with the missing-procedure report (reason, documents searched, and an example line to add to AGENTS.md).

```bash
cd [worktree_dir] && git add draft/design/ && git commit -m "docs: update design for [issue_ref]"
```

When every row is `Rebuttal` and there is no diff, do not create a commit (write the same SHA as pre-fix and post-fix in the version of the Disposition table).

### Step 5: Report the result

Comment on the Issue:

**Always add the verdict marker (required)**: the judgment comment **always** gets `--verdict-step fix-design --verdict-status <STATUS>`. Replace `<STATUS>` with the status this skill returns in "Verdict output" (`PASS` / `ABORT`). The CLI adds `<!-- kaji-verdict: step=fix-design status=<STATUS> -->` as body line 1, and `kaji issue resolve-verdict --step fix-design` and the runner's comment fallback identify the issuing step by this marker. Do not omit it on PASS either (adding it only under conditions is forbidden; [docs/dev/shared_skill_rules.md § verdict marker contract](../../../docs/dev/shared_skill_rules.md#verdict-marker-contract-producer--consumer)). Settle the judgment before posting, then decide the status.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix-design --verdict-status <STATUS> \
  --body-file - <<'EOF'
# Design fix report

### Disposition table

- Input: <URL of the comment with the Remaining items used as input>
- Versions: pre-fix <SHA> → post-fix <SHA>

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: (summary) | Agree | (why it is fixed; for an added responsibility, the requirement it meets or the risk that remains) | (changed section of the design document, commit SHA) |
| Finding 2: (summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |

## Next step

Please verify the fix with `/kaji-issue-verify-design [issue_id]`.
EOF
```

### Step 6: Completion report

Report in the following format:

```
## Design fix complete

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Agree | N items |
| Rebuttal | M items |

### Next step

Run `/kaji-issue-verify-design [issue_id]` to verify the fix.
```

## Verdict output

After the run, output the verdict in the following format:

```
---VERDICT---
status: PASS
reason: |
  Fix complete
evidence: |
  Put every row of the Remaining items in the Disposition table (Agree rows were fixed; Rebuttal rows follow _shared/rebuttal.md)
suggestion: |
---END_VERDICT---
```

**Important**: output the verdict **to stdout as is**. Apart from the Issue comment and the Issue body update, leave the final verdict block on stdout.

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | Fix complete |
| ABORT | Cannot be fixed |
