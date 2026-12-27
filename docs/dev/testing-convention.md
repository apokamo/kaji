# Testing Convention

[日本語版](testing-convention.ja.md)

Testing conventions. Refer to them during design, implementation, and review.

## Test size definitions

Tests are classified into three sizes, S/M/L, by resource constraints (whether they have external dependencies).

| Size | Name | Characteristics | Execution speed |
|--------|------|------|---------|
| **S** | Small | No external dependencies. Pure logic, validation, mapping | Fast (ms) |
| **M** | Medium | Integration with file I/O, DB, internal services | Medium (seconds) |
| **L** | Large | Real API, E2E, connectivity with external services | Slow (seconds to minutes) |

### Markers

```python
@pytest.mark.small
@pytest.mark.medium
@pytest.mark.large
# Subdivisions of Large (use together with large as needed)
@pytest.mark.large_local   # with subprocess / no network
@pytest.mark.large_forge   # real GitHub API connectivity
```

For execution prerequisites and Make targets, see [`testing-size-guide.md` § Large subdivision markers](../reference/testing-size-guide.md).

### Classification criteria

```
Connects to an external API / real service → Large
Integrates with DB / files / internal services → Medium
Everything else (pure functions, fully mocked) → Small
```

## Test file naming convention

Name test files after the module / domain under test.

- **Basic form**: `test_<domain>.py`. `<domain>` is the name of the module under test or of the behavior domain (e.g. `test_dispatcher.py` / `test_provider_type.py`).
- **Do not include phase numbers**: Do not include development phase numbers or milestone numbers (`phase3c` / `phase4`, etc.) in file names. They are temporal artifacts that describe the internal progress of a development project, and once the phase is complete they carry zero information as a file name. Prioritize discoverability, so that a test can be reached by feature name.
- **Test-kind suffixes are allowed**: Test-kind suffixes that correspond to pytest markers (`_large_local`, etc.) may be included in the name (e.g. `test_local_cli_large_local.py`). This is not a temporal artifact but permanent information that describes how the file is executed.

## Test strategy principles

> **Depending on the nature of the change, separate permanent regression tests from change-specific temporary verification.**

First decide "whether the change should add permanent regression tests that stay in the repo", and then choose the
verification means that are needed.

### Expectations per change type

| Change type | Permanent regression tests | Expected verification |
|-----------|----------------|----------------|
| Code change that changes runtime behavior | Required in principle | Design and implement Small / Medium / Large according to the scope of impact |
| docs-only | Not required in principle | Consistency check of links, command examples, referenced targets, and operating rules |
| metadata-only | Not required in principle | Change-specific verification of field values, distribution metadata, and build settings |
| packaging-only | Not required in principle | Change-specific verification of installation, distributions, entry points, and so on |

For `docs-only / metadata-only / packaging-only` changes, **do not mechanically require all S/M/L sizes unless there is
new logic or a lasting regression risk**.

### Changes that change runtime behavior

In the design document's "Test strategy", define the Small / Medium / Large viewpoints according to the scope of impact.
Even when you judge that not every size is needed, state explicitly "why change-specific verification is sufficient".

### docs-only / metadata-only / packaging-only changes

New permanent regression tests are not required when all of the following hold:

1. The change contains almost no addition or change of its own logic
2. The expected defect patterns are already caught by existing tests or existing quality gates
3. Adding new tests would add almost no regression-detection information
4. The reason for not adding tests can be explained in a reviewable form

## Permanent regression tests and change-specific verification

### Permanent regression tests

Tests that are committed to the repo and keep running from now on. Add them when the following hold:

- They continuously protect behavior that affects users
- The same kind of regression could recur with future changes
- They add a new regression signal that existing gates cannot detect

#### Tests that check CHANGELOG entries

A test that checks an entry of `CHANGELOG.md` (for example the three elements of a BREAKING
entry, ADR 008 decision 2) must find its section by the entry's content, such as the Issue
number, not by a fixed heading such as `## [Unreleased]` or `## [X.Y.Z]`. The release moves
the Unreleased entries into a version section (`/kaji-release` Step 3), so a test pinned to a
heading always fails in the release's quality check.

- Look for the content inside the subsection that should hold it (for example `(#669)` inside
  `### BREAKING CHANGE`), so a mention of the same Issue under `### Changed` of a newer version
  does not match
- When the entry is not found, fail with a message that names the missing entry
- Add a test with a CHANGELOG-shaped input string for the lookup itself
  (example: `TestFindBreaking669Section` in `tests/test_skill_kaji_prefix.py`)

