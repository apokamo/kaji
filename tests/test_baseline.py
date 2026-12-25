"""Tests for deterministic pytest baseline collection and comparison."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from kaji_harness.baseline import (
    BaselineArtifact,
    BaselineFailure,
    BaselineSummary,
    classify_baseline,
    compare_failures,
    evaluate_scope,
    load_artifact,
    save_artifact,
)
from kaji_harness.providers.github import GitHubProvider
from kaji_harness.scripts import baseline_precheck
from kaji_harness.workflow import validate_workflow
from tests.repo_profiles import load_repo_workflow

REPO_ROOT = Path(__file__).resolve().parent.parent
# official のみを対象とする（custom variant の routing は kaji の pytest で保証しない。
# 所有権境界の意図的トレードオフ: Issue #352）。
OFFICIAL_DEV_WORKFLOWS = ("dev.yaml",)


def _git_run(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _init_baseline_repo(tmp_path: Path, *, failure_count: int = 0) -> Path:
    project = tmp_path / "baseline-project"
    project.mkdir()
    os.symlink(REPO_ROOT / ".venv", project / ".venv")
    os.symlink(REPO_ROOT / "kaji_harness", project / "kaji_harness")
    (project / ".gitignore").write_text(".kaji-artifacts/\n", encoding="utf-8")
    (project / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n',
        encoding="utf-8",
    )
    tests_dir = project / "tests"
    tests_dir.mkdir()
    test_source = (
        "def test_value():\n    assert True\n"
        if failure_count == 0
        else "\n".join(
            f"def test_failure_{index}():\n    assert False" for index in range(failure_count)
        )
        + "\n"
    )
    (tests_dir / "test_value.py").write_text(test_source, encoding="utf-8")
    _git_run(project, "init", "-b", "main")
    _git_run(project, "config", "user.email", "baseline@example.invalid")
    _git_run(project, "config", "user.name", "Baseline Test")
    _git_run(project, "add", ".")
    _git_run(project, "commit", "-m", "chore: initialize fixture")
    # 実装 commit 判定の基点は remote 側の default branch（#549）
    _git_run(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git_run(project, "switch", "-c", "feat/346")
    return project


def _failure(
    nodeid: str = "tests/test_example.py::test_value",
    kind: str = "FAILED",
    error_type: str = "AssertionError",
) -> BaselineFailure:
    return BaselineFailure(
        nodeid=nodeid,
        kind=kind,
        error_type=error_type,
        message_head="expected value",
    )


def _summary(*, failed: int = 0, errors: int = 0) -> BaselineSummary:
    return BaselineSummary(
        collected=max(10, failed + errors),
        passed=max(0, 10 - failed - errors),
        failed=failed,
        errors=errors,
        skipped=0,
    )


def _artifact(*, failures: list[BaselineFailure] | None = None) -> BaselineArtifact:
    records = failures or []
    status, stop_reason = classify_baseline(
        pytest_exit_code=1 if records else 0,
        summary=_summary(failed=len(records)),
        failures=records,
    )
    return BaselineArtifact(
        schema_version=1,
        issue_id="346",
        branch="feat/346",
        measured_commit="a" * 40,
        measured_at="2026-07-16T03:00:00+00:00",
        pytest_exit_code=1 if records else 0,
        summary=_summary(failed=len(records)),
        status=status,
        stop_reason=stop_reason,
        failures=records,
    )


@pytest.mark.small
class TestClassifyBaseline:
    @pytest.mark.parametrize(
        ("exit_code", "count", "expected_status", "expected_reason"),
        [
            (0, 0, "clean", None),
            (1, 1, "known_failures", None),
            (1, 10, "known_failures", None),
            (1, 11, "blocked", "mass_failures"),
            (6, 0, "invalid", "unexpected_exit_code:6"),
            (42, 0, "invalid", "unexpected_exit_code:42"),
            (-9, 0, "invalid", "unexpected_exit_code:-9"),
        ],
    )
    def test_status_mapping(
        self,
        exit_code: int,
        count: int,
        expected_status: str,
        expected_reason: str | None,
    ) -> None:
        failures = [_failure(nodeid=f"tests/test_x.py::test_{index}") for index in range(count)]
        status, reason = classify_baseline(
            pytest_exit_code=exit_code,
            summary=_summary(failed=count),
            failures=failures,
        )
        assert status == expected_status
        assert reason == expected_reason

    @pytest.mark.parametrize(
        ("exit_code", "summary", "failures"),
        [
            (0, _summary(failed=1), [_failure()]),
            (1, _summary(), []),
            (1, _summary(failed=1), []),
        ],
    )
    def test_inconsistent_report_is_invalid(
        self,
        exit_code: int,
        summary: BaselineSummary,
        failures: list[BaselineFailure],
    ) -> None:
        status, reason = classify_baseline(exit_code, summary, failures)
        assert status == "invalid"
        assert reason == "inconsistent_report"


@pytest.mark.small
class TestFailureComparison:
    def test_matches_regressions_and_resolved(self) -> None:
        baseline = [
            _failure(),
            _failure("tests/test_old.py::test_fixed", error_type="TypeError"),
        ]
        current = [
            _failure(),
            _failure("tests/test_new.py::test_regression"),
        ]
        comparison = compare_failures(baseline, current)
        assert comparison.matched_baseline == [baseline[0].key]
        assert comparison.regressions == [current[1].key]
        assert comparison.resolved == [baseline[1].key]

    def test_changed_error_type_is_regression_and_resolution(self) -> None:
        baseline = [_failure(error_type="AssertionError")]
        current = [_failure(error_type="TypeError")]
        comparison = compare_failures(baseline, current)
        assert comparison.regressions == [current[0].key]
        assert comparison.resolved == [baseline[0].key]


@pytest.mark.small
class TestScopeEvaluation:
    @pytest.mark.parametrize(
        "scope",
        ["tests/test_example.py", "tests"],
    )
    def test_exact_or_directory_overlap_stops(self, scope: str) -> None:
        result = evaluate_scope(_artifact(failures=[_failure()]), [scope])
        assert result.stop is True
        assert result.overlapping == ["tests/test_example.py::test_value"]

    def test_unrelated_scope_continues(self) -> None:
        result = evaluate_scope(_artifact(failures=[_failure()]), ["kaji_harness/baseline.py"])
        assert result.stop is False
        assert result.overlapping == []


@pytest.mark.medium
class TestBaselineArtifact:
    def test_atomic_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "baseline" / "baseline.json"
        expected = _artifact(failures=[_failure()])
        save_artifact(path, expected)
        assert load_artifact(path) == expected
        assert not path.with_suffix(".json.tmp").exists()

    def test_schema_rejects_missing_and_unknown_fields(self) -> None:
        payload = _artifact().model_dump(mode="json")
        payload.pop("measured_commit")
        payload["unknown"] = True
        with pytest.raises(ValidationError):
            BaselineArtifact.model_validate(payload)


@pytest.mark.medium
def test_dev_workflows_route_design_approval_through_agentless_baseline() -> None:
    for relative_path in OFFICIAL_DEV_WORKFLOWS:
        workflow = load_repo_workflow(REPO_ROOT / ".kaji" / "wf" / "official" / relative_path)
        validate_workflow(workflow)
        baseline = workflow.find_step("baseline")
        assert baseline is not None
        assert baseline.skill == "kaji-baseline-precheck"
        assert baseline.agent is None
        assert baseline.timeout == 1800
        assert baseline.on == {"PASS": "implement", "ABORT": "end"}
        assert workflow.find_step("review-design").on["PASS"] == "baseline"  # type: ignore[union-attr]
        assert workflow.find_step("verify-design").on["PASS"] == "baseline"  # type: ignore[union-attr]


@pytest.mark.large
@pytest.mark.large_local
def test_entrypoint_measure_compare_and_post_implementation_reuse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = _init_baseline_repo(tmp_path)
    verdict_path = tmp_path / "verdict.yaml"
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))

    assert baseline_precheck.main([]) == 0
    artifact_path = project / ".kaji-artifacts" / "baseline" / "baseline.json"
    artifact = load_artifact(artifact_path)
    assert artifact.status == "clean"
    assert artifact.measured_commit == _git_run(project, "rev-parse", "HEAD")
    assert yaml.safe_load(verdict_path.read_text(encoding="utf-8"))["status"] == "PASS"
    capsys.readouterr()

    (project / "tests" / "test_value.py").write_text(
        "def test_value():\n    assert False\n",
        encoding="utf-8",
    )
    assert baseline_precheck.main(["--compare"]) == 0
    compare_stdout = capsys.readouterr().out.splitlines()
    assert len(compare_stdout) == 1
    comparison = json.loads(compare_stdout[0])
    assert comparison["verdict"] == "regression"
    assert comparison["regressions"] == [
        "tests/test_value.py::test_value | FAILED | AssertionError"
    ]

    _git_run(project, "add", "tests/test_value.py")
    _git_run(project, "commit", "-m", "feat: introduce implementation change")
    original_text = artifact_path.read_text(encoding="utf-8")
    assert baseline_precheck.main([]) == 0
    assert artifact_path.read_text(encoding="utf-8") == original_text
    reused_verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert reused_verdict["status"] == "PASS"
    assert "reused=true" in reused_verdict["evidence"]

    artifact_path.unlink()
    assert baseline_precheck.main([]) == 0
    unrecoverable = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert unrecoverable["status"] == "ABORT"
    assert unrecoverable["reason"] == "baseline_unrecoverable_post_implement"


@pytest.mark.large
@pytest.mark.large_local
@pytest.mark.parametrize(
    ("failure_count", "expected_status", "expected_verdict"),
    [(1, "known_failures", "PASS"), (11, "blocked", "ABORT")],
)
def test_entrypoint_classifies_non_clean_baseline_and_posts_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_count: int,
    expected_status: str,
    expected_verdict: str,
) -> None:
    project = _init_baseline_repo(tmp_path, failure_count=failure_count)
    verdict_path = tmp_path / "verdict.yaml"
    posted: list[BaselineArtifact] = []
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))
    monkeypatch.setattr(
        baseline_precheck,
        "_post_comment",
        lambda _worktree, _issue_id, artifact, _default_branch: posted.append(artifact),
    )

    assert baseline_precheck.main([]) == 0
    artifact = load_artifact(project / ".kaji-artifacts" / "baseline" / "baseline.json")
    assert artifact.status == expected_status
    assert len(artifact.failures) == failure_count
    assert posted == [artifact]
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == expected_verdict


@pytest.mark.large
@pytest.mark.large_local
def test_entrypoint_maps_pytest_launch_failure_to_invalid_abort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _init_baseline_repo(tmp_path)
    verdict_path = tmp_path / "verdict.yaml"
    original_run = subprocess.run

    def launch_spy(command: list[str], *args: object, **kwargs: object) -> object:
        if command[0] == str(project / ".venv" / "bin" / "python"):
            raise OSError("pytest executable unavailable")
        return original_run(command, *args, **kwargs)

    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))
    monkeypatch.setattr(baseline_precheck.subprocess, "run", launch_spy)
    monkeypatch.setattr(baseline_precheck, "_post_comment", lambda *_: None)

    assert baseline_precheck.main([]) == 0
    artifact = load_artifact(project / ".kaji-artifacts" / "baseline" / "baseline.json")
    assert artifact.status == "invalid"
    assert artifact.pytest_exit_code == 127
    assert artifact.stop_reason == "report_missing_or_invalid"
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == "ABORT"


@pytest.mark.medium
def test_non_clean_github_comment_uses_provider_boundary_spy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GitHubProvider(repo="owner/repo", repo_root=tmp_path)
    calls: list[tuple[str, ...]] = []

    def gh_spy(*args: str, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(
            args,
            0,
            stdout="https://github.example/comment/1\n",
            stderr="",
        )

    monkeypatch.setattr(baseline_precheck, "_resolve_run_config", lambda *_: object())
    monkeypatch.setattr(baseline_precheck, "_assert_provider_matches_run", lambda _: None)
    monkeypatch.setattr(baseline_precheck, "get_provider", lambda _: provider)
    monkeypatch.setattr(provider, "_run_gh", gh_spy)
    artifact = _artifact(failures=[_failure()])

    baseline_precheck._post_comment(tmp_path, "346", artifact, "main")

    assert len(calls) == 1
    assert calls[0][:6] == ("issue", "comment", "346", "--repo", "owner/repo", "--body")
    body = calls[0][6]
    assert body.startswith("## Baseline Check result\n")
    assert "`known_failures`" in body
    assert artifact.measured_commit in body


@pytest.mark.large
@pytest.mark.large_local
def test_compare_detects_stale_baseline_after_history_rewrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = _init_baseline_repo(tmp_path)
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.delenv("KAJI_VERDICT_PATH", raising=False)
    assert baseline_precheck.main([]) == 0
    capsys.readouterr()

    (project / "README.md").write_text("history rewrite\n", encoding="utf-8")
    _git_run(project, "add", "README.md")
    _git_run(project, "commit", "--amend", "--no-edit")
    assert baseline_precheck.main(["--compare"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"verdict": "stale_baseline", "regressions": []}


@pytest.mark.medium
def test_measure_refuses_dirty_worktree_without_writing_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _init_baseline_repo(tmp_path)
    (project / "dirty.txt").write_text("dirty\n", encoding="utf-8")
    verdict_path = tmp_path / "verdict.yaml"
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))
    assert baseline_precheck.main([]) == 0
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == "ABORT"
    assert verdict["reason"] == "dirty_worktree"
    assert not (project / ".kaji-artifacts" / "baseline" / "baseline.json").exists()


def _commit_design_dir_config(project: Path, design_dir: str) -> None:
    """Commit a tracked config with ``design_dir`` and rebase ``main`` onto it."""
    (project / ".kaji").mkdir()
    (project / ".kaji" / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n'
        f'design_dir = "{design_dir}"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/repo"\n',
        encoding="utf-8",
    )
    _git_run(project, "add", ".kaji")
    _git_run(project, "commit", "-m", "chore: add kaji config")
    # the config commit itself is a non-design commit; keep it out of origin/main..HEAD
    _git_run(project, "branch", "-f", "main", "HEAD")
    _git_run(project, "update-ref", "refs/remotes/origin/main", "HEAD")


def _commit_design_doc(project: Path, design_dir: str) -> None:
    doc = project / design_dir / "issue-397-x.md"
    doc.parent.mkdir(parents=True)
    doc.write_text("# design\n", encoding="utf-8")
    _git_run(project, "add", design_dir)
    _git_run(project, "commit", "-m", "docs: add design")


@pytest.mark.medium
@pytest.mark.parametrize(
    ("configured", "design_dir"),
    [(None, "draft/design"), ("designs/issues", "designs/issues")],
)
def test_design_only_commit_is_not_implementation_commit(
    tmp_path: Path, configured: str | None, design_dir: str
) -> None:
    """設計書のみの commit は effective design_dir 配下なら実装 commit と見なさない（#397）。"""
    project = _init_baseline_repo(tmp_path)
    if configured is not None:
        _commit_design_dir_config(project, configured)
    _commit_design_doc(project, design_dir)
    assert baseline_precheck._has_implementation_commit(project, "origin/main") is False


