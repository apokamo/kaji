"""Tests for the ``not_applicable`` baseline outcome (Issue #669, design 方針 2a).

A repository that declares no pytest configuration, or whose measuring interpreter cannot
import pytest, gets ``not_applicable`` (PASS, no known-failure allowance) instead of an
``invalid`` ABORT. Repositories that can be measured keep the existing classification.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from kaji_harness.baseline import (
    BASELINE_SCHEMA_VERSION,
    NOT_APPLICABLE_NOTE,
    BaselineArtifact,
    BaselineSummary,
    has_pytest_config,
    load_artifact,
    not_applicable_reason,
)
from kaji_harness.scripts import baseline_precheck

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "consumer-repos"
_ZERO = BaselineSummary(collected=0, passed=0, failed=0, errors=0, skipped=0)


def _not_applicable_artifact(**overrides: object) -> BaselineArtifact:
    fields: dict[str, object] = {
        "schema_version": BASELINE_SCHEMA_VERSION,
        "issue_id": "669",
        "branch": "feat/669",
        "measured_commit": "abc123",
        "measured_at": datetime(2026, 12, 13, tzinfo=UTC),
        "pytest_exit_code": None,
        "summary": _ZERO,
        "status": "not_applicable",
        "stop_reason": "no_pytest_config",
        "failures": [],
        "note": NOT_APPLICABLE_NOTE,
    }
    fields.update(overrides)
    return BaselineArtifact.model_validate(fields)


# ---------------------------------------------------------------------------
# Small
# ---------------------------------------------------------------------------


@pytest.mark.small
class TestHasPytestConfig:
    """The four pytest configuration declarations are detected from file contents."""

    @pytest.mark.parametrize(
        ("files", "expected"),
        [
            ({"pyproject.toml": '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n'}, True),
            ({"pyproject.toml": '[project]\nname = "x"\n[tool.ruff]\nline-length = 100\n'}, False),
            ({"pytest.ini": "[pytest]\n"}, True),
            ({"pytest.ini": ""}, True),
            ({"setup.cfg": "[tool:pytest]\naddopts = -q\n"}, True),
            ({"setup.cfg": "[metadata]\nname = x\n"}, False),
            ({"tox.ini": "[pytest]\naddopts = -q\n"}, True),
            ({"tox.ini": "[tox]\nenvlist = py311\n"}, False),
            ({}, False),
            ({"package.json": "{}"}, False),
        ],
    )
    def test_declarations(self, files: dict[str, str], expected: bool) -> None:
        assert has_pytest_config(files) is expected

    def test_unparsable_pyproject_is_treated_as_declared(self) -> None:
        """Fail closed: an unreadable config must not silently skip the measurement."""
        assert has_pytest_config({"pyproject.toml": "[tool.pytest.ini_options\n"}) is True


@pytest.mark.small
@pytest.mark.parametrize(
    ("has_config", "importable", "expected"),
    [
        (False, True, "no_pytest_config"),
        (False, False, "no_pytest_config"),
        (True, False, "pytest_unavailable"),
        (True, True, None),
    ],
)
def test_not_applicable_reason(has_config: bool, importable: bool, expected: str | None) -> None:
    assert not_applicable_reason(has_config=has_config, pytest_importable=importable) == expected


@pytest.mark.small
class TestNotApplicableArtifact:
    """The artifact model accepts not_applicable only without a pytest report."""

    @pytest.mark.parametrize("reason", ["no_pytest_config", "pytest_unavailable"])
    def test_valid(self, reason: str) -> None:
        artifact = _not_applicable_artifact(stop_reason=reason)
        assert artifact.status == "not_applicable"
        assert artifact.failures == []
        assert artifact.note == NOT_APPLICABLE_NOTE

    @pytest.mark.parametrize(
        "overrides",
        [
            {"stop_reason": None},
            {"stop_reason": "unexpected_exit_code:5"},
            {"pytest_exit_code": 0},
            {"summary": BaselineSummary(collected=1, passed=1, failed=0, errors=0, skipped=0)},
            {"note": None},
        ],
    )
    def test_rejects_inconsistent_fields(self, overrides: dict[str, object]) -> None:
        with pytest.raises(ValidationError):
            _not_applicable_artifact(**overrides)

    def test_measured_status_requires_exit_code(self) -> None:
        with pytest.raises(ValidationError):
            _not_applicable_artifact(status="clean", stop_reason=None, note=None)

    def test_verdict_is_pass_without_allowance(self) -> None:
        fields = baseline_precheck._verdict_fields(_not_applicable_artifact())
        assert fields["status"] == "PASS"
        assert "baseline_status=not_applicable" in fields["evidence"]
        assert "no known-failure allowance" in fields["evidence"]

    def test_comment_records_no_allowance(self) -> None:
        comment = baseline_precheck._format_comment(_not_applicable_artifact())
        assert "`not_applicable`" in comment
        assert NOT_APPLICABLE_NOTE in comment
        assert "`no_pytest_config`" in comment


# ---------------------------------------------------------------------------
# Medium
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _init_repo_from(tmp_path: Path, source: Path | None, *, ignore: tuple[str, ...] = ()) -> Path:
    """Commit ``source`` into a fresh repo; ``.venv`` is ignored only when a test links one."""
    project = tmp_path / "consumer"
    if source is None:
        project.mkdir()
    else:
        shutil.copytree(source, project)
    ignored = "".join(f"{entry}\n" for entry in (".kaji-artifacts/", *ignore))
    (project / ".gitignore").write_text(ignored, encoding="utf-8")
    _git(project, "init", "-b", "main")
    _git(project, "config", "user.email", "baseline@example.invalid")
    _git(project, "config", "user.name", "Baseline Test")
    _git(project, "add", ".")
    _git(project, "commit", "-m", "chore: initialize fixture")
    _git(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(project, "switch", "-c", "feat/669")
    return project


def _set_run_env(monkeypatch: pytest.MonkeyPatch, project: Path, verdict_path: Path) -> None:
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "669")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/669")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))


def _forbid_pytest(*_args: object) -> int:
    raise AssertionError("pytest must not be launched for a not_applicable baseline")


@pytest.mark.medium
def test_typescript_fixture_is_not_applicable_without_launching_pytest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _init_repo_from(tmp_path, FIXTURES / "typescript")
    verdict_path = tmp_path / "verdict.yaml"
    posted: list[BaselineArtifact] = []
    _set_run_env(monkeypatch, project, verdict_path)
    monkeypatch.setattr(baseline_precheck, "_run_pytest", _forbid_pytest)
    monkeypatch.setattr(
        baseline_precheck,
        "_post_comment",
        lambda _worktree, _issue_id, artifact, _default_branch: posted.append(artifact),
    )

    assert baseline_precheck.main([]) == 0

    artifact = load_artifact(project / ".kaji-artifacts" / "baseline" / "baseline.json")
    assert artifact.status == "not_applicable"
    assert artifact.stop_reason == "no_pytest_config"
    assert artifact.note == NOT_APPLICABLE_NOTE
    assert posted == [artifact]
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == "PASS"
    assert "no known-failure allowance" in verdict["evidence"]


@pytest.mark.medium
def test_python_fixture_without_importable_pytest_is_not_applicable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _init_repo_from(tmp_path, FIXTURES / "python")
    verdict_path = tmp_path / "verdict.yaml"
    _set_run_env(monkeypatch, project, verdict_path)
    monkeypatch.setattr(baseline_precheck, "_run_pytest", _forbid_pytest)
    monkeypatch.setattr(baseline_precheck, "_pytest_importable", lambda _worktree: False)
    monkeypatch.setattr(baseline_precheck, "_post_comment", lambda *_: None)

    assert baseline_precheck.main([]) == 0

    artifact = load_artifact(project / ".kaji-artifacts" / "baseline" / "baseline.json")
    assert artifact.status == "not_applicable"
    assert artifact.stop_reason == "pytest_unavailable"
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == "PASS"


@pytest.mark.medium
def test_python_fixture_without_venv_is_pytest_unavailable(tmp_path: Path) -> None:
    """The measuring interpreter is ``<worktree>/.venv/bin/python``; without it nothing runs."""
    project = _init_repo_from(tmp_path, FIXTURES / "python")
    assert baseline_precheck._pytest_importable(project) is False
    assert baseline_precheck._not_applicable_reason(project) == "pytest_unavailable"


@pytest.mark.medium
def test_kaji_repository_is_measured() -> None:
    """kaji itself declares pytest and can import it, so its requirements are unchanged."""
    assert baseline_precheck._not_applicable_reason(REPO_ROOT) is None


@pytest.mark.medium
def test_declared_config_with_no_tests_stays_invalid_abort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exit code 5 (nothing collected) is still invalid: an anomaly never becomes success."""
    project = _init_repo_from(tmp_path, None, ignore=(".venv", "kaji_harness"))
    (project / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n', encoding="utf-8"
    )
    (project / "tests").mkdir()
    (project / "tests" / "__init__.py").write_text("", encoding="utf-8")
    _git(project, "add", ".")
    _git(project, "commit", "-m", "test: add empty suite")
    _git(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    os.symlink(REPO_ROOT / ".venv", project / ".venv")
    os.symlink(REPO_ROOT / "kaji_harness", project / "kaji_harness")
    verdict_path = tmp_path / "verdict.yaml"
    _set_run_env(monkeypatch, project, verdict_path)
    monkeypatch.setattr(baseline_precheck, "_post_comment", lambda *_: None)

    assert baseline_precheck.main([]) == 0

    artifact = load_artifact(project / ".kaji-artifacts" / "baseline" / "baseline.json")
    assert artifact.status == "invalid"
    assert artifact.stop_reason == "unexpected_exit_code:5"
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == "ABORT"


# ---------------------------------------------------------------------------
# Import probe: only "not installed" is not_applicable (review Finding 7)
# ---------------------------------------------------------------------------


def _fake_interpreter(project: Path, script: str) -> None:
    """Install ``script`` as the measuring interpreter ``<project>/.venv/bin/python``."""
    python = project / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(script, encoding="utf-8")
    python.chmod(0o755)


def _hiding_module(module: str) -> str:
    """An interpreter that runs the probe with ``module`` absent from ``sys.modules``."""
    return (
        "#!/bin/sh\n"
        f"exec {sys.executable} -c "
        f'\'import sys; sys.modules["{module}"] = None; exec(sys.argv[1])\' "$2"\n'
    )


_EXIT_127 = "#!/bin/sh\nexit 127\n"
_KILLED = "#!/bin/sh\nkill -9 $$\n"


def _pytest_ini_repo(tmp_path: Path) -> Path:
    project = _init_repo_from(tmp_path, None, ignore=(".venv",))
    (project / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    _git(project, "add", ".")
    _git(project, "commit", "-m", "test: declare pytest")
    _git(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    return project


@pytest.mark.medium
@pytest.mark.parametrize("module", ["pytest", "kaji_harness"])
def test_probe_reports_missing_module_as_unavailable(tmp_path: Path, module: str) -> None:
    project = _pytest_ini_repo(tmp_path)
    _fake_interpreter(project, _hiding_module(module))
    assert baseline_precheck._pytest_importable(project) is False
    assert baseline_precheck._not_applicable_reason(project) == "pytest_unavailable"


@pytest.mark.medium
@pytest.mark.parametrize(
    "script",
    [_EXIT_127, _KILLED, _hiding_module("pluggy")],
    ids=["exit-127", "signal-kill", "dependency-crash"],
)
def test_probe_abnormal_exit_is_not_unavailable(tmp_path: Path, script: str) -> None:
    """A broken interpreter, a signal or a crash inside pytest is not "pytest is missing"."""
    project = _pytest_ini_repo(tmp_path)
    _fake_interpreter(project, script)
    assert baseline_precheck._pytest_importable(project) is True
    assert baseline_precheck._not_applicable_reason(project) is None


@pytest.mark.medium
@pytest.mark.parametrize("script", [_EXIT_127, _KILLED], ids=["exit-127", "signal-kill"])
def test_probe_abnormal_exit_fails_closed_as_invalid_abort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str
) -> None:
    """Reviewer repro: pytest.ini + an exit-127 interpreter must ABORT, never not_applicable."""
    project = _pytest_ini_repo(tmp_path)
    _fake_interpreter(project, script)
    verdict_path = tmp_path / "verdict.yaml"
    _set_run_env(monkeypatch, project, verdict_path)
    monkeypatch.setattr(baseline_precheck, "_post_comment", lambda *_: None)

    assert baseline_precheck.main([]) == 0

    artifact = load_artifact(project / ".kaji-artifacts" / "baseline" / "baseline.json")
    assert artifact.status == "invalid"
    assert artifact.stop_reason != "pytest_unavailable"
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == "ABORT"
