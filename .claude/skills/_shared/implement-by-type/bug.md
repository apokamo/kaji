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
3. Write the test so that it asserts the OB
   - Write it in the final form (EB) and confirm that it FAILs before the implementation (recommended)
   - Or write a test that asserts "the OB before the fix" and rewrite it to the EB in the Green phase
4. Match the test size to the layer of the root cause (follow the repository's `test` conventions, resolved with
   [project-procedures.md](../project-procedures.md), for the concrete markers):
   - Pure logic → `small`
   - File I/O / subprocess / internal service integration → `medium`
   - External API / E2E → `large`
5. Run it with the repository's `test` procedure, narrowed to the reproduction test
   (`cd [worktree_dir] && <resolved test command for that test>`), and confirm the FAIL:
   - If it PASSes by mistake: the reproduction conditions are wrong → go back to "Steps to reproduce" in the design
     document

> **Escape clause (real logs instead of a pre-implementation Red)**: if the Issue body or a linked page already has a
> real-world failure log that directly shows the OB (a failing command, an error message, an exit code, an API
> response, the run log of a related Issue/PR, and so on), you may skip getting the pre-implementation FAIL log of a
> synthetic reproduction test (step 5) and treat that real log as the pre-implementation Red evidence. The permanent
> regression test itself is still required, and you must confirm that it turns Green after the fix in Steps B2–B3. If
> the real log does not correspond to the OB, or the reason is merely saving effort, shortening run time, or
> after-the-fact convenience, the substitution is not allowed.

### Step B2: Fix the root cause (Green)

- Edit the place described in "Root cause" in the design document
- Least invasive (no refactoring mixed in)
- Check the surroundings for the same defect in related edge cases

### Step B3: Confirm the reproduction test is Green

Run the targeted tests with the repository's `test` procedure (`cd [worktree_dir] && <resolved test command for the affected module>`).

- Confirm that the reproduction test PASSes
- Also confirm that **existing related tests are not broken** (run the whole affected module)

### Step B4: Add regression-prevention tests (optional but recommended)

If the reproduction test covers only a single case, adding **variants** improves detection of future regressions:

- Boundary values (off-by-one, empty input, null)
- Related input patterns

### Step B5: Update docs

- If `docs/cli-guides/`, the coding convention documents of the `develop` procedure, or `docs/dev/` describe the OB as
  the "correct behavior", correct them to the EB
- Entries in the `CHANGELOG` / release notes (not currently used in kaji, so usually not needed)

### Step B6: Quality gate

Run the repository's `commit` procedure, resolved with [project-procedures.md](../project-procedures.md), in
`[worktree_dir]`, and confirm that every gate command is green (`/kaji-issue-implement` Step 7 decides how the baseline
artifact changes the test part).

## Pre-commit checklist

- [ ] You have the log showing the reproduction test going from Red → Green (for copying). **When using a real log
  instead**: you have the real-world failure log that directly shows the OB (Issue body / linked page) + the log of the
  regression test turning Green after the fix (the pre-implementation FAIL log may be omitted)
- [ ] "Steps to reproduce" in the design document matches the asserts of the implemented test
- [ ] You ran the tests of the whole affected module and no other test is broken
- [ ] No refactoring is mixed in (check `git diff` for unrelated changes)
- [ ] You also fixed the **other broken places** listed in "Root cause" in the design document (to avoid missing
  places with the same root)
