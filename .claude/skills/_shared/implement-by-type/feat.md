# Implement by Type: feat (implementing a new feature)

The procedure for implementing an Issue of `type:feature` with `/kaji-issue-implement`.

## Nature of a feat implementation

- Implement the **interface definition** and **use cases** of the design document as the contract.
- Apply the standard TDD cycle (Red → Green → Refactor) as is.
- Mostly new code. Keep intrusion into existing code minimal.

## Procedure

### Step F1: Recheck the interface and usage examples in the design document

- From "Interface" and "Usage examples" in the design document, identify **the code the caller writes**
- Make the usage example patterns the first targets of the tests (tests written from the user's point of view have the
  highest regression value)

### Step F2: Start with Small tests (Red)

- Write failing tests per unit of validation, mapping, and pure logic
- Add `@pytest.mark.small`
- Run them and confirm they go red as expected (ImportError or assert failure)

```bash
cd [worktree_dir] && source .venv/bin/activate && pytest tests/<path> -v
```

### Step F3: Green with the minimal implementation

- Write the minimal code that makes the tests pass
- Do not add abstractions for future extension at this stage (YAGNI)

### Step F4: Medium tests (file I/O / subprocess / internal service integration)

If the design document defines Medium tests:

- File I/O tests using the tmp_path fixture, integration tests that start subprocesses, round-trip tests of CLI calls,
  and so on
- Add `@pytest.mark.medium`
- If you would mock in an integration test, move it up to Large instead (a gap between the mock and the real behavior
  hides regressions)

### Step F5: Large tests (real API / E2E)

If the design document defines Large tests:

- Include real API connectivity, connections to external services, and E2E that actually starts the CLI
- Add `@pytest.mark.large`
- No skipping (a missing API key or an unprepared environment is a problem on the environment side to be fixed)

### Step F6: Refactor

- While confirming the tests stay green, improve names, remove duplication, and strengthen types
- Avoid excessive abstraction (for three similar lines, prefer plainness over abstraction)

### Step F7: Update docs

Update the documents marked "yes" in "Affected documents" of the design document:

- `docs/cli-guides/` — new CLI specification
- `docs/reference/python/` — impact on coding conventions
- `docs/dev/` — impact on the development workflow and test conventions
- `docs/adr/` — technology choices (such as adopting a new library)
- `AGENTS.md` — updates to project conventions or required reading

### Step F8: Quality gate

Run `make check` and confirm that ruff / mypy / pytest are all green (the pre-commit contract in
[AGENTS.md](../../../../AGENTS.md)).

```bash
cd [worktree_dir] && source .venv/bin/activate && make check
```

## Pre-commit checklist

- [ ] Tests pass with calls exactly as in the usage examples
- [ ] The use cases in the design document are covered by E2E tests or similar (for cases that need Large)
- [ ] If you added a new library, it is registered in `pyproject.toml` (no manual `pip install`; sync with `uv sync`)
- [ ] `any` / `Any` is not used (if needed, state the reason)
- [ ] Logs and error messages follow [docs/reference/python/logging.md](../../../../docs/reference/python/logging.md) /
  [docs/reference/python/error-handling.md](../../../../docs/reference/python/error-handling.md)
