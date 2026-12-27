"""Tests for the recovery-related CLI surface (Issue #288).

Small: ``kaji run`` の新 flag parsing / ``_apply_execution_overrides`` の precedence。
Medium: ``[execution] failure_triage`` / ``auto_recover`` の config validation、
``cmd_run`` 終端での handler 起動と exit code 不変、``kaji recover`` の入口検証。
"""

from __future__ import annotations

import json
import subprocess as _sp
from pathlib import Path
from unittest.mock import patch

import pytest

from kaji_harness.commands.exit_codes import (
    EXIT_DEFINITION_ERROR,
    EXIT_INVALID_INPUT,
    EXIT_OK,
    EXIT_RUNTIME_ERROR,
)
from kaji_harness.commands.main import main
from kaji_harness.commands.parser import create_parser
from kaji_harness.commands.run import _apply_execution_overrides
from kaji_harness.config import ExecutionConfig, IncidentConfig, KajiConfig, PathsConfig
from kaji_harness.errors import ConfigLoadError, StepTimeoutError
from kaji_harness.providers.base import Comment
from kaji_harness.providers.github import GitHubProvider
from kaji_harness.recovery.handler import RecoveryHandler
from kaji_harness.recovery.models import RECOVERY_FILE

pytestmark = pytest.mark.usefixtures("stub_github_issue")


@pytest.fixture(autouse=True)
def _offline_github(monkeypatch: pytest.MonkeyPatch) -> None:
    """runner / triage が触る GitHubProvider の gh 呼び出しを決定的 stub にする（#448）。"""
    monkeypatch.setattr(GitHubProvider, "has_open_pull_request", lambda self, branch: False)
    monkeypatch.setattr(
        GitHubProvider,
        "comment_issue",
        lambda self, issue_id, body: Comment(
            author="",
            body=body,
            created_at="",
            ref=f"https://github.com/owner/name/issues/{issue_id}#issuecomment-1",
        ),
    )
    monkeypatch.setattr(GitHubProvider, "list_issue_comments_all", lambda self, issue_id: [])
    monkeypatch.setattr(GitHubProvider, "search_issues_all", lambda self, **kwargs: [])


_ISSUE = "99"


def _parse(argv: list[str]):
    return create_parser().parse_args(["run", "wf.yaml", "1", *argv])


def _config(*, failure_triage: bool = True, auto_recover: bool = False) -> KajiConfig:
    return KajiConfig(
        repo_root=Path("/repo"),
        paths=PathsConfig(artifacts_dir=".kaji-artifacts", skill_dir=".claude/skills"),
        execution=ExecutionConfig(
            default_timeout=1800,
            failure_triage=failure_triage,
            auto_recover=auto_recover,
        ),
    )


# ============================================================
# Small: flag parsing / override precedence
# ============================================================


@pytest.mark.small
class TestRecoveryFlagParsing:
    def test_defaults_are_none(self) -> None:
        args = _parse([])
        assert args.failure_triage is None
        assert args.auto_recover is None
        assert args.recovery_root is None
        assert args.recovery_parent is None

    def test_triage_flags_are_three_state(self) -> None:
        assert _parse(["--failure-triage"]).failure_triage is True
        assert _parse(["--no-failure-triage"]).failure_triage is False

    def test_auto_recover_flags_are_three_state(self) -> None:
        assert _parse(["--auto-recover"]).auto_recover is True
        assert _parse(["--no-auto-recover"]).auto_recover is False

    def test_triage_flags_are_mutually_exclusive(self) -> None:
        with pytest.raises(SystemExit):
            _parse(["--failure-triage", "--no-failure-triage"])

    def test_chain_flags_are_parsed(self) -> None:
        args = _parse(["--recovery-root", "r1", "--recovery-parent", "p1"])
        assert args.recovery_root == "r1"
        assert args.recovery_parent == "p1"