@pytest.mark.medium
def test_legacy_design_commit_is_implementation_commit_when_design_dir_configured(
    tmp_path: Path,
) -> None:
    project = _init_baseline_repo(tmp_path)
    _commit_design_dir_config(project, "designs/issues")
    _commit_design_doc(project, "draft/design")
    assert baseline_precheck._has_implementation_commit(project, "origin/main") is True


def _write_overlay_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Build a main worktree whose gitignored overlay overrides the tracked github repo."""
    main_repo = tmp_path / "main"
    (main_repo / ".kaji").mkdir(parents=True)
    _git_run(main_repo, "init", "-b", "main")
    _git_run(main_repo, "config", "user.email", "baseline@example.invalid")
    _git_run(main_repo, "config", "user.name", "Baseline Test")
    (main_repo / ".kaji" / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/repo"\n',
        encoding="utf-8",
    )
    # gitignored overlay: `git worktree add` never copies it into a feature worktree.
    (main_repo / ".kaji" / "config.local.toml").write_text(
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/overlay"\n',
        encoding="utf-8",
    )
    (main_repo / ".gitignore").write_text(".kaji/config.local.toml\n", encoding="utf-8")
    _git_run(main_repo, "add", ".")
    _git_run(main_repo, "commit", "-m", "chore: seed config")
    feature_worktree = tmp_path / "feature"
    _git_run(main_repo, "worktree", "add", "-b", "feat/overlay", str(feature_worktree))
    return main_repo, feature_worktree


@pytest.mark.medium
def test_run_config_resolves_main_worktree_overlay_from_feature_worktree(
    tmp_path: Path,
) -> None:
    main_repo, feature_worktree = _write_overlay_repo(tmp_path)
    assert not (feature_worktree / ".kaji" / "config.local.toml").exists()

    config = baseline_precheck._resolve_run_config(feature_worktree, "main")

    assert config.repo_root == main_repo.resolve()
    assert config.provider is not None
    # Discovering from the feature worktree would silently resolve the tracked repo and
    # post baseline evidence to the wrong repository.
    assert config.provider.type == "github"
    assert config.provider.github.repo == "owner/overlay"


@pytest.mark.medium
def test_run_config_falls_back_to_worktree_when_main_is_unresolvable(
    outside_project_tmp_path: Path,
) -> None:
    standalone = outside_project_tmp_path / "standalone"
    (standalone / ".kaji").mkdir(parents=True)
    (standalone / ".kaji" / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/repo"\n',
        encoding="utf-8",
    )

    config = baseline_precheck._resolve_run_config(standalone, "main")

    assert config.repo_root == standalone.resolve()
    assert config.provider is not None
    assert config.provider.type == "github"


@pytest.mark.medium
def test_post_comment_fails_loud_when_provider_diverges_from_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main_repo, feature_worktree = _write_overlay_repo(tmp_path)
    (main_repo / ".kaji" / "config.local.toml").unlink()
    # A stale runner selection (e.g. the removed 'local' provider) must not be
    # silently replaced by the discovered github provider.
    monkeypatch.setenv("KAJI_PROVIDER_TYPE", "local")
    posted: list[object] = []
    monkeypatch.setattr(
        baseline_precheck,
        "get_provider",
        lambda _: posted.append("provider built"),
    )

    with pytest.raises(ValueError, match="provider mismatch"):
        baseline_precheck._post_comment(
            feature_worktree,
            "1",
            _artifact(failures=[_failure()]),
            "main",
        )

    assert posted == []


@pytest.mark.large
@pytest.mark.large_local
def test_pytest_plugin_preserves_nodeids_phases_and_exception_types(tmp_path: Path) -> None:
    project = tmp_path / "project"
    tests_dir = project / "tests"
    tests_dir.mkdir(parents=True)
    (project / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n',
        encoding="utf-8",
    )
    (tests_dir / "test_cases.py").write_text(
        """import pytest

