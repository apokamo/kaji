---
description: Final check for the dev workflow. Before the PR, checks the quality gate, docs consistency, design document promotion, and Issue updates together.
name: i-dev-final-check
---

# I Dev Final Check

The final gate of the dev workflow before the PR.
It gathers the evidence produced by earlier steps, updates docs or promotes the design document if needed,
and decides whether the work can go on to the PR.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After Approve in `/issue-review-code` or `/issue-verify-code` | ✅ Required |
| Before creating the PR in the dev workflow | ✅ Required |

**Position in the workflow**: implement → review-code → **i-dev-final-check** → i-pr → close

## Input

### Through the harness (context variables)

**Always injected:**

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
Otherwise use the first argument of `$ARGUMENTS` as `issue_id`.

Through the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). In a manual run, derive `#<issue_id>` from `issue_id`.

## Background to load

1. [docs/dev/development_workflow.md](../../../docs/dev/development_workflow.md)
2. [docs/dev/workflow_completion_criteria.md](../../../docs/dev/workflow_completion_criteria.md)
3. [docs/dev/documentation_update_criteria.md](../../../docs/dev/documentation_update_criteria.md)
4. [docs/dev/shared_skill_rules.md](../../../docs/dev/shared_skill_rules.md)
5. `docs/README.md`
6. [_shared/promote-design.md](../_shared/promote-design.md)

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work

## What to do

1. Resolve the worktree and branch
1.5. Check the previous send-back and count which `BACK`-family verdict this would be (see Step 1.5 details below)
2. Gather the evidence of earlier steps and check it against the Issue completion criteria, excluding the post-workflow checks
3. Check the "Affected documents" of the design document against the actual diff
4. Run the quality gate (see Step 4 details below)
5. Do the final check of docs updates and fix them if needed
6. Decide on design document promotion → promote it if needed, or check whether existing docs were updated
7. Check the completion criteria in the Issue body and update their state, excluding `### Post-workflow checks`
7.5. Attach the design document to the Issue body, right below the NOTE block
8. Comment the final check result on the Issue

## Step 1.5 details: check the previous send-back

The source of truth for final-check send-backs is [_shared/rebuttal.md](../_shared/rebuttal.md) § 6.
Before the judgment (the later Steps), count how many `BACK`-family verdicts final-check has already returned on this Issue.
Count only comments whose body line 1 is a `BACK`-family marker with `step=final-check`. Reruns caused by `RETRY` are not counted.

```bash
# rebuttal: final-check-back-count
# Match the whole body line 1 with the CLI marker grammar (kaji_harness/providers/markers.py) (a line with trailing characters is not a marker).
# A line with duplicated metadata keys is not a marker either, the same as the CLI parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, PRIOR stays empty (ABORT below)
PRIOR=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    PRIOR=$(printf '%s\n' "$COMMENTS_JSON" | jq '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[] | select(.body | marker | .step == "final-check" and (.status | IN("BACK", "BACK_DESIGN", "BACK_IMPLEMENT")))]
      | length
') || PRIOR=""
fi
if [ -z "$PRIOR" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot count the final-check BACK verdicts (kaji issue view / jq failed).
evidence: |
  Evaluating kaji issue view [issue_id] --json comments | jq ... failed and PRIOR became an empty string.
  Treating an unknown count as the first time would drop the limit on reasons from the second time on (_shared/rebuttal.md § 6).
suggestion: |
  Check the kaji CLI and the connection to the GitHub API, then rerun final-check.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# PRIOR == 0 → the BACK-family verdict about to be returned is the first (reasons are not limited)
# PRIOR >= 1 → the BACK-family verdict about to be returned is the second or later (reasons are limited to 3)
```