### Change-specific temporary verification

Verification that is needed to confirm the validity of this change but has little value as a permanent part of the repo. Examples:

- `make verify-docs` — consistency check of docs links and references
- `make verify-packaging` — `uv pip install -e .` in an isolated venv → check entry points and metadata
- Temporary checks using `python -m build` or `importlib.metadata`

Record this kind of verification in the design document or the implementation report: "why it is needed" and "why it is not made a permanent test".

## Handling `uv pip install -e .`

`uv pip install -e .` can be a valid verification means for packaging / metadata changes, but it tends to pollute the
shared environment. The following are the principles:

- Do not make it a standing permanent test that assumes the shared `.venv`
- Do not mechanically build it into everyday `pytest` runs or shared worktree verification
- When you do run it, do it in a disposable isolated environment

Recommended isolation means:

- A dedicated virtualenv (`uv venv`) created in a temporary directory
- An environment that is discarded per CI job
- A disposable environment created with `uv venv` or similar

## Valid reasons / invalid reasons for omitting tests

### Justifiable reasons

| Reason | Example |
|------|-----|
| No runtime logic change, and change-specific verification is sufficient | docs-only / metadata-only / packaging-only |
| Existing gates can catch the defect pattern | link checker, existing CLI / unit tests |
| Physically impossible to create | No sandbox provided, the target interface itself does not exist |

### Invalid reasons (automatically Changes Requested)

| Invalid reason | Response |
|------------|------|
| "It takes too long to run" | Can be shortened, e.g. with a sample period |
| "There is no API key" / "The DB is not running" | An environment gap is something to fix. Consult the user or solve it yourself |
| "Small tests already cover it well enough" | For a runtime code change, define the verification viewpoints for each size |
| "It is a minor change, so no tests are needed" | For a runtime code change, the size of the change alone does not justify omission |
| "Large tests are verified in the staging environment" | For a permanent test, make it reproducible in CI |

## `subprocess.run` / `shutil.which` patch scope

Whether attribute patches of `subprocess.run` / `shutil.which` (`patch("subprocess.run")` and so on; the pre-#284
notations `kaji_harness.cli_main.subprocess.run` /
`kaji_harness.providers._worktree.subprocess.run` also merely go through the binding of a prefix module and spread
globally to the same `sys.modules` singleton) are allowed or forbidden is decided not by the notation but by
**whether the test's execution path reaches worktree resolution (the git calls in `providers/_worktree.py`)**.

If a dispatch / provider integration test blindly stubs the git path of worktree resolution,
implicit branch dependencies creep in, for example through the truthy evaluation of `MagicMock != 0`
(the structure right before it was made fail-fast in gl:21).

| Test layer | Attribute patch | Alternative / condition |
|---------|-----------|-------------|
| Blind stubs in dispatch / provider integration on **paths that reach worktree resolution** (artifacts / baseline paths that involve main worktree resolution, etc.) | **Forbidden** | Family A: real git fixture / real-run passthrough spy. Family B: `patch("kaji_harness.providers.resolve_main_worktree", return_value=...)` |
| Dispatch / provider integration on paths that do not reach worktree resolution (verifying the gh forwarding boundary of the github passthrough, verifying non-calls in fail-fast before the provider is built, directly driving forwarding-layer functions) | Allowed | Must come with an assertion that always fails if the path is reached (`rc` / `call_count` / `argv[0] == "gh"` / `assert_not_called()`). Because of the fail-fast in gl:21, an accidental reach does not pass silently |
| Small unit tests of `resolve_main_worktree()` itself | Allowed | Mocks are required on paths that verify the return values and exception branches of `subprocess.run` |

For details, see the gl:21 design document [`draft/design/issue-21-refactor-drop-test-compat-fallback-in-re.md`](../../draft/design/issue-21-refactor-drop-test-compat-fallback-in-re.md)
§ Constraints and preconditions.

## Tests that start kaji as a child process

In a worktree, `.venv` is shared with the main checkout, so `kaji` or `python -m kaji_harness.cli_main` started as a child process can run main's code instead of the code under test (Issue #728).

