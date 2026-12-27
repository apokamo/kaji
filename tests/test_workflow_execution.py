"""Medium tests: Workflow execution with mock CLI.

Tests the full workflow execution loop using mock CLI processes.
Verifies state transitions, retry cycles, abort handling, --from resume,
--step single execution, MissingResumeSessionError, and run log terminal state.
"""

import json
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from kaji_harness.config import KajiConfig
from kaji_harness.console_log import configure_console_logging
from kaji_harness.errors import (
    MissingResumeSessionError,
    SessionAgentMismatchError,
    WorkflowValidationError,
)
from kaji_harness.models import CLIResult, CostInfo, CycleDefinition, Step, Workflow
from kaji_harness.profiles import ProfileSelection, apply_profile, parse_profiles
from kaji_harness.providers.github import GitHubProvider
from kaji_harness.runner import WorkflowRunner
from kaji_harness.state import SessionState

pytestmark = pytest.mark.usefixtures("stub_github_issue")


@pytest.fixture(autouse=True)
def _no_pr_context(monkeypatch: pytest.MonkeyPatch) -> None:
    """``gh pr list`` を呼ばせず PR 未作成扱いにする。"""
    monkeypatch.setattr(GitHubProvider, "has_open_pull_request", lambda self, branch: False)


def _make_verdict_output(status: str, reason: str = "ok", evidence: str = "test") -> str:
    """Create output text containing a verdict block."""
    suggestion = "fix it" if status in ("ABORT", "BACK") else ""
    return f"""Some output text here.

---VERDICT---
status: {status}
reason: "{reason}"
evidence: "{evidence}"
suggestion: "{suggestion}"
---END_VERDICT---
"""


def _make_cli_result(status: str, session_id: str = "sess-001", reason: str = "ok") -> CLIResult:
    """Create a CLIResult with a verdict block in the output."""
    return CLIResult(
        full_output=_make_verdict_output(status, reason=reason),
        session_id=session_id,
        cost=CostInfo(usd=0.01),
        stderr="",
    )


def _simple_workflow() -> Workflow:
    """Create a minimal 2-step workflow: design → review."""
    return Workflow(
        name="test-workflow",
        description="Test",
        execution_policy="auto",
        steps=[
            Step(
                id="design",
                skill="kaji-issue-design",
                agent="claude",
                on={"PASS": "review", "ABORT": "end"},
            ),
            Step(
                id="review",
                skill="issue-review",
                agent="codex",
                on={"PASS": "end", "ABORT": "end"},
            ),
        ],
    )


def _dead_step_workflow() -> Workflow:
    """Create a workflow whose second step is outside the canonical graph."""
    return Workflow(
        name="dead-step-workflow",
        description="Test canonical graph validation",
        execution_policy="auto",
        steps=[
            Step(id="root", exec=["true"], on={"PASS": "end"}),
            Step(id="orphan", exec=["true"], on={"PASS": "end"}),
        ],
    )


def _cycle_workflow() -> Workflow:
    """Create a workflow with a review cycle (review → fix → verify → ...)."""
    return Workflow(
        name="cycle-test",
        description="Test with cycle",
        execution_policy="auto",
        steps=[
            Step(
                id="implement",
                skill="kaji-issue-implement",
                agent="claude",
                on={"PASS": "review", "ABORT": "end"},
            ),
            Step(
                id="review",
                skill="issue-review",
                agent="codex",
                on={"PASS": "end", "RETRY": "fix", "ABORT": "end"},
            ),
            Step(
                id="fix",
                skill="issue-fix",
                agent="claude",
                resume="implement",
                on={"PASS": "verify", "ABORT": "end"},
            ),
            Step(
                id="verify",
                skill="issue-verify",
                agent="codex",
                on={"PASS": "end", "RETRY": "fix"},
            ),
        ],
        cycles=[
            CycleDefinition(
                name="code-review",
                entry="review",
                loop=["fix", "verify"],
                max_iterations=3,
                on_exhaust="ABORT",
            ),
        ],
    )


