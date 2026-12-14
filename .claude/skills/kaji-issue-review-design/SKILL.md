---
description: Reviews a design document against general software design principles.
name: kaji-issue-review-design
---

# Issue Review Design

> **Important**: Running this skill in a **different session** from the one that did the implementation/design is recommended.
> Running it in the same session can let bias from the implementation affect the review judgment.

Verifies the quality of the design document before entering the implementation phase.
Without depending on specific implementation details (How), checks that the requirements (What), constraints (Constraints), and the user's viewpoint (UX) are clearly defined.

Write human-readable output (Issue comments, verdict reason / evidence / suggestion) in the output language:
follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After the design is complete, before implementation starts | ✅ Required |
| Re-review after a specification change | ⚠️ Recommended |

**Position in the workflow**: design → **review-design** → (fix → verify) → implement

## Input

### Via the harness (context variables)

**Variables that are always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |

**Variables that are injected conditionally:**

| Variable | Type | Condition | Description |
|----------|------|-----------|-------------|
| `cycle_count` | int | Only for steps inside a cycle | Current iteration number |
| `max_iterations` | int | Only for steps inside a cycle | Upper limit of the cycle |

### Manual run (slash command)

```
$ARGUMENTS = <issue_id>
```

### Resolution rule

If the context variable `issue_id` exists, use it.
Otherwise, use the first argument of `$ARGUMENTS` as `issue_id`.

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). On a manual run, derive `#<issue_id>` from `issue_id`.

## Background knowledge to load

Read the following documents with the Read tool before starting work.

1. **Development procedures**: resolve the `test` procedure (test size definitions and strategy) and the `develop`
   procedure (coding conventions) with [_shared/project-procedures.md](../_shared/project-procedures.md), and read only
   the linked sections. This step runs no tests: when a category is missing, write `<category>: not defined` in the
   report and continue

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — format of the Remaining items table to include in a `RETRY` report (§ 1.2)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — how to write each Must Fix row of the Remaining items: the required outcome and its reason, a means only when the contract specifies it, optional implementation examples in the body (§ 2)
- [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) — source of truth for the classification of human key decisions, AI assumptions, and one-way doors, and for the stop conditions. Always load it before the review

## Procedure

### Step 1: Get the Worktree information