@pytest.mark.parametrize("value", [pytest.param(1, id='quoted[\"value\"]')])
def test_bare_assert(value):
    assert value == 2

class TestSetup:
    def setup_method(self):
        raise TypeError("setup failed")

    def test_method(self):
        pass

@pytest.fixture
def teardown_failure():
    yield
    raise RuntimeError("teardown failed")

def test_teardown_error(teardown_failure):
    pass

def test_chained_exception():
    try:
        raise ValueError("inner")
    except ValueError as error:
        raise RuntimeError("outer") from error
""",
        encoding="utf-8",
    )
    (tests_dir / "test_collection_error.py").write_text(
        "import module_that_does_not_exist\n",
        encoding="utf-8",
    )
    report_path = project / "report.json"
    env = os.environ.copy()
    env["KAJI_BASELINE_REPORT_PATH"] = str(report_path)
    current_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(REPO_ROOT) + (
        os.pathsep + current_pythonpath if current_pythonpath else ""
    )
    result = subprocess.run(
        [
            str(REPO_ROOT / ".venv" / "bin" / "python"),
            "-m",
            "pytest",
            "-p",
            "kaji_harness.pytest_baseline_plugin",
            "-n",
            "0",
            "-q",
            "tests/test_cases.py",
        ],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert report_path.exists(), result.stdout + result.stderr
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    failures = {
        (entry["nodeid"], entry["kind"], entry["error_type"]) for entry in payload["failures"]
    }
    assert (
        'tests/test_cases.py::test_bare_assert[quoted["value"]]',
        "FAILED",
        "AssertionError",
    ) in failures
    assert ("tests/test_cases.py::TestSetup::test_method", "ERROR", "TypeError") in failures
    assert (
        "tests/test_cases.py::test_teardown_error",
        "ERROR",
        "RuntimeError",
    ) in failures
    assert (
        "tests/test_cases.py::test_chained_exception",
        "FAILED",
        "RuntimeError",
    ) in failures
    collection_report_path = project / "collection-report.json"
    env["KAJI_BASELINE_REPORT_PATH"] = str(collection_report_path)
    collection_result = subprocess.run(
        [
            str(REPO_ROOT / ".venv" / "bin" / "python"),
            "-m",
            "pytest",
            "-p",
            "kaji_harness.pytest_baseline_plugin",
            "-n",
            "0",
            "-q",
            "tests/test_collection_error.py",
        ],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert collection_result.returncode != 0
    collection_payload = json.loads(collection_report_path.read_text(encoding="utf-8"))
    collection = [
        (entry["nodeid"], entry["kind"], entry["error_type"])
        for entry in collection_payload["failures"]
    ]
    assert collection == [("tests/test_collection_error.py", "ERROR", "ModuleNotFoundError")]


@pytest.mark.medium
def test_outside_commit_on_remote_base_is_not_implementation_commit(tmp_path: Path) -> None:
    """ローカル main が古くても、remote 側で入った commit を実装 commit と数えない（#549）。"""
    project = _init_baseline_repo(tmp_path)
    # kaji の外で remote の main に実行時ファイルの変更が入り、feature branch はその先端から作られた
    _git_run(project, "switch", "-q", "--detach", "main")
    (project / "outside.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git_run(project, "add", "outside.py")
    _git_run(project, "commit", "-m", "feat: change merged outside kaji")
    _git_run(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git_run(project, "switch", "-q", "-C", "feat/346", "origin/main")
    _commit_design_doc(project, "draft/design")

    assert _git_run(project, "rev-list", "--count", "main..origin/main") == "1"
    assert baseline_precheck._has_implementation_commit(project, "origin/main") is False


class _PytestReached(Exception):
    """baseline 計測（pytest 起動）まで進んだことを示す sentinel。"""


@pytest.mark.medium
def test_measure_with_stale_local_main_proceeds_to_first_measurement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ローカル main が古くても初回 baseline を計測に進め、post-implement ABORT にしない（#549）。"""
    project = _init_baseline_repo(tmp_path)
    _git_run(project, "switch", "-q", "--detach", "main")
    (project / "outside.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git_run(project, "add", "outside.py")
    _git_run(project, "commit", "-m", "feat: change merged outside kaji")
    _git_run(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git_run(project, "switch", "-q", "-C", "feat/346", "origin/main")
    _commit_design_doc(project, "draft/design")
    verdict_path = tmp_path / "verdict.yaml"
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))

    def reached(*_args: object) -> int:
        raise _PytestReached

    monkeypatch.setattr(baseline_precheck, "_run_pytest", reached)

    with pytest.raises(_PytestReached):
        baseline_precheck.main([])
    assert not verdict_path.exists()


@pytest.mark.medium
def test_measure_aborts_when_remote_base_ref_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """基点 ref が解決できなければ初回扱いで計測せず、理由付きの ABORT を出す（#549）。"""
    project = _init_baseline_repo(tmp_path)
    _git_run(project, "update-ref", "-d", "refs/remotes/origin/main")
    verdict_path = tmp_path / "verdict.yaml"
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))
    monkeypatch.setattr(
        baseline_precheck,
        "_run_pytest",
        lambda *_: pytest.fail("pytest must not run when the base ref is missing"),
    )

    assert baseline_precheck.main([]) == 0
    verdict = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert verdict["status"] == "ABORT"
    assert verdict["reason"] == "baseline_base_ref_unresolvable"
    assert "origin/main" in verdict["evidence"]
    assert "git fetch origin main" in verdict["suggestion"]
    assert not (project / ".kaji-artifacts" / "baseline" / "baseline.json").exists()


