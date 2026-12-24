"""Small tests: argv that launches the running kaji as a child (Issue #590)."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import cast

import pytest

import kaji_harness
from kaji_harness.commands.parser import create_parser
from kaji_harness.errors import HarnessError
from kaji_harness.providers import IssueProvider
from kaji_harness.scripts import run_watched
from kaji_harness.scripts.run_watched import Draft, DraftMember, ExecuteDeps, ExecuteProvider
from kaji_harness.self_command import (
    KAJI_CLI_BOOTSTRAP,
    SelfCommandError,
    kaji_argv,
    kaji_command_prefix,
    kaji_import_root,
)
from kaji_harness.series import SeriesConfig, SeriesRunner, SeriesState
from kaji_harness.series import runner as series_runner
from kaji_harness.watch import service
from kaji_harness.watch.herdr import TabRef
from tests.self_command_helpers import PREFIX_LENGTH, kaji_tail

pytestmark = pytest.mark.small

CHECKOUT = Path(__file__).resolve().parents[1]


def test_import_root_is_the_checkout_under_test() -> None:
    assert kaji_import_root() == CHECKOUT
    assert kaji_import_root() == Path(kaji_harness.__file__).resolve().parent.parent


def test_prefix_uses_running_python_and_import_root() -> None:
    assert kaji_command_prefix() == [
        sys.executable,
        "-P",
        "-c",
        KAJI_CLI_BOOTSTRAP,
        str(CHECKOUT),
    ]


def test_bootstrap_is_a_constant_without_embedded_values() -> None:
    assert KAJI_CLI_BOOTSTRAP == (
        "import sys; sys.path.insert(0, sys.argv.pop(1)); "
        "from kaji_harness.cli_main import main; sys.exit(main())"
    )


def test_argv_appends_subcommand_in_order() -> None:
    prefix = kaji_command_prefix()
    argv = kaji_argv(prefix, "run", ".kaji/wf/official/dev.yaml", "101", "--quiet")
    assert argv == [*prefix, "run", ".kaji/wf/official/dev.yaml", "101", "--quiet"]
    assert "kaji" not in argv
    assert argv[0] == sys.executable


@pytest.mark.parametrize("executable", ["", None])
def test_unknown_executable_raises(monkeypatch: pytest.MonkeyPatch, executable: str | None) -> None:
    monkeypatch.setattr(sys, "executable", executable)
    with pytest.raises(SelfCommandError, match="sys.executable is empty"):
        kaji_command_prefix()


def test_error_is_a_harness_error() -> None:
    assert issubclass(SelfCommandError, HarnessError)


# ---------------------------------------------------------------------------
# 呼び出し元の 4 経路（完了条件 1・3）。fake を注入して、各経路が実際に渡す argv を捕捉する。
# ファイル I/O と実プロセスに依存しない（状態・記録を伴う結合は Medium / large_local 側で確認する）。
# ---------------------------------------------------------------------------

SERIES_YAML = ".kaji/series/rw-101-102-2611150301.yaml"
REPO_ROOT = Path("/repo")


class _NeverCalled:
    """呼ばれたら失敗する依存（validate / launch が触れないことを示す）。"""

    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"unexpected call: {name}")


class _RecordingHerdr:
    """タブ一覧が空の Herdr。作成したタブと pane で流した 1 行を記録する。"""

    def __init__(self) -> None:
        self.created: list[str] = []
        self.workspaces: list[str] = []
        self.runs: list[tuple[str, str]] = []

    def list_tabs(self) -> list[TabRef]:
        return []

    def create_tab(self, label: str, cwd: Path, workspace: str) -> tuple[str, str]:
        self.created.append(label)
        self.workspaces.append(workspace)
        return "t_1", "p_1"

    def run_in_pane(self, pane_id: str, command: str) -> None:
        self.runs.append((pane_id, command))

    def close_tab(self, tab_id: str) -> None:
        raise AssertionError("unexpected close_tab")

    def pane_foreground(self, pane_id: str) -> tuple[str, list[str]]:
        raise AssertionError("unexpected pane_foreground")

    def owned_agent_status(self, pane_id: str, origin_pane: str, run_id: str) -> str | None:
        raise AssertionError("unexpected owned_agent_status")


def _executor(
    herdr: _RecordingHerdr, commands: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> run_watched._Executor:
    def _run_command(argv: list[str]) -> int:
        commands.append(argv)
        return 0

    deps = ExecuteDeps(
        preflight=lambda: None,
        provider=cast(ExecuteProvider, _NeverCalled()),
        herdr=herdr,
        artifacts_dir=Path("/artifacts"),
        repo_root=REPO_ROOT,
        git_remote="origin",
        default_branch="main",
        run_command=_run_command,
        watch_start=lambda: "unused",
        kaji_prefix=kaji_command_prefix(),
        herdr_workspace="wA",
    )
    draft = Draft(
        draft_id="d-1",
        created_at="2026-11-15T03:01:00+00:00",
        series_id="rw-101-102-2611150301",
        yaml_path=SERIES_YAML,
        members=[
            DraftMember(issue=101, workflow=".kaji/wf/official/dev.yaml"),
            DraftMember(issue=102, workflow=".kaji/wf/official/dev.yaml"),
        ],
        excluded=[],
        approval_required=False,
        snapshot={},
    )
    executor = run_watched._Executor(deps, draft)
    # receipt の保存（draft の JSON 書き込み）だけを無効にする
    monkeypatch.setattr(executor, "save", lambda: None)
    return executor


def test_run_watched_validate_passes_running_kaji_argv(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    executor = _executor(_RecordingHerdr(), commands, monkeypatch)
    path = REPO_ROOT / SERIES_YAML
    executor.validate(path)
    assert [argv[:PREFIX_LENGTH] for argv in commands] == [kaji_command_prefix()] * 2
    assert all(argv[0] == sys.executable and "kaji" not in argv for argv in commands)
    # 修正前: ["kaji", "validate-series", path] / ["kaji", "run-series", path, "--dry-run"]
    assert [kaji_tail(argv) for argv in commands] == [
        ["validate-series", str(path)],
        ["run-series", str(path), "--dry-run"],
    ]


def test_run_watched_launch_runs_running_kaji_line_in_new_tab(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    herdr = _RecordingHerdr()
    executor = _executor(herdr, [], monkeypatch)
    executor.launch(REPO_ROOT / SERIES_YAML, "wA")
    assert herdr.created == ["kaji-series-rw-101-102-2611150301"]
    assert herdr.workspaces == ["wA"]
    assert len(herdr.runs) == 1
    pane_id, line = herdr.runs[0]
    assert pane_id == "p_1"
    argv = shlex.split(line)
    assert argv[0] == sys.executable and Path(argv[0]).is_absolute()
    # 修正前: "kaji run-series <yaml_path>"
    assert kaji_tail(argv) == ["run-series", SERIES_YAML]


def _series_runner(launched: list[list[str]], *, quiet: bool) -> SeriesRunner:
    config = SeriesConfig.model_validate(
        {
            "id": "runner-series",
            "strategy": "sequential",
            "members": [{"issue": 10, "workflow": ".kaji/wf/official/dev.yaml"}],
            "on_failure": "stop",
        }
    )
    runner = SeriesRunner(
        config=config,
        repo_root=REPO_ROOT,
        artifacts_dir=Path("/artifacts"),
        provider=cast(IssueProvider, _NeverCalled()),
        quiet=quiet,
    )
    runner._run_member_child = (  # type: ignore[method-assign]
        lambda state, index, argv, launcher_record, recorder, parent_run_id: launched.append(argv)
    )
    return runner


@pytest.mark.parametrize(
    ("quiet", "extra_argv", "expected_tail"),
    [
        pytest.param(False, None, ["run", ".kaji/wf/official/dev.yaml", "10"], id="plain"),
        pytest.param(
            True, None, ["run", ".kaji/wf/official/dev.yaml", "10", "--quiet"], id="quiet"
        ),
        pytest.param(
            True,
            # 再開経路（_resume_member）が渡す extra_argv と同じ列
            [
                "--from",
                "implement",
                "--recovery-root",
                "261115000000",
                "--recovery-parent",
                "261115000001",
                "--recovery-trigger",
                "series_resume",
            ],
            [
                "run",
                ".kaji/wf/official/dev.yaml",
                "10",
                "--from",
                "implement",
                "--recovery-root",
                "261115000000",
                "--recovery-parent",
                "261115000001",
                "--recovery-trigger",
                "series_resume",
                "--quiet",
            ],
            id="resume",
        ),
    ],
)
def test_series_member_launches_running_kaji_argv(
    monkeypatch: pytest.MonkeyPatch,
    quiet: bool,
    extra_argv: list[str] | None,
    expected_tail: list[str],
) -> None:
    released: list[Path] = []
    monkeypatch.setattr(
        series_runner, "release_launcher_record", lambda path: released.append(path)
    )
    launched: list[list[str]] = []
    runner = _series_runner(launched, quiet=quiet)
    state = SeriesState.create(runner.config)
    launcher_record = Path("/artifacts/10/launcher.json")
    runner._execute_member(state, 0, extra_argv=extra_argv, launcher_record=launcher_record)
    assert len(launched) == 1
    argv = launched[0]
    # kaji_prefix を渡さない既定の runner は、作成時に実行中の Python を基準に解決する
    assert argv[:PREFIX_LENGTH] == kaji_command_prefix()
    assert argv[0] == sys.executable and "kaji" not in argv
    # 修正前: ["kaji", "run", workflow, issue, *extra_argv] (+ "--quiet")
    assert kaji_tail(argv) == expected_tail
    assert released == [launcher_record]


def test_watch_retry_command_runs_running_kaji_recover() -> None:
    workflow = Path(".kaji/wf/official/dev.yaml")
    line = service.retry_command(workflow, 101, "261115000000", kaji_command_prefix())
    argv = shlex.split(line)
    assert argv[0] == sys.executable and Path(argv[0]).is_absolute()
    # 修正前: "kaji recover <workflow> 101 --retry-failed-step --run-id 261115000000"
    tail = kaji_tail(argv)
    assert tail == [
        "recover",
        str(workflow),
        "101",
        "--retry-failed-step",
        "--run-id",
        "261115000000",
    ]
    args = create_parser().parse_args(tail)
    assert args.command == "recover"
    assert args.retry_failed_step is True
    assert args.run_id == "261115000000"
    assert args.issue == "101"
    assert args.workflow == workflow
