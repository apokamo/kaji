# Implement by Type: bug (implementing a bug fix)

The procedure for fixing an Issue of `type:bug` with `/kaji-issue-implement`.

## Nature of a bug implementation

- Where a feat uses TDD, a bug proceeds **with the reproduction test first**.
- "Red = the reproduction test reproduces the OB and fails", "Green = the reproduction test matches the EB".
- The moment the test turns green is the primary definition of the fix being done (checking for secondary regressions
  is also required).

## Procedure

### Step B1: Write the reproduction test (Red)

1. Read the "Steps to reproduce" and "OB / EB" sections of the design document carefully
2. Find the closest existing test file (create a new one if there is none)
3. Write the test so that it asserts the EB, with the conditions of "Steps to reproduce"
4. Run it with the repository's `test` procedure, resolved with [project-procedures.md](../project-procedures.md),
   narrowed to the reproduction test (`cd [worktree_dir] && <resolved test command for that test>`), and confirm that it
   FAILs because of the OB. Keep the FAIL log for the implementation completion report:
   - If it PASSes by mistake: the reproduction conditions are wrong → go back to "Steps to reproduce" in the design
     document

> **Escape clause (real logs instead of a pre-implementation Red)**: a real-world failure log that directly shows the OB
> can replace the FAIL log before the fix (step 4). The conditions are in
> [workflow_completion_criteria.md § Items to check additionally per type](../../../../docs/dev/workflow_completion_criteria.md#items-to-check-additionally-per-type).
> The permanent regression test itself is still required, and you must confirm that it turns Green after the fix in
> Steps B2–B3. Write where the real log is in the implementation completion report.

### Step B2: Fix the root cause (Green)

- Edit the place described in "Root cause" in the design document
- Make the fix that the design document describes, including its structural changes. Do not mix in refactoring
  unrelated to the bug
- Check the surroundings for the same defect in related edge cases
- Also fix the **other broken places** listed in "Root cause" in the design document (to avoid missing places with
  the same root)

### Step B3: Confirm the reproduction test is Green

Run the targeted tests with the repository's `test` procedure (`cd [worktree_dir] && <resolved test command for the affected module>`).

- Confirm that the reproduction test PASSes, and keep the PASS log for the implementation completion report
- Also confirm that **existing related tests are not broken** (run the whole affected module)

### Step B4: Update docs

- If `docs/cli-guides/`, the coding convention documents of the `develop` procedure, or `docs/dev/` describe the OB as
  the "correct behavior", correct them to the EB