- **`PRIOR == 0`**: the `BACK`-family verdict about to be returned is the first, and its reasons are not limited (whether this is the first run or a rerun caused by `RETRY`).
- **`PRIOR >= 1`**: do the following.
  1. Read the Remaining items of your latest `BACK`-family comment (the previous send-back), and the Disposition table of the
     `PASS` marker comment of the send-back target step after it (`design` for `BACK_DESIGN`, `implement` for `BACK_IMPLEMENT`)
     (the response report that consumed the send-back).
  2. Judge each row of the Disposition table from the 3 viewpoints of `_shared/rebuttal.md` § 4, and record the result category in the report under "Judgment on the previous send-back".
     If there is no Disposition table, do not judge from the diff; treat all previous findings as not closed (`_shared/rebuttal.md` § 1.4).
     Check the versions by the final-check rule of `_shared/rebuttal.md` § 1.3. The review, implementation, and fix commits after
     the send-back target step move HEAD forward, so it is enough that the post-fix SHA is an ancestor of HEAD; matching HEAD is not required.
     Also check with `git diff <post-fix SHA>..HEAD` that the same places were not reverted.
  3. The `BACK`-family verdict about to be returned is the second or later, and its reasons are limited to these 3.
     1. Completion criteria that are not met yet
     2. Previous findings that are not closed (`Unresolved / remains`, `Rebuttal rejected / remains`, and the rest of `Partially accepted`)
     3. Regressions caused by the latest fix
  4. Report any other finding as `Should Fix` or as an observation outside the verdict, and do not use it as a reason for a `BACK`-family verdict.
- **Handling `RETRY`**: a `RETRY` for a fix that closes inside final-check is not counted, and its reasons are not limited.
- A report that returns a `BACK`-family verdict always has Remaining items (`_shared/rebuttal.md` § 1.2) for the next fixing step to read.

## Step 2 details: gather the evidence of earlier steps and check the completion criteria

### 2-1. Scan the comments of earlier steps

```bash
kaji issue view [issue_id] --comments
```

Check that the following completion report comments exist:

| Step | Expected comment | Required content |
|------|------------------|------------------|
| `issue-design` | "Design document created" | Design document path, test strategy, affected documents |
| `issue-review-design` | "Design review result" | Approve / Changes Requested judgment |
| `issue-fix-design` → `issue-verify-design` | (only if taken) "Fix verification result" | Approve judgment |
| `issue-implement` | "Implementation completion report" | pytest output (S/M/L results), quality check results |
| `issue-review-code` | "Code review result" | Approve / Changes Requested judgment, results of the independent test run |
| `issue-fix-code` → `issue-verify-code` | (only if taken) "Fix verification result" | Approve judgment |

> **Handling the fix/verify cycle**: in a real workflow, when `issue-review-*` returns Changes Requested,
> the work goes through `issue-fix-*` → `issue-verify-*` and gets Approve again before reaching final-check.
> It is normal for earlier Changes Requested to remain in the comment history. Use the **latest judgment** (the verify Approve)
> as the authoritative judgment. Earlier Changes Requested can be ignored as "resolved findings".

> **Observations outside the verdict from verify-code**: `issue-verify-code` does not include regressions caused by the fix in its verdict;
> it records them under "Observations outside the verdict" in its report (`_shared/rebuttal.md` § 5). If the latest verify-code report
> has this section, read it and judge by the existing criteria whether the recorded regressions affect the completion criteria or the quality gate (Step 4).
> If they do, that is a reason for a send-back (from the second time on, only when it falls under reason 1 or 3).

### 2-2. Check against the completion criteria

Get the `## Completion criteria` section (checkbox form) of the Issue body,
and exclude the last subsection `### Post-workflow checks` from the judgment.
For each remaining criterion:

1. **Identify which earlier step checked it**
2. **Extract the basis of the check** from the comments of earlier steps (prefer the latest comment)
3. **For an unchecked criterion**, decide whether this final-check checks it or a send-back to an earlier step is needed

### 2-3. When evidence from earlier steps is missing

When a send-back is needed, choose by **root cause** as follows. Which statuses can actually be returned is
decided by `final-check.on` in the workflow YAML, and the list of valid statuses is injected through the prompt
(details in § Verdict output § Workflow YAML compatibility rules).

| Root cause | Examples | Recommended status (new YAML) | Compatible status (old YAML) |
|------------|----------|-------------------------------|------------------------------|
| **Design** | Affected documents not evaluated in the design document / test strategy not defined / disagreement in reading the requirements | `BACK_DESIGN` | `BACK` (when the YAML allows only `BACK`) |
| **Implementation** | Missing comment from an earlier step / latest judgment is still Changes Requested / quality gate not passed / missing docs update | `BACK_IMPLEMENT` | `BACK` (when the YAML allows only `BACK`) |
| **Completion criteria not met** | The latest judgment is Approve, but Issue completion criteria are not met | `RETRY` if this final-check can handle it; otherwise `BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK` by root cause | Same as left |

> **When the root cause is unknown**: do not default to `BACK_DESIGN` or similar automatically; return `ABORT` and escalate to operations.

## Step 4 details: run the quality gate

