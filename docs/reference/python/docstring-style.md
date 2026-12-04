# Docstring style conventions

[日本語版](docstring-style.ja.md)

Conventions for writing docstrings and comments in kaji. kaji adopts Google Style docstrings.

Primary source: [Google Python Style Guide §3.8](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings)

## Basic policy

- **Follow Google Style**: kaji's docstring conventions adopt Google Style (this document is the source of truth)
- **Do not duplicate type hints**: express type information with type annotations; in docstrings describe meaning and constraints
- **Conventions that AI agents refer to**: write them at a granularity that is easy to grep and can be applied mechanically
- **A docstring at the top of each module is required** (PEP 257 compliant)

## Module docstrings

Give every module a docstring of one or more lines.

```python
"""Run logger for kaji_harness.

JSONL format execution logger with immediate flush.
"""
```

When multiple lines are needed, use the order: one-line summary → blank line → details.

```python
"""Workflow execution engine for kaji_harness.

Reads a workflow YAML, resolves steps and cycles, and executes them
in order. Resumes from a specific step if --from is specified.
"""
```

## Function and method docstrings

### Basic structure

```python
def parse_verdict(output: str) -> Verdict:
    """Parse the verdict block from step output.

    Extracts the text between ---VERDICT--- / ---END_VERDICT--- and
    returns status / reason / evidence / suggestion.

    Args:
        output: The entire standard output of the step.

    Returns:
        The parsed Verdict object.

    Raises:
        VerdictNotFound: If there is no ---VERDICT--- block.
        VerdictParseError: If a required field is missing.
    """
    ...
```

### Rules for each section

| Section | Required | Description |
|---------|------|------|
| One-line summary | Required | Start with a verb. End with a period |
| Detailed description | Optional | Describe assumptions and behavior that the summary does not convey |
| `Args:` | Required (if there are arguments) | The meaning and constraints of each argument |
| `Returns:` | Required (functions that return something other than None) | The meaning of the return value. Leave the type to the type hints |
| `Raises:` | Required (if there are exceptions that are raised) | Which exception is raised and when |
| `Example:` | Optional | Usage example (doctest format is not needed) |
| `Note:` | Optional | Caveats, constraints, and non-obvious behavior |

### Args section

Because type information is expressed with type hints, describe meaning and constraints in Args.

```python
def run_step(
    step: Step,
    issue: int,
    workdir: Path,
    timeout: int = 300,
) -> Verdict:
    """Run a step and return its verdict.

    Args:
        step: The definition of the step to run.
        issue: GitHub Issue number. Passed to the skill as an argument.
        workdir: The directory in which to run the step. Raises if it does not exist.
        timeout: Timeout in seconds. Unlimited if 0 or less.

    Returns:
        The Verdict parsed from the step output.

    Raises:
        WorkdirNotFoundError: If workdir does not exist.
        StepTimeoutError: If timeout seconds are exceeded.
        VerdictNotFound: If the output has no ---VERDICT--- block.
    """
```

Add an Args section even when there is only one argument.

### Returns section

When returning multiple values, state the contents explicitly.

```python
def extract_session_id(output: str) -> str | None:
    """Extract the Claude session ID from the output.

    Returns:
        The session_id string. None if it is not in the output.
    """
```

### Raises section

Write the concrete subclass of `HarnessError`. Do not use base classes such as `Exception`.

```python
    Raises:
        ConfigNotFoundError: If .kaji/config.toml is not found.
        ConfigLoadError: If parsing or validating the TOML fails.
```

## Class docstrings

Write the class docstring in the class body, not in `__init__`. Describe the main attributes in an `Attributes:` section.

```python
@dataclass
class RunLogger:
    """Class that writes an execution log in JSONL format.

    Writes to the file are flushed immediately (so that the log
    remains even if the process ends partway through).

    Attributes:
        log_path: The path of the JSONL file to write to.
    """

    log_path: Path
```

```python
@dataclass
class WorkflowRunner:
    """Workflow execution engine.

    Attributes:
        config: Settings from .kaji/config.toml.
        logger: Where the execution log is written. No log is written if None.
    """

    config: KajiConfig
    logger: RunLogger | None = None
```

## Docstrings for short functions

For functions of 5 lines or fewer, a one-line docstring is enough.

```python
def is_terminal_status(status: str) -> bool:
    """Return whether status is terminal (no further steps)."""
    return status in ("END", "ABORT")
```

However, expand it to multiple lines when there is a `Raises`.

```python
def find_step(self, step_id: str) -> Step:
    """Find a step by ID.

    Raises:
        KeyError: If no step corresponds to step_id.
    """
    ...
```

## Inline comments

Write only the "why" that the code cannot express. Convey "what it does" through the code and docstrings.

```python
# Send SIGKILL after SIGTERM (to handle processes that catch SIGTERM)
process.kill()

# If step.on is empty, the workflow ends (returning None lets the caller treat it as END)
return None
```

Record temporary constraints with a TODO plus the reason.

```python
# TODO: remove once claude-code supports --no-cache (#123)
env.pop("CLAUDE_CODE_CACHE", None)
```

## Writing without duplicating type information

Do not repeat in Args the information that the type hints already convey.

```python
# ❌ Duplicates the type hints
def get_step(step_id: str) -> Step | None:
    """Get a step.

    Args:
        step_id (str): Step ID.  # obvious from the type hints
    Returns:
        Step | None: The step or None.  # obvious from the type hints
    """

# ✅ Describes only meaning and constraints
def get_step(step_id: str) -> Step | None:
    """Get a step.

    Args:
        step_id: Step ID that is unique within the workflow.

    Returns:
        The Step that was found. None if it does not exist (does not raise).
    """
```

## Checklist

### Implementation checks

- [ ] Is there a docstring at the top of the module?
- [ ] Do all classes and all public functions have docstrings?
- [ ] Does the one-line summary start with a verb?
- [ ] Are `Args:` / `Returns:` / `Raises:` written where needed?
- [ ] Is there no duplicated type information (are types left to the type hints)?

### Review checks

- [ ] Does the docstring match what the code does?
- [ ] Does `Raises:` list concrete exception classes (subclasses of `HarnessError`)?
- [ ] Are non-obvious behavior and constraints written in `Note:` or the body?

## Related documents

- [Python style conventions](./python-style.md) — general coding conventions
- [Naming conventions](./naming-conventions.md) — naming patterns for functions and variables
- [Type hints](./type-hints.md) — division of roles with type annotations
