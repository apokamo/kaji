"""Tests for ``WorkflowRunner._resolve_pr_context_safe`` and prompt-injection
provider neutrality (Issue ``local-pc5090-7``).

The runner is exercised in two slices:

1. ``_resolve_pr_context_safe`` — verifies the helper catches
   ``GitHubProviderError`` and ``PullRequestTargetError`` only and re-raises
   everything else (implementation bugs / signal interrupts) as required by
   ``docs/reference/python/error-handling.md`` § 基本原則 1.
2. Provider-neutrality grep — ensures ``kaji_harness/prompt.py`` and
   ``kaji_harness/runner.py`` do not branch on ``provider.type == "gitlab"`` /
   ``"github"`` (Issue 完了条件「skill のプロンプト注入経路に
   provider-type 分岐が入っていない」).
"""

from __future__ import annotations

import io
import json
import re
from contextlib import redirect_stderr
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from kaji_harness.config import (
    ExecutionConfig,
    GitHubProviderConfig,
    KajiConfig,
    PathsConfig,
    ProviderConfig,
)
from kaji_harness.errors import IssueContextResolutionError
from kaji_harness.models import CLIResult, CostInfo, Step, Verdict, Workflow
from kaji_harness.providers import IssueContext, PRContext, PullRequest
from kaji_harness.providers.github import GitHubProvider, GitHubProviderError
from kaji_harness.runner import WorkflowRunner
from tests.gh_helpers import HangingGh


@pytest.fixture
def runner(tmp_path: Path) -> WorkflowRunner:
    workflow = Workflow(
        name="test",
        description="test",
        execution_policy="sequential",
        steps=[],
        cycles=[],
    )
    return WorkflowRunner(
        workflow=workflow,
        issue_number="1",
        project_root=tmp_path,
        artifacts_dir=tmp_path / "artifacts",
        config=KajiConfig(
            repo_root=tmp_path,
            paths=PathsConfig(skill_dir=".claude/skills", artifacts_dir=".kaji/artifacts"),
            execution=ExecutionConfig(default_timeout=1800),
        ),
    )


CONTEXT = IssueContext(
    issue_id="1",
    issue_ref="#1",
    issue_input="1",
    slug="t",
    branch_prefix="fix",
    branch_name="fix/1",
    worktree_dir="/w/kaji-fix-1",
    design_path="draft/design/issue-1-t.md",
    provider_type="github",
)


