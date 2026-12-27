"""Medium tests: agent pane の消失から triage の incident 記録までの結合（Issue #579）.

例外型名を手で与えず、``WorkflowRunner`` を 1 step の Herdr interactive 設定で動かして run
artifact を生成し、その run dir を ``collect_snapshot`` → ``classify_failure`` →
``RecoveryHandler`` の incident 記録経路に通す。Herdr CLI の関数だけを patch し、
``process-info`` / ``pane get`` は Herdr 0.9.5 の実応答 JSON（``pane_not_found``）を返す。
"""

from __future__ import annotations

import io
import json
import subprocess as _sp
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from kaji_harness.config import IncidentConfig, KajiConfig
from kaji_harness.errors import CLIExecutionError
from kaji_harness.interactive_terminal_herdr import HerdrPaneLaunch
from kaji_harness.models import Step, Workflow
from kaji_harness.providers.base import Comment
from kaji_harness.providers.github import GitHubProvider
from kaji_harness.providers.models import Issue
from kaji_harness.recovery.classify import classify_failure
from kaji_harness.recovery.gates import RetryPlanner
from kaji_harness.recovery.handler import RecoveryHandler
from kaji_harness.recovery.incident import occurrences_path
from kaji_harness.recovery.models import RECOVERY_FILE, read_recovery_json
from kaji_harness.recovery.snapshot import collect_snapshot
from kaji_harness.runner import WorkflowRunner
from tests import codex_interrupt_samples as samples

pytestmark = [pytest.mark.medium, pytest.mark.usefixtures("stub_github_issue")]

_ISSUE = "99"
_STEP_ID = "staging-deploy-plan"
_HERDR = "kaji_harness.interactive_terminal_herdr"
_CODEX_HOME = "codex-home"
_PROCESS_INFO_NOT_FOUND = (
    '{"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:process_info"}'
)
_PANE_GET_NOT_FOUND = (
    '{"error":{"code":"pane_not_found","message":"pane w1:p2 not found"},"id":"cli:pane:get"}'
)
# 実障害 run 261115171806 の terminal.log 末尾の形（kamo2#2292 の引用 3）。ANSI 制御文字を含む。
_INTERRUPTED_LOG = (
    b"\x1b[2K\x1b[1G\xe2\x80\xa2 Reading the staging deploy plan skill\x1b[0m\r\n\r\n"
    b"\x1b[2K\x1b[1G\x1b[31m\xe2\x96\xa0 Conversation interrupted - use /feedback if "
    b"something went wrong\x1b[39m\r\n"
    b"\x1b[2K\x1b[1G\xe2\x80\xba Shutting down...\r\n"
    b"\x1b[2KToken usage: total=25,773 input=24,917 (+ 18,048 cached) output=856 "
    b"(reasoning 512)\r\n"
    b"\x1b[2KTo continue this session, run: codex resume "
    b"01a1de49-001e-7fa1-97da-f3b71c1443d9\r\n"
)
_NOT_INTERRUPTED_LOG = b"\x1b[2K\xe2\x80\xa2 Working on the staging deploy plan\r\n"


@pytest.fixture(autouse=True)
def _offline_github(monkeypatch: pytest.MonkeyPatch) -> None:
    """runner が触る GitHubProvider の gh 呼び出しを決定的 stub にする。"""
    monkeypatch.setattr(GitHubProvider, "has_open_pull_request", lambda self, branch: False)
    monkeypatch.setattr(
        GitHubProvider,
        "comment_issue",
        lambda self, issue_id, body: Comment(author="", body=body, created_at="", ref="r"),
    )
    monkeypatch.setattr(GitHubProvider, "list_issue_comments_all", lambda self, issue_id: [])
    monkeypatch.setattr(GitHubProvider, "search_issues_all", lambda self, **kwargs: [])