# ---------------------------------------------------------------------------
# 有効な baseline の再利用（#761）
# ---------------------------------------------------------------------------


def _artifact_with_status(status: str, measured_commit: str = "a" * 40) -> BaselineArtifact:
    """Build a valid artifact of the given status."""
    if status == "invalid":
        return baseline_precheck._build_invalid_artifact(
            issue_id="346",
            branch="feat/346",
            measured_commit=measured_commit,
            exit_code=127,
            stop_reason="report_missing_or_invalid",
        )
    if status == "not_applicable":
        return baseline_precheck._build_not_applicable_artifact(
            issue_id="346",
            branch="feat/346",
            measured_commit=measured_commit,
            reason="no_pytest_config",
        )
    failure_count = {"clean": 0, "known_failures": 1, "blocked": 11}[status]
    failures = [_failure(nodeid=f"tests/test_x.py::test_{i}") for i in range(failure_count)]
    artifact = _artifact(failures=failures).model_copy(update={"measured_commit": measured_commit})
    assert artifact.status == status
    return artifact


@pytest.mark.small
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("clean", "PASS"),
        ("known_failures", "PASS"),
        ("not_applicable", "PASS"),
        ("blocked", "ABORT"),
        ("invalid", "ABORT"),
    ],
)
def test_verdict_status_of_each_baseline_status(status: str, expected: str) -> None:
    assert baseline_precheck._verdict_fields(_artifact_with_status(status))["status"] == expected


