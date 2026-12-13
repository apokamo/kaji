# Design by Type: bug (bug fix)

Structure guidelines for writing the design document of an Issue labeled `type:bug`.

Write the design document in the output language: follow [_shared/output-language.md](../output-language.md).
The section names below are English names; write them in the output language as that file says.

## Nature of a bug design

- The premise is that "existing behavior is broken". First pin down **What** (the correct behavior) and **Why** (the
  gap from the current state).
- As a rule, no new interface design. The main work is correcting the behavior of an existing interface.
- If implementation starts while the reproduction conditions are vague, the place you think you fixed and the root
  cause drift apart → **pin down the reproduction steps in the design document**.

## Required sections

### 1. Summary (1–2 sentences)

- One sentence on **what** differs from expectations, and in which module / command / API.
- Example: "When `--from` is given, `kaji run` does not load the verdicts of earlier steps and forcibly reruns from the
  beginning"

### 2. Background and purpose (OB / EB required)

Write the following two sections explicitly separated:

- **Observed Behavior (OB)**: the broken behavior that was observed. Quote logs / screenshots / the output of the
  reproducing command as evidence.
- **Expected Behavior (EB)**: the correct behavior. Back it up with primary sources (specifications, existing tests,
  user requirements).

> **Bettenburg et al. (2008)**: a good bug report has OB + EB + steps-to-reproduce. The design document also writes
> these three separately.

### 3. Steps to reproduce

List the minimal reproduction environment and steps, numbered:

1. Preconditions: data / environment (workflow YAML, environment variables, input data)
2. Command to run / operations
3. Observed output (OB)

A bug that cannot be reproduced must not enter the design phase → gather reproducible information in the Issue body,
then start again.

### 4. Root cause

Write the results of the code investigation. Not just "fix this place", but:

- **Why** the problematic logic is wrong
- **Since when** it has been broken (`git blame` or the related PR number)
- The results of checking whether **other places are broken by the same cause**

### 5. Interface

In a bug fix, the interface is kept as a rule. If it changes:

- State before / after explicitly
- Assess backward compatibility (impact on existing callers)

### 6. Change scope

- State the affected modules and files explicitly
- kaji is a single Python stack. Scope branching is not handled

### 7. Approach (fix approach)

- Prefer the least invasive fix (keep the impact local)
- Avoid mixing in refactoring (if you must, a separate Issue is recommended)

### 8. Test strategy (reproduction test required)

**bug-specific rule**: always define at least one reproduction test (regression test) that is Red before the fix.
This cannot be omitted.

> **Escape clause (real logs instead of a pre-implementation Red)**: if the bug Issue body or a linked page has a
> real-world failure log that directly shows the OB (a failing command, an error message, an exit code, an API
> response, the run log of a related Issue/PR, and so on), and the permanent regression test verifies the EB that
> corresponds to that OB, that real log may be treated **in place of the pre-implementation Red evidence**. Even then,
> the permanent regression test itself (Green after the fix) is required and cannot be omitted. If the real log does
> not correspond to the OB, or the reason is merely saving effort, shortening run time, or after-the-fact convenience,
> the substitution is not allowed.

Follow the size definitions in the repository's `test` conventions (resolve the `test` procedure with
[project-procedures.md](../project-procedures.md)) and choose the size to match the layer of the root cause:

- Pure logic → Small
- File I/O / subprocess / internal service integration → Medium
- External API / E2E → Large

Write the reproduction test so that it asserts the OB; the design is verified when it changes from FAIL before the fix
to PASS after the fix.

### 9. Affected documents

- If specifications (`docs/cli-guides/`, the coding conventions of the `develop` procedure, `docs/dev/`) describe the OB as the "correct
  behavior", they are targets of the fix
- Entries in the `CHANGELOG` / release notes (depends on operating rules; not currently used in kaji)

### 10. References

- Numbers of similar past Issues / PRs
- Related primary sources (the relevant part of specifications, API references)

## Common findings

- Vague reproduction steps → CR in review-design
- A shallow root cause investigation that only says "fix this place" without **why**
- The reproduction test is not stated in the design document
- Refactoring mixed in (out of scope)
