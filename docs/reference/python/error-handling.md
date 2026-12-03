# Error handling conventions

[日本語版](error-handling.ja.md)

Unified conventions for exception handling in kaji. Based on the HarnessError hierarchy in `kaji_harness/errors.py`.

## Basic principles

1. **Use hierarchical exception classes** — every custom exception inherits from `HarnessError`
2. **No swallowing** — do not write `except Exception: pass`
3. **Raise with information** — include context information (step_id, path, etc.) in the exception
4. **Wrap at the right granularity** — convert external exceptions into internal exceptions and re-raise them

## HarnessError hierarchy

Exception classes defined in `kaji_harness/errors.py`. New code must always use exceptions within this hierarchy.

```
HarnessError                        # base exception
├── ConfigNotFoundError             # .kaji/config.toml not found
├── ConfigLoadError                 # config loading / validation failed
├── WorkflowValidationError         # static validation error in the workflow YAML
├── SkillNotFound                   # skill file not found
├── SecurityError                   # security violation such as path traversal
├── CLIExecutionError               # CLI process exited non-zero
├── CLINotFoundError                # CLI command not found
├── StepTimeoutError                # step timed out
├── WorkdirNotFoundError            # specified workdir does not exist
├── MissingResumeSessionError       # session ID not found for a resume
├── VerdictNotFound                 # no ---VERDICT--- block in the output
├── VerdictParseError               # required field missing
├── InvalidVerdictValue             # status value not defined in on
└── InvalidTransition               # no transition target for verdict.status
```

## Choosing an exception class

When implementing, choose the exception class by the following criteria.

| Situation | Exception to use |
|------|------------|
| The config file is not found | `ConfigNotFoundError` |
| YAML syntax / schema violation | `WorkflowValidationError` |
| The skill file does not exist | `SkillNotFound` |
| The CLI ended with a non-zero exit | `CLIExecutionError` |
| The CLI command is not found | `CLINotFoundError` |
| The step timed out | `StepTimeoutError` |
| There is no verdict block | `VerdictNotFound` |
| A verdict field is missing | `VerdictParseError` |
| Invalid status value | `InvalidVerdictValue` |
| A new error that existing classes cannot express | Derive a new class from `HarnessError` |

## Exception handling patterns

### Basic pattern: wrap and re-raise

```python
def load_skill(skill_name: str, skills_dir: Path) -> Path:
    """Resolve the path of a skill file."""
    skill_path = skills_dir / skill_name

    try:
        resolved = skill_path.resolve(strict=True)
    except FileNotFoundError:
        raise SkillNotFound(f"Skill not found: {skill_name}") from None

    # Path traversal check
    if not str(resolved).startswith(str(skills_dir)):
        raise SecurityError(f"Path traversal detected: {skill_name}")

    return resolved
```

### Handling CLI execution errors

```python
def execute_cli(cmd: list[str], step_id: str, timeout: int) -> CLIResult:
    """Run a CLI command."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        raise CLINotFoundError(f"Command not found: {cmd[0]}") from None
    except subprocess.TimeoutExpired:
        raise StepTimeoutError(step_id, timeout)

    if proc.returncode != 0:
        raise CLIExecutionError(step_id, proc.returncode, proc.stderr)

    return CLIResult(full_output=proc.stdout, stderr=proc.stderr)
```

### Handling verdict errors

Verdict errors (`VerdictNotFound` / `VerdictParseError` / `InvalidVerdictValue`) are unrecoverable, so propagate them upward without retrying.