class _IncidentProvider:
    """triage コメントと incident 起票経路の呼び出しを記録する FakeProvider。"""

    is_readonly = False

    def __init__(self) -> None:
        self.comments_posted: list[tuple[str, str]] = []
        self.created: list[str] = []
        self.searches: list[list[str]] = []

    def comment_issue(self, issue_id: str, body: str) -> Comment:
        self.comments_posted.append((issue_id, body))
        return Comment(author="", body=body, created_at="", ref="https://x/c/1")

    def create_issue(
        self, *, title: str, body: str, labels: list[str] | None = None, slug: str | None = None
    ) -> Issue:
        self.created.append(title)
        return Issue(id="901", title=title, body=body, state="open")

    def search_issues_all(self, *, labels: list[str], state: str = "all") -> list[Issue]:
        self.searches.append(list(labels))
        return []

    def list_issue_comments_all(self, issue_id: str) -> list[Comment]:
        return []


def _workflow(step_id: str = _STEP_ID) -> Workflow:
    return Workflow(
        name="single",
        description="one interactive agent step",
        execution_policy="auto",
        steps=[
            Step(
                id=step_id,
                skill="staging-deploy-plan",
                agent="codex",
                on={"PASS": "end", "RETRY": "end", "ABORT": "end", "BACK": "end"},
            )
        ],
    )


def _make_config(tmp_path: Path) -> KajiConfig:
    kaji_dir = tmp_path / ".kaji"
    kaji_dir.mkdir(exist_ok=True)
    config_file = kaji_dir / "config.toml"
    config_file.write_text(
        '[paths]\nskill_dir = ".claude/skills"\nartifacts_dir = ".kaji-artifacts"\n\n'
        '[execution]\ndefault_timeout = 1800\nagent_runner = "interactive_terminal"\n\n'
        '[provider]\ntype = "github"\n\n'
        '[provider.github]\nrepo = "owner/name"\n'
    )
    _sp.run(["git", "init", "-q", "--initial-branch=fix/99", str(tmp_path)], check=True)
    return KajiConfig._load(config_file)


def _write_terminal_log(
    transcript: bytes, on_attempt: Callable[[Path], None] | None = None
) -> Callable[..., None]:
    """launcher 起動確認の代わりに attempt dir へ recorder の記録を書く side effect。"""

    def _side_effect(_herdr: str, _pane_id: str, started_path: Path, **_kwargs: object) -> None:
        terminal_log = started_path.parent / "terminal.log"
        terminal_log.write_bytes(transcript)
        (started_path.parent / "terminal.log.state").write_bytes(b"complete".ljust(31) + b"\n")
        if on_attempt is not None:
            on_attempt(started_path.parent)

    return _side_effect


def _run_vanishing_step(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    transcript: bytes,
    *,
    step_id: str = _STEP_ID,
    on_attempt: Callable[[Path], None] | None = None,
) -> Path:
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / _CODEX_HOME))
    runner = WorkflowRunner(
        workflow=_workflow(step_id),
        issue_number=_ISSUE,
        project_root=tmp_path,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        config=_make_config(tmp_path),
    )
    launch = HerdrPaneLaunch(
        pane_id="w1:p2",
        split_target_pane="w1:p1",
        direction="right",
        panes_before=[],
        panes_pruned=[],
    )
    with (
        patch("kaji_harness.runner.validate_skill_exists"),
        patch(f"{_HERDR}._preflight_herdr", return_value=("/usr/bin/herdr", "w1:p1", "0.9.5")),
        patch(f"{_HERDR}._launch_herdr_pane", return_value=launch),
        patch(f"{_HERDR}._mark_herdr_pane"),
        patch(f"{_HERDR}._run_herdr_pane_command"),
        patch(
            f"{_HERDR}._wait_for_herdr_launcher_start",
            side_effect=_write_terminal_log(transcript, on_attempt),
        ),
        patch(
            f"{_HERDR}._get_herdr_process_info",
            side_effect=CLIExecutionError("interactive_terminal", 1, _PROCESS_INFO_NOT_FOUND),
        ),
        patch(
            f"{_HERDR}._get_herdr_pane",
            side_effect=CLIExecutionError("interactive_terminal", 1, _PANE_GET_NOT_FOUND),
        ),
        patch(f"{_HERDR}._close_owned_herdr_pane"),
        patch(f"{_HERDR}.time.sleep"),
        pytest.raises(CLIExecutionError),
    ):
        runner.run()
    runs = tmp_path / ".kaji-artifacts" / _ISSUE / "runs"
    return sorted(p for p in runs.iterdir() if p.is_dir())[-1]


