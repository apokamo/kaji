# Python style conventions

[日本語版](python-style.ja.md)

Style conventions for Python code in kaji. Based on PEP 8, with project-specific requirements added.

## Basic principles

- Priority order: **explicitness > implicitness > brevity**
- Emphasize **type safety** (type hints are required. Details: [type-hints.md](./type-hints.md))
- Clear, grep-friendly conventions designed for **AI-collaborative development**
- **Guaranteed by automated checks with ruff / mypy / pytest** (do not write conventions that cannot be kept by hand)

Manual formatting and case-by-case style debates are not allowed. Everything is judged mechanically through `make check`.

## Formatting rules

ruff applies these automatically. The following explains the intent behind the conventions; there is no need to tidy code by hand.

### Indentation and line length

- Indentation: 4 spaces (tabs forbidden)
- Line length: 100 characters (`[tool.ruff] line-length = 100` in `pyproject.toml`)
- Prefer double quotes `"` to avoid escaping inside strings

```python
def execute_step(
    step: Step,
    state: SessionState,
    config: KajiConfig,
) -> Verdict:
    """Run the step and return a verdict."""
    ...
```

Wrap long strings in parentheses and concatenate them. Avoid `+` concatenation and embedded newline characters.

```python
message = (
    f"Step '{step.id}' failed after {duration_ms}ms: "
    f"exit code {returncode}, stderr: {stderr[:200]}"
)
```

### Import order

Sorted automatically by ruff's `I` rule. There is no need to arrange them by hand, but by convention there are the following 3 groups.

```python
"""Module docstring (required)."""

from __future__ import annotations

# 1. Standard library (alphabetical order)
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 2. Third-party libraries (alphabetical order)
import yaml

# 3. Imports from this project (relative paths forbidden)
from kaji_harness.errors import HarnessError, VerdictNotFound
from kaji_harness.models import Step, Verdict

# 4. Module-level constants
DEFAULT_TIMEOUT = 300
MAX_RETRY_COUNT = 3
```

Add `from __future__ import annotations` to every module. It prevents forward-reference errors and defers the evaluation of type annotations.

## Naming conventions

See [naming-conventions.md](./naming-conventions.md) for details. Only the basic patterns are listed here.

| Target | Rule | Example |
|------|------|-----|
| Variables and functions | `snake_case` | `step_id`, `parse_verdict()` |
| Classes | `PascalCase` | `WorkflowRunner`, `SessionState` |
| Constants | `UPPER_SNAKE_CASE` | `DEFAULT_TIMEOUT` |
| Modules | `snake_case` | `workflow.py`, `runner.py` |

## Module boundaries and private imports

Symbols starting with `_` and private modules (`_*.py`) **must not be imported across packages**.
Symbols that other packages need are made public by listing only the minimum necessary in the `__all__` of
that package's `__init__.py` facade. Implementation details within the same package stay private
(do not make something public merely because it starts with `_`).

Dependencies must not point from a lower layer to a higher layer (foundation → provider → application → command).
A deferred import inside a function to avoid a cycle is treated as a sign that the dependency direction is wrong.

The full text of the rule, the classification rules, and the operation of the time-limited allowlist are defined by
[ADR 009: Module boundaries and private import conventions](../../adr/009-module-boundary-private-import.md) (the source of truth).
Because `__all__` has no enforcement power, private imports across packages are verified mechanically by the fitness test
in `tests/test_private_imports.py`, and the runtime layer direction and the completeness of the module classification by
the fitness test in `tests/test_layer_imports.py`, both through `make check`.
Imports inside a `TYPE_CHECKING` guard are excluded from runtime edges, but deferred imports inside functions are
included in the check as runtime dependencies.

## Comments and strings

Write comments only for the "why" that the code cannot express. Explain behavior with the code and docstrings.

```python
# Send SIGKILL after SIGTERM (to handle processes that catch it)
process.kill()
```

For a temporary limitation, state the reason and the deadline together with a TODO.

```python
# TODO: remove once claude-code supports --no-cache
if not use_cache:
    env["DISABLE_CACHE"] = "1"
```

## Function and class design

### Single responsibility

One function does only one thing. When there are more than 5 arguments, group them into a dataclass.

```python
@dataclass
class StepRunConfig:
    step: Step
    issue: int
    workdir: Path
    timeout: int = 300
    quiet: bool = False

def run_step(config: StepRunConfig) -> Verdict:
    """Run the step and return a verdict."""
    ...
```

### Composition over inheritance

```python
@dataclass
class WorkflowRunner:
    """Workflow execution engine."""

    config: KajiConfig
    logger: RunLogger

    def run(self, workflow: Workflow, issue: int) -> None:
        """Run the workflow."""
        self.logger.log_workflow_start(issue, workflow.name)
        ...
```

## Error handling

See [error-handling.md](./error-handling.md) for details. Only an overview is given here.

- Use the `HarnessError` hierarchy for custom exceptions
- Swallowing exceptions is forbidden
- Catch with a higher-level exception and wrap it into a lower-level one

```python
try:
    result = _call_cli(step)
except FileNotFoundError as e:
    raise CLINotFoundError(f"CLI not found: {step.agent}") from e
```

## Logging

See [logging.md](./logging.md) for details. Output JSONL logs only through `RunLogger`. Avoid using the standard `logging` module directly.

## Checklist

### When finishing coding

- [ ] Is `from __future__ import annotations` at the top?
- [ ] Do all functions and classes have type hints?
- [ ] Are docstrings written in Google style? (details: [docstring-style.md](./docstring-style.md))
- [ ] Is exception handling implemented properly?
- [ ] Does `make check` pass completely?

### When reviewing code

- [ ] Does it follow the [naming conventions](./naming-conventions.md)?
- [ ] Is each function's responsibility clear and single?
- [ ] Is error handling comprehensive?
- [ ] Is the use of the `Any` type kept to a minimum?

## Related documents

- [Type hints](./type-hints.md) — detailed guide to type annotations
- [Naming conventions](./naming-conventions.md) — more detailed naming patterns
- [docstring style](./docstring-style.md) — how to write docstrings
- [Error handling](./error-handling.md) — implementation patterns for exception handling
- [Logging](./logging.md) — how to use RunLogger