- Pass `env=checkout_env()` (`tests/conftest.py`) to the child process. It puts the root of the checkout under test first in `PYTHONPATH`, and raises an error when that path contains the separator of `PYTHONPATH` (`:` on Linux). To change other variables, build on it: `{**checkout_env(), "PATH": ...}`
- Do not rely on the current directory: it is not searched by the `kaji` console script, nor when `PYTHONSAFEPATH` is set
- Exception: tests that inspect a distribution installed in an isolated environment must not use it, because they would read the checkout's code instead of the distribution. For the same reason, do not set `PYTHONPATH` for the whole test run

## `tmp_path` and outside-project fixtures when running inside a workflow

kaji workflow agent / exec steps are started with `TMPDIR` / `TMP` / `TEMP` set to the attempt-specific
`<project_root>/tmp/kaji/<issue_id>/<NNNN>/` (Issue #407 / #508). Therefore, when `make check` / `pytest` runs inside a
workflow, pytest's `tmp_path` is **inside the repository**.

- Processing that searches upward from a temporary directory (the `.kaji/config.toml` search in `KajiConfig.discover`,
  `git rev-parse`, etc.) finds the real repository.
- Tests that assume "outside a kaji project / outside git" (not-found / non-git failure cases, etc.) use the
  `outside_project_tmp_path` fixture in `tests/conftest.py` instead of `tmp_path`.
  This fixture creates a unique dir under the platform default candidate that does not refer to `TMPDIR` etc. (`/tmp` on POSIX),
  checks that no ancestor has `.kaji/config.toml` / `.git`, and fails loudly (does not skip) if that does not hold.
- All other tests use `tmp_path` as before.

## Warning about AI's tendency to omit tests

> **AI tends to cut tests conveniently, even for runtime code changes.**
>
> However, that warning must not be applied mechanically to docs-only / metadata-only / packaging-only changes.
> What matters is "whether the verification is appropriate for the change type".

## How to write the test strategy section of a design document

```markdown
## Test strategy

> **CRITICAL**: Define a verification policy appropriate for the change type.
> For runtime code changes, consider the Small / Medium / Large viewpoints;
> for docs-only / metadata-only / packaging-only changes, define change-specific verification.

### For runtime code changes

#### Small tests
- (List what is verified: unit logic, validation, mapping, etc.)

#### Medium tests
- (List what is verified: DB integration, internal service integration, etc.)

#### Large tests
- (List what is verified: real API connectivity, E2E data flow, etc.)

### For docs-only / metadata-only / packaging-only

#### Change-specific verification
- (e.g. link check, `importlib.metadata` check, `uv pip install -e .` in an isolated environment)

#### Why no permanent tests are added
- (Write it along the 4 conditions above)
```

## Review checklist

```
- [ ] Is the change type (runtime code change / docs-only / metadata-only / packaging-only) stated explicitly?
- [ ] For a runtime code change, are the Small / Medium / Large verification viewpoints defined?
- [ ] When no permanent tests are added, is the reason explained along the 4 conditions?
- [ ] When verification with side effects such as `uv pip install -e .` is performed, is an isolation policy defined?
```

## Criteria for auditing existing tests

When reviewing whether existing tests are excessive, check the following:

1. Does the test make a temporary docs / metadata / packaging check permanent, rather than test runtime behavior?
2. Can existing gates already detect the same defect?
3. Does it have side effects that pollute the shared environment?
4. Is its regression value worth its maintenance cost?

When the audit becomes broad and involves deleting or reclassifying multiple files or changing workflows,
do not take it all on in this Issue; open a derived Issue and track it there.

## Test execution matrix

Criteria for when to run what.

| Timing | What to run | Rationale |
|-----------|-------------|------|
| During implementation (Red/Green cycle) | `pytest` (target tests or the whole suite) | Checking behavior during development |
| Before commit | `ruff check` + `ruff format --check` + `mypy` + `pytest` | Quality gate (equivalent to `make check`. Non-destructive. Formatting is `make fmt`) |
| Before PR (`/kaji-issue-review-code`, and `/kaji-issue-verify-code` after a fix) | `make check` | Final quality check |
| Before a docs-only PR (`/kaji-i-doc-final-check`) | `make verify-docs` | Link consistency check |
| CI | `make check` + `make verify-docs` | Automated quality verification |

### Execution principles

- **Runtime code changes**: always run all tests with `pytest` (no `-m` filter). Running only specific tests is just an aid during development
- **docs-only changes**: `make verify-docs` is sufficient. `pytest` is run as a regression check, but adding new tests is not required
- **When there are baseline failures**: use the structured artifact and `--compare` from [baseline-check.md](baseline-check.md),
  and treat only new FAILED/ERROR as regressions