def _events(run_dir: Path, name: str) -> list[dict[str, object]]:
    lines = (run_dir / "run.log").read_text(encoding="utf-8").splitlines()
    return [event for event in map(json.loads, lines) if event.get("event") == name]


def _triage(tmp_path: Path, run_dir: Path, provider: _IncidentProvider) -> RecoveryHandler:
    return RecoveryHandler(
        workflow=_workflow(),
        workflow_path=Path("single.yaml"),
        issue_id=_ISSUE,
        issue_ref="#99",
        artifacts_dir=tmp_path / ".kaji-artifacts",
        run_dir=run_dir,
        workdir=tmp_path,
        provider=provider,  # type: ignore[arg-type]
        auto_recover=False,
        incident=IncidentConfig(),
        wait_seconds=0,
        sleep=lambda _s: None,
        child_launcher=lambda _argv, _cwd: 0,
        stderr=io.StringIO(),
    )


def test_interrupted_vanish_is_suppressed_from_incident_recording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run_vanishing_step(tmp_path, monkeypatch, _INTERRUPTED_LOG)

    failure = _events(run_dir, "failure_event")
    assert len(failure) == 1
    assert failure[0]["kind"] == "dispatch_exception"
    assert failure[0]["step_id"] == _STEP_ID
    assert failure[0]["exception_type"] == "AgentPaneInterruptedError"
    result = json.loads(
        (run_dir / "steps" / _STEP_ID / "attempt-001" / "result.json").read_text(encoding="utf-8")
    )
    assert result["step_id"] == _STEP_ID
    assert "interactive_terminal" not in result["error"]
    assert (run_dir / "steps" / _STEP_ID / "attempt-001" / "pane-metadata.json").is_file()

    snapshot = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        provider_available=True,
    )
    assert classify_failure(snapshot).cause == "agent_pane_interrupted"

    provider = _IncidentProvider()
    outcome = _triage(tmp_path, run_dir, provider).run()

    assert outcome.decision.decision == "comment_only"
    assert outcome.decision.classification.cause == "agent_pane_interrupted"
    assert len(provider.comments_posted) == 1
    assert provider.searches == []
    assert provider.created == []
    assert not occurrences_path(tmp_path / ".kaji-artifacts").exists()
    suppressed = _events(run_dir, "incident_suppressed")
    assert len(suppressed) == 1
    assert suppressed[0]["cause"] == "agent_pane_interrupted"
    assert not _events(run_dir, "incident_recorded")
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_suppressed is True
    assert persisted.decision == "comment_only"


def test_vanish_without_interrupt_is_recorded_as_dispatch_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = _run_vanishing_step(tmp_path, monkeypatch, _NOT_INTERRUPTED_LOG)

    failure = _events(run_dir, "failure_event")
    assert failure[0]["step_id"] == _STEP_ID
    assert failure[0]["exception_type"] == "CLIExecutionError"

    provider = _IncidentProvider()
    outcome = _triage(tmp_path, run_dir, provider).run()

    assert outcome.decision.classification.cause == "dispatch_failure"
    assert not _events(run_dir, "incident_suppressed")
    occurrences = occurrences_path(tmp_path / ".kaji-artifacts")
    assert occurrences.is_file()
    assert occurrences.read_text(encoding="utf-8").strip()
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_suppressed is False


