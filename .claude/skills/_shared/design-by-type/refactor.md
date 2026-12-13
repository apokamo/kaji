# Design by Type: refactor (refactoring)

Structure guidelines for writing the design document of an Issue labeled `type:refactor`.

Write the design document in the output language: follow [_shared/output-language.md](../output-language.md).
The section names below are English names; write them in the output language as that file says.

## Nature of a refactor design

- **Not changing externally observable behavior** is an absolute requirement.
- Unless "what gets better" is pinned down with **measurable metrics**, the work turns into imposing aesthetics.
- Tests assume reuse of existing ones. As a rule, new tests are only bridging tests that guarantee "no behavior change".

## Required sections

### 1. Summary (1–2 sentences)

- One sentence: the target module + the purpose of the refactoring (what gets better).
- Example: "Reorganize `kaji_harness.runner` from a single module into three modules with separated responsibilities,
  removing a circular dependency"

### 2. Background and purpose (improvement metrics required)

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

### 3. Baseline measurement

Record the state before the change. This is the baseline that is measured again at the start of the implementation
phase and compared with the state after the change:

- Lines of code / cyclomatic complexity
- Test coverage (the modules being changed)
- Benchmark results (for performance refactoring)
- Number of warnings from static analysis tools (the linters / type checkers of the `commit` gate)

State the measurement commands in the design document so that anyone who runs them gets the same values.

### 4. Interface

- Declare that **the public interface is unchanged as a rule**
- If changes are unavoidable, list the changed places and the migration path (such as a deprecation period)
- Briefly present the new structure of internal interfaces (calls between modules)

### 5. Change scope

- State the affected files explicitly
- If the scope looks likely to grow, consider splitting into stages ("the first PR only extracts, the second PR
  replaces", and so on)
- kaji is a single Python stack. Scope branching is not handled

### 6. Approach

- Show the Before / After structure side by side as a diagram or pseudocode
- Migration steps (an order such as "replace A, then B")

### 7. Test strategy (guaranteeing no behavior change)

**refactor-specific rule**: assess in advance whether existing tests can guarantee that behavior has not changed.
For details, see the repository's `test` conventions (resolve the `test` procedure with
[project-procedures.md](../project-procedures.md)).

- **Assess the coverage of existing tests**:
  - Measure the test coverage of the modules being changed
  - Where coverage is low, **add tests first, then start the refactoring** (safety net)
- **bridging test**:
  - At least one test that guarantees the same input → the same output before and after the refactoring
  - If existing tests are enough, none is needed (write the evidence)
- **For performance refactoring**: include a baseline vs. after benchmark in the Large tests

### 8. Affected documents

- `docs/adr/`: create an ADR if there are decisions about internal structure
- `docs/dev/`: if it affects the development workflow or test conventions
- The coding-convention documents (reached from the `develop` procedure): if it affects coding conventions
- External documents: no update needed if the interface is unchanged; required if it changes

### 9. References

- Grounds for the refactoring technique (Fowler's Refactoring book, internal RFCs if any)
- The relevant places in existing code (file path:line)

## Common findings

- Only subjective goals such as "better readability" and no measurable metrics → CR
- No baseline measurement, so the improvement cannot be shown → CR
- Behavior changes mixed in (changing the specification along the way) → CR + request to separate the scope
- Starting the refactoring while leaving gaps in existing test coverage → build the safety net first