def _make_config(tmp_path: Path) -> KajiConfig:
    """Create a minimal KajiConfig for use in tests."""
    import subprocess as _sp

    kaji_dir = tmp_path / ".kaji"
    kaji_dir.mkdir(exist_ok=True)
    config_file = kaji_dir / "config.toml"
    if not config_file.exists():
        config_file.write_text(
            '[paths]\nskill_dir = ".claude/skills"\nartifacts_dir = ".kaji/artifacts"\n\n[execution]\ndefault_timeout = 1800\n\n[provider]\ntype = "github"\n\n[provider.github]\nrepo = "owner/name"\n'
        )
    # main worktree resolution requires a git repo.
    if not (tmp_path / ".git").exists():
        _sp.run(["git", "init", "-q", "--initial-branch=main", str(tmp_path)], check=True)
    return KajiConfig._load(config_file)


def _make_runner(
    tmp_path: Path,
    workflow: Workflow,
    issue: int = 99,
    config: KajiConfig | None = None,
    **kwargs: object,
) -> WorkflowRunner:
    """Create a WorkflowRunner with project_root and artifacts_dir."""
    if config is None:
        config = _make_config(tmp_path)
    return WorkflowRunner(
        workflow=workflow,
        issue_number=issue,
        project_root=tmp_path,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        config=config,
        **kwargs,  # type: ignore[arg-type]
    )


@pytest.mark.medium
class TestWorkflowExecution:
    """Full workflow execution with mocked CLI."""

    def test_simple_workflow_pass_through(self, tmp_path: Path) -> None:
        """Two-step workflow with PASS → PASS completes successfully."""
        workflow = _simple_workflow()
        results = [
            _make_cli_result("PASS", session_id="sess-design"),
            _make_cli_result("PASS", session_id="sess-review"),
        ]
        call_count = 0

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            nonlocal call_count
            r = results[call_count]
            call_count += 1
            return r

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow)
            state = runner.run()

        assert state.last_completed_step == "review"
        assert len(state.step_history) == 2
        assert state.step_history[0].step_id == "design"
        assert state.step_history[1].step_id == "review"

    def test_workflow_abort_stops_early(self, tmp_path: Path) -> None:
        """Workflow stops when a step returns ABORT."""
        workflow = _simple_workflow()

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            return _make_cli_result("ABORT")

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow)
            state = runner.run()

        assert state.last_completed_step == "design"
        assert len(state.step_history) == 1

    def test_cycle_retry_and_pass(self, tmp_path: Path) -> None:
        """Review cycle: implement → review(RETRY) → fix → verify(PASS)."""
        workflow = _cycle_workflow()
        results = [
            _make_cli_result("PASS", session_id="sess-impl"),  # implement
            _make_cli_result("RETRY", session_id="sess-review"),  # review → RETRY
            _make_cli_result("PASS", session_id="sess-fix"),  # fix
            _make_cli_result("PASS", session_id="sess-verify"),  # verify → PASS (exit)
        ]
        call_count = 0

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            nonlocal call_count
            r = results[call_count]
            call_count += 1
            return r

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow)
            state = runner.run()

        assert state.last_completed_step == "verify"
        assert len(state.step_history) == 4

    def test_from_step_resumes_workflow(self, tmp_path: Path) -> None:
        """--from skips earlier steps and starts from specified step."""
        workflow = _simple_workflow()

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            return _make_cli_result("PASS", session_id="sess-review")

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow, from_step="review")
            state = runner.run()

        # Only review was executed (design was skipped)
        assert len(state.step_history) == 1
        assert state.step_history[0].step_id == "review"

    def test_single_step_executes_only_one(self, tmp_path: Path) -> None:
        """--step executes only the specified step, no transitions."""
        workflow = _simple_workflow()

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            return _make_cli_result("PASS", session_id="sess-design")

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow, single_step="design")
            state = runner.run()

        assert len(state.step_history) == 1
        assert state.step_history[0].step_id == "design"

    def test_unknown_from_step_raises_error(self, tmp_path: Path) -> None:
        """--from with non-existent step raises WorkflowValidationError."""
        workflow = _simple_workflow()

        with patch("kaji_harness.runner.validate_skill_exists"):
            with pytest.raises(WorkflowValidationError):
                runner = _make_runner(tmp_path, workflow, from_step="nonexistent")
                runner.run()

    def test_unknown_single_step_raises_error(self, tmp_path: Path) -> None:
        """--step with non-existent step raises WorkflowValidationError."""
        workflow = _simple_workflow()

        with patch("kaji_harness.runner.validate_skill_exists"):
            with pytest.raises(WorkflowValidationError):
                runner = _make_runner(tmp_path, workflow, single_step="nonexistent")
                runner.run()

    @pytest.mark.parametrize(
        "start_option",
        [{"from_step": "orphan"}, {"single_step": "orphan"}],
        ids=["from", "step"],
    )
    def test_dead_step_start_is_rejected_before_resolution_and_dispatch(
        self, tmp_path: Path, start_option: dict[str, str]
    ) -> None:
        """A partial-run option cannot turn an unreachable step into another root."""
        workflow = _dead_step_workflow()

        with (
            patch("kaji_harness.runner.execute_exec") as execute_exec_mock,
            patch.object(WorkflowRunner, "_resolve_start_step") as resolve_start_step_mock,
            pytest.raises(WorkflowValidationError, match="orphan.*not reachable"),
        ):
            runner = _make_runner(tmp_path, workflow, **start_option)
            runner.run()

        resolve_start_step_mock.assert_not_called()
        execute_exec_mock.assert_not_called()

    def test_resume_without_session_id_raises_error(self, tmp_path: Path) -> None:
        """Resume step without prior session_id raises MissingResumeSessionError."""
        workflow = _cycle_workflow()
        # implement PASS → review RETRY → fix (needs resume from implement but no session)
        results = [
            _make_cli_result("PASS", session_id=None),  # implement - no session_id!
            _make_cli_result("RETRY"),  # review
        ]
        call_count = 0

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            nonlocal call_count
            r = results[call_count]
            call_count += 1
            return r

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow)
            with pytest.raises(MissingResumeSessionError):
                runner.run()


