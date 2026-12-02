# Rules for reporting unrelated problems (shared)

The procedure for reporting a problem unrelated to your own change, found during work (running tests, code review,
checking documents, and so on).

Write the Issues and comments in the output language: follow [_shared/output-language.md](output-language.md).

## Problems in scope

- Test failures and errors
- Code defects, dead code, logic errors
- Inconsistencies and typos in documents

## Criteria

A problem that has no relation to the files and modules in the diff of `git diff [git_remote]/[default_branch]...HEAD`
is judged "unrelated".

If unsure, do not conclude "unrelated"; search existing Issues and report it (prefer over-reporting to
under-reporting).

## Reporting flow

1. Search existing Issues (by failing test name, error message, or a summary of the problem)
2. If an existing Issue exists → add a comment (that it reproduced, and environment information)
3. If no existing Issue exists → create a new Issue

## Use on the verifying side

On the verifying side, such as verify skills and re-reviews, a finding that is unrelated to both the previous findings
and the fix is not included in the verdict and is handled as follows (for the distinction from regressions, see
[rebuttal.md](rebuttal.md) § 5).

- A problem **outside** the branch diff (the criteria above, `git diff [git_remote]/[default_branch]...HEAD`) → follow
  the reporting flow above (search Issues, create one)
- A problem **inside** the branch diff → only record it in the "Observations outside the verdict" field of the
  verifying side's report. Do not include it in the verdict; it serves as material for later reviews and the PR review

## Required items in a report

### For a test failure

- Failing test name (for example `tests/test_foo.py::test_bar`)
- Error log (traceback)
- Reproduction command (for example `pytest tests/test_foo.py::test_bar -v`)
- Branch and commit at the time of discovery

### For a code or document problem

- Location of the problem (file path, line number, symbol name)
- Summary of the problem and its grounds
- Branch and commit at the time of discovery