class _MeasureHarness:
    """Real git repo with a design commit; only pytest and the Issue comment are replaced."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.project = _init_baseline_repo(tmp_path)
        self.base_commit = _git_run(self.project, "rev-parse", "HEAD")
        self.artifact_path = self.project / ".kaji-artifacts" / "baseline" / "baseline.json"
        self.posted: list[BaselineArtifact] = []
        self._verdict_path = tmp_path / "verdict.yaml"
        _commit_design_doc(self.project, "draft/design")
        monkeypatch.setenv("KAJI_WORKTREE_DIR", str(self.project))
        monkeypatch.setenv("KAJI_ISSUE_ID", "346")
        monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
        monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
        monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
        monkeypatch.setenv("KAJI_VERDICT_PATH", str(self._verdict_path))

        def reached(*_args: object) -> int:
            raise _PytestReached

        monkeypatch.setattr(baseline_precheck, "_run_pytest", reached)
        monkeypatch.setattr(
            baseline_precheck,
            "_post_comment",
            lambda _worktree, _issue_id, artifact, _default_branch: self.posted.append(artifact),
        )

    def save(self, status: str) -> BaselineArtifact:
        """Store an artifact measured on the commit before the design commit."""
        artifact = _artifact_with_status(status, self.base_commit)
        save_artifact(self.artifact_path, artifact)
        return artifact

    def save_unusable(self, kind: str) -> None:
        """Store a baseline that must not be reused."""
        if kind == "unreadable":
            self.artifact_path.mkdir(parents=True)  # read_text は OSError になる
            return
        self.save("clean")
        if kind == "malformed":
            self.artifact_path.write_text("{", encoding="utf-8")
            return
        if kind.startswith("commit_id_"):
            payload = json.loads(self.artifact_path.read_text(encoding="utf-8"))
            payload["measured_commit"] = {
                "commit_id_with_nul": "abc\0def",
                "commit_id_too_long": "a" * 200_000,  # 1 引数の上限を超え、git を起動できない
                "commit_id_is_ref_name": "HEAD",  # 祖先と判定されるが、測定した commit を示さない
            }[kind]
            self.artifact_path.write_text(json.dumps(payload), encoding="utf-8")
            return
        measured_commit = "0" * 40
        if kind == "not_ancestor":
            tree = _git_run(self.project, "rev-parse", "HEAD^{tree}")
            measured_commit = _git_run(self.project, "commit-tree", tree, "-m", "unrelated")
        save_artifact(self.artifact_path, _artifact_with_status("clean", measured_commit))

    def leave_uncommitted_change(self) -> None:
        (self.project / "leftover.py").write_text("VALUE = 1\n", encoding="utf-8")

    def commit_implementation(self) -> None:
        (self.project / "feature.py").write_text("VALUE = 1\n", encoding="utf-8")
        _git_run(self.project, "add", "feature.py")
        _git_run(self.project, "commit", "-m", "feat: implement")

    def run(self) -> dict[str, str]:
        """Run measure mode and return the published verdict."""
        assert baseline_precheck.main([]) == 0
        verdict = yaml.safe_load(self._verdict_path.read_text(encoding="utf-8"))
        assert isinstance(verdict, dict)
        return verdict


@pytest.fixture
def measure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _MeasureHarness:
    return _MeasureHarness(tmp_path, monkeypatch)


UNUSABLE_BASELINES = (
    "malformed",
    "commit_id_with_nul",
    "commit_id_too_long",
    "commit_id_is_ref_name",
    "not_ancestor",
    "unknown_commit",
    "unreadable",
)


@pytest.mark.medium
@pytest.mark.parametrize("status", ["clean", "known_failures", "not_applicable"])
@pytest.mark.parametrize("uncommitted", [True, False], ids=["uncommitted", "no-uncommitted"])
def test_measure_reuses_valid_baseline_before_implementation_commit(
    measure: _MeasureHarness, status: str, uncommitted: bool
) -> None:
    """有効な結果があれば、未 commit の変更の有無に関係なく測り直さない（#761）。"""
    artifact = measure.save(status)
    original = measure.artifact_path.read_bytes()
    if uncommitted:
        measure.leave_uncommitted_change()

    verdict = measure.run()

    assert verdict["status"] == "PASS"
    assert "reused=true" in verdict["evidence"]
    assert measure.artifact_path.read_bytes() == original
    assert measure.posted == ([] if status == "clean" else [artifact])