@pytest.mark.medium
class TestWorkflowSessionManagement:
    """Session ID tracking across workflow steps."""

    def test_session_ids_saved_per_step(self, tmp_path: Path) -> None:
        """Each step's session_id is saved in state."""
        workflow = _simple_workflow()
        results = [
            _make_cli_result("PASS", session_id="sess-1"),
            _make_cli_result("PASS", session_id="sess-2"),
        ]
        call_count = 0

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            nonlocal call_count
            r = results[call_count]
            call_count += 1
            return r

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow)
            state = runner.run()

        assert state.sessions.get("design") == "sess-1"
        assert state.sessions.get("review") == "sess-2"


@pytest.mark.medium
class TestWorkflowEndLogging:
    """Verify run.log terminal state reflects actual workflow outcome."""

    def test_abort_workflow_logs_abort_status(self, tmp_path: Path) -> None:
        """Workflow ending via ABORT logs status=ABORT in workflow_end."""
        workflow = _simple_workflow()
        logged_calls: list[dict] = []

        def capture_workflow_end(status: str, cycle_counts: dict, **kwargs: object) -> None:
            logged_calls.append({"status": status, **kwargs})

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            return _make_cli_result("ABORT")

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch(
                "kaji_harness.logger.RunLogger.log_workflow_end",
                side_effect=capture_workflow_end,
            ),
        ):
            runner = _make_runner(tmp_path, workflow)
            runner.run()

        assert len(logged_calls) == 1
        assert logged_calls[0]["status"] == "ABORT"

    def test_pass_workflow_logs_complete_status(self, tmp_path: Path) -> None:
        """Workflow ending via PASS logs status=COMPLETE in workflow_end."""
        workflow = _simple_workflow()
        logged_calls: list[dict] = []

        def capture_workflow_end(status: str, cycle_counts: dict, **kwargs: object) -> None:
            logged_calls.append({"status": status, **kwargs})

        results = [
            _make_cli_result("PASS", session_id="sess-1"),
            _make_cli_result("PASS", session_id="sess-2"),
        ]
        call_count = 0

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            nonlocal call_count
            r = results[call_count]
            call_count += 1
            return r

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch(
                "kaji_harness.logger.RunLogger.log_workflow_end",
                side_effect=capture_workflow_end,
            ),
        ):
            runner = _make_runner(tmp_path, workflow)
            runner.run()

        assert len(logged_calls) == 1
        assert logged_calls[0]["status"] == "COMPLETE"

    def test_exception_logs_error_status(self, tmp_path: Path) -> None:
        """Exception during workflow logs status=ERROR with error message."""
        workflow = _simple_workflow()
        logged_calls: list[dict] = []

        def capture_workflow_end(status: str, cycle_counts: dict, **kwargs: object) -> None:
            logged_calls.append({"status": status, **kwargs})

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            raise RuntimeError("test failure")

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
            patch(
                "kaji_harness.logger.RunLogger.log_workflow_end",
                side_effect=capture_workflow_end,
            ),
        ):
            runner = _make_runner(tmp_path, workflow)
            with pytest.raises(RuntimeError):
                runner.run()

        assert len(logged_calls) == 1
        assert logged_calls[0]["status"] == "ERROR"
        assert "RuntimeError" in logged_calls[0]["error"]


