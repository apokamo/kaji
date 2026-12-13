# Design by Type: feat (new feature)

Structure guidelines for writing the design document of an Issue labeled `type:feature`.
This file is dispatched from the `kaji-issue-design` skill.

Write the design document in the output language: follow [_shared/output-language.md](../output-language.md).
The section names below are English names; write them in the output language as that file says.

## Nature of a feat design

- The main purpose is to add **new value**. The center is **use cases and interface design** rather than constraints on
  existing behavior.
- There is no premise that "observed behavior is wrong" → the OB/EB sections for bugs are not needed.
- Instead, pin down "who", "through which operation", and "gets what" with use cases.

## Required sections

Using the design document template of `kaji-issue-design` as the base, a feat **makes the following concrete**.

### 1. Summary (1–2 sentences)

- One sentence: the feature name + the value it provides.
- Example: "A `--from` option for workflow YAML. It lets a run resume from a step in the middle"

### 2. Background and purpose

- At least one **user story or use case**:
  "As a [Role], I want to [Action] so that [Goal]"
- Alternatives and why they were rejected (optional but recommended): writing why existing features cannot serve as a
  substitute makes review-design easier to pass.

### 3. Interface

For a feat, the interface is the contract itself. Always fill in the following.

- **Input**: arguments, parameters, settings (type, unit, required/optional)
- **Output**: return values, side effects (file writes / CLI output / logs / external API requests), artifacts
- **Usage examples**: the caller's code as 3–10 lines of pseudocode
- **Errors**: expected failures (validation errors, failures of external dependencies) and the return values /
  exceptions in those cases

### 4. Constraints and assumptions

- Dependencies on existing modules (imports, file I/O, external APIs, subprocesses)
- Performance constraints (response time, concurrency, rate limits)
- Rules for keeping compatibility with existing features

### 5. Change scope

- State the affected modules and files explicitly
- kaji is a single Python stack. The backend / frontend / fullstack Scope branching inherited from kamo2 is not handled

### 6. Approach (Minimal How)

- Describe the main data flow in prose or as a sequence
- Only the **names and responsibilities** of new modules, classes, and functions (do not write implementation details)

### 7. Test strategy

A feat verifies "both the contract (interface) and the value (use cases)".
Follow the size definitions in the repository's `test` conventions (resolve the `test` procedure with
[project-procedures.md](../project-procedures.md)) and consider the following:

- **Small**: validation, mapping, pure functions
- **Medium**: file I/O / subprocess / internal service integration
- **Large**: real API connectivity and E2E flows (such as cases that actually start the CLI)

> **Deciding to omit**: a size may be skipped only when all four conditions under "reasons that allow omission /
> reasons that do not" in the repository's `test` conventions are met. For a
> feat that changes runtime code, do not decide up front that "Small is enough".

### 8. Affected documents

A feat tends to create new user-facing documents. Always assess the following:

- `docs/cli-guides/` — additions to the CLI specification
- The coding-convention documents (reached from the `develop` procedure) — when it affects coding conventions
- `docs/dev/` — impact on the development workflow and test conventions
- `docs/adr/` — required if there is a technology choice (such as adopting a new library)
- `AGENTS.md` — updates to project conventions or required reading

### 9. References (primary sources)

- Official documentation URLs of newly adopted libraries / APIs / protocols
- Add a 1–2 line quote that grounds the design decision

## Common findings (likely to be CR in review-design)

- Vague interface types and units (only "a number" is written)
- No usage examples / too many implementation details, going beyond What
- Undefined behavior for error cases
- Omitting Medium / Large tests by saying "Small is enough" (omitting them without meeting the four conditions of
  `testing-convention`)

## Handling the docs type

Issues with type=docs are out of scope for this skill. Route them to `/kaji-i-doc-update`.
