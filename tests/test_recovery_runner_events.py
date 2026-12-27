"""Medium tests: runner が emit する ``failure_event`` と ``AttemptResult.synthetic`` (Issue #288).

emit 箇所 5 / kind 6 種（dispatch 例外 / verdict 例外 / cycle exhaust /
ambiguous worktree / agent ABORT / 割込み）が ``run.log`` に構造化記録されること、
Issue #403 の終端 status 契約（``COMPLETE`` / ``ABORT`` / ``ERROR`` / 割込み）、
``result.json`` の ``synthetic`` が except 経路で true・agent ABORT で false に
なること、``recovery-chain.json`` が ``--recovery-*`` 付き run でのみ書かれることを
tmp fs + stub dispatch で検証する。
"""

from __future__ import annotations

import json
import os
import subprocess as _sp
from pathlib import Path
from unittest.mock import patch

import pytest

from kaji_harness.config import KajiConfig
from kaji_harness.errors import (
    CLINotFoundError,
    StepTimeoutError,
    VerdictNotFound,
    WorkflowValidationError,
)
from kaji_harness.logger import RUN_LOG_SCHEMA_VERSION
from kaji_harness.models import CLIResult, CostInfo, CycleDefinition, Step, Workflow
from kaji_harness.providers.base import Comment
from kaji_harness.providers.github import GitHubProvider
from kaji_harness.recovery.classify import classify_failure
from kaji_harness.recovery.snapshot import collect_snapshot
from kaji_harness.result import AttemptResult
from kaji_harness.runner import WorkflowRunner
from kaji_harness.worktree_discovery import AmbiguousWorktreeError

pytestmark = [pytest.mark.medium, pytest.mark.usefixtures("stub_github_issue")]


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


_CANONICAL = "99"


def _make_config(tmp_path: Path) -> KajiConfig:
    kaji_dir = tmp_path / ".kaji"
    kaji_dir.mkdir(exist_ok=True)
    config_file = kaji_dir / "config.toml"
    config_file.write_text(
        '[paths]\nskill_dir = ".claude/skills"\nartifacts_dir = ".kaji-artifacts"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n'
        '[provider.github]\nrepo = "owner/name"\n'
    )
    if not (tmp_path / ".git").exists():
        _sp.run(["git", "init", "-q", "--initial-branch=main", str(tmp_path)], check=True)
    return KajiConfig._load(config_file)


def _verdict_block(status: str) -> str:
    return (
        "---VERDICT---\n"
        f"status: {status}\n"
        'reason: "r"\n'
        'evidence: "e"\n'
        'suggestion: "s"\n'
        "---END_VERDICT---\n"
    )


def _cli_result(output: str) -> CLIResult:
    return CLIResult(full_output=output, session_id="sess", cost=CostInfo(usd=0.0), exit_code=0)


def _single_step_workflow() -> Workflow:
    return Workflow(
        name="single",
        description="one agent step",
        execution_policy="auto",
        steps=[
            Step(
                id="implement",
                skill="kaji-issue-implement",
                agent="claude",
                on={"PASS": "end", "RETRY": "end", "ABORT": "end", "BACK": "end"},
            )
        ],
    )


def _cycle_workflow() -> Workflow:
    return Workflow(
        name="cyc",
        description="cycle",
        execution_policy="auto",
        steps=[
            Step(
                id="implement",
                skill="kaji-issue-implement",
                agent="claude",
                on={"PASS": "end", "RETRY": "implement", "ABORT": "end"},
            )
        ],
        cycles=[
            CycleDefinition(
                name="impl",
                entry="implement",
                loop=["implement"],
                max_iterations=1,
                on_exhaust="ABORT",
            )
        ],
    )


def _make_runner(tmp_path: Path, workflow: Workflow, **kwargs: object) -> WorkflowRunner:
    return WorkflowRunner(
        workflow=workflow,
        issue_number="99",
        project_root=tmp_path,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        config=_make_config(tmp_path),
        **kwargs,  # type: ignore[arg-type]
    )


def _run_dir(tmp_path: Path) -> Path:
    runs = tmp_path / ".kaji-artifacts" / _CANONICAL / "runs"
    dirs = sorted(p for p in runs.iterdir() if p.is_dir())
    assert dirs, "no run dir created"
    return dirs[-1]


