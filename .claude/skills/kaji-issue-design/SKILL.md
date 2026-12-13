---
description: Creates a design document in draft/design/ based on the Issue requirements. Must be run inside a worktree.
name: kaji-issue-design
---

# Issue Design

Creates a design document (Markdown) for the given Issue.
The design document is created in `draft/design/` and is archived into the Issue body during `kaji-i-dev-final-check`.

Write human-readable output (Issue comments, the design document, verdict reason / evidence / suggestion) in the
output language: follow [_shared/output-language.md](../_shared/output-language.md).

## When to use

| Timing | Use this skill |
|--------|----------------|
| After starting the Issue, before implementation | ✅ Required |
| No worktree exists | ❌ Run `/kaji-issue-start` first |

**Position in the workflow**: create → start → **design** → review-design → implement → review-code → doc-check → kaji-i-dev-final-check → kaji-i-pr → close

## Input

### Via the harness (context variables)

**Variables that are always injected:**

| Variable | Type | Description |
|----------|------|-------------|
| `issue_id` | str | Normalized Issue ID (GitHub number) |
| `issue_ref` | str | Human-readable Issue reference (`#<issue_id>` on GitHub) |
| `step_id` | str | Current step ID |
| `git_remote` | str | git remote name (resolved from the `provider.<type>.git_remote` config). Used as the diff-range base `[git_remote]/[default_branch]` |
| `default_branch` | str | Default branch name (resolved from the `provider.<type>.default_branch` config). Used as the diff-range base |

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

### Common (always load)

1. **Development procedures**: resolve the `develop` procedure (coding conventions) and the `test` procedure
   (test size definitions and strategy) with [_shared/project-procedures.md](../_shared/project-procedures.md),
   and read only the linked sections. This step runs no tests: when a category is missing, write
   `<category>: not defined` in the report and continue
2. **Critical decision checklist**: `.claude/skills/_shared/critical-decision-checklist.md`

## Preconditions

- `/kaji-issue-start` has been run
- The Issue body contains the Worktree information

## Design document rules

| Rule | Description |
|------|-------------|
| **What & Constraint** | Inputs/outputs and constraints only |
| **Minimal How** | Implementation details as approach only. Pseudocode is OK |
| **Primary Sources** | Always list the URL/path of primary sources (official documentation, etc.) |
| **API specifications** | Refer to the official link (no copy-paste) |
| **Test Strategy** | Put the verification viewpoints into words instead of listing IDs |
| **Decision Provenance** | Separate the source of human decisions, AI assumptions, and the refinements made in the design |

This phase is not the place to make new key decisions; it is **the place to refine decided approaches to an
implementable level of detail**. Judge the boundary between refinement and undecided matters with the
reversibility criterion in
[_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md).

### Accessibility rule for primary sources

> **Important**: Primary sources that the reviewer (agent) cannot access must not be used.

| Kind of information | How to handle it |
|---------------------|------------------|
| Public URL | List it as is (recommended) |
| Login required / paid | Download it and place it in the repository, or quote the relevant part |
| Internal only / NDA | Not allowed. Find a public version, or substitute a screenshot or quote of the relevant part |

If the design review finds an inaccessible primary source, the review is interrupted.

## Common rules

- [_shared/report-unrelated-issues.md](../_shared/report-unrelated-issues.md) — rules for reporting unrelated problems found during the work
- [_shared/critical-decision-checklist.md](../_shared/critical-decision-checklist.md) — source of truth for the classification of human key decisions, AI assumptions, and one-way doors, and for the stop conditions

## Procedure

### Step 1: Get the Worktree information

Follow the procedure in [_shared/worktree-resolve.md](../_shared/worktree-resolve.md) to get
the absolute path of the Worktree. Use this path in the following steps.

### Step 1.5: Determine the type and load the type-specific guide

Get the `type:*` labels from the Issue labels **as an array**:

```bash
kaji issue view [issue_id] --json labels --jq '[.labels[].name] | map(select(startswith("type:")))'
```

**Cardinality check (decide this first)**:

- **The array has 2 or more elements** → multiple type labels are set. Do not enter the design phase; stop and point to a send-back to `/kaji-issue-review-ready` (ABORT). Limiting each Issue to one type label is that step's responsibility
- **The array is empty** → no type label is set. Do not enter the design phase; stop and point to a send-back to `/kaji-issue-review-ready` (ABORT). Ensuring the type label is set is the responsibility of the earlier readiness step
- **The array has exactly 1 element** → adopt that element and continue with the decision below

**Branch by type value**:

1. **`type:docs`** → **out of scope for this skill**. Use `/kaji-i-doc-update`. Stop and guide the user there (ABORT)
2. **canonical (`type:feature` / `type:bug` / `type:refactor`)** → Read the corresponding file
3. **non-canonical (`type:test` / `type:chore` / `type:perf` / `type:security`, etc.)** → Read `feat.md` (fallback rule)

| type | File to load |
|------|--------------|
| `type:feature` | `.claude/skills/_shared/design-by-type/feat.md` |
| `type:bug` | `.claude/skills/_shared/design-by-type/bug.md` |
| `type:refactor` | `.claude/skills/_shared/design-by-type/refactor.md` |
| non-canonical | `.claude/skills/_shared/design-by-type/feat.md` (fallback) |

Use the loaded type-specific guide as the criteria for the design document's section structure, required items, and test strategy in Step 2.

### Step 1.55: Classify key decisions and decide whether to stop

Read the Issue body, human Issue comments, and the designated source of truth, and classify the decisions
into the following 3 kinds according to `_shared/critical-decision-checklist.md`.