@pytest.mark.parametrize(
    ("step_id", "transcript", "exception_type", "cause"),
    [
        ("refresh-token", _INTERRUPTED_LOG, "AgentPaneInterruptedError", "agent_pane_interrupted"),
        ("refresh-token", _NOT_INTERRUPTED_LOG, "CLIExecutionError", "dispatch_failure"),
        (
            "check-overloaded-queue",
            _INTERRUPTED_LOG,
            "AgentPaneInterruptedError",
            "agent_pane_interrupted",
        ),
        ("check-overloaded-queue", _NOT_INTERRUPTED_LOG, "CLIExecutionError", "dispatch_failure"),
    ],
)
def test_step_id_is_not_a_failure_signal_for_resume_gates_and_classification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    step_id: str,
    transcript: bytes,
    exception_type: str,
    cause: str,
) -> None:
    """指摘 1（Issue #579 review）: 実 step ID は記録に残し、障害の文字列判定には使わない。

    ``refresh-token`` は sensitive marker（``token``）、``check-overloaded-queue`` は transient
    pattern（``overloaded``）を ID に含む。runner が生成した artifact を、手動再開の
    ``RetryPlanner``（``kaji recover --retry-failed-step`` / ``kaji run-series --resume`` が共有）と
    triage の分類に通し、ID が gate・自動再開候補の判定を変えないことを確かめる。
    """
    run_dir = _run_vanishing_step(tmp_path, monkeypatch, transcript, step_id=step_id)

    failure = _events(run_dir, "failure_event")
    assert failure[0]["step_id"] == step_id
    assert failure[0]["exception_type"] == exception_type
    result = json.loads(
        (run_dir / "steps" / step_id / "attempt-001" / "result.json").read_text(encoding="utf-8")
    )
    # 記録（result.json の error と fingerprint の入力）は実 step ID を保つ。
    assert f"Step '{step_id}'" in result["error"]

    snapshot = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        provider_available=True,
    )
    assert snapshot.attempt_error == result["error"]
    classification = classify_failure(snapshot)
    assert classification.cause == cause
    assert classification.recoverability_hint == "no"

    plan = RetryPlanner(
        workflow=_workflow(step_id),
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        pane_inspector=lambda _pane: "absent",  # type: ignore[arg-type,return-value]
    ).plan()
    assert "sensitive_failure_pattern" not in [gate.name for gate in plan.gates]


# --- Issue #770: Codex の rollout による中断の判定 --------------------------------------------

_INTERRUPTED = (samples.TASK_STARTED, samples.TURN_ABORTED, samples.ITEM_COMPLETED)


def _triage_cause(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    transcript: str,
    on_attempt: Callable[[Path], None] | None = None,
) -> tuple[str, bool]:
    """run から triage まで通し、``(cause, インシデントとして記録したか)`` を返す。"""
    run_dir = _run_vanishing_step(
        tmp_path, monkeypatch, transcript.encode("utf-8"), on_attempt=on_attempt
    )
    outcome = _triage(tmp_path, run_dir, _IncidentProvider()).run()
    recorded = occurrences_path(tmp_path / ".kaji-artifacts").exists()
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_suppressed is not recorded
    assert bool(_events(run_dir, "incident_suppressed")) is not recorded
    return outcome.decision.classification.cause, recorded


def _rollout(tmp_path: Path, *records: dict[str, object]) -> Callable[[Path], None]:
    """attempt の prompt.txt の path を含む rollout を置く ``on_attempt``。"""

    def _write(attempt_dir: Path) -> None:
        samples.write_rollout(
            tmp_path / _CODEX_HOME,
            samples.rollout_text(*records, marker=str(attempt_dir / "prompt.txt")),
        )

    return _write


@pytest.mark.parametrize("shape", samples.SHAPES)
def test_interrupt_recorded_in_rollout_is_not_an_incident(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    result = _triage_cause(
        tmp_path, monkeypatch, samples.SHAPES[shape](), _rollout(tmp_path, *_INTERRUPTED)
    )

    assert result == ("agent_pane_interrupted", False)


@pytest.mark.parametrize("shape", ["old-redraw", "old-usage"])
def test_known_screen_shapes_need_no_rollout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shape: str
) -> None:
    result = _triage_cause(tmp_path, monkeypatch, samples.SHAPES[shape]())

    assert result == ("agent_pane_interrupted", False)


