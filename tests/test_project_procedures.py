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
import yaml

from kaji_harness.workflow import load_workflow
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
    # Checks for a kind of change are kaji's own targets (review of #669, Finding 4).
    "make verify-docs",
    "make verify-packaging",
    "make validate-workflows",
    "scripts/check_doc_links.py",
)
#: (skill, token) pairs that are not kaji's own procedures. ``kaji-onboard`` (Issue #672) names
#: ``pyproject.toml`` as one of the build files it reads in any repository, next to Makefile and
#: ``package.json``; it never tells the destination to run kaji's commands.
SURVEY_TOKENS_ALLOWED = frozenset({("kaji-onboard", "pyproject.toml")})
#: Skills that run or judge the pre-commit quality gate.
GATE_SKILLS = (
    "kaji-issue-implement",
    "kaji-issue-fix-code",
    "kaji-issue-verify-code",
    "kaji-issue-review-code",
    "kaji-issue-small-change-execute",
    "kaji-issue-small-change-review",
    "kaji-pr-fix",
    "kaji-pr-verify",
    "kaji-review",
)

#: Skills that commit without being a GATE_SKILL (review of #669, Finding 5).
COMMITTING_SKILLS = (
    "kaji-issue-design",
    "kaji-issue-fix-design",
    "kaji-i-doc-update",
    "kaji-i-doc-fix",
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


def _skill_with_verify_gate(skill: str) -> str:
    """The skill, with ``_shared/verify-gate.md`` when the skill points to it (Issue #810)."""
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    if "(../_shared/verify-gate.md)" in text:
        text += (SKILLS_DIR / "_shared" / "verify-gate.md").read_text(encoding="utf-8")
    return text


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
                if (path.relative_to(SKILLS_DIR).parts[0], token) in SURVEY_TOKENS_ALLOWED:
                    continue
                if token in line:
                    hits.append(f"{path.relative_to(ROOT)}:{i}: [{token}] {line.strip()[:100]}")
    assert hits == [], "kaji-specific procedures remain:\n" + "\n".join(hits)


@pytest.mark.parametrize("skill", GATE_SKILLS)
def test_gate_skills_resolve_procedures_and_abort_when_missing(skill: str) -> None:
    text = _skill_with_verify_gate(skill)
    assert "_shared/project-procedures.md" in text
    assert "missing-procedure report" in text
    assert "before running the tests or committing" in text


def test_fixture_copy_is_independent_of_kaji(tmp_path: Path) -> None:
    """A fresh copy of the TypeScript fixture resolves without any kaji file around it."""
    repo = tmp_path / "ts"
    shutil.copytree(FIXTURES / "typescript", repo)
    assert resolve("commit", repo).commands == ["pnpm lint && pnpm typecheck && pnpm test"]


# ---------------------------------------------------------------------------
# Review of #669: worktree preparation, commit gate, test evidence, change-type checks
# ---------------------------------------------------------------------------


def _section_of(text: str, heading: str) -> str:
    start = text.index(heading)
    rest = text[start + len(heading) :]
    end = rest.find("\n## ")
    return rest if end < 0 else rest[:end]


def test_worktree_preparation_runs_before_tests_and_commits() -> None:
    """Finding 2: the steps that need dependencies run the worktree procedure themselves."""
    section = _section_of(SHARED_PROCEDURES.read_text(encoding="utf-8"), "## Worktree preparation")
    assert "runs no agent" in section
    assert "before the first `test` / `commit` command" in section
    assert "a command fails: stop before running the tests or committing" in section
    assert "`ABORT`" in section
    assert "`worktree: not defined`" in section
    start = (SKILLS_DIR / "kaji-issue-start" / "SKILL.md").read_text(encoding="utf-8")
    assert "project-procedures.md#worktree-preparation" in start


DEV_SMALL = ROOT / ".kaji" / "wf" / "custom" / "dev" / "dev-small.yaml"
PREPARE_SKILL = SKILLS_DIR / "kaji-worktree-prepare" / "SKILL.md"


def _is_exec_script(skill: str) -> bool:
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    front = yaml.safe_load(text[4 : text.index("\n---", 4)])
    return isinstance(front, dict) and "exec_script" in front


def test_dev_small_prepares_the_worktree_before_the_agentless_baseline() -> None:
    """verify Finding 2 (order): start -> prepare (agent) -> baseline (agentless) -> change."""
    workflow = load_workflow(DEV_SMALL)
    path = []
    step = workflow.find_step("start")
    while step is not None and step.id != "change":
        path.append(step.id)
        step = workflow.find_step(step.on["PASS"])
    assert path == ["start", "prepare", "baseline"]
    prepare = workflow.find_step("prepare")
    assert prepare is not None
    assert prepare.skill == "kaji-worktree-prepare"
    assert prepare.on == {"PASS": "baseline", "ABORT": "end"}
    assert prepare.tier is not None, "an agent must run the preparation"
    # start and baseline run no agent, so neither can run the repository's preparation.
    assert _is_exec_script("kaji-issue-start")
    assert _is_exec_script("kaji-baseline-precheck")
    assert not _is_exec_script("kaji-worktree-prepare")


def test_worktree_prepare_records_undefined_and_stops_on_failure() -> None:
    """verify Finding 2 (undefined record, failure stop): the prepare skill follows the shared rule."""
    text = PREPARE_SKILL.read_text(encoding="utf-8")
    assert "project-procedures.md#worktree-preparation" in text
    # Undefined: record and PASS (worktree is optional).
    assert "`worktree: not defined`" in text
    assert (
        "| PASS | The procedure is defined and every command exited 0, or it is not defined" in text
    )
    # Failure: stop at once with the failing command; never continue to the baseline.
    assert "stop at once" in text
    assert "Return `ABORT` with the failing command" in text
    assert "The baseline must not run on an unprepared worktree" in text
    # A preparation that leaves files would stop the baseline as dirty_worktree: report it here.
    assert "git status --porcelain" in text
    assert "`dirty_worktree`" in text
    assert "| ABORT | A preparation command failed, or the worktree is dirty" in text
    # Only the preparation: no tests, no commit gate, no commits.
    assert "Do not run the `test` or `commit` procedures here" in text
    assert "--verdict-step [step_id] --verdict-status <STATUS>" in text
    section = _section_of(SHARED_PROCEDURES.read_text(encoding="utf-8"), "## Worktree preparation")
    assert "`prepare` step (`kaji-worktree-prepare`)" in section
    assert "`dev-small` runs `start` → `prepare` → `baseline`" in section


@pytest.mark.parametrize("skill", COMMITTING_SKILLS)
def test_committing_skills_run_the_commit_gate_before_committing(skill: str) -> None:
    """Finding 5: design / docs commits resolve `commit` and stop before committing when missing."""
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    assert "project-procedures.md#before-every-commit" in text
    assert "stop before committing" in text
    assert "explicitly exempt" in text
    assert "`ABORT`" in text


def test_before_every_commit_section_requires_an_explicit_exemption() -> None:
    section = _section_of(SHARED_PROCEDURES.read_text(encoding="utf-8"), "## Before every commit")
    assert "explicitly" in section and "exempt" in section
    assert "Without an explicit exemption,\nrun the gate" in section
    assert "stop before committing" in section


@pytest.mark.parametrize("skill", ("kaji-issue-review-code",))
def test_test_evidence_is_not_tied_to_pytest(skill: str) -> None:
    """Finding 3: a repository whose tests are `pnpm test` can pass the review."""
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    assert "pytest" not in text
    assert "`test` procedure that the `commit` gate does not already run" in text


def test_review_code_runs_test_commands_outside_the_gate() -> None:
    text = (SKILLS_DIR / "kaji-issue-review-code" / "SKILL.md").read_text(encoding="utf-8")
    assert "Also run every command of the `test` procedure that the `commit` gate does not" in text


def test_typescript_fixture_has_a_test_command_outside_the_commit_gate() -> None:
    """The fixture that review-code must cover: `pnpm test:e2e` is not part of the gate."""
    repo = FIXTURES / "typescript"
    gate = " ".join(resolve("commit", repo).commands)
    tests = resolve("test", repo).commands
    outside = [c for c in tests if c not in gate]
    assert "pnpm test:e2e" in outside


def test_change_type_checks_come_from_the_repository() -> None:
    """Finding 4: kaji keeps its make targets in its own AGENTS.md, skills resolve them."""
    section = _section_of(
        SHARED_PROCEDURES.read_text(encoding="utf-8"), "## Checks for a kind of change"
    )
    assert "never from a fixed command in a skill" in section
    assert "check: not defined" in section
    commands = resolve("test", ROOT).commands
    for target in ("make verify-docs", "make verify-packaging", "make validate-workflows"):
        assert target in commands
    for skill in (
        "kaji-i-doc-update",
        "kaji-i-doc-final-check",
        "kaji-i-doc-review",
        "kaji-i-doc-fix",
        "kaji-i-doc-verify",
        "kaji-issue-review-code",
        "kaji-issue-verify-code",
        "kaji-issue-small-change-execute",
        "kaji-issue-small-change-review",
        "kaji-pr-verify",
    ):
        text = _skill_with_verify_gate(skill)
        assert "project-procedures.md#checks-for-a-kind-of-change" in text, skill
