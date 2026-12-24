---
description: Layer 2. Execution-based review of the investigation artifact. Prepares a disposable verification environment, starts the kaji-incident-reviewer subagent, judges by the duty to try refutation, independent verification, and the acceptance criteria (proof), and posts the review result comment and the verdict. The review conclusion and the review verdict are separate axes.
name: kaji-incident-review
---

# Incident Review (peer review)

**Execution-based review** of the investigation artifact. The main session only prepares the environment, transcribes
the result, and issues the verdict; the `kaji-incident-reviewer` subagent does the verification itself inside a
disposable verification environment.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

**Separate judgment axes (#303 decision D)**: the review evaluates **only the quality of the investigation** (meeting
the acceptance criteria, resistance to refutation, sufficiency of the write-up), not the conclusion value itself.
"The conclusion is `INCONCLUSIVE`, but the rejected hypotheses, missing evidence, and reproduction results are written
up sufficiently, so the verdict is PASS" is explicitly allowed.

**Position in the workflow**: investigate → **review** → (PASS: report / RETRY: fix)

## Input

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | ID of the target incident issue |
| `issue_ref` | str | Human-readable Issue reference |
| `step_id` | str | Current step ID |
| `cycle_count` / `max_iterations` | int | Injected because this is a step inside a cycle |

In a manual run, use the first token of `$ARGUMENTS` as `issue_id`.

## Common rules

Follow `.claude/skills/kaji-incident-investigate/SKILL.md` § Common rules for all kaji-incident-* skills
(no reference to `worktree_dir` / three verdict paths / foreground + timeout / no side effects / sanitize logs /
avoid the auto-close hazard).

## Acceptance criteria (§ separate-axes design; #303 decisions A / D)

- When the conclusion is `internal-bug` / `upstream` / `environment` / `transient` / `duplicate`:
  **an actual reproduction, or a quote from the actual failure log (a citation with `<run_id>:<file>`), is required**.
  Without it, RETRY.
- When the conclusion is `INCONCLUSIVE`: the rejected hypotheses (with refuting evidence), the list of missing
  evidence, and the record of the reproduction attempts are required. Without them, RETRY. If they are sufficient,
  PASS (the conclusion being `INCONCLUSIVE` is not itself a deduction).
- `risk-accepted` is a human-only term. It is not part of the review result's vocabulary.

## Steps

### Step 0: Prerequisite guard

Resolve the artifact root (see the common rules; every path below is based on this absolute root):

```bash
ART="$(kaji config artifacts-dir)"
```

Resolve `KIND_LABEL` as in "Resolving `kind_label`" of the common rules. If it cannot be resolved, ABORT.
On success, get the labels of the incident issue.

```bash
kaji issue view [issue_id] --json labels,body
```

Check that the investigation artifact (`$ART/[issue_id]/investigation/report.md`) and the latest investigation report
comment exist. If the target turns out not to be an incident (no entry in `labels[].name` matches `KIND_LABEL`
(case-insensitive) / no identity marker), ABORT.

### Step 1: Collect the input

1. Read the full investigation artifact (`$ART/[issue_id]/investigation/report.md`), the incident issue body, and the
   latest investigation report comment.
2. From the artifact's metadata, get the list of run_ids investigated and the proposer model.

### Step 2: Prepare the disposable verification environment

```bash
# Example: a temporary worktree that detaches main's HEAD. Discard it after the review.
git worktree add --detach /tmp/kaji-incident-review-[issue_id] HEAD
```

An isolated venv or a scratch dir is also fine. The requirement is **not to dirty the main checkout with the
verification**.

### Step 3: Start the reviewer (capability-based fallback)

Try to start the reviewer with the Agent tool. The result of that attempt is the only branching condition; do not branch
on environment variables or on which agent is running.

- **Route A (subagent)**: the start succeeds, that is, you get a response from `subagent_type: "kaji-incident-reviewer"`.
  In the prompt, pass "the target issue number, a summary of the body/comments, the full investigation artifact, the
  verification environment path, the list of run_ids investigated, and the proposer model" (the source of truth of the
  input contract is `.claude/agents/kaji-incident-reviewer.md` § input).
- **Route B (self-review, fallback)**: the Agent tool is not available, starting it fails, or the agent definition is not
  loaded. When success or failure cannot be decided (for example, a timeout without a response), also take this route as
  the safe side. The main session applies the rubric of `.claude/agents/kaji-incident-reviewer.md` in its own session.
  This is a **degradation**.

### Step 4: Receive the report and discard the environment

Receive the subagent's report (refutation attempts, independent verification, re-run of the reproduction, independent
search, the acceptance recommendation `accept` / `needs-fix` / `reject`, and the **self-reported model ID**). Discard
the disposable verification environment:

```bash
git worktree remove --force /tmp/kaji-incident-review-[issue_id]
```

### Step 5: Add the model metadata (#303 decision B)

In **only the Metadata section** of the investigation artifact, add `Reviewer model` (the subagent's self-reported
value; if it cannot be obtained, the configured value in the frontmatter), `Review route` (`subagent` /
`main-session`), and `Model degradation` ("yes" when the proposer model and the reviewer model are the same).
**Do not change the body of the investigation.** When degraded, also state it in the verdict's evidence.

### Step 6: Post the review result comment and issue the verdict

Compare the acceptance criteria (§ Acceptance criteria) with the subagent's recommendation, and post the review result
comment (with the verdict marker).

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review --verdict-status <STATUS> \
  --body-file <review result markdown>
```

verdict:

| Recommendation / state | verdict | Transition |
|------------------------|---------|------------|
| Meets the acceptance criteria (`accept`) | PASS | report |
| Findings that a fix can resolve (`needs-fix` / `reject`) | RETRY | fix |
| Broken prerequisite (the target is not an incident, etc.) | ABORT | end |

List the findings in the review result comment in the `Finding N` form. For `RETRY`, always include the Remaining items
table that has them as rows ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2). The next `kaji-incident-fix` takes only
this table as input:

```markdown
### Remaining items

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | (the fix requested) | (artifact section and sha256, or a reproduction result) | `Initial` |
```

## Verdict output

---VERDICT---
status: PASS
reason: |
  Confirmed investigation quality that meets the acceptance criteria
evidence: |
  Proof present (reproduction or actual failure log quote) / INCONCLUSIVE write-up sufficient. review route=<subagent|main-session>, degradation=<yes|no>
suggestion: |
---END_VERDICT---

### How to choose the status

| status | Condition |
|--------|-----------|
| PASS | Meets the acceptance criteria (investigation quality is sufficient; the conclusion value does not matter) |
| RETRY | There are findings. Fix them in fix and check again |
| ABORT | Broken prerequisite (the target is not an incident, etc.) |
