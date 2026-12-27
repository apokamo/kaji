# Deterministic Baseline Check

[日本語版](baseline-check.ja.md)

The source of truth for the dev workflow's pre-implementation pytest baseline, the stop criteria for known failures, and the final regression comparison.
The source of truth for the decision logic is `kaji_harness/baseline.py`, and the execution entrypoint is
`kaji_harness.scripts.baseline_precheck`.

## Position in the workflow

The 4 dev workflows run the agentless `baseline` step after `review-design` or `verify-design` returns PASS,
and proceed to `implement` only on PASS.

```text
review-design / verify-design --PASS--> baseline --PASS--> implement
                                      `--ABORT--> end
```

In custom `dev-small`, `prepare` runs the repository’s optional worktree setup after `start`.
If a command fails or the worktree is dirty, `prepare` returns ABORT before the baseline runs.

```text
start --PASS--> prepare --PASS--> baseline --PASS--> change
  |               |                 |
  +--ABORT--> end +--ABORT--> end   +--ABORT--> end
```

The baseline step runs the whole pytest suite once when applicable and writes the result atomically to
`[worktree]/.kaji-artifacts/baseline/baseline.json`.
"Not run" means the artifact is absent, and "run and clean" means `status: clean`; the decision is not
based on whether a comment exists.

## artifact schema

The artifact is validated with Pydantic v2 on both read and write. It holds `schema_version: 1`, the Issue / branch,
`measured_commit` (a full commit ID), `measured_at` in UTC, the pytest exit code, a summary, the status, the stop_reason, and the
list of failures. The regression comparison key of a failure is
`(nodeid, kind, error_type)`. `kind` is `FAILED` for a call failure, and `ERROR` for a setup / teardown / collection
error.

status takes only the following 5 values.

| Condition | status | verdict |
|------|--------|---------|
| exit 0, 0 failures | `clean` | PASS |
| exit 1, 1 to 10 failures | `known_failures` | PASS |
| exit 1, 11 or more failures | `blocked` (`mass_failures`) | ABORT |
| Inconsistent or missing report, or an exit other than 0/1 | `invalid` | ABORT |
| Not measured: no pytest configuration declared, or pytest cannot be imported (see below) | `not_applicable` | PASS |

The exit code is fail-closed: 2 to 6, unknown values, and negative values caused by signals all become `invalid` with
`unexpected_exit_code:<code>`.

### `not_applicable` (repositories that are not measured, Issue #669)

The baseline is measured only when the repository declares a pytest configuration
(`[tool.pytest.ini_options]` in `pyproject.toml`, a `pytest.ini`, `[tool:pytest]` in `setup.cfg`, or
`[pytest]` in `tox.ini`) and the measuring interpreter (`[worktree]/.venv/bin/python`) can import
pytest and the baseline plugin. Otherwise the step does not start pytest and writes a
`not_applicable` artifact with `stop_reason` `no_pytest_config` or `pytest_unavailable`,
`pytest_exit_code: null`, no failures, and a `note` saying that there is no known-failure allowance.
The verdict is PASS and the evidence comment records the same note.
`pytest_unavailable` needs proof: the interpreter is absent, or the import probe exits 3 **and** prints its
marker line with the per-run nonce and the missing module (`pytest`, `kaji_harness`, or the plugin).
Any other probe result, exit 3 without the marker included (for example `SystemExit(3)` raised while
importing), is measured and fails closed as `invalid` (ABORT).

`not_applicable` never turns a failure into a success: the baseline only creates an allowance for
known failures, and without it every later step runs every gate of the repository's `commit`
procedure as is. A declared configuration that collects nothing (exit 5) stays `invalid` → ABORT.
A config file that cannot be parsed counts as declared, so the measurement runs and fails closed.
The decision uses only the repository's declaration and the interpreter; there is no config key.
kaji itself declares pytest and can import it, so it is always measured.

## Obtaining the pytest report

JUnit XML and pytest text are not parsed. The internal plugin
`kaji_harness/pytest_baseline_plugin.py` collects the raw nodeid, the phase, and the exception type from the
`ExceptionInfo` of the runtest / collection hooks, and writes a JSON report atomically.
The entrypoint uses the worktree's `.venv/bin/python` and starts pytest without going through a shell.

## At the start of implement

`kaji-issue-implement` validates the artifact and confirms that `measured_commit` is an ancestor of HEAD.
For `known_failures`, it passes the change scope of the design document to the following evaluation function.
Calls with `--evaluate` / `--compare` must always pass `--worktree [worktree_dir]`
(`KAJI_WORKTREE_DIR` is not injected into agent steps).
Run these calls with the Python interpreter of the installed `kaji` command (the interpreter on the first line of
its launcher), which is the interpreter the agentless baseline step used. The shell's `python` cannot import
`kaji_harness` when kaji is installed in an isolated environment (for example `uv tool install`). If the interpreter
cannot be resolved or cannot import `kaji_harness`, the agent returns ABORT instead of skipping the call.

```bash
KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")")
"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \
  --evaluate --scope kaji_harness/example.py --scope tests/test_example.py
