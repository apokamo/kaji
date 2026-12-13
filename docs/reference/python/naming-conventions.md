# Naming conventions

[日本語版](naming-conventions.ja.md)

Unified naming conventions for kaji. They cover Python code, files, and configuration items.

## Basic principles

- **Clarity**: the purpose and role can be understood immediately from the name
- **Consistency**: use unified patterns across the whole project
- **Searchability**: easy to find with grep / IDE search (avoid abbreviations and invented words)
- **Brevity**: just as long as needed. But prefer verbosity over shortening so much that the meaning is lost

## Python code naming

### Basic patterns

| Target | Rule | Example | Notes |
|------|------|-----|------|
| Variables | `snake_case` | `step_id`, `session_state` | Nouns / noun phrases |
| Functions | `snake_case` | `execute_step()`, `parse_verdict()` | Start with a verb |
| Classes | `PascalCase` | `WorkflowRunner`, `SessionState` | Nouns / noun phrases |
| Constants | `UPPER_SNAKE_CASE` | `DEFAULT_TIMEOUT`, `MAX_RETRIES` | Module level only |
| Modules | `snake_case` | `workflow.py`, `verdict.py` | Short and clear |
| Packages | `snake_case` | `kaji_harness/` | No hyphens |

### Private and protected

```python
# Module-private (not used from outside)
def _internal_helper() -> None:
    ...

_INTERNAL_CONSTANT = 42

# Class-private (subclasses may touch it)
class RunLogger:
    def _write(self, event: str, **kwargs: Any) -> None:
        ...
```

Name mangling (`__double_leading`) is forbidden. It makes tests and mocks significantly harder.

### Choosing verbs

Follow the Python standard library and widely adopted naming conventions.

#### Data retrieval

```python
def get_step(step_id: str) -> Step | None:                # Get a single item by ID (None on failure)
def find_cycle_for_step(step_id: str) -> Cycle | None:    # Search by condition
def load_workflow(path: Path) -> Workflow:                # Read from a file
```

#### Data creation and processing

```python
def create_session(step_id: str) -> SessionState:         # Create new
def run_step(step: Step, issue: int) -> Verdict:          # Execute / process (with side effects)
def execute_cli(cmd: list[str]) -> CLIResult:             # Run an external process
def build_command(step: Step, issue: int) -> list[str]:   # Build an object (no side effects)
```

#### Parsing and conversion

```python
def parse_verdict(output: str) -> Verdict:                # Text to a structure
def extract_session_id(output: str) -> str | None:        # Extract specific information
def format_step_summary(step: Step) -> str:               # To a display string
```

#### Checks and validation

```python
def is_terminal_status(status: str) -> bool:              # State check (bool)
def validate_workflow(workflow: Workflow) -> None:         # Validation (raise on failure)
def has_cycle(workflow: Workflow, step_id: str) -> bool:  # Existence check
```

## Unified kaji-specific terms

The vocabulary used in the kaji domain is unified as follows. AI agents must use it consistently.

| Concept | Unified term | Forbidden / discouraged |
|------|--------|------------|
| Workflow execution unit | `step` | task, job, operation |
| Step judgment result | `verdict` | result, outcome, decision |
| Repeated execution | `cycle` | loop, iteration (`iteration` as a variable name is allowed) |
| Skill file | `skill` | script, prompt, template |
| Execution engine | `harness` | runner (the class name `WorkflowRunner` is allowed) |
| Workflow definition | `workflow` | pipeline, process |
| Session state | `session_state` | context, state (a standalone `state` is allowed) |

### Usage examples

```python
# step related
step_id: str
current_step: Step
find_step(step_id: str) -> Step | None

# verdict related
verdict: Verdict
parse_verdict(output: str) -> Verdict
verdict_status: str  # "PASS", "FAIL", "ABORT", etc.

# cycle related
cycle: CycleDefinition
cycle_count: int
max_iterations: int  # iterations is natural for the repetition count inside a cycle

# skill related
skill_path: Path
resolve_skill(name: str) -> Path

# workflow related
workflow: Workflow
workflow_name: str
load_workflow(path: Path) -> Workflow
```

## File and directory naming

### kaji_harness/ module structure

```
kaji_harness/
├── __init__.py
├── cli.py              # CLI entry point
├── runner.py           # WorkflowRunner implementation
├── workflow.py         # Workflow parsing and validation
├── executor.py         # Step execution logic
├── verdict.py          # Verdict parsing
├── logger.py           # RunLogger implementation
├── models.py           # dataclass definitions
├── errors.py           # Exception class definitions
└── config.py           # Configuration loading
```

### Test files

Test files use the form `tests/test_[module].py`.

```
tests/
├── test_runner.py
├── test_workflow.py
├── test_verdict.py
└── conftest.py
```

### Workflow and skill files

```
.kaji/wf/
├── official/            # Provided, updated, and tested by kaji
│   ├── dev.yaml
│   └── docs.yaml
└── custom/              # Repository-specific, managed by the user
    └── dev/
        └── dev-small.yaml

.claude/skills/
├── kaji-issue-start/
│   └── ...
└── kaji-issue-implement/
    └── ...
```

## Abbreviations and acronyms

### Recommended abbreviations

```python
id          # identifier
cli         # command-line interface
yaml        # YAML Ain't Markup Language
cfg         # config (only as the variable name of a configuration object)
```

### Abbreviations to avoid

```python
# ❌ Hard-to-understand abbreviations
mgr         # manager → keep manager
proc        # process → keep process
tmp         # temporary → temp or temporary
wf          # workflow → keep workflow
```

## Checklist

### Checks during implementation

- [ ] Are the purpose and role clear from the name?
- [ ] Are kaji-specific terms unified? (see the table above)
- [ ] Is the choice of verbs consistent? (`get_` / `find_` / `parse_`, etc.)
- [ ] Do private methods start with `_`?
- [ ] Are abbreviations in the recommended list?

### Checks during review

- [ ] Are different names used for the same concept?
- [ ] Is it easy to find with grep / IDE search?
- [ ] Are kaji-specific terms unified?

## Related documents

- [Python style conventions](./python-style.md) — basic coding style
- [Type hints](./type-hints.md) — type annotations for type names and variable names
- [docstring style](./docstring-style.md) — describing names in docstrings