@pytest.mark.medium
class TestConsoleProgress:
    """Issue #235: 起動コンソール向け console progress（kaji.* logging）の検証。"""

    def test_progress_lines_routed_to_stdout(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        workflow = _simple_workflow()
        results = [
            _make_cli_result("PASS", session_id="sess-1"),
            _make_cli_result("PASS", session_id="sess-2"),
        ]
        call_count = 0

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            nonlocal call_count
            r = results[call_count]
            call_count += 1
            return r

        configure_console_logging(logging.INFO)
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow)
            runner.run()
        out = capsys.readouterr().out

        assert "[kaji] workflow start: test-workflow" in out
        assert "step start: design attempt-001 dispatch=agent agent=claude" in out
        assert "verdict detected: design source=" in out
        assert "step end: design status=PASS" in out and "next=review" in out
        assert "step end: review status=PASS" in out and "next=end" in out
        assert "workflow end: status=COMPLETE" in out

    def test_run_log_jsonl_unchanged_by_console_progress(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """console progress を有効化しても run.log の JSONL イベント列は不変。"""
        import json as _json

        workflow = _simple_workflow()
        results = [
            _make_cli_result("PASS", session_id="sess-1"),
            _make_cli_result("PASS", session_id="sess-2"),
        ]
        call_count = 0

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            nonlocal call_count
            r = results[call_count]
            call_count += 1
            return r

        configure_console_logging(logging.INFO)
        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(tmp_path, workflow)
            runner.run()

        run_logs = list((tmp_path / ".kaji-artifacts").rglob("run.log"))
        assert run_logs, "run.log not found"
        events = [
            _json.loads(line)["event"]
            for line in run_logs[0].read_text().splitlines()
            if line.strip()
        ]
        # console progress 行は run.log（JSONL 機械可読ログ）に混入しない。
        assert "workflow_start" in events
        assert "workflow_end" in events
        for ev in events:
            assert not ev.startswith("[kaji]")


@pytest.mark.medium
class TestSessionAgentCompatibility:
    """Resume stops before dispatch when the session's origin agent differs (Issue #612)."""

    def _seed(self, tmp_path: Path, agent: str | None) -> None:
        state = SessionState(issue_number="99", artifacts_dir=tmp_path / ".kaji-artifacts")
        state.save_session_id("implement", "old-session", agent)

    def _run_fix(self, tmp_path: Path) -> MagicMock:
        cli = MagicMock(return_value=_make_cli_result("PASS"))
        with (
            patch("kaji_harness.runner.execute_cli", cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(
                tmp_path,
                _cycle_workflow(),
                from_step="fix",
                profile_selection=ProfileSelection("codex-only", "cli"),
            )
            with pytest.raises(SessionAgentMismatchError) as exc_info:
                runner.run()
        self.error = exc_info.value
        return cli

    def test_different_origin_agent_stops_before_dispatch(self, tmp_path: Path) -> None:
        self._seed(tmp_path, "codex")
        cli = self._run_fix(tmp_path)
        cli.assert_not_called()
        assert self.error.recorded_agent == "codex"
        assert self.error.agent == "claude"
        assert "[profile codex-only]" in str(self.error)
        assert "--from implement" in str(self.error)

    def test_unrecorded_session_stops_before_dispatch(self, tmp_path: Path) -> None:
        self._seed(tmp_path, None)
        cli = self._run_fix(tmp_path)
        cli.assert_not_called()
        assert self.error.recorded_agent is None
        assert "'unknown'" in str(self.error)

    def test_matching_origin_agent_resumes(self, tmp_path: Path) -> None:
        self._seed(tmp_path, "claude")
        results = [_make_cli_result("PASS"), _make_cli_result("PASS")]
        calls: list[dict[str, object]] = []

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            calls.append(kwargs)
            return results[len(calls) - 1]

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            _make_runner(tmp_path, _cycle_workflow(), from_step="fix").run()
        assert calls[0]["session_id"] == "old-session"

    def test_restart_from_origin_records_agent_and_resume_proceeds(self, tmp_path: Path) -> None:
        """After the guided ``--from implement``, the new session is recorded and fix resumes."""
        self._seed(tmp_path, None)
        results = [
            _make_cli_result("PASS", session_id="new-session"),  # implement
            _make_cli_result("RETRY", session_id="review-session"),  # review
            _make_cli_result("PASS", session_id="new-session"),  # fix (resume)
            _make_cli_result("PASS", session_id="verify-session"),  # verify
        ]
        calls: list[dict[str, object]] = []

        def mock_execute_cli(**kwargs: object) -> CLIResult:
            calls.append(kwargs)
            return results[len(calls) - 1]

        with (
            patch("kaji_harness.runner.execute_cli", side_effect=mock_execute_cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            _make_runner(tmp_path, _cycle_workflow(), from_step="implement").run()
        assert len(calls) == 4
        assert calls[2]["session_id"] == "new-session"
        state = SessionState.load_or_create("99", artifacts_dir=tmp_path / ".kaji-artifacts")
        assert state.get_session_agent("implement") == "claude"


@pytest.mark.medium
class TestProfileRecord:
    """``kaji run`` records the profile and prints the resolved table (Issue #612)."""

    def test_profile_json_and_table(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with (
            patch("kaji_harness.runner.execute_cli", return_value=_make_cli_result("PASS")),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            runner = _make_runner(
                tmp_path,
                _simple_workflow(),
                profile_selection=ProfileSelection("claude-only", "config.local"),
            )
            runner.run()
        assert runner.last_run_dir is not None
        record = json.loads((runner.last_run_dir / "profile.json").read_text(encoding="utf-8"))
        assert record["profile"] == "claude-only"
        assert record["source"] == "config.local"
        assert [step["id"] for step in record["steps"]] == ["design", "review"]
        out = capsys.readouterr().out
        assert "profile=claude-only (source=config.local)" in out

    def test_adapter_receives_resolved_values(self, tmp_path: Path) -> None:
        """Tier steps reach the adapter with the profile's agent / model / effort."""
        raw = Workflow(
            name="tiered",
            description="Test",
            execution_policy="auto",
            steps=[Step(id="design", skill="kaji-issue-design", tier="t", on={"PASS": "end"})],
        )
        profiles = parse_profiles(
            {"p": {"tiers": {"t": {"agent": "codex", "model": "m1", "effort": "low"}}}}
        )
        selection = ProfileSelection("p", "cli")
        cli = MagicMock(return_value=_make_cli_result("PASS"))
        with (
            patch("kaji_harness.runner.execute_cli", cli),
            patch("kaji_harness.runner.validate_skill_exists"),
        ):
            _make_runner(
                tmp_path,
                apply_profile(raw, selection, profiles),
                profile_selection=selection,
            ).run()
        step = cli.call_args.kwargs["step"]
        assert (step.agent, step.model, step.effort) == ("codex", "m1", "low")