```

dev-small has no design document, so the scope input is as follows.

- `kaji-issue-small-change-execute`: the target paths fixed as the policy before editing
- `kaji-issue-small-change-review`: the paths of the actual diff from `git diff --name-only [git_remote]/[default_branch]...HEAD`

```bash
KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")")
"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] \
  --evaluate --scope kaji_harness/example.py --scope tests/test_example.py
```

If the file path of a failure nodeid exactly matches a scope, or is under a scope directory, the result is
`stop: true`. Even with `stop: false`, the agent stops if the failure semantically affects the same feature, for example through an indirect dependency.
Counts and path overlap are the responsibility of the deterministic entrypoint; semantic relatedness is the responsibility of the agent.

## Before commit and in later reviews

This is the comparison procedure of the kaji repository; AGENTS.md reaches it from the `commit`
category of its Development procedures, and the skills find it through
`.claude/skills/_shared/project-procedures.md` (Issue #669). When the artifact is `clean` (or
`not_applicable`), use `make check` as usual. For `known_failures`, run the
non-pytest gates on all targets, and then replace pytest with the following comparison.

```bash
KAJI_PY=$(sed -n '1s/^#![[:space:]]*//p' "$(readlink -f "$(command -v kaji)")")
"$KAJI_PY" -m kaji_harness.scripts.baseline_precheck --worktree [worktree_dir] --compare
```

A commit is allowed only when ruff / format / mypy all PASS and `--compare` returns
`verdict: ok` and `regressions: []`. `kaji-issue-implement` / `kaji-issue-review-code` /
`kaji-issue-fix-code` / `kaji-issue-verify-code` / `kaji-pr-fix` / `kaji-pr-verify` / `kaji-review`, and dev-small's
`kaji-issue-small-change-execute` / `kaji-issue-small-change-review` use the same artifact and comparison function, and do not
search Issue comments, re-parse pytest text, or compare 3-tuples by hand.

## Re-measurement and resume

One measurement is the baseline of the branch. The step first looks for a valid artifact, and reuses it without
starting pytest, whether or not there are implementation commits or uncommitted changes (#761). An artifact is
valid when all of the following hold.

- The file can be read and passes the schema validation
- `measured_commit` is an ancestor of HEAD
- The status is `clean`, `known_failures`, or `not_applicable`

The verdict is PASS with `reused=true` in the evidence, and the artifact is not rewritten.

Without a valid artifact, the step checks the following in order.

1. The base ref (`<git_remote>/<default_branch>`) cannot be resolved: ABORT with `baseline_base_ref_unresolvable`
   (it is not treated as a first run and does not proceed to measurement)
2. There is an implementation commit: it does not measure
   - The artifact is absent or invalid, or its `measured_commit` is not an ancestor of HEAD: ABORT with
     `baseline_unrecoverable_post_implement`
   - The status is `blocked` or `invalid`: ABORT with `reused=true`
3. There are uncommitted changes: ABORT with `dirty_worktree`
4. Otherwise: measure and write the artifact. A `blocked` or `invalid` baseline is measured again here, after its
   cause is fixed

An implementation commit is a commit in `<KAJI_GIT_REMOTE>/<KAJI_DEFAULT_BRANCH>..HEAD` that changes a file outside
the design directory (based on the remote default branch; `origin/main` by default). The local default branch may be
older than the remote, and would misjudge commits that came in outside kaji as implementation commits, so it is not
used (#549).

As a result, the artifact is always "the pre-change baseline measured on a clean tree that contains no implementation commits".
The comment is human-facing evidence for `status != clean`; consumers do not read it.

To measure again on purpose, first confirm that the branch has **no implementation commit** and that
`git status --porcelain` prints nothing. Then delete `.kaji-artifacts/baseline/baseline.json` and rerun the step.
If either condition does not hold, do not delete the file: the step cannot measure and stops with ABORT. A clean
tree alone is not enough, because it is also clean after the implementation is committed.
