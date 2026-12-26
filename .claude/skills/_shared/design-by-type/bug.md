# Design by Type: bug (bug fix)

What the design document of an Issue labeled `type:bug` adds to the template in Step 2 of `kaji-issue-design`.
The template is the base. Sections marked "(added section)" are not in the template; the mark is not part of the
section name.

Write the design document in the output language: follow [_shared/output-language.md](../output-language.md).
The section names below are English names; write them in the output language as that file says.

## Background and purpose (OB / EB required)

Write the following two sections explicitly separated:

- **Observed Behavior (OB)**: the broken behavior that was observed. Quote logs / screenshots / the output of the
  reproducing command as evidence.
- **Expected Behavior (EB)**: the correct behavior. Back it up with primary sources (specifications, existing tests,
  user requirements).

## Steps to reproduce (added section)

List the minimal reproduction environment and steps, numbered:

1. Preconditions: data / environment (workflow YAML, environment variables, input data)
2. Command to run / operations
3. Observed output (OB)

Write these steps in every case. Design a bug only when it has been reproduced, or when a real-world failure log shows
the OB and a permanent regression test can verify the EB. Otherwise, gather the evidence in the Issue body, then start
again.

## Root cause (added section)

Write the results of the code investigation. Not just "fix this place", but:

- **Why** the problematic logic is wrong
- **Since when** it has been broken (`git blame` or the related PR number)
- The results of checking whether **other places are broken by the same cause**

## Interface

In a bug fix, the interface is kept as a rule. If it changes:

- State before / after explicitly
- Assess backward compatibility (impact on existing callers)

## Change scope (added section)

- State the affected modules and files explicitly

## Approach (fix approach)

- Choose the fix that removes the root cause and leaves the whole simplest. Do not choose by the size of the change.
- Do not mix in refactoring unrelated to the bug. A structural change that removes the root cause is part of the fix:
  write it in the change scope and the test strategy.

## Test strategy (reproduction test required)

**bug-specific rule**: always define at least one reproduction test (regression test) that is Red before the fix.
This cannot be omitted.

A real-world failure log that directly shows the OB can replace the evidence of the failure before the fix. The
conditions are in
[workflow_completion_criteria.md § Items to check additionally per type](../../../../docs/dev/workflow_completion_criteria.md#items-to-check-additionally-per-type).
The regression test itself still cannot be omitted.

Write the reproduction test so that it asserts the EB; the design is verified when it changes from FAIL before the fix
to PASS after the fix.

## Affected documents

- If specifications (`docs/cli-guides/`, the coding conventions of the `develop` procedure, `docs/dev/`) describe the OB as the "correct
  behavior", they are targets of the fix
- Entries in the `CHANGELOG` / release notes (when the repository uses them)