1. Refinement of a decided approach
2. Undecided two-way door
3. Undecided one-way door

If a design document already exists, include its "Key decision provenance" in the input as well. Do not
overwrite, weaken, or demote to mere reference material any document that a human designated as the source of
truth for design convenience. If primary sources contradict each other and a human has not decided their
priority, the AI does not choose.

- Kind 1: identify the source and the scope of the decision, and record the refinement within that scope in Step 2
- Kind 2: identify the AI assumption, its basis, and where a later step checks it; record them in Step 2 and continue
- Kind 3: do not proceed to Step 2 or later; `ABORT`. In `suggestion`, list the items to decide, the competing
  options and sources, and the condition for resuming

For representative axes that tend to become kind 3, see "Decision axes that tend to be one-way doors" in the same source of truth.
Decide by "can it be fixed cheaply later if it is wrong", not by the item name. If a human decision exists and
only the reference or format is missing, you may supplement the provenance in the design document and continue.

### Step 1.6: Detect a restart via BACK and branch

In the `dev` workflow, when `review-code` / `kaji-i-dev-final-check` etc. return a `BACK` verdict whose target is `design`, this skill is restarted
(e.g. `BACK: design` of `review-code` at `.kaji/wf/official/dev.yaml:134`). On this restart path the design document and implementation commits already exist, so
naively running the normal flow from Step 2, which assumes a first run, is a scope violation. This step observes the internal state with the `[worktree_dir]` resolved in Step 1 and branches between a first run and a restart via
BACK.

**Principle for the step position**: this step comes **right after** Step 1 (worktree resolve) and Step 1.5 (type determination). The worktree absolute path is fixed in Step 1, and
the type label cardinality / canonical checks (multiple labels / no label / `type:docs`) run first in Step 1.5 as guards that the restart path cannot bypass. In this step,
`[worktree_dir]` reuses the absolute path obtained in Step 1 and is not resolved again.

#### Observation commands

Make the following 3 observations. All of them assume the `[worktree_dir]` resolved in Step 1.

```bash
# 1. Whether a design document exists
ls [worktree_dir]/draft/design/issue-[issue_id]-*.md 2>/dev/null

# 2. Whether post-design commits (implementation or skill/doc changes) exist
#    The fix/[issue_id] branch has 2 or more commits since it branched off
#    [git_remote]/[default_branch] (the first is the design document commit; besides it,
#    implementation / skill / doc change commits exist). Fixing the pathspec to the code, tests and
#    build settings of the repository (see the `develop` / `commit` procedures) would miss
#    instruction-only (.claude/skills/ changes) / docs-only Issues, so count commits
#    across the whole repository and exclude draft/design/.
TOTAL=$(git -C [worktree_dir] log --oneline [git_remote]/[default_branch]..HEAD | wc -l)
NON_DESIGN=$(git -C [worktree_dir] log --oneline [git_remote]/[default_branch]..HEAD -- ':(exclude)draft/design/' | wc -l)
# Condition: TOTAL >= 2 and NON_DESIGN >= 1

# 3. Whether a recent BACK verdict marker comment with target `design` exists
#    Producer skills (review-code / kaji-i-dev-final-check / implement, etc.) always pass
#    `kaji issue comment --verdict-step <step> --verdict-status <STATUS>` when they post
#    a verdict comment, and the CLI embeds the deterministic HTML marker
#    `<!-- kaji-verdict: step=<step> status=<STATUS> -->` on line 1 of the body
#    (the source of truth for the contract is the CLI code = kaji_harness.providers.markers.
#    ADR 008 decision 3: cross-skill contracts live in the CLI/harness layer, not in SKILL.md prose).
#
#    The consumer refers **only to this marker**. The old verdict-heading gate
#    (OR of the old Japanese code-review-result / final-check-result headings) and the old regex
#    (`[x] Changes Requested / BACK` / a BACK row in the old verdict table) were removed completely
#    (ADR 008 decision 1: no backward-compatible fallback. The old detection never
#    worked, so there is no "working past" to stay compatible with).
#
#    Set of statuses whose target is design = {BACK, BACK_DESIGN}
#      - In dev-family workflows, a bare `BACK` (from implement / review-code) always
#        goes to design. `BACK_DESIGN` (from final-check) also goes to design
#      - `BACK_IMPLEMENT` / `BACK_FALLBACK` are excluded by exact match
#        (the regex matches the whole status token, never a partial match)
#      - Only when a new status that targets design is added, append it to this status set
#        (the `(BACK|BACK_DESIGN)` alternation)
#
#    (a) Strict line-1 marker match: match the whole first line of the body (split on newlines)
#        against the CLI marker grammar (`_VERDICT_MARKER_RE` in kaji_harness.providers.markers,
#        including metadata tokens) anchored with `^...-->$`. Do not detect a marker quoted on
#        line 2 or later, nor a line where explanatory text follows the marker on line 1 (e.g.
#        `<!-- kaji-verdict: step=design status=PASS --> is an example.`).
#        A line with duplicated metadata keys (e.g. `... run=r1 run=r2 -->`) is not treated
#        as a marker either, the same as the CLI's `parse_kaji_verdict_marker`
#    (b) Per-comment filter: keep comment boundaries by iterating `.comments[]`
#        (avoids false grep matches on a stream of comments joined with newlines)
#    (c) fail-loud: if kaji / jq fails and we silently fall through as "zero BACK detected =
#        first run", the scope violation comes back. Do not add `2>/dev/null`;
#        check the exit status of the fetch (kaji issue view) and of jq separately
#        (a fetch that prints JSON and then exits non-zero is also a failure).
#        If either fails, BACK_COUNT becomes an empty string and (e) routes it to ABORT
#
#    `kaji issue view --json comments` returns a top-level object that holds the comment array in
#    the `.comments` property (each element is a GitHub REST API Issue Comments
#    resource with fields such as `body` / `created_at`). Use the gh-compatible `--json`
#    field form (https://cli.github.com/manual/gh_issue_view ).
#
#    (f) Exclude consumed final-check send-backs: if `step=design status=PASS` comes after
#        `step=final-check status=BACK_DESIGN`, that send-back is consumed (already handled) and
#        is not counted (_shared/rebuttal.md § 6). The counting of a bare `BACK` (from review-code /
#        implement) stays unchanged
```

