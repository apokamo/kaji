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

- Add tests for branches / edge cases that are not covered. If the existing tests are enough, add none and write the
  evidence in the implementation completion report
- The tests at this stage pin down "the current (pre-refactoring) behavior". They become the bridge that guarantees the
  same results after the change
- Confirm that the tests are green before going to Step R3

### Step R3: Make the change

- Replace step by step, following the Before / After in "Approach" of the design document
- Run the tests at each step and keep them green. How to split the change into commits follows the repository's
  `commit` procedure
- If a diff looks like a behavior change, pause, go back to the design document, and check the intent

### Step R4: Verify no behavior change

After the change, run the whole test suite again with the repository's `test` procedure
(`cd [worktree_dir] && <resolved test command>`).

- The existing tests + the safety net added in Step R2 all PASS
- If the baseline is `known_failures`, judge by the comparison of `/kaji-issue-implement` Step 7 instead. A failure of
  the safety net or a new failure is still not allowed
- A failure that is not allowed means a behavior change crept in → find the cause and fix it

### Step R5: Measure the improvement metrics again

Measure the values after the change with the same commands as Step R1:

```bash
cd [worktree_dir] && <measurement command> | tee "[skill_tmp_dir]/after.txt"
```

- Put the values before and after the change in the implementation completion report
- Check whether the target values in "Improvement metrics" of the design document are reached

If a target is not reached, never edit the design document, and do not mix in changes outside its scope:

- The implementation can be fixed within the design: fix it and measure again.
- The design has to change: complete Steps 7 to 9 of `/kaji-issue-implement` as usual with the status `BACK`, and add the
  measured values and the reason to the report.
- The design has to change, and the gate cannot pass without that change: leave the changes uncommitted in the worktree
  and return `BACK`. Give the measured values, the reason, the gate output, and the changes left in the work report.

A gate failure that you can fix within the design is not a reason for `BACK`: handle it as in Step 7.
