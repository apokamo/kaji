---
description: Layer 2. Using the converged investigation artifact as the source of truth, posts the final proposal comment on the incident issue (readable summary, investigation conclusion, countermeasures, semantically similar incidents, consolidation proposal, disposition menu, model metadata). Does not change labels, close, or file issues (people carry those out).
name: kaji-incident-report
---

# Incident Report (final proposal)

Using the converged investigation artifact as the source of truth, post the **final proposal comment** on the incident
issue. The two paths review PASS (accepted first time) and verify PASS (accepted after a fix) join here.

Write human-readable output in the output language: follow [_shared/output-language.md](../_shared/output-language.md).

**Every terminal state is a "proposal"** (#303 decision D): **never** add or remove labels, close / reopen, file a bug
issue, or carry out a consolidation. Those are a person's disposition decisions.

**Position in the workflow**: review/verify (PASS) → **report** → end

## Input

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | ID of the target incident issue |
| `issue_ref` | str | Human-readable Issue reference |
| `step_id` | str | Current step ID |

In a manual run, use the first token of `$ARGUMENTS` as `issue_id`.

## Common rules

Follow `.claude/skills/kaji-incident-investigate/SKILL.md` § Common rules for all kaji-incident-* skills.

## Steps

### Step 1: Read the investigation artifact

Resolve the artifact root (see the common rules):

```bash
ART="$(kaji config artifacts-dir)"
```

Read `$ART/[issue_id]/investigation/report.md` (converged) as the source of truth.

### Step 2: Compose the final proposal comment

Compose a final proposal comment that contains the following (they correspond to "readable summary, semantically
similar incidents, consolidation proposal" in the Issue's Completion criteria).

1. **Readable summary**: a plain 2 to 3 sentence summary of the failure (more readable than the template-generated
   filing body).
2. **Investigation conclusion**: the conclusion (6 values), the confidence, and a summary of the evidence citations.
3. **Proposed countermeasures**: mitigation and permanent fix (including the body draft if a bug issue is filed;
   people carry it out).
4. **Semantically similar incidents**: re-assess Layer 1's fuzzy match candidates at the level of meaning, and also
   point out similar incidents that string similarity cannot catch (#303 decision F).
5. **Consolidation proposal**: when the conclusion is `duplicate`, the issue to consolidate into and the reason (people
   carry it out).
6. **Disposition menu**: a table from conclusion → recommended labels and follow-up actions (checkbox form, so that a
   person can decide on it as is; keep it consistent with the table in `docs/dev/incident-labels.md`).
7. **Model metadata**: proposer / reviewer model, review route, and whether there was a degradation.

Table for the disposition menu (conclusion → recommended labels and follow-up actions; people carry them out):

| conclusion | Recommended status label | Recommended classification label | Follow-up action (carried out by a person) |
|------------|--------------------------|----------------------------------|--------------------------------------------|
| `internal-bug` | `kaji:incident:mitigated` etc. | `kaji:incident:cause:internal` | File the bug-issue draft; decide on mitigation / permanent fix |
| `upstream` | `kaji:incident:mitigated` etc. | `kaji:incident:cause:upstream` | Report to / watch the upstream issue; apply a workaround |
| `environment` | `kaji:incident:mitigated` etc. | `kaji:incident:cause:environment` | Fix the environment; update the operating procedure |
| `transient` | (Layer 1 may have added it automatically) | `kaji:incident:cause:transient` | Monitor the frequency. If it recurs often, decide on promotion |
| `duplicate` | (consolidated into the target) | Same as the target | Consolidate into the target (carried out by a person) |
| `INCONCLUSIVE` | Keep `kaji:incident:investigating` | Do not add | Re-investigate after collecting the missing evidence |

> The label names in the table are the default (recommended) names. If `[incident]` changes a label name, use the
> configured name; for labels without a config key, use the name the repository adopted (see `docs/dev/incident-labels.md`).

> `risk-accepted` is a human-only term and is not part of this comment's output vocabulary.

### Step 3: Post the final proposal comment

Always add the verdict marker. Follow the auto-close hazard avoidance rule (in the proposal text, use noun phrases such
as "bug-issue drafting" and avoid a hazard pattern directly followed by an issue number).

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step report --verdict-status <STATUS> \
  --body-file <final proposal markdown>
```

**Never change labels, close, or file issues.** PASS: end.

## Verdict output

---VERDICT---
status: PASS
reason: |
  Posted the final proposal comment (readable summary, investigation conclusion, countermeasures, similar incidents, consolidation proposal, disposition menu)
evidence: |
  conclusion=<value>; posted the final proposal including the disposition menu and model metadata
suggestion: |
  A person decides on carrying out the label transition, close, bug-issue drafting, and consolidation
---END_VERDICT---

### How to choose the status

| status | Condition |
|--------|-----------|
| PASS | Posted the final proposal comment |
| ABORT | Broken prerequisite (the target is not an incident / the artifact does not exist, etc.) |
