# Test size decision guide

[日本語版](testing-size-guide.ja.md)

Decision criteria for boundary cases where classifying the test size (S/M/L) is unclear.
For the basic definitions, see [Testing conventions](../dev/testing-convention.md).

## Decision flowchart

```
Check what is under test
  ├── Communicates with an external API / real service → Large
  ├── Integrates with file I/O / DB / internal services → Medium
  └── Pure logic, fully covered by mocks → Small
```

## Boundary cases

### File I/O to a tmp directory

| Case | Size | Reason |
|--------|--------|------|
| Reading and writing files with the `tmp_path` fixture | Medium | Integrates with the file system |
| In-memory I/O with `io.StringIO` | Small | No external dependencies |

### subprocess / command execution

| Case | Size | Reason |
|--------|--------|------|
| Running a real CLI command with subprocess | Large | Communicates with an external process |
| Testing only the logic that builds command arguments | Small | String operations only |
| CLI tests with `click.testing.CliRunner` | Medium | Integrates with internal services |

### Mocks / patches

| Case | Size | Reason |
|--------|--------|------|
| Mocking an external API and testing the calling logic | Small | Fully covered by mocks |
| Mocks + verifying file output | Medium | Includes file I/O |

### Loading config files

| Case | Size | Reason |
|--------|--------|------|
| TOML/YAML parsing (string input) | Small | Pure parsing |
| Loading settings from a real file | Medium | File I/O |
| Searching for config files (directory traversal) | Medium | Integrates with the file system |

## How to apply markers

```python
import pytest

@pytest.mark.small
def test_parse_config_string():
    """Parse settings from a string (no external dependencies)"""
    ...

@pytest.mark.medium
def test_load_config_file(tmp_path):
    """Load settings from a file (with file I/O)"""
    ...

@pytest.mark.large
def test_cli_end_to_end():
    """E2E test of the CLI (runs an external process)"""
    ...
```

### Sub-markers for Large

`large` is the size for E2E tests that include communication with external processes. Depending on whether they
depend on a real API / the network, also add one of the following markers (to separate the execution scope and keep
`make check` stable).

| Marker | Purpose | Run command |
|----------|------|--------------|
| `large_local` | With subprocess / no external network (kaji's own CLI, etc.) | `make test-large-local` |
| `large_forge` | E2E that requires communication with the real GitHub API | (currently via `make test-large`) |