@pytest.mark.small
class TestRecoveryOverridePrecedence:
    def test_cli_flag_overrides_config(self) -> None:
        merged = _apply_execution_overrides(
            _config(failure_triage=True, auto_recover=False), _parse(["--auto-recover"])
        )
        assert merged.execution.auto_recover is True
        merged = _apply_execution_overrides(
            _config(failure_triage=True, auto_recover=False), _parse(["--no-failure-triage"])
        )
        assert merged.execution.failure_triage is False

    def test_unspecified_flags_keep_config_values(self) -> None:
        args = _parse([])
        merged = _apply_execution_overrides(_config(failure_triage=True, auto_recover=True), args)
        assert merged.execution.failure_triage is True
        assert merged.execution.auto_recover is True

    def test_config_level_triage_off_also_disables_auto_recover(self) -> None:
        args = _parse([])
        merged = _apply_execution_overrides(_config(failure_triage=False, auto_recover=True), args)
        assert merged.execution.auto_recover is False

    def test_auto_recover_is_disabled_when_triage_disabled(self) -> None:
        args = _parse(["--no-failure-triage", "--auto-recover"])
        merged = _apply_execution_overrides(_config(), args)
        assert merged.execution.failure_triage is False
        # triage 無効時は auto_recover を有効にできない（handler 自体が起動しないため）。
        assert merged.execution.auto_recover is False


# ============================================================
# Medium: config validation
# ============================================================


def _write_config(tmp_path: Path, execution_extra: str = "") -> Path:
    kaji = tmp_path / ".kaji"
    kaji.mkdir(parents=True, exist_ok=True)
    path = kaji / "config.toml"
    path.write_text(
        '[paths]\nskill_dir = ".claude/skills"\nartifacts_dir = ".kaji-artifacts"\n\n'
        f"[execution]\ndefault_timeout = 1800\n{execution_extra}\n"
        '[provider]\ntype = "github"\n\n'
        '[provider.github]\nrepo = "owner/name"\n'
    )
    return path


@pytest.mark.medium
class TestRecoveryConfig:
    def test_defaults(self, tmp_path: Path) -> None:
        config = KajiConfig._load(_write_config(tmp_path))
        assert config.execution.failure_triage is True
        assert config.execution.auto_recover is False

    def test_values_are_read(self, tmp_path: Path) -> None:
        config = KajiConfig._load(
            _write_config(tmp_path, "failure_triage = false\nauto_recover = true\n")
        )
        assert config.execution.failure_triage is False
        assert config.execution.auto_recover is True

    @pytest.mark.parametrize("key", ["failure_triage", "auto_recover"])
    def test_non_bool_rejected(self, tmp_path: Path, key: str) -> None:
        with pytest.raises(ConfigLoadError, match=f"execution.{key} must be a boolean"):
            KajiConfig._load(_write_config(tmp_path, f'{key} = "yes"\n'))

    def test_overlay_overrides_tracked_value(self, tmp_path: Path) -> None:
        path = _write_config(tmp_path)
        (tmp_path / ".kaji" / "config.local.toml").write_text("[execution]\nauto_recover = true\n")
        assert KajiConfig._load(path).execution.auto_recover is True


# ============================================================
# Medium: cmd_run 終端 / kaji recover
# ============================================================


def _repo(tmp_path: Path, execution_extra: str = "") -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _sp.run(["git", "init", "-q", "--initial-branch=main", str(repo)], check=True)
    _write_config(repo, execution_extra)
    (repo / "wf.yaml").write_text(
        "name: single\ndescription: d\nrequires_provider: any\nexecution_policy: auto\n\n"
        "steps:\n"
        "  - id: implement\n"
        "    skill: kaji-issue-implement\n"
        "    agent: claude\n    model: test-model\n    effort: medium\n"
        "    on:\n"
        "      PASS: end\n"
        "      ABORT: end\n"
    )
    skill_dir = repo / ".claude" / "skills" / "kaji-issue-implement"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# kaji-issue-implement\n", encoding="utf-8")
    # safety gate（worktree 実在 + branch 一致）を満たすため、repo 自身を worktree として
    # state に焼き込む。これを省くと triage が常に worktree_unavailable で止まる。
    state_dir = repo / ".kaji-artifacts" / _ISSUE
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "session-state.json").write_text(
        json.dumps(
            {
                "issue_number": _ISSUE,
                "sessions": {},
                "step_history": [],
                "cycle_counts": {},
                "last_completed_step": None,
                "last_transition_verdict": None,
                "worktree_dir": str(repo),
                "branch_name": "main",
            }
        ),
        encoding="utf-8",
    )
    return repo


def _run_dir(repo: Path) -> Path:
    runs = repo / ".kaji-artifacts" / _ISSUE / "runs"
    return sorted(p for p in runs.iterdir() if p.is_dir())[-1]


