---
description: Reviews a design document against general software design principles.
name: kaji-issue-review-design
---

# Issue Review Design

For a manual run, a different session from the one that wrote the design is recommended.

Verifies the quality of the design document before entering the implementation phase.
Without depending on specific implementation details (How), checks that the requirements (What), constraints (Constraints), and the user's viewpoint (UX) are clearly defined.

Write human-readable output (Issue comments, verdict reason / evidence / suggestion) in the output language:
follow [_shared/output-language.md](../_shared/output-language.md).

## Input

### Via the harness (context variables)

**Variables that are always injected:**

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

Via the harness, `issue_ref` is injected into the prompt automatically (formatted per provider in `prompt.py`). On a manual run, derive `#<issue_id>` from `issue_id`.

`[design_dir]` is the directory part of `design_path`; in a manual run, it is the output of `kaji config design-dir`.

## Background knowledge to load

Read the following documents before starting work.

1. **Development procedures**: resolve the `test` procedure (test size definitions and strategy) and the `develop`
   procedure (coding conventions) with [_shared/project-procedures.md](../_shared/project-procedures.md), and read only
   the linked sections. This step runs no tests: when a category is missing, write `<category>: not defined` in the
   report and continue

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/rebuttal.md](../_shared/rebuttal.md) — format of the Remaining items table to include in a `RETRY` report (§ 1.2)
- [_shared/review-proportionality.md](../_shared/review-proportionality.md) — the definition of `Must Fix`, and how to write each of its rows in the Remaining items: the required outcome and its reason, a means only when the contract specifies it, optional implementation examples in the body (§ 2)
- [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) — source of truth for the classification of human key decisions, AI assumptions, and one-way doors, and for the stop conditions. Always load it before the review

## Procedure

### Step 1: Get the Worktree information