@pytest.mark.medium
def test_measure_reuses_valid_baseline_when_remote_base_ref_is_missing(
    measure: _MeasureHarness,
) -> None:
    measure.save("clean")
    _git_run(measure.project, "update-ref", "-d", "refs/remotes/origin/main")

    verdict = measure.run()

    assert verdict["status"] == "PASS"
    assert "reused=true" in verdict["evidence"]


@pytest.mark.medium
@pytest.mark.parametrize("status", ["blocked", "invalid"])
def test_measure_retries_failed_baseline_only_before_implementation(
    measure: _MeasureHarness, status: str
) -> None:
    """``blocked`` / ``invalid`` は、実装 commit がなければ測り直せる（#761）。"""
    artifact = measure.save(status)
    with pytest.raises(_PytestReached):
        measure.run()

    measure.leave_uncommitted_change()
    assert measure.run()["reason"] == "dirty_worktree"
    assert measure.posted == []

    measure.commit_implementation()
    verdict = measure.run()
    assert verdict["status"] == "ABORT"
    assert verdict["reason"] == f"deterministic baseline classification: {status}"
    assert "reused=true" in verdict["evidence"]
    assert measure.posted == [artifact]


@pytest.mark.medium
@pytest.mark.parametrize("kind", UNUSABLE_BASELINES)
def test_measure_does_not_reuse_unusable_baseline(measure: _MeasureHarness, kind: str) -> None:
    """有効でない結果は、実装 commit の前なら測り直し、後なら止まる（#761）。"""
    measure.save_unusable(kind)
    with pytest.raises(_PytestReached):
        measure.run()

    measure.leave_uncommitted_change()
    assert measure.run()["reason"] == "dirty_worktree"

    measure.commit_implementation()
    verdict = measure.run()
    assert verdict["status"] == "ABORT"
    assert verdict["reason"] == "baseline_unrecoverable_post_implement"
    assert verdict["evidence"] == (
        "artifact measured_commit is not an ancestor of current HEAD"
        if kind in ("not_ancestor", "unknown_commit")
        else "implementation commit exists and no valid baseline artifact can be reused"
    )


