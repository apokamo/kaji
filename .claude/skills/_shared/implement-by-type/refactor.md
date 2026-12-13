# Implement by Type: refactor (implementing a refactoring)

The procedure for implementing an Issue of `type:refactor` with `/kaji-issue-implement`.

## Nature of a refactor implementation

- **Not changing** externally observable behavior is an absolute requirement.
- Instead of the usual TDD cycle, it has four stages: "baseline measurement → secure a safety net → change → measure
  again".
- As a rule, new tests are only bridging tests (guaranteeing that behavior is kept).

## Procedure

### Step R1: Baseline measurement

Run the commands given in the "Baseline measurement" section of the design document and record the current values:

- Test coverage (target modules)
- Number of static analysis warnings / circular dependencies
- Benchmarks (for performance refactoring)
- Lines of code / complexity

The record goes into the "implementation completion report" Issue comment, so keep the standard output as is.
Resolve the storage location `[skill_tmp_dir]` only once before measuring, with
[`skill-tmp-resolve.md`](../skill-tmp-resolve.md), and reuse it in Step R5 too (if resolution fails, stop without
measuring). If the `develop` procedure ([project-procedures.md](../project-procedures.md)) says how to activate the
development environment, do that first:

```bash
cd [worktree_dir] && <measurement command> | tee "[skill_tmp_dir]/baseline.txt"
```

### Step R2: Safety net (strengthening existing tests)

Assess the existing test coverage of the target modules, and if it is insufficient, add tests **first**. Run the targeted
tests with the repository's `test` procedure, resolved with [project-procedures.md](../project-procedures.md), with
coverage measurement if the repository documents it (`cd [worktree_dir] && <resolved test command for the target modules>`).

- Add tests for branches / edge cases that are not covered
- The tests at this stage pin down "the current (pre-refactoring) behavior". They become the bridge that guarantees the
  same results after the change
- Confirm that the tests are green before going to Step R3

### Step R3: Make the change

- Replace step by step, following the Before / After in "Approach" of the design document
- Run the tests at each step and keep them green (commit in small pieces)
- If a diff looks like a behavior change, pause, go back to the design document, and check the intent

### Step R4: Verify no behavior change

After the change, run the whole test suite again with the repository's `test` procedure
(`cd [worktree_dir] && <resolved test command>`).

- The existing tests + the safety net added in Step R2 all PASS
- Even one FAIL means a behavior change crept in → find the cause and fix it

### Step R5: Measure the improvement metrics again

Measure the values after the change with the same commands as Step R1:

```bash
cd [worktree_dir] && <measurement command> | tee "[skill_tmp_dir]/after.txt"
```

- Check whether the target values in "Improvement metrics" of the design document are reached
- If not, go back to the design document and revise the approach (do not mix in additional changes on your own)

### Step R6: Update docs

- If the design document specifies an ADR on internal structure, add it (`docs/adr/`)
- If it affects the development workflow or test conventions, update `docs/dev/`
- The public interface is unchanged, so external documents usually need no update
- Only if an interface change is unavoidable, update `docs/cli-guides/` and the like

### Step R7: Quality gate

Run the repository's `commit` procedure, resolved with [project-procedures.md](../project-procedures.md), in
`[worktree_dir]`, and confirm that every gate command is green (`/kaji-issue-implement` Step 7 decides how the baseline
artifact changes the test part).

## Pre-commit checklist

- [ ] The baseline comparison of Step R1 / R5 (whether the improvement metrics are reached) is kept in a form you can
  paste into an Issue comment
- [ ] All existing tests PASS (FAIL = a behavior change crept in)
- [ ] The safety net tests added in Step R2 are green
- [ ] No change to the public interface (if there is one, check that it is within the scope approved in the design
  document)
- [ ] No incidental bug fixes or features mixed in (if needed, split them into a separate Issue)
- [ ] The change range of `git diff --stat` matches the Scope of the design document
