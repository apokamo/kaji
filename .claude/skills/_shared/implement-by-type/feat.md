# Implement by Type: feat (implementing a new feature)

The procedure for implementing an Issue of `type:feature` with `/kaji-issue-implement`.

## Nature of a feat implementation

- Implement the **interface definition** and **use cases** of the design document as the contract.
- Apply the standard TDD cycle (Red → Green → Refactor) as is.
- Mostly new code. Keep intrusion into existing code minimal.

## Procedure

### Step F1: Recheck the interface and usage examples in the design document

- From "Interface" and "Usage examples" in the design document, identify **the code the caller writes**
- Make the usage example patterns the first targets of the tests (tests written from the user's point of view have the
  highest regression value)

### Step F2: Start with Small tests (Red)

- Write failing tests per unit of validation, mapping, and pure logic
- Mark them `small` the way the repository's `test` conventions say
- Run them and confirm they go red as expected (import error or assert failure)

Run the targeted tests with the repository's `test` procedure, resolved with
[project-procedures.md](../project-procedures.md) (`cd [worktree_dir] && <resolved test command, narrowed to the target tests>`).

### Step F3: Green with the minimal implementation

- Write the minimal code that makes the tests pass
- Do not add abstractions for future extension at this stage (YAGNI)

### Step F4: Medium tests (file I/O / subprocess / internal service integration)

If the design document defines Medium tests:

- File I/O tests using a temporary directory, integration tests that start subprocesses, round-trip tests of CLI calls,
  and so on
- Mark them `medium` the way the repository's `test` conventions say
- If you would mock in an integration test, move it up to Large instead (a gap between the mock and the real behavior
  hides regressions)

### Step F5: Large tests (real API / E2E)

If the design document defines Large tests:

- Include real API connectivity, connections to external services, and E2E that actually starts the CLI
- Mark them `large` the way the repository's `test` conventions say
- No skipping (a missing API key or an unprepared environment is a problem on the environment side to be fixed)

### Step F6: Refactor

- While confirming the tests stay green, improve names, remove duplication, and strengthen types
- Avoid excessive abstraction (for three similar lines, prefer plainness over abstraction)

### Step F7: Update docs

Update the documents marked "yes" in "Affected documents" of the design document:

- `docs/cli-guides/` — new CLI specification
- The coding convention documents of the `develop` procedure — impact on coding conventions
- `docs/dev/` — impact on the development workflow and test conventions
- `docs/adr/` — technology choices (such as adopting a new library)
- `AGENTS.md` — updates to project conventions or required reading

### Step F8: Quality gate

Run the repository's `commit` procedure, resolved with [project-procedures.md](../project-procedures.md), in
`[worktree_dir]`, and confirm that every gate command is green (`/kaji-issue-implement` Step 7 decides how the baseline
artifact changes the test part).

## Pre-commit checklist

- [ ] Tests pass with calls exactly as in the usage examples
- [ ] The use cases in the design document are covered by E2E tests or similar (for cases that need Large)
- [ ] If you added a dependency, it is registered the way the `develop` procedure says (no manual, unrecorded install)
- [ ] `any` / `Any` is not used (if needed, state the reason)
- [ ] Logs and error messages follow the repository's `develop` conventions
