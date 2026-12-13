# Development

## Conventions

Follow PEP 8 with the ruff settings in `pyproject.toml`. Type hints are required.

## Testing

Run the whole suite with `uv run pytest`. Mark slow tests with `@pytest.mark.slow`.

## Quality gate

Before every commit run:

```bash
uv run ruff check . && uv run mypy src && uv run pytest
```

Commit messages follow Conventional Commits.

## Worktree setup

After creating a worktree run `uv sync`.