@pytest.mark.parametrize(
    "later",
    [
        pytest.param([samples.event("task_started", turn_id="t2")], id="new-turn"),
        pytest.param(
            [
                samples.event("task_started", turn_id="t2"),
                samples.event("turn_aborted", reason="interrupted", error={"message": "x"}),
            ],
            id="failed-turn",
        ),
        pytest.param([samples.TASK_STARTED, samples.TASK_COMPLETE], id="completed-turn"),
    ],
)
def test_turn_after_interrupt_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, later: list[dict[str, object]]
) -> None:
    result = _triage_cause(
        tmp_path, monkeypatch, samples.codex_0180(), _rollout(tmp_path, *_INTERRUPTED, *later)
    )

    assert result == ("dispatch_failure", True)


def test_corrupt_turn_after_interrupt_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """新しいターンの行に不正な UTF-8 があれば不明とし、その前の中断を最後のターンとしない。"""

    def _write(attempt_dir: Path) -> None:
        records = (*_INTERRUPTED, samples.event("task_started", turn_id="t2"))
        text = samples.rollout_text(*records, marker=str(attempt_dir / "prompt.txt"))
        path = samples.write_rollout(tmp_path / _CODEX_HOME, text)
        head, name, tail = path.read_bytes().rpartition(b"task_started")
        assert name
        path.write_bytes(head + b"task_\xfftarted" + tail)

    result = _triage_cause(tmp_path, monkeypatch, samples.codex_0180(), _write)

    assert result == ("dispatch_failure", True)


@pytest.mark.parametrize(
    "transcript",
    [
        pytest.param(
            samples.codex_0180(before_hint="ERROR: app server connection lost\r\n"), id="fatal-exit"
        ),
        pytest.param(
            samples.codex_0180(before_shutdown=samples.FAILURES["error-word"]), id="error-word"
        ),
        pytest.param(
            samples.codex_0180(before_shutdown=samples.FAILURES["error-item"]), id="error-item"
        ),
        pytest.param(samples.failure_after_blank(samples.FAILURES["error-word"]), id="old-tail"),
    ],
)
def test_failure_after_interrupt_is_recorded_despite_rollout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, transcript: str
) -> None:
    result = _triage_cause(tmp_path, monkeypatch, transcript, _rollout(tmp_path, *_INTERRUPTED))

    assert result == ("dispatch_failure", True)


@pytest.mark.parametrize("has_rollout", [True, False], ids=["rollout", "no-rollout"])
@pytest.mark.parametrize(
    "transcript",
    [
        pytest.param(
            samples.notice_redrawn_after(samples.FAILURES["error-word"]), id="notice-redrawn"
        ),
        pytest.param(
            samples.notice_redrawn_after(
                samples.FAILURES["plain-sentence"], before=samples.QUOTED_FAILURE
            ),
            id="quoted-and-notice-redrawn",
        ),
        pytest.param(
            samples.failure_after_blank(
                samples.FAILURES["plain-sentence"], before=samples.QUOTED_FAILURE
            ),
            id="quoted",
        ),
    ],
)
def test_failure_hidden_by_redraw_or_quote_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, transcript: str, has_rollout: bool
) -> None:
    on_attempt = _rollout(tmp_path, *_INTERRUPTED) if has_rollout else None

    assert _triage_cause(tmp_path, monkeypatch, transcript, on_attempt) == (
        "dispatch_failure",
        True,
    )


@pytest.mark.parametrize("problem", ["missing", "unreadable", "other-attempt"])
def test_unusable_rollout_is_recorded_without_an_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    def _write(_attempt_dir: Path) -> None:
        path = samples.write_rollout(
            tmp_path / _CODEX_HOME,
            samples.rollout_text(*_INTERRUPTED, marker="/elsewhere/attempt-001/prompt.txt"),
        )
        if problem == "unreadable":
            path.unlink()
            path.mkdir()

    result = _triage_cause(
        tmp_path, monkeypatch, samples.codex_0180(), None if problem == "missing" else _write
    )

    assert result == ("dispatch_failure", True)