kaji is a single Python stack. When the baseline artifact is `clean`, run this one command.

```bash
cd [worktree_dir] && source .venv/bin/activate && make check
```

`make check` runs ruff / format / mypy / pytest together (the same as the pre-commit contract in AGENTS.md).

Only when the artifact is `known_failures`, split the same targets into these 2 commands.

```bash
cd [worktree_dir] && source .venv/bin/activate && ruff check kaji_harness/ tests/ experiments/ && ruff format --check kaji_harness/ tests/ experiments/ && mypy kaji_harness/
cd [worktree_dir] && source .venv/bin/activate && python -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] --compare
```

When a specific marker or a change-type-specific check is needed, run it in addition, following the design document's "Test strategy":

| Change type | Additional check |
|-------------|------------------|
| docs-only | `make verify-docs` |
| metadata-only / packaging-only | `make verify-packaging` |
| Normal | None (`make check` is enough) |

> **Handling baseline failures**: when `[worktree]/.kaji-artifacts/baseline/baseline.json` is
> `known_failures`, use the split gate above.
> Allow only `verdict: ok` with 0 regressions. The source of truth for details is
> [docs/dev/baseline-check.md](../../../docs/dev/baseline-check.md).

## Step 6 details: decide on design document promotion

Following [_shared/promote-design.md](../_shared/promote-design.md),
decide whether to promote `draft/design/issue-[issue_id]-*.md` to permanent documentation or to merge it into existing docs.

Criteria:

- A new feature or a decision on the level of a new ADR → promote to permanent docs (`docs/adr/` and others)
- Can be absorbed by updating existing docs → update the existing docs (do not promote)
- A minor change whose design decisions should stay at the draft stage → no promotion needed

## Step 7 details: update the completion criteria in the Issue body

### On PASS

Update the checkboxes of the in-workflow completion criteria in the Issue body to `[x]`.
Do not update the checkboxes in `### Post-workflow checks`; keep them `[ ]`.

Resolve the place for temporary files, `[skill_tmp_dir]`, once with
[`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) before getting the body, and reuse it in Step 7.5.
If the resolution fails (non-zero exit code or empty output), do not edit the body and return `ABORT`.

```bash
# Get the body
kaji issue view [issue_id] --json body -q '.body' > "[skill_tmp_dir]/issue-body.md"

# Update the checkboxes (change only the checked criteria before the post-workflow checks to [x])
# Example: sed -i 's/- \[ \] Criterion A/- [x] Criterion A/' "[skill_tmp_dir]/issue-body.md"

# Apply the update
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"
```

### On BACK

Leave the checkboxes `[ ]`. State the unmet criteria and the send-back target in the comment, and include the Remaining items (`_shared/rebuttal.md` § 1.2).

### On RETRY

Do not update the body (the check is rerun after a minor fix).

## Step 7.5 details: attach the design document to the Issue body

After Step 7 (updating the completion criteria) and before Step 8 (the final check comment), attach the design document to the Issue body, right below the NOTE block.

The attachment is the language-independent marker line `<!-- kaji-design-attachment -->` followed directly by the heading.
Write the heading in the output language (`## Design document` in English; for other languages use the
"Design document" row of [_shared/output-language.md](../_shared/output-language.md) § 5).

### 7.5-1. Idempotency check

