# Design by Type: feat (new feature)

What the design document of an Issue labeled `type:feature` adds to the template in Step 2 of `kaji-issue-design`.
The template is the base. Sections marked "(added section)" are not in the template; the mark is not part of the
section name.

Write the design document in the output language: follow [_shared/output-language.md](../output-language.md).
The section names below are English names; write them in the output language as that file says.

## Background and purpose

- At least one **user story or use case**:
  "As a [Role], I want to [Action] so that [Goal]"
- Alternatives and why they were rejected (optional but recommended), including why existing features cannot serve as a
  substitute

## Interface

For a feat, the interface is the contract itself. Always fill in the following.

- **Input**: arguments, parameters, settings (type, unit, required/optional)
- **Output**: return values, side effects (file writes / CLI output / logs / external API requests), artifacts (type,
  and unit where one applies)
- **Usage examples**: the caller's code as pseudocode
- **Errors**: expected failures (validation errors, failures of external dependencies) and the return values /
  exceptions in those cases

## Change scope (added section)

- State the affected modules and files explicitly

## Test strategy

A feat verifies "both the contract (interface) and the value (use cases)".