> **Normalization of YAML-forbidden control characters (Issue #298)**: `_parse_yaml_fields` (`verdict.py`)
> normalizes control characters outside the YAML 1.2 printable range (ESC, etc.) to `U+FFFD`
> before passing them to `yaml.safe_load`. As a result, `VerdictParseError` no longer occurs
> because of "mixed-in control characters", and allowed characters such as TAB/LF/CR are
> interpreted as-is. The code points and positions of the normalized characters are recorded by
> `RunLogger.log_verdict_sanitization` (the `verdict_sanitization` event) (see [Logging](./logging.md)).
> The required-field validation of status / reason / evidence still runs afterward as before, so
> if the content does not form a valid verdict even after the control characters are removed,
> `VerdictParseError` still occurs.

```python
def parse_verdict(output: str) -> Verdict:
    """Parse the verdict from the output."""
    match = VERDICT_PATTERN.search(output)
    if match is None:
        raise VerdictNotFound("---VERDICT--- block not found in output")

    block = match.group(1)
    data = _parse_yaml_block(block)

    if "status" not in data:
        raise VerdictParseError("Required field 'status' missing from verdict")

    return Verdict(
        status=data["status"],
        reason=data.get("reason", ""),
        evidence=data.get("evidence", ""),
        suggestion=data.get("suggestion", ""),
    )
```

### Aggregation at the top level

At the top level, such as `WorkflowRunner.run()`, catch every `HarnessError`, log it, and re-raise it.

```python
def run(self, workflow: Workflow, issue: int) -> None:
    """Run the workflow."""
    self.logger.log_workflow_start(issue, workflow.name)
    try:
        self._run_steps(workflow, issue)
    except HarnessError as e:
        self.logger.log_workflow_end(
            status="error",
            cycle_counts={},
            total_duration_ms=0,
            total_cost=None,
            error=str(e),
        )
        raise
```

## Forbidden patterns

### Swallowing

```python
# ❌ Forbidden
try:
    result = parse_verdict(output)
except Exception:
    pass  # silently ignored

# ✅ At least write a log, and re-raise if possible
try:
    result = parse_verdict(output)
except VerdictNotFound:
    self.logger.log_step_end(step.id, ...)
    raise
```

### Re-raising without information

```python
# ❌ Context information is lost
try:
    skill_path = resolve_skill(step.skill)
except FileNotFoundError:
    raise HarnessError("error")  # neither the step_id nor the path is known

# ✅ Add context
try:
    skill_path = resolve_skill(step.skill)
except FileNotFoundError:
    raise SkillNotFound(f"Skill '{step.skill}' not found for step '{step.id}'") from None
```

### Catching too broadly

```python
# ❌ Treats all exceptions the same
try:
    result = run_step(step)
except Exception as e:
    logger.error(str(e))

# ✅ Catch only the expected exceptions
try:
    result = run_step(step)
except StepTimeoutError:
    logger.warning(f"Step {step.id} timed out, proceeding to timeout handler")
    return _handle_timeout(step)
except CLIExecutionError as e:
    logger.error(f"Step {step.id} CLI failed: exit={e.returncode}")
    raise
```

## Adding a new exception class

When you need a new error that existing classes cannot express, add it by the following rules.

1. Derive it from `HarnessError` or a suitable subclass of it
2. Keep context information (step_id / path, etc.) as attributes in `__init__`
3. Write the error message in English (because there is no Japanese UI)

```python
class WorkdirNotFoundError(HarnessError):
    """The workdir specified for step execution does not exist."""

    def __init__(self, step_id: str, workdir: Path):
        self.step_id = step_id
        self.workdir = workdir
        super().__init__(f"Step '{step_id}' workdir does not exist: {workdir}")
```

## Verifying errors in tests

```python
import pytest
from kaji_harness.errors import VerdictNotFound, CLIExecutionError


def test_parse_verdict_missing_block() -> None:
    with pytest.raises(VerdictNotFound):
        parse_verdict("no verdict block here")


def test_cli_exit_nonzero() -> None:
    with pytest.raises(CLIExecutionError) as exc_info:
        execute_cli(["false"], step_id="test", timeout=10)
    assert exc_info.value.returncode == 1
    assert exc_info.value.step_id == "test"
```

## Checklist

### Implementation checks

- [ ] Are custom exceptions derived from the `HarnessError` hierarchy?
- [ ] Is there no `except Exception: pass`?
- [ ] When catching external exceptions, do you add context information and re-raise?
- [ ] Are verdict errors not retried (they are unrecoverable)?
- [ ] Do new exception classes include attributes such as `step_id` / `path`?

### Review checks

- [ ] Is the granularity of caught exceptions appropriate (not too broad)?
- [ ] Do error messages have enough context information?
- [ ] Are `from e` / `from None` used appropriately?

## Related documents

- [Python style conventions](./python-style.md) — general coding conventions
- [Logging](./logging.md) — log output when errors occur
- `kaji_harness/errors.py` — implementation of the exception classes