@pytest.mark.large
@pytest.mark.large_local
def test_entrypoint_reuses_baseline_after_design_fix_with_uncommitted_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #761 の再現手順を、実際の pytest で測った結果を使って通す。"""
    project = _init_baseline_repo(tmp_path)
    # 1 回目の pytest が残す __pycache__ で dirty にならないようにする
    (project / ".gitignore").write_text(".kaji-artifacts/\n__pycache__/\n", encoding="utf-8")
    _git_run(project, "commit", "-am", "chore: ignore bytecode")
    _git_run(project, "update-ref", "refs/remotes/origin/main", "HEAD")
    verdict_path = tmp_path / "verdict.yaml"
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(project))
    monkeypatch.setenv("KAJI_ISSUE_ID", "346")
    monkeypatch.setenv("KAJI_BRANCH_NAME", "feat/346")
    monkeypatch.setenv("KAJI_DEFAULT_BRANCH", "main")
    monkeypatch.setenv("KAJI_GIT_REMOTE", "origin")
    monkeypatch.setenv("KAJI_VERDICT_PATH", str(verdict_path))

    assert baseline_precheck.main([]) == 0
    first = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert first["status"] == "PASS"
    assert "reused=false" in first["evidence"]
    assert _git_run(project, "status", "--porcelain") == ""
    artifact_path = project / ".kaji-artifacts" / "baseline" / "baseline.json"
    original = artifact_path.read_bytes()

    _commit_design_doc(project, "draft/design")
    (project / "leftover.py").write_text("VALUE = 1\n", encoding="utf-8")
    assert baseline_precheck.main([]) == 0

    second = yaml.safe_load(verdict_path.read_text(encoding="utf-8"))
    assert second["status"] == "PASS", second["reason"]
    assert "reused=true" in second["evidence"]
    assert artifact_path.read_bytes() == original
