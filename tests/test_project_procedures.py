"""Medium tests: skills delegate development procedures to the repository (Issue #669).

* The resolver rules of ``_shared/project-procedures.md`` (encoded in
  ``tests/procedure_resolver.py``) find the four categories in the Python and TypeScript
  consumer fixtures and in kaji's own AGENTS.md, and report missing required categories with
  the documented reasons (partial fixtures (a)–(f) of the design).
* Distributed skills and ``_shared`` no longer hardcode kaji's own procedures, and the skills
  that run quality gates point at the shared procedure and stop with ABORT when it is missing.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tests.procedure_resolver import resolve

pytestmark = pytest.mark.medium

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / ".claude" / "skills"
FIXTURES = ROOT / "tests" / "fixtures" / "consumer-repos"
SHARED_PROCEDURES = SKILLS_DIR / "_shared" / "project-procedures.md"

#: Not distributed (#670): starter maintenance, Herdr, release; vendored skill.
NOT_DISTRIBUTED = frozenset(
    {
        "kaji-release",
        "kaji-release-starter",
        "kaji-update-starter",
        "kaji-review-starter-update",
        "kaji-herdr-kaji-launch",
        "show-and-grill",
    }
)
#: Development-procedure tokens that are specific to kaji's own repository.
KAJI_PROCEDURE_TOKENS = (
    ".venv",
    "make check",
    "make fmt",
    "ruff",
    "mypy",
    "kaji_harness/",
    "pyproject.toml",
    "docs/reference/python/",
    "docs/dev/testing-convention.md",
    "docs/dev/development_workflow.md",
    "docs/guides/git-commit-flow.md",
    "docs/guides/git-worktree.md",
)
#: Skills that run or judge the pre-commit quality gate.
GATE_SKILLS = (
    "kaji-issue-implement",
    "kaji-issue-fix-code",
    "kaji-issue-verify-code",
    "kaji-issue-review-code",
    "kaji-i-dev-final-check",
    "kaji-issue-small-change-execute",
    "kaji-issue-small-change-review",
    "kaji-pr-fix",
    "kaji-pr-verify",
    "kaji-review",
)


# ---------------------------------------------------------------------------
# Resolver on fixtures
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fixture", "test_command", "commit_command"),
    [
        ("typescript", "pnpm test:e2e", "pnpm lint && pnpm typecheck && pnpm test"),
        ("python", "uv run pytest", "uv run ruff check . && uv run mypy src && uv run pytest"),
    ],
)
def test_consumer_fixtures_satisfy_all_categories(
    fixture: str, test_command: str, commit_command: str
) -> None:
    repo = FIXTURES / fixture
    results = {c: resolve(c, repo) for c in ("develop", "test", "commit", "worktree")}
    assert all(r.found for r in results.values()), results
    assert test_command in results["test"].commands
    assert commit_command in results["commit"].commands


def test_kaji_agents_md_reaches_its_own_requirements() -> None:
    """kaji keeps make check and the baseline comparison through the same search."""
    results = {c: resolve(c, ROOT) for c in ("develop", "test", "commit", "worktree")}
    assert all(r.found for r in results.values()), results
    assert "source .venv/bin/activate && make check" in results["commit"].commands
    assert any(s.startswith("docs/dev/baseline-check.md") for s in results["commit"].searched)
    assert any(s.startswith("docs/dev/testing-convention.md") for s in results["test"].searched)
    assert any(s.startswith("docs/reference/python") for s in results["develop"].searched)
    assert any(s.startswith("docs/guides/git-worktree.md") for s in results["worktree"].searched)


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return repo


@pytest.mark.parametrize(
    ("label", "files", "category", "reason"),
    [
        ("a: no entry", {"README.md": "# x\n"}, "commit", "no_entry"),
        (
            "b: no commit statement",
            {"AGENTS.md": "# A\n\n- test: `pnpm test`\n"},
            "commit",
            "no_entry",
        ),
        (
            "c: rules only",
            {"AGENTS.md": "# A\n\n- commit: Conventional Commits\n"},
            "commit",
            "no_command",
        ),
        (
            "d: empty linked section",
            {
                "AGENTS.md": "# A\n\n- test: [docs/dev.md#testing](docs/dev.md#testing)\n",
                "docs/dev.md": "# Dev\n\n## Testing\n\n## Style\n\nUse ESLint.\n",
            },
            "test",
            "empty_section",
        ),
        (
            "e: broken link",
            {"AGENTS.md": "# A\n\n- commit: [docs/gone.md#gate](docs/gone.md#gate)\n"},
            "commit",
            "broken_link",
        ),
    ],
)
def test_partial_fixtures_report_missing_reason(
    tmp_path: Path, label: str, files: dict[str, str], category: str, reason: str
) -> None:
    result = resolve(category, _repo(tmp_path, files))  # type: ignore[arg-type]
    assert not result.found, label
    assert result.reason == reason, label


def test_partial_fixture_f_linked_command_satisfies_rules_only_statement(tmp_path: Path) -> None:
    repo = _repo(
        tmp_path,
        {
            "AGENTS.md": (
                "# A\n\n- commit: Conventional Commits."
                " Gate: [docs/dev.md#quality-gate](docs/dev.md#quality-gate)\n"
            ),
            "docs/dev.md": "# Dev\n\n## Quality gate\n\n```bash\nnpm run lint && npm test\n```\n",
        },
    )
    result = resolve("commit", repo)
    assert result.found
    assert result.commands == ["npm run lint && npm test"]
    assert result.sources == ["docs/dev.md#quality-gate"]


def test_claude_md_is_the_fallback_entry(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"CLAUDE.md": "# C\n\n- test: `go test ./...`\n"})
    assert resolve("test", repo).commands == ["go test ./..."]


def test_optional_categories_missing_are_reported_not_fatal(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"AGENTS.md": "# A\n\n- test: `pnpm test`\n- commit: `pnpm test`\n"})
    assert resolve("worktree", repo).reason == "no_entry"
    assert resolve("develop", repo).reason == "no_entry"


# ---------------------------------------------------------------------------
# Static checks on skills
# ---------------------------------------------------------------------------


def _distributed_docs() -> list[Path]:
    docs: list[Path] = []
    for skill_dir in sorted(SKILLS_DIR.iterdir()):
        if not skill_dir.is_dir() or skill_dir.name in NOT_DISTRIBUTED:
            continue
        docs.extend(sorted(skill_dir.rglob("*.md")))
    return docs


def test_shared_procedure_document_exists() -> None:
    text = SHARED_PROCEDURES.read_text(encoding="utf-8")
    for needle in ("AGENTS.md", "CLAUDE.md", "no_entry", "empty_section", "broken_link"):
        assert needle in text
    for category in ("`develop`", "`test`", "`commit`", "`worktree`"):
        assert category in text
    assert "no_command" in text and "ABORT" in text


def test_distributed_skills_do_not_hardcode_kaji_procedures() -> None:
    hits = []
    for path in _distributed_docs():
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for token in KAJI_PROCEDURE_TOKENS:
                if token in line:
                    hits.append(f"{path.relative_to(ROOT)}:{i}: [{token}] {line.strip()[:100]}")
    assert hits == [], "kaji-specific procedures remain:\n" + "\n".join(hits)


@pytest.mark.parametrize("skill", GATE_SKILLS)
def test_gate_skills_resolve_procedures_and_abort_when_missing(skill: str) -> None:
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    assert "_shared/project-procedures.md" in text
    assert "missing-procedure report" in text
    assert "before running the tests or committing" in text


def test_fixture_copy_is_independent_of_kaji(tmp_path: Path) -> None:
    """A fresh copy of the TypeScript fixture resolves without any kaji file around it."""
    repo = tmp_path / "ts"
    shutil.copytree(FIXTURES / "typescript", repo)
    assert resolve("commit", repo).commands == ["pnpm lint && pnpm typecheck && pnpm test"]
