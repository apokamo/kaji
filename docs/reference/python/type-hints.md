# Type hints

[日本語版](type-hints.ja.md)

Conventions for type hints in kaji. Assumes Python 3.11+.

## Basic principles

- **Type hints are required on every function and method** (for both arguments and return values)
- **Avoid the `Any` type** (when it is truly unavoidable, state the reason in a comment)
- **Add `from __future__ import annotations` to every module**
- **Passing mypy is the quality bar** (checked with `make check`)

## Basic type hints

### Primitive types

The Python 3.11+ notation is the standard. Do not use `typing.Optional` / `typing.Union`.

```python
from __future__ import annotations

# Primitive types
step_id: str = "review"
timeout: int = 300
cost_usd: float = 0.05
is_quiet: bool = False

# Types that allow None (use X | None)
session_id: str | None = None
model: str | None = None
```

### Collection types

```python
from __future__ import annotations

# Use the Python 3.9+ built-in types (do not use typing.List, etc.)
step_ids: list[str] = ["design", "implement"]
transitions: dict[str, str] = {"PASS": "next", "FAIL": "fix"}
unique_agents: set[str] = {"claude", "codex"}

# Tuple (fixed length)
point: tuple[int, int] = (1, 2)

# More abstract types (for read-only use)
from collections.abc import Sequence, Mapping

def process_steps(steps: Sequence[Step]) -> None: ...  # Accepts both list and tuple
def read_config(cfg: Mapping[str, str]) -> None: ...   # Read-only version of dict
```

### The Any type

```python
from __future__ import annotations
from typing import Any

# ❌ Avoid
def _write(self, event: str, **kwargs: Any) -> None: ...  # Any is unavoidable for kwargs

# ✅ When unavoidable, state the reason in a comment
def _write(self, event: str, **kwargs: Any) -> None:
    # Any, because JSONL value types vary (str/int/float/None/dict)
    entry: dict[str, Any] = {"event": event, **kwargs}
```

## Choosing between Pydantic and dataclass

Choose the data structure by whether the data comes from outside the trust boundary.

| Use | What to use | Example |
|------|---------|-----|
| External input (YAML written by the user, CLI input JSON, etc.) | Pydantic v2 `BaseModel` | `SeriesConfig` ([ADR 010](../../adr/010-pydantic-series-input-validation.md)), `TrackingPlanInput` |
| Structured artifacts / state that are persisted and read back later | Pydantic v2 `BaseModel` | `BaselineArtifact` / `PluginReport` (`kaji_harness/baseline.py`), `SeriesState` |
| Internal data structures that receive validated data | `@dataclass` | `Step` / `Workflow`, `RunLogger` |

- Validate external input with Pydantic (an always-apply rule in `AGENTS.md`). Do not hand-write field validation
  in each caller
- The existing workflow YAML is validated with `@dataclass` + explicit validators and has not been migrated
  to Pydantic (ADR 010). When adding a new external input contract, validate it with Pydantic

### Pydantic models (external input and artifacts)

Reject unknown fields with `extra="forbid"`. Choose the validation method according to the input format.

- JSON strings (JSON artifacts / state files, etc.): parse and validate at once with `model_validate_json()`
- YAML: `model_validate_json()` is JSON-only and does not accept YAML, so pass the result parsed with
  `yaml.safe_load()` to `model_validate()` (example: `SeriesConfig` in `kaji_harness/series/loader.py`)
- Already-parsed Python objects (such as the result of `json.loads()`): `model_validate()`

The following is an example of reading a JSON artifact.

```python
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class BaselineSummary(BaseModel):
    """Machine-readable pytest summary counts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    collected: int = Field(ge=0)
    passed: int = Field(ge=0)


def load_summary(path: Path) -> BaselineSummary:
    return BaselineSummary.model_validate_json(path.read_text(encoding="utf-8"))
```

## dataclass patterns

Use `@dataclass` for internal data structures that handle validated data.

### Basic dataclass

```python
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Step:
    """Definition of one step in a workflow."""

    id: str
    skill: str
    agent: str
    model: str | None = None
    effort: str | None = None
    max_budget_usd: float | None = None
    timeout: int | None = None
    workdir: str | None = None
    resume: str | None = None
    on: dict[str, str] = field(default_factory=dict)
```

### Use field(default_factory=...) for mutable defaults

```python
# ❌ NG: a mutable default is shared
@dataclass
class Workflow:
    steps: list[Step] = []  # mypy / dataclass warns

# ✅ OK
@dataclass
class Workflow:
    steps: list[Step] = field(default_factory=list)
```