@pytest.mark.medium
class TestResolvePrContextSafe:
    """``_resolve_pr_context_safe`` の警告と、例外の吸収範囲（Issue local-pc5090-7 / #816）。"""

    @staticmethod
    def _provider(**changes: object) -> MagicMock:
        provider = MagicMock()
        provider.has_open_pull_request.return_value = True
        provider.view_issue.return_value.body = (
            "> [!NOTE]\n> **Worktree**: `../kaji-fix-1`\n> **Branch**: `fix/1`\n\n本文"
        )
        provider.list_branch_pull_requests.return_value = [
            PullRequest(
                42, "https://github.com/owner/name/pull/42", "OPEN", "fix/1", "a" * 40, False
            )
        ]
        provider.configure_mock(**changes)
        return provider

    def test_returns_the_decided_pr(
        self, runner: WorkflowRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        provider = self._provider()
        result = runner._resolve_pr_context_safe(provider, CONTEXT)
        assert result == PRContext(pr_id="42", pr_ref="gh:42")
        provider.has_open_pull_request.assert_called_once_with("fix/1")
        assert capsys.readouterr().err == ""

    def test_without_an_open_pr_neither_reads_the_note_nor_warns(
        self, runner: WorkflowRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """PR を作る前の工程。NOTE がまだない時点でも警告を出さない。"""
        provider = self._provider(**{"has_open_pull_request.return_value": False})
        assert runner._resolve_pr_context_safe(provider, CONTEXT) is None
        provider.view_issue.assert_not_called()
        assert capsys.readouterr().err == ""

    @pytest.mark.parametrize(
        ("changes", "expected"),
        [
            ({"has_open_pull_request.side_effect": GitHubProviderError("API down")}, "API down"),
            ({"view_issue.side_effect": GitHubProviderError("API down")}, "API down"),
            ({"view_issue.return_value.body": "本文"}, "the NOTE of the Issue body"),
            ({"list_branch_pull_requests.return_value": []}, "cannot decide which pull request"),
        ],
        ids=["first-lookup", "later-lookup", "note", "undecided"],
    )
    def test_failed_lookup_and_undecided_pr_are_warnings(
        self,
        runner: WorkflowRunner,
        capsys: pytest.CaptureFixture[str],
        changes: dict[str, object],
        expected: str,
    ) -> None:
        assert runner._resolve_pr_context_safe(self._provider(**changes), CONTEXT) is None
        stderr = capsys.readouterr().err
        assert "WARNING" in stderr
        assert "fix/1" in stderr
        assert expected in stderr

    @pytest.mark.parametrize("error", [AttributeError, TypeError, KeyboardInterrupt])
    def test_other_exceptions_are_not_caught(
        self, runner: WorkflowRunner, error: type[BaseException]
    ) -> None:
        """Implementation bugs must surface, not be swallowed."""
        provider = self._provider(**{"has_open_pull_request.side_effect": error("bug")})
        with pytest.raises(error):
            runner._resolve_pr_context_safe(provider, CONTEXT)


def _respond_before_steps(args: list[str]) -> str:
    if args[:2] == ["issue", "view"]:
        labels = [{"name": "type:bug"}]
        body = "> [!NOTE]\n> **Worktree**: `../kaji-fix-1`\n> **Branch**: `fix/1`\n"
        return json.dumps({"number": 1, "title": "t", "body": body, "labels": labels})
    assert args[:2] == ["pr", "list"], args
    pull_request = {
        "number": 42,
        "url": "https://github.com/owner/name/pull/42",
        "state": "OPEN",
        "headRefName": "fix/1",
        "headRefOid": "a" * 40,
        "isCrossRepository": False,
    }
    return json.dumps([pull_request])


@pytest.mark.small
class TestGhHangsBeforeSteps:
    """Issue #783: 工程が始まる前の取得で ``gh`` が返らなくても、``kaji run`` は止まらない。"""

    @pytest.fixture
    def github_runner(self, runner: WorkflowRunner) -> WorkflowRunner:
        runner.config = replace(
            runner.config,
            provider=ProviderConfig(type="github", github=GitHubProviderConfig(repo="owner/name")),
        )
        return runner

    @staticmethod
    def _gh(monkeypatch: pytest.MonkeyPatch, hang: dict[str, int]) -> HangingGh:
        gh = HangingGh(_respond_before_steps, hang)
        monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr("subprocess.run", gh)
        return gh

    def test_issue_is_read_again_after_one_hang(
        self, github_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh = self._gh(monkeypatch, {"issue view": 1})
        assert github_runner._resolve_issue_context().branch_name == "fix/1"
        assert gh.count("issue view") == 2

    def test_issue_fails_after_two_hangs(
        self, github_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh = self._gh(monkeypatch, {"issue view": 5})
        with pytest.raises(IssueContextResolutionError, match="gh issue view"):
            github_runner._resolve_issue_context()
        assert gh.count("issue view") == 2

    def test_pull_request_is_searched_again_after_one_hang(
        self, github_runner: WorkflowRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        gh = self._gh(monkeypatch, {"pr list": 1})
        provider = GitHubProvider(repo="owner/name", repo_root=tmp_path)
        assert github_runner._resolve_pr_context_safe(provider, CONTEXT) == PRContext(
            pr_id="42", pr_ref="gh:42"
        )
        # 有無の確認を 1 回やり直し、その後で候補を読む
        assert gh.count("--state open") == 2
        assert gh.count("--state all") == 1

    def test_pull_request_is_skipped_with_a_warning_after_two_hangs(
        self,
        github_runner: WorkflowRunner,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self._gh(monkeypatch, {"pr list": 5})
        provider = GitHubProvider(repo="owner/name", repo_root=tmp_path)
        assert github_runner._resolve_pr_context_safe(provider, CONTEXT) is None
        err = capsys.readouterr().err
        assert "WARNING" in err and "'gh pr list' did not finish within 60 seconds" in err


def _make_verdict_output(status: str = "PASS") -> str:
    suggestion = "fix it" if status in ("ABORT", "BACK") else ""
    return (
        "Some output text.\n\n"
        "---VERDICT---\n"
        f"status: {status}\n"
        'reason: "ok"\n'
        'evidence: "test"\n'
        f'suggestion: "{suggestion}"\n'
        "---END_VERDICT---\n"
    )


def _make_cli_result(status: str = "PASS") -> CLIResult:
    return CLIResult(
        full_output=_make_verdict_output(status),
        session_id="sess-001",
        cost=CostInfo(usd=0.0),
        stderr="",
    )


def _one_step_workflow() -> Workflow:
    return Workflow(
        name="one-step",
        description="single step",
        execution_policy="auto",
        steps=[
            Step(
                id="implement",
                skill="impl-skill",
                agent="claude",
                on={"PASS": "end", "ABORT": "end"},
            ),
        ],
    )


def _bootstrap_github_runner(tmp_path: Path) -> WorkflowRunner:
    """``provider.type=github`` で 1-step workflow を回せる WorkflowRunner を構築する。

    Phase 3-e 以降は ``WorkflowRunner.run()`` 前に IssueContext 解決が走る
    ため、呼び出し側で ``stub_github_issue`` fixture により ``view_issue`` を
    gh 不要の決定的 Issue に置き換えておく。
    """
    import subprocess as _sp

    # main worktree resolution requires a git repo.
    _sp.run(["git", "init", "-q", "--initial-branch=main", str(tmp_path)], check=True)
    kaji_dir = tmp_path / ".kaji"
    kaji_dir.mkdir(parents=True, exist_ok=True)
    config_file = kaji_dir / "config.toml"
    config_file.write_text(
        "[paths]\n"
        'skill_dir = ".claude/skills"\n'
        'artifacts_dir = ".kaji/artifacts"\n\n'
        "[execution]\n"
        "default_timeout = 1800\n\n"
        "[provider]\n"
        'type = "github"\n\n'
        "[provider.github]\n"
        'repo = "owner/name"\n'
    )
    config = KajiConfig._load(config_file)

    return WorkflowRunner(
        workflow=_one_step_workflow(),
        issue_number=1,
        project_root=tmp_path,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        config=config,
    )


@pytest.mark.medium
@pytest.mark.usefixtures("stub_github_issue")
class TestRunnerPromptInjectionRoundTrip:
    """Issue 完了条件: ``WorkflowRunner.run()`` 経由で prompt に
    ``pr_id`` / ``pr_ref`` が自動注入されることの round-trip 検証。

    ``has_open_pull_request`` と ``resolve_open_pull_request`` を patch することで、
    PR が決まった経路を再現する（注入経路は provider 中立: 完了条件 4 で grep 検証済）。
    """

    def test_pr_context_present_injects_pr_id_and_pr_ref_into_prompt(self, tmp_path: Path) -> None:
        runner = _bootstrap_github_runner(tmp_path)
        captured: dict[str, str] = {}

        def fake_execute_cli(**kwargs: object) -> CLIResult:
            captured["prompt"] = str(kwargs["prompt"])
            return _make_cli_result("PASS")

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=fake_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch.object(GitHubProvider, "has_open_pull_request", return_value=True),
            patch(
                "kaji_harness.runner.resolve_open_pull_request",
                return_value=PullRequest(42, "url", "OPEN", "fix/1", "a" * 40, False),
            ),
        ):
            runner.run()

        prompt = captured["prompt"]
        assert "- pr_id: 42" in prompt
        assert "- pr_ref: gh:42" in prompt

    def test_pr_context_none_omits_pr_variables_from_prompt(self, tmp_path: Path) -> None:
        runner = _bootstrap_github_runner(tmp_path)
        captured: dict[str, str] = {}

        def fake_execute_cli(**kwargs: object) -> CLIResult:
            captured["prompt"] = str(kwargs["prompt"])
            return _make_cli_result("PASS")

        # 明示的に patch して「開いた PR がない」のケースを意図として固定する。
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=fake_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch.object(GitHubProvider, "has_open_pull_request", return_value=False),
        ):
            runner.run()

        prompt = captured["prompt"]
        assert "- pr_id:" not in prompt
        assert "- pr_ref:" not in prompt
        # IssueContext 由来の他の変数は注入され続けることを併せて確認する
        # （pr_* 不在 = 注入経路全体が壊れた、という誤検出を防ぐ）。
        assert "- issue_id: 1" in prompt

    def test_github_provider_error_warns_and_continues_without_pr_variables(
        self, tmp_path: Path
    ) -> None:
        """``GitHubProviderError`` raise 時、workflow は止まらず prompt から
        ``pr_*`` を除外する（``_resolve_pr_context_safe`` の WARN + None 経路）。
        """
        runner = _bootstrap_github_runner(tmp_path)
        captured: dict[str, str] = {}

        def fake_execute_cli(**kwargs: object) -> CLIResult:
            captured["prompt"] = str(kwargs["prompt"])
            return _make_cli_result("PASS")

        buf = io.StringIO()
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=fake_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch.object(
                GitHubProvider,
                "has_open_pull_request",
                side_effect=GitHubProviderError("API down"),
            ),
            redirect_stderr(buf),
        ):
            state = runner.run()

        assert "- pr_id:" not in captured["prompt"]
        assert "WARNING" in buf.getvalue()
        assert "API down" in buf.getvalue()
        # workflow は止まっていない（1 step 完了している）
        assert state.last_completed_step == "implement"
        assert isinstance(state.last_transition_verdict, Verdict)
        assert state.last_transition_verdict.status == "PASS"


@pytest.mark.small
class TestProviderNeutralInjectionPath:
    """注入経路に provider-type 分岐が入っていないことを diff レベルで担保する。

    GitLab forge 撤去後も、注入経路に ``provider.type == "github"`` /
    ``"gitlab"`` 比較や ``isinstance(..., GitHubProvider)`` 分岐が入って
    いないことを保証する。`kaji_harness/` 配下に GitLab 言及が残っていない
    こと自体は § 再計測 で機械検証されるため、本テストは「分岐の不在」を
    焦点とする。
    """

    @pytest.fixture
    def kaji_root(self) -> Path:
        # tests/ -> repo root
        return Path(__file__).resolve().parent.parent

    @pytest.mark.parametrize("module", ["prompt.py", "runner.py"])
    def test_no_provider_type_branching(self, kaji_root: Path, module: str) -> None:
        path = kaji_root / "kaji_harness" / module
        source = path.read_text(encoding="utf-8")
        # 禁止パターン: provider.type / provider_type の "github" / "gitlab" 文字列比較
        forbidden = [
            r'provider\.type\s*==\s*["\']gitlab["\']',
            r'provider\.type\s*==\s*["\']github["\']',
            r'provider_type\s*==\s*["\']gitlab["\']',
            r'provider_type\s*==\s*["\']github["\']',
            r"isinstance\([^)]*GitLabProvider\)",
            r"isinstance\([^)]*GitHubProvider\)",
        ]
        for pattern in forbidden:
            assert not re.search(pattern, source), (
                f"{module} contains provider-type branching: {pattern!r}"
            )