Decision for observation 3 (implements (a)–(f) above):

```bash
# rebuttal: design-back-count
# Match the whole line 1 of the body against the CLI marker grammar (kaji_harness.providers.markers); a line with trailing text is not a marker.
# A line with duplicated metadata keys is not a marker either, the same as the CLI's parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, BACK_COUNT stays empty (ABORT below)
BACK_COUNT=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    BACK_COUNT=$(printf '%s\n' "$COMMENTS_JSON" | jq '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[].body] | to_entries
      | (map(select(.value | marker | .step == "design" and .status == "PASS")) | last | .key // -1) as $done
      | [ .[]
          | select(.value | marker | .status == "BACK" or .status == "BACK_DESIGN")
          | select(((.value | marker | .step == "final-check" and .status == "BACK_DESIGN") and .key < $done) | not)
        ]
      | length
') || BACK_COUNT=""
fi

# (e) fail-loud handler: when kaji / jq fails, BACK_COUNT is an empty string. Do not
#     silently proceed to the first-run flow; print an ABORT verdict block that the
#     workflow runner can read to stdout, and do not proceed to Step 2 or later.
#     `exit 1` alone is treated as `VerdictNotFound` by the workflow runner and the
#     on:ABORT transition does not happen, so always print
#     `---VERDICT--- ... ---END_VERDICT---` to stdout before ending the skill.
if [ -z "$BACK_COUNT" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  BACK detection pipeline failed (kaji issue view / jq error).
evidence: |
  Evaluating `kaji issue view [issue_id] --json comments | jq ...` failed
  and BACK_COUNT became an empty string. A silent fallthrough to the first-run flow
  would bring back the scope violation of overwriting the existing design document, so it is blocked.
suggestion: |
  Check the kaji CLI, the GitHub API connection, and the `[provider]` settings in .kaji/config.toml,
  then run `/kaji-issue-design [issue_id]` again.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
# BACK_COUNT >= 1 → a design re-entry marker exists
#
# `--json comments` returns a gh-compatible structure (`.comments[].body`).
```

`[worktree_dir]` reuses the absolute path obtained in Step 1 (it is not resolved again).

#### Branch decision

Branch 4 ways on the 3 values: observation 1 (existing design document), observation 2 (post-design commits), and observation 3 (design re-entry marker `BACK_COUNT >= 1`):

| Observation 1 | Observation 2 | Observation 3 | Branch |
|:---:|:---:|:---:|--------|
| ✓ | ✓ | ✓ | Restart via BACK → go to **Step 1.7** |
| ✓ | ✓ | ✗ (`BACK_COUNT == 0`) | **Ambiguous state → fail-safe ABORT** (print the block below to stdout and end) |
| ✗ or (✓ ∧ observation 2 ✗) | | | First run (or a near case) → normal flow from **Step 2** |
| `BACK_COUNT` is an empty string (pipeline failure) | | | fail-loud ABORT (already handled by the (e) handler of observation 3) |

**fail-safe ABORT (design document present + post-design commits present + no marker)**: in the ambiguous state where "the design document and post-design commits are both present, but there is not a single design re-entry marker", proceeding to Step 2 as a first run could overwrite the existing design document. The case where only a consumed `final-check BACK_DESIGN` (a send-back followed by `design PASS`) exists also lands here. Do not re-apply an already handled send-back in Step 1.7, and do not overwrite in the first-run flow. ABORT to turn the outcome from an "overwrite accident" into a "pause" (decision 5 and the ADR 008 consequence. This is not a backward-compatibility measure but a permanent safety design, and it also serves as the backstop when a producer fails to attach the marker). When this applies, print the following block to stdout and end the skill.

Split the recovery guidance by whether a send-back comment exists after the latest `design PASS` marker comment. Reposting an already handled finding makes it count as a new marker and Step 1.7 re-applies it, so reposting may be suggested only in (ii):