```bash
kaji issue view [issue_id] --json body -q '.body' | tr -d '\r' | awk '
  /^ ? ? ?([`][`][`]|~~~)/ {
    line = $(0); sub(/^ */, "", line)
    ch = substr(line, 1, 1); n = 0
    while (substr(line, n + 1, 1) == ch) n++
    if (fence == "") {
      if (ch == "`" && index(substr(line, n + 1), "`") > 0) next
      fence = ch; flen = n; next
    }
    if (ch == fence && n >= flen && substr(line, n + 1) ~ /^[ \t]*$/) fence = ""
    next
  }
  fence == "" && /^(<!-- kaji-design-attachment -->$|## 設計書)/ { found = 1; exit }
  END { exit !found }'
```

If the body already has the marker line (the marker alone on its line; a line that only starts with the marker, such as
the marker quoted in prose, does not count), or the old Japanese design document heading of an Issue attached before
skills were translated (the second alternative of the pattern), skip (do not move it).
Lines inside a fenced code block (opened by three or more backticks or tildes, closed by a fence of the same character
that is at least as long) are not checked, so a marker or heading shown as an example in a code block does not count.
A backtick line whose text after the opening backticks contains another backtick (such as inline code at the start of a
line) does not open a fence, as in GitHub Flavored Markdown.
Exit code 0 means attached (skip); 1 means not attached.
The whole record is written `$(0)` because Claude Code replaces a dollar sign followed directly by a digit in a
skill with the skill arguments.

### 7.5-2. Decide what to attach

| Condition | What to attach |
|-----------|----------------|
| Step 6 promoted it to permanent docs | The final promoted version (under `docs/...`) |
| Not promoted | The `draft/design/` version |

### 7.5-3. Decide the attachment position (rule for inserting right below NOTE)

Scan the Issue body line by line and decide the insertion position by these rules:

| Case | Insertion position |
|------|--------------------|
| One NOTE block exists (standard) | After the blank line that follows the end of the NOTE block |
| Several NOTE blocks exist | After the blank line that follows the end of the **first** NOTE block |
| No NOTE block exists (old Issue) | At the start of the body |
| A design document attachment already exists at another position | **Skip** (detected in 7.5-1) |

> End of a NOTE block: it starts at `> [!NOTE]`, and ends at the first blank line where the run of lines with the `> ` prefix stops.

### 7.5-4. Attachment format

**When promoted:**
```markdown
<!-- kaji-design-attachment -->
## Design document

Promoted to permanent documentation: [`docs/...`](https://github.com/apokamo/kaji/tree/main/docs/...)
```

**When not promoted:**
```markdown
<!-- kaji-design-attachment -->
## Design document

<details>
<summary>Click to expand</summary>

(full text of the design document)

</details>
```

### 7.5-5. Insert into the Issue body

```bash
# Get the body
BODY=$(kaji issue view [issue_id] --json body -q '.body')

# Find the end of the NOTE block and insert after the blank line that follows it
# new_body = body[:insert_at] + design document section + body[insert_at:]
kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body-updated.md"
```

### 7.5-6. Fallback

When `kaji issue edit` fails, for example because the body exceeds the size limit:

1. Post the full text of the design document as an Issue **comment**
2. In the body, add only the marker line, the `## Design document` section, and a link to the comment
3. Treat the fallback as **PASS** too (the design document itself can be read; only its position is the problem)

## Step 8 details: final check comment template

**Always add the verdict marker (required)**: the final check result comment **always** gets `--verdict-step final-check --verdict-status <STATUS>`. Replace `<STATUS>` with the status this skill returns (`PASS` / `RETRY` / `BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK`; `BACK` when it is rounded to `BACK` for old YAML compatibility). The CLI deterministically adds `<!-- kaji-verdict: step=final-check status=<STATUS> -->` as body line 1, and the BACK re-entry detection of `issue-design` Step 1.6 counts only the `BACK` / `BACK_DESIGN` markers as design re-entry (the source of truth for the contract is the CLI code; ADR 008 decision 3). Output that adds it "only on BACK" is forbidden (decision 3; always add it, also on `PASS` / `RETRY`). `--body-file -` reads the body from stdin, so add the flags in the following order.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step final-check --verdict-status <STATUS> \
  --body-file - <<'EOF'
## Final check result

### Evidence from earlier steps

| Step | Comment present | Latest judgment |
|------|-----------------|-----------------|
| issue-design | ✅ | Design document created |
| issue-review-design | ✅ | Approve |
| (fix-design → verify-design) | (if taken) | (Approve) |
| issue-implement | ✅ | All tests PASSED (or matches the baseline) |
| issue-review-code | ✅ | Approve |
| (fix-code → verify-code) | (if taken) | (Approve) |

### Judgment on the previous send-back

(Only when `PRIOR >= 1` in Step 1.5. When `PRIOR == 0`, write "None (first time)")

- Previous send-back: <URL of the latest final-check BACK-family comment>
- Response report: <URL of the PASS comment of the send-back target step>

| Finding | Result | Reason |
|---------|--------|--------|
| Finding 1 | `Fixed` / `Unresolved / remains` / `Rebuttal accepted / finding withdrawn` / `Rebuttal rejected / remains` / `Partially accepted` | (judgment from the 3 viewpoints) |

### State of the in-workflow completion criteria

| Criterion | Met | Checked by |
|-----------|-----|------------|
| (criterion 1) | ✅ / ❌ | (which step/comment checked it) |
| (criterion 2) | ✅ / ❌ | (which step/comment checked it) |

### Quality gate

| Gate | Result | Notes |
|------|--------|-------|
| `make check` | PASS / FAIL | ruff / format / mypy / pytest together |
| Change-type-specific check | PASS / FAIL / N/A | e.g. `make verify-docs` / `make verify-packaging` |

### Docs consistency

- Design document promotion: done (`docs/...`) / not needed
- Docs update: done / not needed

### Issue body update

- Checkbox update: done / not needed
- Design document attachment: done / skipped (already present) / fallback (posted as a comment)

### Judgment

PASS / RETRY / BACK_DESIGN / BACK_IMPLEMENT / BACK

(Only for the BACK family) This BACK-family verdict is the first / the second or later (reason: unmet completion criteria / previous findings not closed / regression caused by the latest fix)

### Remaining items

(For the BACK family and RETRY. `_shared/rebuttal.md` § 1.2. RETRY is not counted toward the BACK-family count)

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | (the minimum fix required) | (path and version) | Initial / (result category) / Regression |

### Observations outside the verdict

(Findings not used as reasons for a second or later BACK, and Should Fix. Write "None" if there are none)
EOF
```

> Backward compatibility: when an old workflow YAML allows only `BACK`, return `BACK`. Details in § Verdict output § Workflow YAML compatibility rules.

## Verdict output

```text
---VERDICT---
status: PASS
reason: |
  Completed the final check of the dev workflow and confirmed the work can go on to the PR
evidence: |
  Gathered the evidence of earlier steps and confirmed the in-workflow completion criteria, excluding the post-workflow checks, are met. Updated the target checkboxes of the Issue body
suggestion: |
---END_VERDICT---
```

### Status selection criteria

| status | Condition |
|--------|-----------|
| PASS | All in-workflow completion criteria, excluding the post-workflow checks, are met, and the Issue body is updated |
| RETRY | A minor fix that closes in the final-check context is needed |
| BACK_DESIGN | A gap caused by the design (affected documents not evaluated / test strategy not defined / disagreement in reading the requirements, etc.). Return to `design`. **Use only with a YAML whose `final-check.on` defines `BACK_DESIGN`** |
| BACK_IMPLEMENT | A gap caused by the implementation (missing comment from an earlier step / quality gate not passed / missing docs update, etc.). Return to `implement`. **Use only with a YAML whose `final-check.on` defines `BACK_IMPLEMENT`** |
| BACK | A send-back in an old YAML (only `BACK` is valid). **Kept for backward compatibility**. State the unmet criteria and the send-back target in `suggestion` |
| ABORT | A serious inconsistency in assumptions, or failure to get the count in Step 1.5 |

> **The second or later BACK-family verdict**: when `PRIOR >= 1` in Step 1.5, the reasons for `BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK` are limited to
> the 3 in `_shared/rebuttal.md` § 6. Reruns caused by `RETRY` are not counted, and the reasons for `RETRY` are not limited.

> `BACK_DESIGN` / `BACK_IMPLEMENT` / `BACK` / `ABORT` all require the `suggestion` field. The harness `verdict.py` rejects an empty suggestion with `VerdictParseError`.

### Workflow YAML compatibility rules

`i-dev-final-check` is called from several workflows, so the skill **treats the list of valid statuses
injected through the prompt (`valid_statuses = list(step.on.keys())` in `prompt.py:75, 92-97`) as the
authoritative source**. Returning only the statuses the prompt says may be used keeps it compatible with
several workflows.

| `final-check.on` keys of the calling workflow | Status the skill should return |
|-----------------------------------------------|--------------------------------|
| Both `BACK_DESIGN` and `BACK_IMPLEMENT` are defined (e.g. `dev.yaml`) | Judge the root cause and choose `BACK_DESIGN` / `BACK_IMPLEMENT`. Do not use plain `BACK` |
| Only `BACK` is defined (e.g. `implement-to-pr.yaml`) | Return `BACK` as before (follow the YAML constraint whatever the root-cause judgment is) |
| No BACK family is defined (e.g. a custom workflow without BACK-family transitions) | Do not return the BACK family. Express it as `RETRY` (minor fix) or `ABORT` (serious inconsistency in assumptions) |
| Only `BACK_DESIGN` / only `BACK_IMPLEMENT` is defined | **Unexpected configuration**. Return `ABORT` and ask operations to review the workflow YAML |

When the prompt and the skill output disagree (a status not in the valid statuses is returned), the harness
rejects it with `InvalidVerdictValue`. The skill returns only the valid statuses in the prompt.
