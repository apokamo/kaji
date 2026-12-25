# Design by Type: refactor (refactoring)

What the design document of an Issue labeled `type:refactor` adds to the template in Step 2 of `kaji-issue-design`.
The template is the base. Sections marked "(added section)" are not in the template; the mark is not part of the
section name.

Write the design document in the output language: follow [_shared/output-language.md](../output-language.md).
The section names below are English names; write them in the output language as that file says.

**Not changing externally observable behavior** is an absolute requirement.

## Background and purpose (improvement metrics required)

- **Current problem**: what hurts. Subjective statements such as "low readability" are not allowed. Turn it into an
  **observable form** such as:
  - The existence of circular dependencies (output of a static analysis tool)
  - The number of places with duplicated logic (grep results)
  - Untestability (a concrete example where no mock injection point is available)
  - Run time / memory use (benchmark results)
- **Improvement metrics**: quantitative or qualitative goals that correspond to the above:
  - 0 circular dependencies (report of the detection tool)
  - N lines removed by merging duplicates
  - Unit tests can be written for the target function (impossible today)
  - X% reduction in run time

## Baseline measurement (added section)

Record the state before the change. This is the baseline that is measured again at the start of the implementation
phase and compared with the state after the change:

- Lines of code / cyclomatic complexity
- Test coverage (the modules being changed)
- Benchmark results (for performance refactoring)
- Number of warnings from static analysis tools (the linters / type checkers of the `commit` gate)

State the measurement commands in the design document so that anyone who runs them gets the same values.

## Interface

- Declare that **the public interface is unchanged as a rule**
- If changes are unavoidable, list the changed places and the migration path (such as a deprecation period)
- Briefly present the new structure of internal interfaces (calls between modules)

## Change scope (added section)

- State the affected files explicitly
- Design within the scope of the Issue. For a split that changes its purpose or Completion criteria, follow Step 1.55 of
  `kaji-issue-design`

## Approach

- Show the Before / After structure side by side as a diagram or pseudocode
- Migration steps (an order such as "replace A, then B")

## Test strategy (guaranteeing no behavior change)

**refactor-specific rule**: assess in advance whether existing tests can guarantee that behavior has not changed.

- **Assess the coverage of existing tests**:
  - Measure the test coverage of the modules being changed
  - Where coverage is low, **add tests first, then start the refactoring** (safety net)
- **bridging test**:
  - At least one test that guarantees the same input → the same output before and after the refactoring
  - If existing tests are enough, none is needed (write the evidence)
- **For performance refactoring**: include a baseline vs. after benchmark