Follow the procedure in [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get
the absolute path of the Worktree. Use this path in the following steps.

### Step 1.5: Load the design document and check primary sources and provenance (Gate Check)

1. **Load the design document**:
   ```bash
   cat [worktree_dir]/draft/design/issue-[issue_id]-*.md
   ```

2. **Check that primary sources are listed**:

Check that the design document clearly states the following:

- [ ] **The list of primary sources referred to** (official documentation, RFCs, API specifications, library source code, etc.)
- [ ] **The URL/path of each primary source** (in a verifiable form)

3. **Check Key decision provenance**:

- [ ] It has the 4 elements `decision / approach / source or assumption / refinement made in the design`
- [ ] The source of human decisions can be verified
- [ ] AI assumptions are distinguished from human decisions and have a basis and a place where a later step checks them
- [ ] Even for "None", the basis for that check is given

#### Order of the Gate Check decision

1. Compare the provenance and primary sources against the Issue body, human comments, and the designated
   source of truth
2. If there is a truly undecided one-way door, or an unresolved contradiction between sources of truth,
   do not proceed to the normal review; `ABORT`
3. If a human decision exists but the listing or referencing of primary sources or provenance is insufficient, or
   the design overwrites, weakens, or demotes an explicitly stated approach but can be restored to the original decision,
   `RETRY` (Changes Requested)

For `ABORT`, list the undecided decisions, the competing options and sources, and the condition for resuming in a comment
with `--verdict-step review-design --verdict-status ABORT`, then end. Do not route it to `RETRY` and have
`/kaji-issue-fix-design` fill in the human judgment.

#### Primary sources or provenance not listed properly → early return

If the human decision itself can be confirmed but the design document does not list primary sources or provenance, or
lists them insufficiently, **do not enter the main review**; post the following comment and end (this early
return is equivalent to Changes Requested = `RETRY`, so attach the verdict marker with `RETRY`).

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-design --verdict-status RETRY \
  --body-file - <<'EOF'
# Design review: primary sources / provenance must be listed

## Findings

The design document's **primary sources (Primary Sources) or Key decision provenance are not listed sufficiently**.

To run the design review, add the following to the design document:

### Required information

1. **The list of primary sources referred to**
   - Official documentation, RFCs, API specifications, library source code, etc.
   - State the URL or file path

2. **The basis taken from the primary sources**
   - Quote or summarize the information that supports the design decisions

3. **Key decision provenance**
   - Decision / approach / source or assumption / refinement made in the design
   - For AI assumptions, state the basis and where a later step checks them

### Example

\`\`\`markdown
## References (Primary Sources)

| Source | URL/path | Basis (quote/summary) |
|--------|----------|-----------------------|
| Python official documentation | https://docs.python.org/... | "By using ..., ..." (quote of the relevant part) |
| Pydantic 2 Migration | https://docs.pydantic.dev/... | ... is recommended (summary) |
\`\`\`

## Remaining items

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | (The decision or design claim whose basis cannot be verified) — add its primary sources (Primary Sources) and Key decision provenance so the reviewer can verify that basis (reason: which decision is made without a source; not only a generic list of missing items) | (Path and commit SHA of the design document) | `Initial` |

## Verdict

❌ **Changes Requested** - Add the primary sources, then request the review again.

### Next step

\`/kaji-issue-fix-design [issue_id]\` to add the primary sources
EOF
```

**The review ends here. Do not run Step 2 or later.**

---

### Step 2: Design review (referring to primary sources)

Proceed to this step only when primary sources and Key decision provenance are listed and the Gate Check found no truly
undecided one-way door.

**Important**: when reviewing, check consistency not only with what the design document says but also by **actually referring to the primary sources**.

#### Using primary sources during the review

1. **Get the primary sources**: access the URLs listed in the design document, or read the files
2. **Consistency check**: verify that the design does not contradict the primary sources
3. **Currency check**: check that the primary sources are not outdated (deprecated APIs, etc.)

#### When a primary source cannot be accessed

If a primary source cannot be accessed, ask the designer to address it as **Changes Requested**.

For how to address it, see the "Accessibility rule for primary sources" in `kaji-issue-design`:
- Public URL → list it as is
- Login required / paid → download it and place it in the repository, or quote the relevant part
- Internal only / NDA → not allowed; substitute a public version or a quote

#### Get the type and weight the viewpoints

Get the `type:*` labels from the Issue labels **as an array** and adjust the weighting of the common viewpoints:

```bash
kaji issue view [issue_id] --json labels --jq '[.labels[].name] | map(select(startswith("type:")))'
```

**Cardinality check (decide this first)**:

- **The array has 2 or more elements** → multiple type labels are set. Do not enter the design review; post a send-back to `/kaji-issue-review-ready` as a Must Fix (observation: multiple type labels set). Stop with Changes Requested
- **The array is empty** → no type label is set. Do not enter the design review; post a send-back to `/kaji-issue-review-ready` as a Must Fix (observation: no type label set)
- **The array has exactly 1 element** → adopt that element and continue with the decision below

**Branch by type value**:

1. **canonical (`type:feature` / `type:bug` / `type:refactor` / `type:docs`)** → apply the corresponding weighting
2. **non-canonical (`type:test` / `type:chore` / `type:perf` / `type:security`, etc.)** → treat it the same as `type:feature` (fallback rule)

**Weighting per type (emphasis on common viewpoints 1–5)**:

| Viewpoint | feat | bug | refactor | docs |
|-----------|:----:|:---:|:--------:|:----:|
| 1. Abstraction and separation of responsibilities | **High** (interface design is central) | Medium | **High** (reorganizing responsibilities is the subject) | — |
| 2. Interface design | **High** (usage examples, naming, idioms required) | Low (interface unchanged in principle) | Medium (confirm the interface is unchanged) | — |
| 3. Reliability and edge cases | High (error paths of new logic) | **High** (OB/EB consistency, gaps with the same root) | Low (behavior unchanged) | — |
| 4. Testability (test strategy) | **High** (S/M/L coverage) | **High** (reproduction test required) | **High** (safety net, bridging test) | — |
| 5. Affected documents | High | Medium | Medium | **High** (the subject if docs-only) |

**Type-specific additional viewpoints**:

- **feat**: alternatives were considered / use cases are concrete / usage examples are presented before implementation
- **bug**: OB and EB are supported by primary sources / reproduction steps are minimal / the root cause is written down to the "why" / other breakages with the same root have been investigated
- **refactor**: the baseline measurement command is stated / improvement metrics are measurable / there is a declaration that the public interface is unchanged / the safety-net test approach is clear
- **docs**: type=docs is basically the territory of `/kaji-i-doc-review`. Arriving at review-design of the dev workflow is a wrong route → consider a send-back to `/kaji-i-doc-update`

> **Applying the weighting**: if a viewpoint marked "High" in the table above has a gap, decide CR with a Must Fix. For "Low", keep it as a Should Fix. For findings on viewpoints unrelated to the type (common ones), decide Must / Should by content as before.

#### Key decision audit

Using `_shared/critical-decision-checklist.md` as the source of truth, check the following independently before the
general design quality review.

1. Whether human decisions can be traced from the Issue body, human comments, existing contracts, and the designated source of truth
2. Whether the design refines within the scope of the human decision, without overwriting or weakening the decision itself
3. Whether the source of truth has not been demoted to reference material without human confirmation
4. Whether AI assumptions are explicit, are two-way doors, and have a basis and a place where a later step checks them
5. Referring to "Decision axes that tend to be one-way doors" in the same source of truth, whether the AI has not filled
   an undecided representative axis with its own interpretation

Decide as follows.

- Truly undecided matters or a contradiction in the source of truth → `ABORT`
- A decision exists but the provenance transcription or referencing is insufficient, or the design deviates from an explicitly stated approach → `RETRY`
- Only refinement of decided approaches and checkable two-way-door assumptions → continue with the normal review

#### Review criteria

Review based on the following general principles.

1. **Abstraction and separation of responsibilities (Abstraction & Scope)**:
   - **What & Why**: is it clear "what to build" and "why to build it"?
   - **No Implementation Details**: does it avoid going too deep into the internal implementation (How) of a specific language or library? (Pseudocode is OK)
   - **Constraints**: are the system's constraints (performance, security, dependencies) stated?

2. **Interface design (Interface Design)**:
   - **Usage Sample**: does it include example code or API definitions for how users will actually use it?
   - **Idiomatic**: does the interface fit the conventions (idioms) of the target language or platform?
   - **Naming**: are the names intuitive and do they convey the intent?

3. **Reliability and edge cases (Reliability)**:
   - **Source of Truth**: is the design consistent with the content of the primary sources? (Is it based on understanding rather than copy-paste?)
   - **Decision Provenance**: are the source of human decisions, AI assumptions, and the refinements made in the design separated?
   - **No Downgrade**: is the source of truth designated by a human not overwritten, weakened, or demoted?
   - **Error Handling**: is the behavior defined not only for the normal path but also for abnormal paths (errors, boundary values)?
   - **Divergence from primary sources**: is there anything stated in the primary sources that the design does not take into account?

4. **Testability (Testability)**:
   - Are **"the viewpoints to verify"** put into words, rather than a list of test cases?
   - **Test strategy check per change type (per the repository's `test` conventions)**:
     - [ ] Is the change type (runtime code change / docs-only / metadata-only / packaging-only) stated?
     - [ ] For a runtime code change, are the Small / Medium / Large verification viewpoints defined?
     - [ ] When no permanent tests are added, is the reason given along the 4 conditions in the "docs-only / metadata-only / packaging-only changes" section?
     - [ ] Is the evidence for skipping (existing test names, external guarantees, what was checked) listed?
     - [ ] When running verification with side effects such as `uv pip install -e .`, is the isolation approach stated?
     - [ ] Is there a "Placement of long-running acceptance" subsection? If something applies (a nested full workflow, dogfooding that includes an external agent, acceptance repeated in a fresh environment, verification whose estimated duration for one run exceeds 25% of the timeout of the step it is placed in), is there either (a) a numeric basis that the whole attempt of the step it is placed in fits within the timeout (implementation, verification, upper limit on acceptance runs × estimated duration, reporting time, and reserve time R summing to ≤ timeout), or (b) separation into an independent acceptance step / a different workflow (the destination and where it is evidenced)? A design where something applies but neither is present is Changes Requested (`RETRY`). When nothing applies, is there a basis for "None"?
   - **Changes that require new tests in principle** (see the "Changes that alter runtime behavior" section of the `test` conventions, or its equivalent): adding domain logic, adding conditional branches, changing data conversion specifications, changing API contracts, preventing recurrence of past incidents. If a change of these kinds omits tests, it is Changes Requested
   - **Illegitimate reasons for omission** (if it falls under the "Reasons that must not be used for omission" section, it is Changes Requested):
     - "It takes too long to run", "Large tests are verified in staging", etc. → it can be shortened with a sample period, etc. / make it reproducible in CI
     - Environment gaps such as "there is no API key" or "the DB is not running" → these are fixable problems, not reasons to skip
     - For a runtime code change, "it is sufficiently covered by Small tests" → what is verified differs by test size

5. **Affected documents**:
   - Does the "Affected documents" section exist, and is the scope of impact assessed properly?

### Step 2.5: Staged check of the Completion criteria

If the Issue body has a `## Completion criteria` section, check that the design is structured so it can meet the Completion criteria.

Examples of what to check:
- Whether the test approach of the design document meets what the Completion criteria require
- Whether the assessment of Affected documents is consistent with the Completion criteria
- Whether no condition that should be handled at the design stage is missing

Include the result in the Issue comment of Step 3 as evidence for later steps.

### Step 3: Comment the review result

Comment the review result on the GitHub Issue.

**Always attach the verdict marker (required)**: **always** attach `--verdict-step review-design --verdict-status <STATUS>` to the review result comment. Replace `<STATUS>` with the status this skill returns (`PASS` / `RETRY` / `ABORT`). review-design does not issue a design re-entry BACK, but always attaching the marker structurally rules out, at the status-vocabulary level, the recurrence path of the old bug where "a review-design Changes Requested comment is falsely detected as a design re-entry BACK in `kaji-issue-design` Step 1.6" (ADR 008 decision 3. In the old implementation, this confusion was a source of false detection). Conditional output of "attach it only for BACK" is prohibited.

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step review-design --verdict-status <STATUS> \
  --body-file - <<'EOF'
# Design review result

## Key decision audit

- **Source of human decisions**: (Issue sections, comments, existing contracts that were checked)
- **AI assumptions**: (assumption, reversibility, where a later step checks it. If none, "None")
- **Source of truth**: (what is designated, and confirmation that it is not overwritten or demoted)
- **One-way door**: (none undecided / undecided items and the reason for stopping)

## Primary sources referred to

(The primary sources checked during the review and the result of the check)

| Source | Check result |
|--------|--------------|
| [URL] | ✅ consistent with the design / ⚠️ differs |

## Summary

(Clarity of the design, and whether implementation can start)

## Findings (Must Fix)

- [ ] **Finding 1 — item**: content of the finding
  - (Missing requirements, logical contradictions, unclear interfaces, etc.)
  - **Relation to primary sources**: (if applicable)
  - (Optional implementation examples go here or under Suggestions, not in the Remaining items)

## Remaining items

<!-- Always include this for Changes Requested (RETRY). Make each Must Fix item one `Finding N` row; the next fixing side takes only this table as input (_shared/rebuttal.md § 1.2). Write the Summary as _shared/review-proportionality.md § 2 says -->

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | (The required outcome and its reason; a means is required only when the contract specifies it. A counterexample is one piece of evidence, not the whole pass condition) | (Section/line of the design document and commit SHA) | `Initial` |

## Suggestions (Should Fix)

- **Item**: content of the suggestion
  - (Better naming, a structure that considers future needs, etc.)

## Staged check of the Completion criteria

Whether the design-stage Completion criteria are met:

- [ ] (Condition 1): ✅ handled in ○○ of the design document / ❌ missing (reason)
- [ ] (Condition 2): ✅ / ❌

## Verdict

[ ] Approve (implementation can start)
[ ] Changes Requested (design fix needed)
EOF
```

### Step 4: Completion report

Report in the following format:

```
## Design review complete

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Verdict | Approve / Changes Requested |

### Next step

- Approve: start implementation with `/kaji-issue-implement [issue_id]`
- Changes Requested: fix with `/kaji-issue-fix-design [issue_id]`
```

## Verdict output

After the run completes, output the verdict in the following format:

```
---VERDICT---
status: PASS
reason: |
  Meets the design quality criteria
evidence: |
  Checked Key decision provenance and the source of truth against the Issue and the primary sources. AI assumptions are two-way doors with the place where a later step checks them stated, and there is no undecided one-way door. Test strategy covers S/M/L
suggestion: |
---END_VERDICT---
```

**Important**: output the verdict **directly to stdout**. Separately from Issue comments and Issue body updates, leave the final verdict block on stdout.

### Criteria for choosing the status

| status | Condition |
|--------|-----------|
| PASS | Approve |
| RETRY | A human decision exists but the listing of provenance or primary sources is insufficient, the design overwrites, weakens, or demotes an explicitly stated approach but can be restored, or any other Changes Requested |
| ABORT | A one-way door is undecided by a human, the sources of truth contradict each other unresolved, or any other serious problem |

In the `ABORT` `suggestion`, list concretely the items a human decides, the competing options and sources, and the condition
for resuming.