@pytest.mark.medium
class TestCmdRunTriage:
    def test_triage_runs_on_failure_and_keeps_exit_code(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _repo(tmp_path)
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            rc = main(["run", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])

        assert rc == EXIT_RUNTIME_ERROR
        err = capsys.readouterr().err
        assert "--- failure triage ---" in err
        assert (_run_dir(repo) / RECOVERY_FILE).exists()

    def test_no_failure_triage_flag_skips_handler(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _repo(tmp_path)
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            rc = main(
                [
                    "run",
                    str(repo / "wf.yaml"),
                    "99",
                    "--workdir",
                    str(repo),
                    "--no-failure-triage",
                ]
            )

        assert rc == EXIT_RUNTIME_ERROR
        assert "--- failure triage ---" not in capsys.readouterr().err
        assert not (_run_dir(repo) / RECOVERY_FILE).exists()

    def test_run_dir_absent_failure_skips_handler(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _repo(tmp_path)
        rc = main(["run", str(repo / "wf.yaml"), "99", "--from", "ghost", "--workdir", str(repo)])
        assert rc == EXIT_DEFINITION_ERROR
        assert "--- failure triage ---" not in capsys.readouterr().err

    def test_successful_run_does_not_trigger_triage(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from kaji_harness.models import CLIResult, CostInfo

        repo = _repo(tmp_path)
        verdict = "---VERDICT---\nstatus: PASS\nreason: r\nevidence: e\nsuggestion: s\n---END_VERDICT---\n"
        result = CLIResult(full_output=verdict, session_id="s", cost=CostInfo(usd=0.0), exit_code=0)
        with (
            patch("kaji_harness.runner.execute_cli", return_value=result),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            rc = main(["run", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])

        assert rc == EXIT_OK
        assert "--- failure triage ---" not in capsys.readouterr().err
        assert not (_run_dir(repo) / RECOVERY_FILE).exists()

    def test_recovery_parent_without_root_is_definition_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _repo(tmp_path)
        rc = main(
            [
                "run",
                str(repo / "wf.yaml"),
                "99",
                "--workdir",
                str(repo),
                "--recovery-parent",
                "260710110000",
            ]
        )
        assert rc == EXIT_DEFINITION_ERROR
        assert "--recovery-parent requires --recovery-root" in capsys.readouterr().err


@pytest.mark.medium
class TestCmdRecover:
    def _failed_run(self, repo: Path) -> Path:
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            main(
                [
                    "run",
                    str(repo / "wf.yaml"),
                    "99",
                    "--workdir",
                    str(repo),
                    "--no-failure-triage",
                ]
            )
        return _run_dir(repo)

    def test_recover_uses_latest_run_when_run_id_omitted(self, tmp_path: Path) -> None:
        repo = _repo(tmp_path)
        run_dir = self._failed_run(repo)

        rc = main(["recover", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])

        assert rc == EXIT_OK
        decision = json.loads((run_dir / RECOVERY_FILE).read_text(encoding="utf-8"))
        assert decision["classification"]["cause"] == "dispatch_failure"
        assert decision["decision"] == "comment_only"

    def test_recover_with_explicit_run_id(self, tmp_path: Path) -> None:
        repo = _repo(tmp_path)
        run_dir = self._failed_run(repo)

        rc = main(
            [
                "recover",
                str(repo / "wf.yaml"),
                "99",
                "--run-id",
                run_dir.name,
                "--workdir",
                str(repo),
            ]
        )
        assert rc == EXIT_OK

    def test_recover_rejects_unknown_run_id(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _repo(tmp_path)
        self._failed_run(repo)
        rc = main(
            ["recover", str(repo / "wf.yaml"), "99", "--run-id", "999", "--workdir", str(repo)]
        )
        assert rc == EXIT_INVALID_INPUT
        assert "run dir not found" in capsys.readouterr().err

    def test_recover_rejects_in_progress_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _repo(tmp_path)
        runs = repo / ".kaji-artifacts" / _ISSUE / "runs"
        runs.mkdir(parents=True)
        (runs / "260710120000").mkdir()
        (runs / "260710120000" / "run.log").write_text(
            json.dumps({"event": "workflow_start", "issue": _ISSUE, "workflow": "s"}) + "\n"
        )
        rc = main(["recover", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])
        assert rc == EXIT_INVALID_INPUT
        assert "still in progress" in capsys.readouterr().err

    def test_recover_rejects_missing_runs_dir(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo = _repo(tmp_path)
        rc = main(["recover", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])
        assert rc == EXIT_INVALID_INPUT
        assert "no runs found" in capsys.readouterr().err

    def test_recover_records_absolute_workflow_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """相対 workflow path は絶対化して記録する。

        child run は ``--workdir`` を cwd として起動するため、相対のまま渡すと
        invocation cwd と ``--workdir`` が異なる場合に workflow を解決できない。
        """
        repo = _repo(tmp_path)
        run_dir = self._failed_run(repo)
        monkeypatch.chdir(tmp_path)

        rc = main(["recover", "repo/wf.yaml", "99", "--workdir", str(repo)])

        assert rc == EXIT_OK
        decision = json.loads((run_dir / RECOVERY_FILE).read_text(encoding="utf-8"))
        assert decision["workflow_path"] == str(repo / "wf.yaml")
        assert str(repo / "wf.yaml") in decision["resume_command"]

    @pytest.mark.parametrize(
        ("replacement", "expected"),
        [
            ("PASS: missing", "transitions to unknown step 'missing'"),
            ("skill: missing-skill", "missing-skill/SKILL.md not found"),
        ],
    )
    def test_recover_rejects_l2_and_l3_invalid_workflows(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        replacement: str,
        expected: str,
    ) -> None:
        repo = _repo(tmp_path)
        run_dir = self._failed_run(repo)
        workflow = repo / "invalid.yaml"
        source = (repo / "wf.yaml").read_text(encoding="utf-8")
        if replacement.startswith("PASS"):
            source = source.replace("PASS: end", replacement)
        else:
            source = source.replace("skill: kaji-issue-implement", replacement)
        workflow.write_text(source, encoding="utf-8")

        rc = main(["recover", str(workflow), "99", "--workdir", str(repo)])

        assert rc == EXIT_DEFINITION_ERROR
        assert expected in capsys.readouterr().err
        assert not (run_dir / RECOVERY_FILE).exists()

    def test_recover_rejects_removed_inject_verdict_key(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """stale 'inject_verdict' キーは L1 parse で migration error になり、recover を
        止める（#383）。CLI 経路は EXIT_DEFINITION_ERROR + RECOVERY_FILE 未生成が観測境界（G4-cli）。"""
        repo = _repo(tmp_path)
        run_dir = self._failed_run(repo)
        workflow = repo / "wf-inject.yaml"
        workflow.write_text(
            (repo / "wf.yaml")
            .read_text()
            .replace(
                "    agent: claude\n    model: test-model\n    effort: medium\n    on:\n",
                "    agent: claude\n    model: test-model\n    effort: medium\n    inject_verdict: true\n    on:\n",
            ),
            encoding="utf-8",
        )

        rc = main(["recover", str(workflow), "99", "--workdir", str(repo)])

        assert rc == EXIT_DEFINITION_ERROR
        assert "inject_verdict" in capsys.readouterr().err
        assert not (run_dir / RECOVERY_FILE).exists()


# ============================================================
# Medium: [incident] 設定の配線（Issue #434）
# ============================================================

_INCIDENT_TOML = (
    "\n[incident]\n"
    'kind_label = "ops:incident"\n'
    'initial_status_label = "ops:investigating"\n'
    'transient_label = "ops:transient"\n'
    'labels_guide_path = "docs/ops/guide.md"\n'
)


def _append_incident_config(repo: Path) -> IncidentConfig:
    config_path = repo / ".kaji" / "config.toml"
    config_path.write_text(config_path.read_text() + _INCIDENT_TOML)
    return KajiConfig.discover(repo).incident


@pytest.mark.medium
class TestIncidentConfigWiring:
    def test_run_failure_triage_passes_config_incident_to_handler(self, tmp_path: Path) -> None:
        repo = _repo(tmp_path)
        expected = _append_incident_config(repo)
        assert expected.kind_label == "ops:incident"
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch("kaji_harness.commands.run.RecoveryHandler", wraps=RecoveryHandler) as handler,
        ):
            rc = main(["run", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])

        assert rc == EXIT_RUNTIME_ERROR
        handler.assert_called_once()
        assert handler.call_args.kwargs["incident"] == expected

    def test_run_failure_triage_uses_default_incident_when_unconfigured(
        self, tmp_path: Path
    ) -> None:
        repo = _repo(tmp_path)
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch("kaji_harness.commands.run.RecoveryHandler", wraps=RecoveryHandler) as handler,
        ):
            main(["run", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])

        assert handler.call_args.kwargs["incident"] == IncidentConfig()

    def test_recover_passes_config_incident_to_handler(self, tmp_path: Path) -> None:
        repo = _repo(tmp_path)
        expected = _append_incident_config(repo)
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            main(
                ["run", str(repo / "wf.yaml"), "99", "--workdir", str(repo), "--no-failure-triage"]
            )

        with patch(
            "kaji_harness.commands.recover.RecoveryHandler", wraps=RecoveryHandler
        ) as handler:
            rc = main(["recover", str(repo / "wf.yaml"), "99", "--workdir", str(repo)])

        assert rc == EXIT_OK
        handler.assert_called_once()
        assert handler.call_args.kwargs["incident"] == expected


# ============================================================
# Issue #540: launch record / process.json（生存記録）の書き込み規則
# ============================================================


@pytest.mark.medium
class TestRunLaunchRecords:
    def _artifacts(self, repo: Path) -> Path:
        return repo / ".kaji-artifacts"

    def test_launch_record_failure_exits_3_before_issue_resolution(self, tmp_path: Path) -> None:
        repo = _repo(tmp_path)
        with (
            patch(
                "kaji_harness.commands.run.write_launch_record",
                side_effect=OSError("read-only file system"),
            ),
            patch("kaji_harness.runner.WorkflowRunner._resolve_run_issue_context") as resolve,
        ):
            rc = main(["run", str(repo / "wf.yaml"), _ISSUE, "--workdir", str(repo)])
        assert rc == EXIT_RUNTIME_ERROR
        resolve.assert_not_called()
        assert not (self._artifacts(repo) / _ISSUE / "runs").exists()

    def test_issue_is_alive_and_launching_during_issue_resolution(self, tmp_path: Path) -> None:
        from kaji_harness.runner import WorkflowRunner
        from kaji_harness.runstate.facts import collect_issue_facts

        repo = _repo(tmp_path)
        observed: list[tuple[bool | None, bool | None, object]] = []
        original = WorkflowRunner._resolve_run_issue_context

        def _observe(self: WorkflowRunner) -> object:
            facts = collect_issue_facts(self.artifacts_dir, _ISSUE)
            observed.append((facts.any_run_alive, facts.launching, facts.latest_run))
            return original(self)

        with (
            patch.object(WorkflowRunner, "_resolve_run_issue_context", _observe),
            patch(
                "kaji_harness.runner.execute_cli",
                return_value=_cli_result_pass(),
            ),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            rc = main(["run", str(repo / "wf.yaml"), _ISSUE, "--workdir", str(repo)])
        assert rc == EXIT_OK
        assert observed == [(True, True, None)]
        # 正常終了で launch record は削除され、run dir には process.json が残る
        launches = self._artifacts(repo) / _ISSUE / "launches"
        assert list(launches.glob("*.json")) == []
        run_dirs = sorted((self._artifacts(repo) / _ISSUE / "runs").iterdir())
        assert (run_dirs[-1] / "process.json").is_file()

    def test_process_json_failure_keeps_run_alive_via_launch_record(self, tmp_path: Path) -> None:
        from kaji_harness.runstate.facts import collect_issue_facts

        repo = _repo(tmp_path)
        observed: list[tuple[bool | None, bool | None]] = []

        def _dispatch(*_args: object, **_kwargs: object) -> object:
            facts = collect_issue_facts(self._artifacts(repo), _ISSUE)
            observed.append((facts.any_run_alive, facts.launching))
            return _cli_result_pass()

        with (
            patch("kaji_harness.runner.write_process_record", side_effect=OSError("no space")),
            patch("kaji_harness.runner.execute_cli", side_effect=_dispatch),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            rc = main(["run", str(repo / "wf.yaml"), _ISSUE, "--workdir", str(repo)])
        assert rc == EXIT_OK
        assert observed == [(True, False)]
        run_dirs = sorted((self._artifacts(repo) / _ISSUE / "runs").iterdir())
        assert not (run_dirs[-1] / "process.json").exists()
        # 記録なしの終了済み run は run.log の COMPLETE で finished_by_log
        after = collect_issue_facts(self._artifacts(repo), _ISSUE)
        assert after.latest_run is not None
        assert after.latest_run.liveness.basis == "finished_by_log"

    def test_recovery_trigger_requires_root(self, tmp_path: Path) -> None:
        repo = _repo(tmp_path)
        rc = main(
            [
                "run",
                str(repo / "wf.yaml"),
                _ISSUE,
                "--workdir",
                str(repo),
                "--recovery-trigger",
                "retry_failed_step",
            ]
        )
        assert rc == EXIT_DEFINITION_ERROR


def _cli_result_pass() -> object:
    from kaji_harness.models import CLIResult

    return CLIResult(
        full_output="---VERDICT---\nstatus: PASS\nreason: ok\nevidence: ok\n---END_VERDICT---\n",
        stderr="",
    )