- **(i) No send-back comment after the latest `design PASS`** (including the case where only consumed send-backs exist): the send-back is already handled. Do not repost any verdict comment. If a new send-back is needed, rerun the issuing step (`final-check` etc.) so it issues a new verdict; otherwise, resume the workflow from the step after design
- **(ii) A send-back comment without a marker exists after the latest `design PASS`** (the producer failed to attach the marker): repost only that comment, with its issuing step and status (replace `[step]` / `[status]` with that comment's issuing step and status)

The block's suggestion shows both (i) and (ii) as conditional cases. In the report, also state which one applies after checking the Issue comments:

```bash
cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Ambiguous restart state: design doc + post-design commit exist but no
  kaji-verdict BACK/BACK_DESIGN marker was found among issue comments.
evidence: |
  Observation 1 (design document present) and observation 2 (post-design commits present) are true, but
  observation 3 found 0 open design re-entry markers (<!-- kaji-verdict: ... status=(BACK|BACK_DESIGN) -->;
  a final-check BACK_DESIGN followed by design PASS is excluded as consumed).
  Proceeding to Step 2 as a first run would overwrite the existing design document, so this stops.
suggestion: |
  (i) If there is no send-back comment after the latest design PASS: it is an already handled send-back, so do not repost it.
  If a new send-back is needed, rerun the issuing step (final-check etc.) so it issues a new verdict;
  otherwise, resume the workflow from the step after design.
  (ii) Only if there is a send-back comment without a marker after the latest design PASS: repost that comment
  with a verdict marker using `kaji issue comment [issue_id] --verdict-step [step] --verdict-status [status] --body <reposted content>`,
  then run `/kaji-issue-design [issue_id]` again.
---END_VERDICT---
VERDICT_BLOCK
exit 1
```

> **Single source for the marker and preventing false detection**: the old implementation used "a verdict-heading gate + the `[x] Changes Requested / BACK` regex", and since the producer templates never emitted that wording, BACK detection was always 0 (the root cause of the original Issue). The new implementation refers only to the line-1 marker that the CLI attaches deterministically. Producer verdict comments always carry the marker regardless of status, so a review-design RETRY comment or a final-check menu line being falsely detected as BACK is structurally ruled out at the status-vocabulary level. The old maintenance point "when you add a new verdict step, append it to the heading list" is gone; the only one left is "when you add a new status that targets design, append it to the status set of observation 3 (`(BACK|BACK_DESIGN)`)".

> **fail-loud**: if the kaji CLI / GitHub API fails and stderr is swallowed with `2>/dev/null`, silently falling through as "zero BACK detected → first-run flow" brings back, by another path, the failure mode that the original Issue set out to prevent (a scope violation that overwrites the existing design document). The observation 3 pipeline does not suppress stderr, and if `$BACK_COUNT` is an empty string, the skill **prints a `---VERDICT--- status: ABORT ... ---END_VERDICT---` block to stdout and then** ends, without proceeding to Step 2 or later (`exit 1` alone is treated as `VerdictNotFound` by the workflow runner and the `on:ABORT` transition does not happen, so printing the verdict block is required).

> **Important**: do not adopt a branch of "ABORT because implementation was detected". For a restart via BACK, which is a legitimate transition in the workflow specification
> (the `BACK` = send-back: rerun an earlier step definition at `docs/dev/workflow-authoring.md:130`), return `PASS` in Step 1.7 and return to the normal flow.

### Step 1.7: Fix / recheck flow on a restart via BACK

Run this only when Step 1.6 decided it is a restart via BACK. Returning with `PASS` is the rule; return `ABORT` only when you can judge that the problem is "fundamentally unfixable from the design-review viewpoint".

#### Sub-steps

1. **Read the existing design document**: `Read` `[worktree_dir]/draft/design/issue-[issue_id]-*.md`
2. **Identify the latest BACK verdict**: with the same verdict marker filter as Step 1.6 (including (f), the exclusion of consumed `final-check BACK_DESIGN`), pick **the last (latest) one in the array** among comments whose body line 1 is `<!-- kaji-verdict: step=<step> status=(BACK|BACK_DESIGN) -->`, and extract the list of findings from line 2 onward (the verdict comment body). The issuing step (the marker's `step=` value: `review-code` / `final-check` / `implement`, etc.) does not matter. Example extraction command:

```bash
# rebuttal: design-back-select
# Match the whole line 1 of the body against the CLI marker grammar (kaji_harness.providers.markers); a line with trailing text is not a marker.
# A line with duplicated metadata keys is not a marker either, the same as the CLI's parse_kaji_verdict_marker.
# Check the exit status of the fetch (kaji issue view) and of jq separately. If either fails, LAST_BACK stays empty (ABORT below)
LAST_BACK=""
if COMMENTS_JSON=$(kaji issue view [issue_id] --json comments); then
    LAST_BACK=$(printf '%s\n' "$COMMENTS_JSON" | jq -r '
      def marker: split("\n")[0] | rtrimstr("\r")
        | capture("^<!-- kaji-verdict: step=(?<step>[a-z][a-z0-9_-]*) status=(?<status>PASS|RETRY|ABORT|BACK|BACK_[A-Z0-9_]+)(?<meta>(?: [a-z][a-z0-9_]*=[A-Za-z0-9][A-Za-z0-9._/-]*)*) -->$")?
        | select([.meta | scan(" ([a-z][a-z0-9_]*)=") | .[0]] | length == (unique | length));
      [.comments[].body] | to_entries
      | (map(select(.value | marker | .step == "design" and .status == "PASS")) | last | .key // -1) as $done
      | [ .[]
          | select(.value | marker | .status == "BACK" or .status == "BACK_DESIGN")
          | select(((.value | marker | .step == "final-check" and .status == "BACK_DESIGN") and .key < $done) | not)
        ]
      | if length == 0 then "NONE" else (last | .value) end
') || LAST_BACK=""
fi
# If empty (pipeline failure) or NONE (disagrees with the Step 1.6 decision), ABORT so an already handled finding is not picked up
if [ -z "$LAST_BACK" ] || [ "$LAST_BACK" = "NONE" ]; then
    cat <<'VERDICT_BLOCK'
---VERDICT---
status: ABORT
reason: |
  Cannot identify the latest open design send-back (BACK / BACK_DESIGN).
evidence: |
  kaji issue view [issue_id] --json comments | jq ... failed, or there was no open send-back
  (a final-check BACK_DESIGN followed by design PASS is excluded as consumed).
suggestion: |
  Check the kaji CLI and the GitHub API connection, and the marker of the send-back comment, then run /kaji-issue-design [issue_id] again.
---END_VERDICT---
VERDICT_BLOCK
    exit 1
fi
printf '%s\n' "$LAST_BACK"
```
3. **Classify the findings**: classify each finding as "design-caused" or "implementation-caused"
   - **Design-caused**: a finding caused by a gap in the design document (missing interface design, undefined test strategy, insufficient primary sources, missing Affected documents, etc.)
   - **Implementation-caused**: the design is correct but the implementation deviated (heading notation, code quality, test failures, etc.)
4. **Run the branch**:
   - If there is a design-caused finding → make a minimal fix to the relevant parts only → run the pre-commit check of Step 3 ([_shared/project-procedures.md § Before every commit](../_shared/project-procedures.md#before-every-commit); `ABORT` before committing if `commit` is missing) → `git commit` the design document → post the "Comment format (with fixes)" below → **`PASS`**
   - If there is no design-caused finding → leave the design document unchanged → post the "Comment format (no fixes)" below → **`PASS`**
   - Fundamentally unfixable from the design-review viewpoint (e.g. the primary source itself is gone, the premise of the requirements has collapsed) → **`ABORT`**

Always include the basis for the decision (which findings you judged design-caused) in the comment.

**For a send-back from final-check (`BACK_DESIGN`)**: if the issuer of the latest BACK verdict is `final-check` (`step=final-check status=BACK_DESIGN`),
take its Remaining items as input, build the Disposition table of [_shared/rebuttal.md](../_shared/rebuttal.md) § 1, and put it in the design recheck comment below.
`Rebuttal` rows do not change the design document. This comment (`step=design status=PASS`) becomes the consumption marker for the send-back, and
the next `kaji-i-dev-final-check` reads this Disposition table to decide whether to accept each Rebuttal (`_shared/rebuttal.md` § 6).
If the issuer is `review-code` / `implement`, proceed as before (no Disposition table needed).

> **Attaching the verdict marker (required)**: whichever comment format below you post, attach the verdict marker in the form `kaji issue comment [issue_id] --commit --verdict-step design --verdict-status <STATUS> --body-file - <<'EOF' ... EOF`. Replace `<STATUS>` with the status this sub-step returns (`PASS` when returning with `PASS`, `ABORT` when fundamentally unfixable). Neither `status=PASS` nor `status=ABORT` is hit by the BACK re-entry detection of Step 1.6 (which counts only `BACK` / `BACK_DESIGN`), so this "design recheck result" comment itself structurally cannot pollute the population for the next BACK detection (in the old implementation, this comment quoted the regex and became a source of false detection).

#### Comment format (no fixes: no design change needed)

```markdown
## Design recheck result (restart via BACK)

Checked the latest `BACK: design` verdict (issuing step: <review-code | kaji-i-dev-final-check etc.>).

### Findings of the latest BACK verdict

- Finding 1: ...
- Finding 2: ...

### Design-caused / implementation-caused classification

| Finding | Classification | Basis |
|---------|----------------|-------|
| Finding 1 | Implementation-caused | The requirement is stated in section X of the design document. The implementation deviated |
| Finding 2 | Implementation-caused | ... |

### Verdict

No design-caused findings → returning PASS without changing the design document.
Fix the implementation in the following flow (review-design → implement).
```

#### Comment format (with fixes: design document updated)

```markdown
## Design recheck result (restart via BACK)

Checked the latest `BACK: design` verdict (issuing step: <review-code | kaji-i-dev-final-check etc.>) and fixed the following parts of the design document.

### Fixed parts

- Design document section X: ...
- Design document section Y: ...

### Classification of the latest BACK verdict findings

| Finding | Classification | Action |
|---------|----------------|--------|
| Finding 1 | Design-caused | Fixed section X of the design document |
| Finding 2 | Implementation-caused | Handled in the following implement phase |

### Verdict

Design fix complete → PASS.
```

> **Convention**: do not write an auto-close hazard pattern (`Clos(e[sd]?|ing)` / `Fix(e[sd]|ing)?` / `Resolv(e[sd]?|ing)` / `Implement(s|ing|ed)?`
> immediately followed by `#[0-9]`) in this comment body. Refer to findings only in the form `Finding N` / `Must Fix item N` / `point N`
> (see: [`docs/dev/shared_skill_rules.md`](../../../docs/dev/shared_skill_rules.md) § auto-close keyword avoidance convention).

#### Behavior after Step 1.7

When the restart-via-BACK flow returns `PASS`, do not run the normal flow from Step 2. Returning with `PASS` lets the
`PASS: review-design` transition of `design` at `.kaji/wf/official/dev.yaml:82` work, and the normal flow (`review-design` → `implement` → `review-code`) resumes.

#### Effect on the first run (backward compatibility)

On a first run, where at least one of the 3 observations of Step 1.6 is missing, Step 1.6 passes through as a no-op and the normal flow from Step 2 runs. The first-run behavior is completely unchanged.

### Step 2: Create the design document

1. **Create the directory** (use the absolute path):
   ```bash
   mkdir -p [worktree_dir]/draft/design
   ```

2. **Decide the file name**:
   - `draft/design/issue-[issue_id]-[short-name].md`
   - Example: `draft/design/issue-42-workflow.md`

3. **Design document template** (write the headings in the output language; see [_shared/output-language.md](../_shared/output-language.md) § 5 "Design document"):

```markdown
# [Design] Title

Issue: [issue_ref]

## Summary

(What it achieves, in 1-2 sentences)

## Background and purpose

(Why this change is needed)

## Interface

### Input

(Arguments, parameters, settings, etc.)

### Output

(Return values, side effects, artifacts, etc.)

### Usage examples

\`\`\`python
# Example user code
\`\`\`

## Constraints and assumptions

- (Technical constraints)
- (Business constraints)
- (Dependencies)

## Approach

(The general implementation approach. Pseudocode is OK)

## Key decision provenance

| Decision | Approach | Source or assumption | Refinement made in the design |
|----------|----------|----------------------|-------------------------------|
| (A decision that a later step can check independently) | (Adopted approach) | (Issue body / human comment / existing contract, or "AI assumption" + basis + where a later step checks it) | (What was made concrete within the scope of the decision) |

> Even when there is no key decision, do not omit this; write "None" and the basis for that check.
> Demoting the source of truth, a one-way door without a source, and disguising an AI assumption as a human decision are prohibited.

## Test strategy

> **CRITICAL**: Define a verification approach that fits the change type.
> For runtime code changes, define the Small / Medium / Large viewpoints.
> For docs-only / metadata-only / packaging-only changes, state the change-specific verification
> and the reason for not adding permanent tests.
> For details, see the repository's `test` conventions (resolve the `test` procedure with `_shared/project-procedures.md`;
> for kaji: § Test strategy principles).

### Change type
- (Runtime code change / docs-only / metadata-only / packaging-only)

### For runtime code changes

#### Small tests
- (List what is verified: unit logic, validation, mapping, etc.)
- (If not needed: the reason, and the basis for meeting the 4 conditions of the test conventions resolved with the `test` procedure)

#### Medium tests
- (List what is verified: DB integration, internal service integration, etc.)
- (If not needed: the reason, and the basis for meeting the 4 conditions of the test conventions resolved with the `test` procedure)

#### Large tests
- (List what is verified: real API connectivity, E2E data flow, etc.)
- (If not needed: the reason, and the basis for meeting the 4 conditions of the test conventions resolved with the `test` procedure)

### For docs-only / metadata-only / packaging-only changes

#### Change-specific verification
- (e.g. the repository's docs check from its `test` procedure, installing the package in an isolated environment, checking the installed metadata)

#### Why no permanent tests are added
- (Write it along the 4 conditions of the test conventions resolved with the `test` procedure)

### Placement of long-running acceptance

> **CRITICAL**: Do not create a design whose acceptance processing does not deterministically fit within the timeout of one step attempt.
> The hard deadline of an agent step is not extended (source of truth: [workflow-authoring.md](../../../docs/dev/workflow-authoring.md) § timeout and attempt deadline).
> Do not omit this subsection. When nothing applies, write "None" and the basis.

**What applies**: a nested full workflow (nested `kaji run`), dogfooding that includes an external agent, acceptance repeated in a
fresh environment for each fix, and any other verification whose estimated duration for one run exceeds 25% of the timeout of the step it is placed in.

If something applies, one of the following is required:

- **(a) Bounded basis**: show with numbers that the **whole attempt** of the step it is placed in fits within the timeout.
  Estimate for implementation and fixing failures + estimate for verification other than acceptance (tests / the `commit` gate / Pre-Handoff Review, etc.)
  + upper limit on the number of acceptance runs × estimated duration of one run (based on measurements from past runs, etc.) + time for reporting, commit,
  and saving the verdict + reserve time R ≤ the timeout of the step it is placed in. Include the upper limit on fail → fix → rerun cycles.
  R = `min(max(300 seconds, 0.1 × T), 0.25 × T)` (T = the timeout in seconds of the step it is placed in)
- **(b) Separation**: separate it into an independent acceptance step or a different workflow, and state the destination and where that acceptance is
  run and evidenced as a Completion criterion of the original Issue

Moving a required acceptance of the original Issue to another Issue, or omitting it and treating the Issue as complete, is a change to the Completion criteria,
and the design agent does not choose it. Likewise, if the workflow change needed for the separation is outside the Issue's scope,
`ABORT` under the "scope change" axis of Step 1.55 and ask a human about the separation approach.

- (Whether anything applies; if it does, the numeric formula of (a) or the destination of (b). If nothing applies, "None" and the basis)

## Affected documents

List the documents that this change may require updating.

| Document | Affected | Reason |
|----------|----------|--------|
| docs/adr/ | Yes/No | (When there is a new technology choice) |
| docs/ARCHITECTURE.md | Yes/No | (When the architecture changes) |
| docs/dev/ | Yes/No | (When the workflow or development procedure changes) |
| docs/reference/ | Yes/No | (When API specifications or conventions change) |
| docs/cli-guides/ | Yes/No | (When the CLI specification changes) |
| AGENTS.md | Yes/No | (When conventions change) |

## References (Primary Sources)

| Source | URL/path | Basis (quote/summary) |
|--------|----------|-----------------------|
| (Official documentation name) | (URL) | (Quote or summary that supports the design decision) |

> **Important**: Always list the primary sources that are the basis for design decisions.
> - Not only the URL: the **basis (quote/summary)** is also required
> - If primary sources are missing at review time, the design review is interrupted
```

### Step 2.5: Staged check of the Completion criteria

Check the quality of the design document and whether the Issue's Completion criteria are met, step by step.

1. **Check that the required sections exist**:
   - [ ] Summary
   - [ ] Background and purpose
   - [ ] Interface (Input / Output)
   - [ ] Constraints and assumptions
   - [ ] Approach
   - [ ] Key decision provenance
   - [ ] Test strategy (sections that fit the change type)
   - [ ] Affected documents
   - [ ] References (Primary Sources)

2. **Check that the content is valid**:
   - Whether the test strategy is valid for the change type
   - Whether the Primary Sources include the basis
   - Whether Key decision provenance separates the source of human decisions, AI assumptions, and the refinements made in the design
   - Whether there is no demotion of the source of truth and no self-interpretation of a one-way door
   - Whether the Affected documents are comprehensive

3. **Staged check of the Issue's Completion criteria**:
   If the Issue body has a `## Completion criteria` section,
   check the conditions that can be checked at the design stage, excluding `### Post-workflow checks`.
   - Whether the design document has the sections that the Completion criteria require
   - Whether technical constraints and assumptions are reflected in the design document

4. **Check the separation between in-workflow and outside-workflow items**:
   Following [workflow_completion_criteria.md § Separating in-workflow completion criteria from post-workflow checks](../../../docs/dev/workflow_completion_criteria.md#separating-in-workflow-completion-criteria-from-post-workflow-checks),
   check that the ordinary Completion criteria do not mix in items that cannot produce the same result independent of the environment when the workflow is RETRYed.
   If you find a misclassification, resolve the temporary file location `[skill_tmp_dir]` exactly once with
   [`_shared/skill-tmp-resolve.md`](../_shared/skill-tmp-resolve.md) (if it fails, `ABORT` without editing the body), and
   fetch the current Issue body into `[skill_tmp_dir]/issue-body.md`. Keeping the item wording and check state unchanged,
   move the item between the Completion criteria and `### Post-workflow checks`, the last subsection of `## Completion criteria`,
   and apply it with `kaji issue edit [issue_id] --commit --body-file "[skill_tmp_dir]/issue-body.md"`.
   If there are no post-workflow checks, delete that subsection or write `- None`.

If anything is missing, supplement the design document before committing. Include the conditions checked at this stage in the Issue comment of Step 4 as evidence for later steps.

### Step 2.6: Self-Check (before handoff / MANDATORY)

Compare the design document in progress against the `/kaji-issue-review-design` rubric to suppress optimism bias right before handoff. **Do not create a duplicate checklist**. Refer to the review-design SKILL.md as the **single source of the rubric**, and if anything is missing, supplement the design document before proceeding to Step 3 (commit).

#### Sections of the review-design rubric to refer to

**Read directly** the following sections of `.claude/skills/kaji-issue-review-design/SKILL.md`:

1. **Step 1.5 (primary sources and the Gate Check)**
   - Whether the design document's "References (Primary Sources)" lists URLs/paths
   - Whether the quotes / summaries of primary sources work as "support for design decisions"
   - Whether the accessibility rule (public URL / login required / internal only) is violated
   - Whether the design document's "Key decision provenance" has the 4 elements (decision / approach / source or assumption / refinement made in the design)
   - Whether the source of human decisions can be verified, and whether AI assumptions have a basis and a place where a later step checks them
2. **Step 2 § Get the type and weight the viewpoints**
   - Whether the weighting table for the adopted type label (feat / bug / refactor / docs) and the emphasis of the design document agree
   - **feat**: whether there are alternatives / use cases / usage examples
   - **bug**: primary-source support for OB / EB / minimal reproduction steps / the "why" of the root cause / investigation of other breakages with the same root
   - **refactor**: baseline measurement command / measurability of improvement metrics / declaration that the public interface is unchanged / safety-net approach
3. **Step 2 § Review criteria 1–5**
   - 1. Abstraction and separation of responsibilities (What & Why / Constraints)
   - 2. Interface design (Usage Sample / Idiomatic / Naming)
   - 3. Reliability and edge cases (Source of Truth / Error Handling / divergence from primary sources)
   - 4. Testability (verification viewpoints per test size / mapping to the 4 conditions of the test conventions resolved with the `test` procedure / ruling out illegitimate reasons for omission)
   - 5. Affected documents
4. **Key decisions and provenance**
   - Whether it follows the 3 kinds and the reversibility criterion of `_shared/critical-decision-checklist.md`
   - Whether human decision sources and AI assumptions are distinguished, and whether assumptions have a place where a later step checks them
   - Whether the source of truth is not overwritten, weakened, or demoted
   - If an undecided one-way door is found, do not hand off; `ABORT`

#### Self-Check procedure

1. Read the 4 sections above in order
2. Reread the design document and evaluate internally how well it meets the checklist items of each section
3. If something is missing, **supplement the design document before proceeding to Step 3** (after supplementing, rerun this Step 2.6)
4. Copy the result (the decision per section and whether anything was missing) into the `## Self-Check result` section of the Issue comment in Step 4

#### Output format (for copying into the Issue comment, used in Step 4)

```markdown
## Self-Check result (design pre-handoff)

- **Route**: main-session self-check
- **Target commit**: <git-sha>
- **Rubric referred to**: `/kaji-issue-review-design` SKILL.md Step 1.5 / Step 2 § type weighting / Step 2 § key decision audit / Step 2 § review criteria 1–5

### Step 1.5: Gate Check (primary sources, provenance)
- Decision: ✅ / ⚠️ / ❌
- Basis: the state of the design document's "References (Primary Sources)" and "Key decision provenance" sections

### Step 2 § type weighting (type: <adopted type>)
- Decision: ✅ / ⚠️ / ❌
- Basis: agreement with the emphasized viewpoints

### Step 2 § key decision audit
- Decision: ✅ / ⚠️ / ❌
- Basis: the results of checking provenance, human decisions, AI assumptions, and the source of truth

### Step 2 § review criteria 1–5
- 1. Abstraction and separation of responsibilities: ✅ / ⚠️ / ❌
- 2. Interface design: ✅ / ⚠️ / ❌
- 3. Reliability and edge cases: ✅ / ⚠️ / ❌
- 4. Testability: ✅ / ⚠️ / ❌
- 5. Affected documents: ✅ / ⚠️ / ❌

### Supplemented items
- (List the gaps detected before supplementing and what was supplemented. If none, "None")

### Self-Check Verdict
- **Yes** — ready for handoff (all ✅, or only ⚠️ that have been supplemented)
- **With fixes** — this phase must be run again after supplementing
- **No** — a large fix equivalent to `/kaji-issue-fix-design` is needed (cannot be resolved within this phase)
```

> **Convention**: do not write an auto-close hazard pattern (`Clos(e[sd]?|ing)` / `Fix(e[sd]|ing)?` / `Resolv(e[sd]?|ing)` / `Implement(s|ing|ed)?` immediately followed by `#[0-9]`) in this comment body. Refer to findings only in the form `Finding N` / `Must Fix item N` / `point N` (see: [`docs/dev/shared_skill_rules.md`](../../../docs/dev/shared_skill_rules.md) § auto-close keyword avoidance convention).

### Step 3: Commit

Before committing, follow [_shared/project-procedures.md § Before every commit](../_shared/project-procedures.md#before-every-commit):
resolve the `commit` procedure in `[worktree_dir]` and, after the worktree preparation, run its gate commands unless the
repository's documents explicitly exempt this kind of commit (quote the exemption and its source in the report).
A failing gate command means do not commit. If `commit` is missing, stop before committing and return `ABORT`
with the missing-procedure report (reason, documents searched, and an example line to add to AGENTS.md).

```bash
cd [worktree_dir] && git add draft/design/ && git commit -m "docs: add design for [issue_ref]"
```

### Step 4: Comment on the Issue

Post a comment on the Issue that the design is complete.

**Always attach the verdict marker (required)**: attach `--verdict-step design --verdict-status PASS` to the design-complete comment (the status design returns on completion is `PASS`). The CLI adds `<!-- kaji-verdict: step=design status=PASS -->` on line 1 of the body. This is the skill's own verdict comment, and the marker is attached for consistency with the always-attach principle (ADR 008 decision 3). Since it is `status=PASS`, it is never hit by the BACK re-entry detection of Step 1.6 (which counts only `BACK` / `BACK_DESIGN`).

```bash
kaji issue comment [issue_id] --commit \
  --verdict-step design --verdict-status PASS \
  --body-file - <<'EOF'
## Design document created

Created the design document.

### Deliverables

- **File**: `draft/design/issue-[issue_id]-xxx.md`

### Key points of the design

1. **What**: (what it achieves)
2. **Why**: (why this design)
3. **Constraints**: (main constraints)

### Key decision provenance

- (Key points: sources of human decisions, AI assumptions and where they are checked, refinements made in the design)

### Test strategy

- (Main verification points)

### Self-Check result (design pre-handoff)

(Paste the "Self-Check result" block generated in Step 2.6 as is: Route / Target commit / Rubric referred to / decisions for the 5 viewpoints / supplemented items / Verdict)

### Staged check of the Completion criteria

In-workflow Completion criteria that can be checked at this stage (excluding `### Post-workflow checks`):

- [ ] (Checked condition 1): ✅ handled in section ○○ of the design document
- [ ] (Checked condition 2): ✅ handled in section △△ of the design document
- (If any condition is not checked yet): to be checked at the implementation stage or later

### Next step

Please review with `/kaji-issue-review-design [issue_id]`.
EOF
```

### Step 5: Completion report

Report in the following format:

```
## Design document created

| Item | Value |
|------|-------|
| Issue | [issue_ref] |
| Design document | draft/design/issue-[issue_id]-xxx.md |
| Commit | [commit-hash] |

### Next step

Run the review with `/kaji-issue-review-design [issue_id]`.
```

## Verdict output

After the run completes, output the verdict in the following format:

```
---VERDICT---
status: PASS
reason: |
  Design document created and committed
evidence: |
  Created draft/design/issue-XX-*.md
suggestion: |
---END_VERDICT---
```

**Important**: output the verdict **directly to stdout**. Separately from Issue comments and Issue body updates, leave the final verdict block on stdout.

### Criteria for choosing the status

| status | Condition |
|--------|-----------|
| PASS | The design document is created and committed, or the design recheck on a restart via BACK is complete (Step 1.6 / 1.7) |
| ABORT | Any of the following: (a) a one-way door is undecided by a human, or the priority between sources of truth is undecided / (b) the Issue requirements are logically broken and cannot be realized at the design level / (c) a restart via BACK, but the findings are fundamentally unfixable from the design-review viewpoint (e.g. the primary source itself is gone, the premise of the requirements has collapsed) |

For a one-way door `ABORT`, list concretely in `suggestion` the items a human decides, the competing options and
sources, and the condition for resuming. The design agent does not pick a plausible approach and continue.

> **Important**: "implementation commits already exist" or "restarted via BACK" are **not** in themselves `ABORT` conditions. A restart via BACK is a legitimate transition in the workflow YAML specification, and Step 1.6 / 1.7 return with `PASS` (consistent with the `BACK` = send-back: rerun an earlier step definition at `docs/dev/workflow-authoring.md:130`).