### dataclass comparison and hashing

```python
from dataclasses import dataclass

@dataclass(eq=True, frozen=True)  # When making it immutable
class VerdictKey:
    step_id: str
    status: str
```

## Union and Literal types

```python
from __future__ import annotations
from typing import Literal

# Literal: allow only specific values
VerdictStatus = Literal["PASS", "FAIL", "ABORT", "RETRY", "BACK"]

def next_step(status: VerdictStatus, on: dict[str, str]) -> str | None:
    return on.get(status)

# Union: allow multiple types (Python 3.10+ | notation)
StepRef = str | Step  # A name or a Step object
```

## Callable types

```python
from __future__ import annotations
from collections.abc import Callable

# Callback type
StepHook = Callable[[Step, Verdict], None]

def run_with_hook(step: Step, hook: StepHook | None = None) -> Verdict:
    verdict = _execute(step)
    if hook is not None:
        hook(step, verdict)
    return verdict
```

## TypeAlias (Python 3.10+)

Makes complex types easier to understand.

```python
from __future__ import annotations
from typing import TypeAlias

# Type alias definitions
StepId: TypeAlias = str
VerdictStatus: TypeAlias = str
TransitionMap: TypeAlias = dict[str, str]  # {verdict_status: next_step_id}

def find_transition(step_id: StepId, status: VerdictStatus, on: TransitionMap) -> StepId | None:
    return on.get(status)
```

## Protocol (structural subtyping)

```python
from __future__ import annotations
from typing import Protocol


class Runnable(Protocol):
    """Protocol for runnable objects."""

    def run(self, issue: int) -> None: ...


class WorkflowRunner:
    def run(self, issue: int) -> None:
        ...  # Conforms to Runnable
```

## Generic types

```python
from __future__ import annotations
from typing import Generic, TypeVar

T = TypeVar("T")


class Result(Generic[T]):
    """Generic type representing success or failure."""

    def __init__(self, value: T | None, error: Exception | None = None) -> None:
        self._value = value
        self._error = error

    @property
    def ok(self) -> bool:
        return self._error is None

    def unwrap(self) -> T:
        if self._error is not None:
            raise self._error
        assert self._value is not None
        return self._value
```

## mypy configuration

Already configured in kaji's `pyproject.toml`. Change it only when additional settings are needed.

```toml
[tool.mypy]
python_version = "3.11"
strict = true
warn_return_any = true
warn_unused_ignores = true
```

Because strict mode is enabled, the following apply implicitly:

- `disallow_untyped_defs = true` — forbids function definitions without type hints
- `disallow_any_generics = true` — forbids using `list` / `dict` without parameters
- `warn_redundant_casts = true` — warns about redundant `cast()`

## Common type errors and how to fix them

### Missing None check

```python
# ❌ mypy error: session_id is str | None but there is no None check
def resume_from(session_id: str | None) -> str:
    return session_id.upper()  # error: Item "None" of "str | None" has no attribute "upper"

# ✅ Explicit None check
def resume_from(session_id: str | None) -> str:
    if session_id is None:
        return ""
    return session_id.upper()
```

### dict value types

```python
# ❌ Ambiguous type
def get_field(cfg: dict, key: str):
    return cfg.get(key)

# ✅ Concrete type
def get_field(cfg: dict[str, str], key: str) -> str | None:
    return cfg.get(key)
```

### Using cast()

When a type becomes `Any`, for example from an external library, make the type explicit with `cast()`. But do not overuse it.

```python
from typing import cast
import yaml

raw = yaml.safe_load(text)
data = cast(dict[str, Any], raw)  # The return value of yaml.safe_load is Any
```

## Checklist

### Checks during implementation

- [ ] Is `from __future__ import annotations` at the top of the module?
- [ ] Do all functions have type hints for arguments and return values?
- [ ] Is `X | None` used instead of `Optional[X]`?
- [ ] Is built-in notation such as `list[X]` / `dict[K, V]` used? (Is `typing.List`, etc. avoided?)
- [ ] Is `field(default_factory=...)` used for mutable defaults?
- [ ] Does `mypy` pass without errors? (`make check`)

## Related documents

- [Python style conventions](./python-style.md) — basic coding conventions
- [Naming conventions](./naming-conventions.md) — naming patterns for type names and variable names
- [docstring style](./docstring-style.md) — describing type information in docstrings
