# Critical Decision Checklist (source of truth)

The source of truth, shared by the workflow skills, for separating key human decisions from AI assumptions.
`kaji-issue-review-ready` / `kaji-issue-design` / `kaji-issue-review-design` refer to this document and do not copy its judgment
criteria into individual skills.

`kaji-grill-me` / `show-and-grill` (a human picks one of them), which interview for requirements before a workflow starts,
also reuse this document's decision axes and provenance format. They do not copy this document as a fixed list of
questions; they build the undecided branches from the Issue and the investigation results.

Write human-readable output (design documents, verdict `reason` / `suggestion`) in the output language: follow
[_shared/output-language.md](output-language.md).

## Principles

Once a workflow has started, later steps proceed, as a rule, without synchronous human intervention. Therefore the AI
must not override, weaken, or downgrade to "reference material" the key decisions that humans made.
When primary sources contradict each other, the AI does not pick whichever is convenient either.

`kaji-issue-design` is not the place to newly decide requirements or key policies; it is **the place to refine decided
policies to an implementable level of detail**. Within the decided scope, the AI may make the implementation approach,
test viewpoints, and the application of existing patterns concrete.

## Three categories of key decisions

Classify not by a whitelist of permitted items but by **whether a wrong decision can be cheaply fixed later
(reversibility)**.

| Category | State | Handling | Record |
|----------|-------|----------|--------|
| 1. Refining a decided policy | A human has given the policy and the decided scope | Proceed within the decided scope | Record the source of the human decision and the refinement made in the design |
| 2. Undecided two-way door | Undecided, but a mistake can be cheaply fixed in review / verify / PR review | Proceed, stating the assumption and its grounds | Record that it is an AI assumption and where later steps check it |
| 3. Undecided one-way door | Irreversible, or costly to fix later | The AI does not fill it in; `ABORT` | List concretely in `suggestion` the items a human must decide |

Category 2 does not mean the AI may decide without a record. Do not pass off an assumption as a human decision; keep it
in a form that later steps can check again. When unsure about the boundary between categories 2 and 3, stop as
category 3.

## Handling the source of truth

- Keep any designation a human made explicitly as the source of truth, for the Issue body, Issue comments, existing
  contracts, mocks, Figma, specifications, and so on
- Changing, weakening, or downgrading a source of truth to reference material requires explicit human confirmation
- If several sources of truth contradict each other and a human has not set their priority, stop as an undecided
  one-way door
- A summary or design document written by the AI is not treated as the source of a human decision on that ground
  alone. Only when you can trace a fact that a human approved or specified, record that reference in the provenance
- When a later human comment explicitly changes an earlier decision, keep both the latest decision and the source of
  the change traceable. No implicit overrides

## Decision axes that tend to be one-way doors

The following are representative examples, not a complete list. The final judgement is by reversibility, not by the
item name.

### User value and UI/UX

- Whose problem is solved, the main use cases, the screen and interaction structure
- Whether a mock / Figma / screenshot / prototype is the source of truth
- How much of the existing UI is kept and how much is rebuilt
- Whether out-of-scope differences are taken in this time

### Public CLI / API and data contracts

- The contract of public CLI arguments, exit codes, standard output, and standard error
- The contract of public API requests / responses, errors, and compatibility
- Changes to persisted schemas, file formats, and event formats
- Migration, moving existing data, and the rollback policy

### Operations and compatibility

- Operational impact such as deploy, batch, scheduler, monitoring, permissions, and incident response
- Incompatible changes for existing users, external integrations, and existing data
- Skipping the quality gate or required tests
- Scope changes that change the Issue's purpose or Completion criteria

Details that can be cheaply fixed later, such as naming, splitting internal functions, and local log wording, are
usually two-way doors. However, when they are exposed in a public contract or an operating procedure, they are not
treated the same way.

## Provenance record format

The design document has, for each key decision, a table with at least the following four columns.

| Decision | Policy | Source or assumption | Refinement made in the design |
|----------|--------|----------------------|-------------------------------|
| Public CLI compatibility | Keep the existing arguments | Issue body "Change approach" (human decision) | Broken down into a structure that only adds a new option |
| page size | 50 items | AI assumption. Grounded in the convention of existing lists. Checked in review-code | Defined as the default value |

When recording, meet the following.

- **Decision**: write what was decided in units that later steps can check independently
- **Policy**: write what is adopted
- **Source or assumption**: for a human decision, give a verifiable reference such as a section of the Issue body, a
  comment, or an existing contract. For an AI assumption, state "AI assumption", its grounds, and where later steps
  check it
- **Refinement made in the design**: separate the human decision itself from what the AI made concrete within the
  decided scope
- If there is nothing to decide, do not omit the table; record "none" and the grounds for that check

If the provenance column is empty, the source cannot be verified, or the AI has filled a one-way door with its own
interpretation, do not proceed with the design.

## Defense per step

| step | Responsibility |
|------|----------------|
| `kaji-grill-me` / `show-and-grill` (outside the workflow, started on purpose, one of the two) | In the human-attended part, check undecided branches one question at a time, and pin the human decisions in the Issue body `## Decisions` and the grounds in a provenance comment. Does not judge readiness |
| `kaji-issue-review-ready` | Detects undecided one-way doors and source-of-truth contradictions in the Issue body and human comments before work starts |
| `kaji-issue-design` | Refines decided policies and records the decision provenance and AI assumptions in the design document. Stops if a one-way door surfaces during the design |
| `kaji-issue-review-design` | Independently checks the sources in the provenance, and checks for overridden human decisions, disguised assumptions, and undecided one-way doors |

The earlier a step stops, the smaller the rework, but do not skip later checks because an earlier step passed.

## Choosing the verdict

- **Gaps in writing or reflecting decisions**: if a human decision exists and the fix is to add the reference or the
  provenance entry, or to bring the design back to the stated policy, `RETRY`
- **A truly undecided one-way door**: if the human decision itself does not exist, the sources of truth contradict each
  other, or the work cannot proceed without the AI making the human's decision, `ABORT`
- The `suggestion` of an `ABORT` lists, instead of abstract wording such as "confirm with someone", the items to
  decide, the competing options and sources, and the conditions for resuming

Always point out an override, weakening, or downgrade of a human decision, but if the original decision is clear and
can be restored mechanically, `RETRY` is fine. Do not use `RETRY` to make the AI's fix step fill in a one-way door.
The existing
`PASS` / `RETRY` / `ABORT` can express this, so no new verdict or workflow transition is added.

## Non-goals

- Always treating mocks or Figma as the source of truth
- A whitelist restriction that the AI can only refine what is written in the Issue
- A fixed list of every one-way door item
- Migrating existing Issues and design documents in bulk