Follow the procedure in [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get
the absolute path of the Worktree. Use this path in the following steps.

### Step 1.5: Load the design document and check primary sources and provenance (Gate Check)

1. **Load the design document**:
   ```bash
   cat [worktree_dir]/[design_dir]/issue-[issue_id]-*.md
   ```

2. **Check that primary sources are listed**:

Check that the design document clearly states the following:

- [ ] **The list of primary sources referred to** (official documentation, RFCs, API specifications, library source code, etc.)
- [ ] **The URL/path of each primary source** (in a verifiable form)

#### Order of the Gate Check decision

This check decides only whether to stop with `ABORT`. The gaps in item 3 do not end the review: the workflow does not
run this review again after a `RETRY`, and `/kaji-issue-verify-design` checks only the findings and the fix diff.

1. Compare the design, its provenance, and its primary sources yourself with the Issue body, human comments, existing
   contracts, and the designated source of truth. Following
   [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md), including its "Provenance record
   format", check:
   - **Human decisions**: the source can be traced, and the design only refines within the decided scope, without
     overwriting or weakening the decision, or demoting a source of truth to reference material without human confirmation
   - **AI assumptions**: they are distinguished from human decisions, are two-way doors, and have a basis and a place
     where a later step checks them
   - **One-way doors**: the AI has not filled an undecided one with its own interpretation (see "Decision axes that tend
     to be one-way doors")
2. If there is a truly undecided one-way door, or an unresolved contradiction between sources of truth,
   do not proceed to the normal review; `ABORT`
3. Otherwise go on to Step 2. Note each of the following as a Must Fix, and put it in the one report of Step 3
   together with the findings of Step 2 and Step 2.5 (`RETRY`):
   - The listing or referencing of primary sources or provenance is insufficient
   - The design overwrites, weakens, or demotes an explicitly stated approach but can be restored to the original decision

For `ABORT`, list the undecided decisions, the competing options and sources, and the condition for resuming in a comment
with `--verdict-step review-design --verdict-status ABORT`, then end.

---

### Step 2: Design review (referring to primary sources)

Proceed to this step unless the Gate Check ended with `ABORT`. If an `ABORT` condition of Step 1.5 turns up during this
step or Step 2.5, stop with `ABORT` in the same way, even when Must Fix items have been noted.

#### Using primary sources during the review

1. **Open the primary sources**: actually open each URL or file listed in the design document
2. **Consistency check**: verify that the design does not contradict the primary sources
3. **Currency check**: check that the primary sources are not outdated (deprecated APIs, etc.)

#### When a primary source is missing or cannot be accessed

Continue the review with what can be checked, such as the Issue, the source of truth, and the code. Add a Must Fix row to
the Remaining items for each design claim that could not be verified, with the evidence it needs (for the form of the
evidence, see "Accessibility rule for primary sources" in `kaji-issue-design`). A claim that is not in the table is
treated as closed ([_shared/rebuttal.md](../_shared/rebuttal.md) § 1.2).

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

1. **canonical (`type:feature` / `type:bug` / `type:refactor` / `type:docs`)** → use the entry for that type in the list below
2. **non-canonical (`type:test` / `type:chore` / `type:perf` / `type:security`, etc.)** → treat it the same as `type:feature` (fallback rule)

**Where to look closely per type (review criteria 1–5)**:

- **feat**: all of criteria 1–5, with interface design (2) at the center. The use cases are concrete / the usage examples,
  naming, and idioms fit / the error paths of new logic are defined / the S/M/L viewpoints are covered. Considering
  alternatives is **optional**: a design that does not mention them has no gap
- **bug**: criteria 3 and 4. OB and EB are supported by primary sources / the reproduction steps are minimal / the root
  cause is written down to the "why" / other breakages with the same root have been investigated / there is a
  reproduction test (**required**). The interface is unchanged in principle
- **refactor**: criteria 1 and 4. The baseline measurement command is stated / the improvement metrics are measurable /
  there is a declaration that the public interface is unchanged / the safety-net test approach is clear. It needs a
  bridging test only when the existing tests are not enough; when they are, the evidence for that is sufficient
- **docs**: criterion 5 only. type=docs is basically the territory of `/kaji-i-doc-review`. Arriving at review-design of the dev workflow is a wrong route → consider a send-back to `/kaji-i-doc-update`

> **Applying the weighting**: the list shows where to look closely. Whatever it says, decide Must / Should by [_shared/review-proportionality.md](../_shared/review-proportionality.md) § 2.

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
   - **Error Handling**: is the behavior defined not only for the normal path but also for abnormal paths (errors, boundary values)?
   - **Divergence from primary sources**: is there anything stated in the primary sources that the design does not take into account?

4. **Testability (Testability)**:
   - Are **"the viewpoints to verify"** put into words, rather than a list of test cases?
   - **Test strategy check per change type (per the repository's `test` conventions)**: the design states the change type (runtime code change / docs-only / metadata-only / packaging-only). For a runtime code change, it defines the Small / Medium / Large verification viewpoints. When it adds no permanent tests, it gives the reason along the 4 conditions in the "docs-only / metadata-only / packaging-only changes" section. It lists the evidence for skipping (existing test names, external guarantees, what was checked). For verification with side effects such as `uv pip install -e .`, it states the isolation approach
     - [ ] **Long-running acceptance**: judge from the content of the verification whether something applies: a nested full workflow, a check that uses an external agent, acceptance repeated in a fresh environment, or verification whose estimated duration for one run exceeds 25% of the timeout of the step it is placed in
       - **Something applies**: the "Placement of long-running acceptance" subsection needs either (a) a numeric basis that the whole attempt of that step fits within the timeout (the sum in (a) of "Long-running acceptance" in `kaji-issue-design` Step 2), or (b) separation into an independent acceptance step / a different workflow (the destination and where it is evidenced). A design with neither (a) nor (b) is Changes Requested (`RETRY`), even when the subsection is missing
       - **Nothing applies**: the subsection is not required. Its absence, or a "None" without a basis, is not a finding
   - **Changes that require new tests in principle** (see the "Changes that change runtime behavior" section of the `test` conventions, or its equivalent): adding domain logic, adding conditional branches, changing data conversion specifications, changing API contracts, preventing recurrence of past incidents. If a change of these kinds omits tests, it is Changes Requested
   - **Illegitimate reasons for omission** (if it falls under the "Invalid reasons (automatically Changes Requested)" section, or its equivalent, it is Changes Requested):
     - "It takes too long to run", "Large tests are verified in staging", etc.
     - Environment gaps such as "there is no API key" or "the DB is not running"
     - For a runtime code change, "it is sufficiently covered by Small tests"

5. **Affected documents**:
   - Does the "Affected documents" section exist, and is the scope of impact assessed properly?

### Step 2.5: Staged check of the Completion criteria

If the Issue body has a `## Completion criteria` section, check that the design is structured so it can meet the Completion criteria.
Include the result in the Issue comment of Step 3 as evidence for later steps.

### Step 3: Comment the review result

Comment the review result on the GitHub Issue.

**Always attach the verdict marker (required)**: whatever the verdict, attach `--verdict-step review-design --verdict-status <STATUS>` to the review result comment. Replace `<STATUS>` with the status this skill returns (`PASS` / `RETRY` / `ABORT`).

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
  - (Which condition of _shared/review-proportionality.md § 2 it meets: 1, 2, or 3)
  - **Relation to primary sources**: (if applicable)
  - (Optional implementation examples go here or under Suggestions, not in the Remaining items)

## Remaining items

<!-- Always include this for Changes Requested (RETRY). Make each Must Fix item one `Finding N` row; the next fixing side takes only this table as input (_shared/rebuttal.md § 1.2). Write the Summary as _shared/review-proportionality.md § 2 says -->

| ID | Summary | Basis | Origin |
|----|---------|-------|--------|
| Finding 1 | (The required outcome and its reason; a means is required only when the contract specifies it. A counterexample is one piece of evidence, not the whole pass condition) | (Section/line of the design document and commit SHA. For condition 2, also the path that leads to it; for 3, the loss or exposure) | `Initial` |

## Suggestions (Should Fix)

- **Item**: (every finding that is not a Must Fix, with what is uncertain about it)

## Staged check of the Completion criteria

Whether the design-stage Completion criteria are met:

- [ ] (Condition 1): ✅ handled in ○○ of the design document / ❌ missing (reason)
- [ ] (Condition 2): ✅ / ❌

## Verdict

[ ] Approve (no Must Fix; implementation can start)
[ ] Changes Requested (design fix needed)
EOF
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