def _events(run_dir: Path, event: str) -> list[dict[str, object]]:
    lines = (run_dir / "run.log").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if json.loads(line).get("event") == event]


def _result_json(run_dir: Path, step_id: str, attempt: str = "attempt-001") -> dict[str, object]:
    path = run_dir / "steps" / step_id / attempt / "result.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _seed_state(tmp_path: Path, cycle_counts: dict[str, int]) -> None:
    state_dir = tmp_path / ".kaji-artifacts" / _CANONICAL
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "session-state.json").write_text(
        json.dumps(
            {
                "issue_number": _CANONICAL,
                "sessions": {},
                "step_history": [],
                "cycle_counts": cycle_counts,
                "last_completed_step": None,
                "last_transition_verdict": None,
                "worktree_dir": str(tmp_path),
                "branch_name": "feat/99",
            }
        ),
        encoding="utf-8",
    )


# --- kind 5 種の emit ---


def test_dispatch_exception_event_and_synthetic_result(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(StepTimeoutError),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "dispatch_exception"
    assert events[0]["exception_type"] == "StepTimeoutError"
    assert events[0]["step_id"] == "implement"
    assert events[0]["synthetic"] is True
    assert _result_json(run_dir, "implement")["synthetic"] is True


def test_cli_not_found_emits_dispatch_exception_event(tmp_path: Path) -> None:
    # CLINotFoundError も dispatch 失敗であり、構造化記録経路から漏れてはならない
    # （漏れると failure_event 無しの ERROR 終端になり、triage が原因を特定できない）。
    _seed_state(tmp_path, {})
    runner = _make_runner(tmp_path, _single_step_workflow())
    err = CLINotFoundError("CLI 'claude' not found. Is it installed?")
    with (
        patch("kaji_harness.runner.execute_cli", side_effect=err),
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(CLINotFoundError),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "dispatch_exception"
    assert events[0]["exception_type"] == "CLINotFoundError"
    assert events[0]["step_id"] == "implement"
    assert events[0]["synthetic"] is True
    assert _result_json(run_dir, "implement")["synthetic"] is True

    snapshot = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_CANONICAL,
        provider_available=True,
    )
    classification = classify_failure(snapshot)
    assert classification.cause == "dispatch_failure"
    assert classification.recoverability_hint == "no"


def test_unknown_from_step_creates_no_incomplete_run(tmp_path: Path) -> None:
    # 開始 step の検証は run_dir 作成前に済ませる。workflow_end の無い run.log を残すと
    # failure triage がそれを artifact 破損（kaji_bug_suspected）と誤読する。
    runner = _make_runner(tmp_path, _single_step_workflow(), from_step="no-such-step")
    with (
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(WorkflowValidationError),
    ):
        runner.run()

    assert runner.last_run_dir is None
    assert not (tmp_path / ".kaji-artifacts" / _CANONICAL / "runs").exists()


def test_unknown_single_step_creates_no_incomplete_run(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow(), single_step="no-such-step")
    with (
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(WorkflowValidationError),
    ):
        runner.run()

    assert runner.last_run_dir is None
    assert not (tmp_path / ".kaji-artifacts" / _CANONICAL / "runs").exists()


def test_workflow_start_records_run_log_schema_version(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("PASS"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    starts = _events(_run_dir(tmp_path), "workflow_start")
    assert starts[0]["schema_version"] == RUN_LOG_SCHEMA_VERSION


def test_verdict_exception_event(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result("no verdict here")),
        patch("kaji_harness.runner.validate_skill_exists"),
        # AI formatter fallback は外部 CLI を起動するため無効化する。
        patch("kaji_harness.runner.create_verdict_formatter", return_value=None),
        pytest.raises(VerdictNotFound),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "verdict_exception"
    assert events[0]["exception_type"] == "VerdictNotFound"
    assert events[0]["synthetic"] is True
    assert _result_json(run_dir, "implement")["synthetic"] is True


def test_agent_abort_event_is_not_synthetic(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("ABORT"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "agent_abort"
    assert events[0]["step_id"] == "implement"
    assert events[0]["synthetic"] is False
    assert _result_json(run_dir, "implement")["synthetic"] is False


def test_pass_verdict_emits_no_failure_event(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("PASS"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    assert _events(run_dir, "failure_event") == []
    assert _result_json(run_dir, "implement")["synthetic"] is False


def test_cycle_exhausted_event(tmp_path: Path) -> None:
    _seed_state(tmp_path, {"impl": 1})
    runner = _make_runner(tmp_path, _cycle_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("PASS"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "cycle_exhausted"
    assert events[0]["cycle_name"] == "impl"
    assert events[0]["step_id"] == "implement"
    assert events[0]["synthetic"] is True


def test_ambiguous_worktree_event(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    err = AmbiguousWorktreeError(_CANONICAL, [("/a", "feat/99"), ("/b", "fix/99")])
    with (
        patch("kaji_harness.runner.discover_existing_worktree", side_effect=err),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "ambiguous_worktree"
    assert events[0]["synthetic"] is True


# --- last_run_dir / recovery chain ---


def test_last_run_dir_is_exposed_after_failure(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    assert runner.last_run_dir is None
    with (
        patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(StepTimeoutError),
    ):
        runner.run()
    assert runner.last_run_dir == _run_dir(tmp_path)


def test_recovery_chain_json_written_for_child_run(tmp_path: Path) -> None:
    runner = _make_runner(
        tmp_path,
        _single_step_workflow(),
        recovery_root="260710110000",
        recovery_parent="260710110000",
    )
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("PASS"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    chain = json.loads((_run_dir(tmp_path) / "recovery-chain.json").read_text(encoding="utf-8"))
    # Issue #540: chain_index（親が root なら 1）と trigger（既定 auto_recover）を追記する。
    assert chain == {
        "root_run_id": "260710110000",
        "parent_run_id": "260710110000",
        "chain_index": 1,
        "trigger": "auto_recover",
    }


def test_process_json_and_chain_trigger_for_retry_child(tmp_path: Path) -> None:
    """Issue #540: run dir 採番直後に process.json を書き、trigger / chain_index を記録する。"""
    parent = tmp_path / ".kaji-artifacts" / _CANONICAL / "runs" / "260710110000"
    parent.mkdir(parents=True, exist_ok=True)
    (parent / "recovery-chain.json").write_text(
        json.dumps(
            {"root_run_id": "260710100000", "parent_run_id": "260710100000", "chain_index": 1}
        ),
        encoding="utf-8",
    )
    runner = _make_runner(
        tmp_path,
        _single_step_workflow(),
        recovery_root="260710100000",
        recovery_parent="260710110000",
        recovery_trigger="retry_failed_step",
    )
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("PASS"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()
    run_dir = runner.last_run_dir
    assert run_dir is not None
    chain = json.loads((run_dir / "recovery-chain.json").read_text(encoding="utf-8"))
    assert chain["chain_index"] == 2
    assert chain["trigger"] == "retry_failed_step"
    process = json.loads((run_dir / "process.json").read_text(encoding="utf-8"))
    assert process["role"] == "run"
    assert process["pid"] == os.getpid()
    assert process["run_id"] == run_dir.name


def test_no_recovery_chain_json_without_flags(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("PASS"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()
    assert not (_run_dir(tmp_path) / "recovery-chain.json").exists()


# --- result.json 後方互換 ---


def test_attempt_result_synthetic_defaults_to_false() -> None:
    result = AttemptResult(
        step_id="implement",
        attempt=1,
        status="PASS",
        exit_code=0,
        signal=None,
        started_at="t",
        ended_at="t",
        duration_ms=1,
        session_id=None,
        dispatch="agent",
    )
    assert result.synthetic is False


def test_legacy_result_json_without_synthetic_key_loads(tmp_path: Path) -> None:
    legacy = {
        "step_id": "implement",
        "attempt": 1,
        "status": "ABORT",
        "exit_code": 1,
        "signal": None,
        "started_at": "t",
        "ended_at": "t",
        "duration_ms": 1,
        "session_id": None,
        "dispatch": "agent",
        "error": "VerdictNotFound: x",
    }
    path = tmp_path / "result.json"
    path.write_text(json.dumps(legacy), encoding="utf-8")
    loaded = AttemptResult(**json.loads(path.read_text(encoding="utf-8")))
    assert loaded.synthetic is False


# --- Issue #403: 割込みの終端整合と workflow_end 契約 ---


def _workflow_end(run_dir: Path) -> list[dict[str, object]]:
    return _events(run_dir, "workflow_end")


def test_keyboard_interrupt_during_dispatch_records_error_end(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", side_effect=KeyboardInterrupt()),
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(KeyboardInterrupt),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    ends = _workflow_end(run_dir)
    assert len(ends) == 1
    assert ends[0]["status"] == "ERROR"
    assert str(ends[0]["error"]).startswith("KeyboardInterrupt:")
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "interrupted"
    assert events[0]["step_id"] == "implement"
    assert events[0]["exception_type"] == "KeyboardInterrupt"
    assert events[0]["synthetic"] is True
    # 進行中 attempt の result.json は作らない（pane 内 agent は生存しうるため）。
    assert list(run_dir.glob("steps/*/attempt-*/result.json")) == []


def test_keyboard_interrupt_before_dispatch_records_error_end_without_step_id(
    tmp_path: Path,
) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch.object(WorkflowRunner, "_apply_cycle_reset", side_effect=KeyboardInterrupt()),
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(KeyboardInterrupt),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    ends = _workflow_end(run_dir)
    assert len(ends) == 1
    assert ends[0]["status"] == "ERROR"
    events = _events(run_dir, "failure_event")
    assert len(events) == 1
    assert events[0]["kind"] == "interrupted"
    assert events[0]["step_id"] is None
    assert list(run_dir.glob("steps/*/attempt-*/result.json")) == []


def test_pre_loop_exception_records_error_workflow_end(tmp_path: Path) -> None:
    # Issue #403 § 方針 3-3: 保護範囲拡大で pre-loop の Exception も triage 可能になる。
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch.object(WorkflowRunner, "_apply_cycle_reset", side_effect=RuntimeError("boom")),
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(RuntimeError),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    ends = _workflow_end(run_dir)
    assert len(ends) == 1
    assert ends[0]["status"] == "ERROR"
    assert ends[0]["error"] == "RuntimeError: boom"


def test_ambiguous_worktree_abort_logs_single_workflow_end(tmp_path: Path) -> None:
    # workflow_end_logged フラグの回帰: 保護範囲拡大で ABORT + COMPLETE の二重記録に
    # ならないこと。
    runner = _make_runner(tmp_path, _single_step_workflow())
    err = AmbiguousWorktreeError(_CANONICAL, [("/a", "feat/99"), ("/b", "fix/99")])
    with (
        patch("kaji_harness.runner.discover_existing_worktree", side_effect=err),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    ends = _workflow_end(_run_dir(tmp_path))
    assert len(ends) == 1
    assert ends[0]["status"] == "ABORT"


def test_normal_completion_records_complete_workflow_end(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("PASS"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    ends = _workflow_end(_run_dir(tmp_path))
    assert len(ends) == 1
    assert ends[0]["status"] == "COMPLETE"
    assert ends[0].get("error") is None


def test_agent_abort_records_abort_workflow_end(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", return_value=_cli_result(_verdict_block("ABORT"))),
        patch("kaji_harness.runner.validate_skill_exists"),
    ):
        runner.run()

    ends = _workflow_end(_run_dir(tmp_path))
    assert len(ends) == 1
    assert ends[0]["status"] == "ABORT"


def test_dispatch_exception_records_error_workflow_end(tmp_path: Path) -> None:
    runner = _make_runner(tmp_path, _single_step_workflow())
    with (
        patch("kaji_harness.runner.execute_cli", side_effect=StepTimeoutError("implement", 5)),
        patch("kaji_harness.runner.validate_skill_exists"),
        pytest.raises(StepTimeoutError),
    ):
        runner.run()

    run_dir = _run_dir(tmp_path)
    ends = _workflow_end(run_dir)
    assert len(ends) == 1
    assert ends[0]["status"] == "ERROR"
    assert _events(run_dir, "failure_event")[0]["kind"] == "dispatch_exception"
