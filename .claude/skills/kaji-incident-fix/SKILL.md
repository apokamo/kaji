---
description: Layer 2. Responds to the findings of a review RETRY with additional investigation, re-running experiments, and fixing the artifact, or with a rebuttal backed by technical evidence. Continues (resumes) the investigation session and posts a Disposition table with one row per finding as a comment. Does not widen the scope.
name: kaji-incident-fix
---

# Incident Fix (fix)

Responds to the findings of the latest review RETRY comment and updates the investigation artifact. In `incident.yaml`
it is started with `resume: investigate` (continues the investigation session).

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

**Convergence guarantee**: do not widen the scope beyond responding to the findings (no new investigation topics).

**Position in the workflow**: review/verify (RETRY) → **fix** → verify

## Input

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | ID of the target incident issue |
| `issue_ref` | str | Human-readable Issue reference |
| `step_id` | str | Current step ID |
| `cycle_count` / `max_iterations` | int | Injected because this is a step inside a cycle |

`resume: investigate` injects a summary of the latest review verdict into the prompt. In a manual run, use the first
token of `$ARGUMENTS` as `issue_id`.

## Common rules

Follow `.claude/skills/kaji-incident-investigate/SKILL.md` § Common rules for all kaji-incident-* skills.

[_shared/rebuttal.md](../_shared/rebuttal.md) is the source of truth for the conditions of a rebuttal and for passing
the Disposition table and the Remaining items table between skills.

## Steps

### Step 1: Extract the findings

Resolve the artifact root (see the common rules; every path below is based on this absolute root):

```bash
ART="$(kaji config artifacts-dir)"
```

Following [_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2, take as input only the Remaining items table of
**the latest one** of the `RETRY` comments whose body has a marker with `step=review` or `step=verify` on line 1.
Extract not only `Finding N` but every ID in the Remaining items table (including `Regression N` and child IDs
`Finding N.1`). Do not read earlier reports:

```bash
kaji issue view [issue_id] --comments
```

Note the artifact's `sha256sum` at the start of the fix (the pre-fix version), and copy the pre-fix text under its
sha256 name (so that `kaji-incident-verify` can compare the pre-fix and post-fix texts; a hash alone cannot be compared):

```bash
REPORT="$ART/[issue_id]/investigation/report.md"
PRE_SHA=$(sha256sum "$REPORT" | cut -d' ' -f1)
mkdir -p "$ART/[issue_id]/investigation/versions"
cp "$REPORT" "$ART/[issue_id]/investigation/versions/report.$PRE_SHA.md"
```

Do not overwrite or delete the copy (it is named by sha256, so the same text gets the same path).

### Step 2: Respond to the findings

For each row of the Remaining items table, decide `Agree` or `Rebuttal`, and build the Disposition table following
[_shared/rebuttal.md](../_shared/rebuttal.md) (format, version, and child IDs: § 1.1 / § 1.2; when a rebuttal is
allowed: § 2; what to write in a `Rebuttal` row: § 3).

- **`Agree`**: respond with additional investigation, re-running experiments, and fixing the artifact: add the missing
  citations, retry the reproduction experiment, strengthen the rejected hypotheses and the missing evidence, and
  revisit the conclusion. If you use a disposable verification environment, discard it after the investigation.
- **`Rebuttal`**: attach the evidence (citations / reproduction results).
- **When you agree with part of one finding and rebut the rest**: split that row into child IDs (`Finding N.1` =
  `Agree`, `Finding N.2` = `Rebuttal`) and write one row per child. A child ID that is not closed goes back to the next
  Remaining items table as the same child ID (§ 1.2).
- A finding that needs a person's judgment is not rebutted; return `ABORT`.

Update the investigation artifact (`$ART/[issue_id]/investigation/report.md`) only for the `Agree` rows. When every row
is a `Rebuttal`, do not change the artifact (write the same sha256 as pre-fix and post-fix). **Do not add new
investigation topics (no scope widening).**

### Step 3: Post the Disposition table as a comment

Post the Disposition table as a comment. Refer to findings in the `Finding N` form (to avoid the auto-close hazard).
Always add the verdict marker. Include the following heading and table in the report.

```markdown
### Disposition table

- Input: <URL of the comment with the Remaining items table used as input>
- Version: artifact `$ART/[issue_id]/investigation/report.md` pre-fix sha256 <hex> → post-fix sha256 <hex>
- Copy of the pre-fix text: `$ART/[issue_id]/investigation/versions/report.<pre-fix sha256>.md`

| Finding | Disposition | Reason | Evidence |
|---------|-------------|--------|----------|
| Finding 1: (summary) | Agree | (why it is fixed) | (the artifact section that changed) |
| Finding 2.1: (part of the summary) | Agree | (why it is fixed) | (the artifact section that changed) |
| Finding 2.2: (the rest of the summary) | Rebuttal | Condition N | Evidence: … Alternative: … Remaining risk: … |
```

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step fix --verdict-status <STATUS> \
  --body-file <response report markdown>
```

## Verdict output

---VERDICT---
status: PASS
reason: |
  Responded to the review findings and updated the investigation artifact
evidence: |
  Recorded Agree / Rebuttal in each row of the Disposition table. Added citations and reproduction results to the artifact
suggestion: |
---END_VERDICT---

### How to choose the status

| status | Condition |
|--------|-----------|
| PASS | Every row of the Remaining items table is in the Disposition table (on to verify for checking) |
| ABORT | Broken prerequisite (the target is not an incident, etc.) |
