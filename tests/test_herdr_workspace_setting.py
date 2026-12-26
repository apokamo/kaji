"""Tests: ``[execution] herdr_workspace`` decides where series and watch start (Issue #705).

継承した ``HERDR_WORKSPACE_ID`` や画面のフォーカスではなく、設定した表示名から起動先を決めること、
決められないときは副作用の前に exit 2 で止まることを、fake の ``herdr`` で確かめる。
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any, Literal

import pytest

from kaji_harness import interactive_terminal_herdr
from kaji_harness.commands.main import main
from kaji_harness.config import KajiConfig
from kaji_harness.errors import CLIExecutionError, ConfigLoadError, WatchPreconditionError
from kaji_harness.interactive_terminal_herdr import HerdrWorkspace, list_workspaces
from kaji_harness.providers import Issue, Label
from kaji_harness.scripts import run_watched
from kaji_harness.scripts.run_watched import load_draft
from kaji_harness.watch import __main__ as watch_main
from kaji_harness.watch import preflight, service
from kaji_harness.watch.constants import CONTRACT_LABELS
from kaji_harness.watch.models import WatchEventFile
from kaji_harness.watch.preflight import check_watch_preconditions, resolve_configured_workspace
from kaji_harness.watch.store import ORIGIN_FILE, WatchStore
from tests.fake_herdr_cli import (
    FAKE_HERDR,
    created_workspaces,
    read_calls,
    set_herdr_workspace,
    workspace_list_json,
    write_executable,
)
from tests.runstate_helpers import write_config
from tests.test_run_watched_execute import FakeIssue
from tests.test_run_watched_execute import FakeProvider as ExecuteFakeProvider

KAJI = {"label": "kaji", "workspace_id": "w1"}
OTHER = {"label": "charcuterie", "workspace_id": "wGV"}


def _repo(root: Path) -> Path:
    write_config(root)
    path = root / ".kaji" / "config.toml"
    path.write_text(path.read_text(encoding="utf-8") + "\n[watch]\n", encoding="utf-8")
    return root


def _load(root: Path) -> KajiConfig:
    return KajiConfig.discover(start_dir=root)


def _completed(stdout: str, returncode: int = 0) -> Callable[..., Any]:
    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        assert argv == ["/x/herdr", "workspace", "list"]
        return subprocess.CompletedProcess(argv, returncode, stdout, "")

    return run


# ---------------------------------------------------------------------------
# Small: 一覧の応答の検証
# ---------------------------------------------------------------------------


@pytest.mark.small
def test_list_workspaces_reads_label_and_id(monkeypatch: pytest.MonkeyPatch) -> None:
    stdout = workspace_list_json({**KAJI, "focused": True, "number": 1}, {**OTHER, "label": ""})
    monkeypatch.setattr(interactive_terminal_herdr.subprocess, "run", _completed(stdout))
    # label が空の要素は設定値と一致しえないので、エラーにしない
    assert [(w.label, w.workspace_id) for w in list_workspaces("/x/herdr")] == [
        ("kaji", "w1"),
        ("", "wGV"),
    ]


@pytest.mark.small
@pytest.mark.parametrize(
    ("stdout", "where"),
    [
        ("not json", "invalid JSON"),
        ('{"result":{"type":"workspace_list"}}', "workspaces"),
        ('{"result":{"type":"workspace_list","workspaces":{}}}', "workspaces"),
        ('{"result":{"type":"tab_list","workspaces":[]}}', "type"),
        (workspace_list_json("kaji"), "workspaces.0"),
        (workspace_list_json(KAJI, {"workspace_id": "w2"}), "workspaces.1.label"),
        (workspace_list_json(KAJI, {"label": "x"}), "workspaces.1.workspace_id"),
        (workspace_list_json({"label": 1, "workspace_id": "w1"}), "workspaces.0.label"),
        (workspace_list_json({"label": "kaji", "workspace_id": 1}), "workspaces.0.workspace_id"),
        (workspace_list_json({"label": "kaji", "workspace_id": ""}), "workspaces.0.workspace_id"),
        (workspace_list_json({"label": "kaji", "workspace_id": " "}), "workspaces.0.workspace_id"),
        # 設定値と一致しない要素の ID が空でも、一覧全体を不正とする
        (
            workspace_list_json(KAJI, {"label": "x", "workspace_id": ""}),
            "workspaces.1.workspace_id",
        ),
    ],
)
def test_list_workspaces_rejects_invalid_response(
    monkeypatch: pytest.MonkeyPatch, stdout: str, where: str
) -> None:
    monkeypatch.setattr(interactive_terminal_herdr.subprocess, "run", _completed(stdout))
    with pytest.raises(CLIExecutionError) as exc:
        list_workspaces("/x/herdr")
    assert where in exc.value.stderr


# ---------------------------------------------------------------------------
# Medium: 設定の読み込みと重ね合わせ
# ---------------------------------------------------------------------------


@pytest.mark.medium
def test_config_unset_is_none(tmp_path: Path) -> None:
    execution = _load(_repo(tmp_path)).execution
    assert (execution.herdr_workspace, execution.herdr_workspace_source) == (None, None)


@pytest.mark.medium
def test_config_local_overrides_tracked_and_keeps_spaces(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    set_herdr_workspace(root, '"tracked"', local=False)
    execution = _load(root).execution
    assert (execution.herdr_workspace, execution.herdr_workspace_source) == ("tracked", "config")
    set_herdr_workspace(root, '" local "')
    execution = _load(root).execution
    assert (execution.herdr_workspace, execution.herdr_workspace_source) == (
        " local ",
        "config.local",
    )


@pytest.mark.medium
@pytest.mark.parametrize("value", ['""', '"  "', "1", "true", '["kaji"]'])
@pytest.mark.parametrize("local", [True, False])
def test_config_rejects_invalid_value_and_names_its_file(
    tmp_path: Path, value: str, local: bool
) -> None:
    root = _repo(tmp_path)
    if local:
        # ローカルが不正なら、正しい追跡設定があっても戻さない
        set_herdr_workspace(root, '"kaji"', local=False)
    set_herdr_workspace(root, value, local=local)
    with pytest.raises(ConfigLoadError) as exc:
        _load(root)
    assert exc.value.path.name == ("config.local.toml" if local else "config.toml")
    assert "execution.herdr_workspace" in str(exc.value)
    assert "herdr workspace list" in str(exc.value)


# ---------------------------------------------------------------------------
# Medium: 名前の解決（設定ファイルから読んだ config を使う）
# ---------------------------------------------------------------------------


def _workspaces(*pairs: tuple[str, str]) -> Callable[[str], list[HerdrWorkspace]]:
    return lambda _herdr: [HerdrWorkspace(label=label, workspace_id=wid) for label, wid in pairs]


@pytest.mark.medium
def test_resolve_exact_single_match(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    set_herdr_workspace(root, '"kaji"')
    lister = _workspaces(("charcuterie", "wGV"), ("Kaji", "w8"), ("kaji-2", "w9"), ("kaji", "w1"))
    assert resolve_configured_workspace(_load(root), "herdr", lister) == "w1"


@pytest.mark.medium
@pytest.mark.parametrize("value", ["none", "KAJI", "kaj", " kaji ", "w1", "1"])
def test_resolve_without_exact_match_fails(tmp_path: Path, value: str) -> None:
    root = _repo(tmp_path)
    set_herdr_workspace(root, f'"{value}"')
    with pytest.raises(WatchPreconditionError) as exc:
        resolve_configured_workspace(
            _load(root), "herdr", _workspaces(("kaji", "w1"), ("charcuterie", "wGV"))
        )
    message = str(exc.value)
    assert exc.value.reason == "workspace"
    assert "config.local.toml" in message and "herdr_workspace" in message
    assert repr(value) in message and "'kaji'" in message and "'charcuterie'" in message
    assert "herdr workspace list" in message


@pytest.mark.medium
def test_resolve_duplicate_label_fails_with_ids(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    set_herdr_workspace(root, '"kaji"', local=False)
    with pytest.raises(WatchPreconditionError) as exc:
        resolve_configured_workspace(
            _load(root), "herdr", _workspaces(("kaji", "w1"), ("kaji", "w7"))
        )
    message = str(exc.value)
    assert exc.value.reason == "workspace"
    assert "w1" in message and "w7" in message and "rename" in message
    # 値を定義したファイルを示す
    assert str(root / ".kaji" / "config.toml") in message
    assert "herdr_workspace" in message and "herdr workspace list" in message


@pytest.mark.medium
def test_resolve_unset_does_not_query_herdr(tmp_path: Path) -> None:
    def lister(_herdr: str) -> list[HerdrWorkspace]:
        raise AssertionError("must not be called")

    root = _repo(tmp_path)
    with pytest.raises(WatchPreconditionError) as exc:
        resolve_configured_workspace(_load(root), "herdr", lister)
    message = str(exc.value)
    assert exc.value.reason == "workspace"
    assert str(root / ".kaji" / "config.local.toml") in message
    assert "[execution]" in message and "herdr_workspace = " in message
    assert "herdr workspace list" in message


@pytest.mark.medium
@pytest.mark.parametrize(
    "error",
    [
        CLIExecutionError("interactive_terminal", 124, "Herdr command timed out"),
        PermissionError(13, "cannot execute"),
        UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad byte"),
    ],
)
def test_resolve_converts_query_failure(tmp_path: Path, error: Exception) -> None:
    def lister(_herdr: str) -> list[HerdrWorkspace]:
        raise error

    root = _repo(tmp_path)
    set_herdr_workspace(root, '"kaji"')
    with pytest.raises(WatchPreconditionError) as exc:
        resolve_configured_workspace(_load(root), "herdr", lister)
    message = str(exc.value)
    assert exc.value.reason == "workspace"
    assert "config.local.toml" in message and "herdr_workspace" in message
    assert "herdr workspace list" in message
    detail = error.stderr if isinstance(error, CLIExecutionError) else str(error)
    assert detail in message


# ---------------------------------------------------------------------------
# Medium: 前提の検証での切り替え
# ---------------------------------------------------------------------------


class _LabelProvider:
    def list_labels(self) -> list[Label]:
        return [Label(name=name) for name in CONTRACT_LABELS]


@pytest.mark.medium
@pytest.mark.parametrize("inherited", ["wGV", None])
def test_preconditions_config_mode_ignores_inherited_workspace(
    tmp_path: Path, inherited: str | None
) -> None:
    root = _repo(tmp_path)
    set_herdr_workspace(root, '"kaji"')
    env = {"HERDR_ENV": "1", "HERDR_PANE_ID": "p_1"}
    if inherited is not None:
        env["HERDR_WORKSPACE_ID"] = inherited
    context = check_watch_preconditions(
        _load(root),
        require_herdr=True,
        workspace_from="config",
        provider=_LabelProvider(),  # type: ignore[arg-type]
        env=env,
        herdr_resolver=lambda: "/usr/bin/herdr",
        workspace_lister=_workspaces(("kaji", "w1"), ("charcuterie", "wGV")),
    )
    assert context.herdr_workspace_id == "w1"
    assert context.herdr_pane_id == "p_1"


class _RecordingEnv(Mapping[str, str]):
    """読まれたキーを記録する環境変数（``get`` と ``in`` も ``__getitem__`` を通る）。"""

    def __init__(self, values: dict[str, str]) -> None:
        self._values = values
        self.read: set[str] = set()

    def __getitem__(self, key: str) -> str:
        self.read.add(key)
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)


@pytest.mark.medium
@pytest.mark.parametrize(("workspace_from", "reads"), [("config", False), ("caller", True)])
def test_preconditions_read_inherited_workspace_only_in_caller_mode(
    tmp_path: Path, workspace_from: Literal["caller", "config"], reads: bool
) -> None:
    root = _repo(tmp_path)
    set_herdr_workspace(root, '"kaji"')
    env = _RecordingEnv({"HERDR_ENV": "1", "HERDR_PANE_ID": "p_1", "HERDR_WORKSPACE_ID": "wGV"})
    context = check_watch_preconditions(
        _load(root),
        require_herdr=True,
        workspace_from=workspace_from,
        provider=_LabelProvider(),  # type: ignore[arg-type]
        env=env,
        herdr_resolver=lambda: "/usr/bin/herdr",
        workspace_lister=_workspaces(("kaji", "w1"), ("charcuterie", "wGV")),
    )
    assert context.herdr_workspace_id == ("wGV" if reads else "w1")
    assert ("HERDR_WORKSPACE_ID" in env.read) is reads


# ---------------------------------------------------------------------------
# Medium: CLI の入口
# ---------------------------------------------------------------------------


class _WatchProvider(_LabelProvider):
    def without_read_retry(self) -> _WatchProvider:
        return self

    def search_issues_all(self, *, labels: list[str], state: str = "all") -> list[Issue]:
        return []


class _ExecuteProvider(ExecuteFakeProvider, _LabelProvider):
    pass


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def herdr_log(outside_project_tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Herdr の pane の中を模した環境。継承した workspace は別プロジェクトの ``wGV``。"""
    log = outside_project_tmp_path / "herdr.jsonl"
    fake = write_executable(outside_project_tmp_path / "fake-herdr", FAKE_HERDR)
    for name in ("FAKE_HERDR_WORKSPACES", "FAKE_HERDR_WORKSPACES_RC"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FAKE_HERDR_LOG", str(log))
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_PANE_ID", "wGV:p0")
    monkeypatch.setenv("HERDR_WORKSPACE_ID", "wGV")
    monkeypatch.setenv("HERDR_BIN_PATH", str(fake))
    return log


@pytest.fixture
def repo(outside_project_tmp_path: Path, herdr_log: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """remote を持つ git repo。GitHub の provider だけを差し替える。"""
    remote = outside_project_tmp_path / "remote.git"
    _git(outside_project_tmp_path, "init", "--bare", "-b", "main", str(remote))
    root = outside_project_tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "user.email", "t@example.invalid")
    _repo(root)
    workflow = root / ".kaji" / "wf" / "official" / "dev.yaml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: dev\nsteps: []\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-m", "init")
    _git(root, "remote", "add", "origin", str(remote))
    _git(root, "push", "origin", "main")
    monkeypatch.setattr(preflight, "get_provider", lambda config: _WatchProvider())
    return root


@pytest.fixture
def execute_provider(repo: Path, monkeypatch: pytest.MonkeyPatch) -> _ExecuteProvider:
    provider = _ExecuteProvider({101: FakeIssue(), 102: FakeIssue()})
    monkeypatch.setattr(preflight, "get_provider", lambda config: provider)
    monkeypatch.setattr("kaji_harness.providers.get_provider", lambda config: provider)
    monkeypatch.setattr(run_watched, "_run_command", lambda argv: 0)
    return provider


def _artifacts(repo: Path) -> Path:
    return repo / ".kaji-artifacts"


def _plan(repo: Path, capsys: pytest.CaptureFixture[str]) -> str:
    """未設定のまま ``plan`` を実行する（起動先の設定を求めない）。"""
    argv = ["--workdir", str(repo), "plan", "--issues", "101,102", "--workflow", "dev"]
    assert run_watched.main(argv) == 0
    return str(json.loads(capsys.readouterr().out)["draft_id"])


def _execute(repo: Path, draft_id: str) -> int:
    return run_watched.main(["--workdir", str(repo), "execute", "--draft", draft_id])


def _workspace_queries(log: Path) -> int:
    return sum(args[:2] == ["workspace", "list"] for args in read_calls(log))


#: 解決に失敗する条件: (設定値, workspace list の応答, その exit code, エラーに含む語)
_FAILURES = {
    "unset": (None, None, 0, "not set"),
    "no_match": ('"nope"', None, 0, "'nope'"),
    "duplicate": (
        '"kaji"',
        workspace_list_json(KAJI, {"label": "kaji", "workspace_id": "w7"}),
        0,
        "w7",
    ),
    "query_failed": ('"kaji"', None, 1, "herdr server is not running"),
    "invalid_response": ('"kaji"', "not json", 0, "invalid JSON"),
    "empty_id": (
        '"kaji"',
        workspace_list_json({"label": "kaji", "workspace_id": ""}),
        0,
        "workspace_id",
    ),
    "blank_id": (
        '"kaji"',
        workspace_list_json({"label": "kaji", "workspace_id": "  "}),
        0,
        "workspace_id",
    ),
    "invalid_value": ('" "', None, 0, "non-empty string"),
}


def _inject(repo: Path, monkeypatch: pytest.MonkeyPatch, case: str) -> str:
    value, stdout, rc, word = _FAILURES[case]
    if value is not None:
        set_herdr_workspace(repo, value)
    if stdout is not None:
        monkeypatch.setenv("FAKE_HERDR_WORKSPACES", stdout)
    monkeypatch.setenv("FAKE_HERDR_WORKSPACES_RC", str(rc))
    return word


def _assert_guidance(message: str, word: str) -> None:
    assert word in message
    assert "config.local.toml" in message
    assert "herdr_workspace" in message
    assert "herdr workspace list" in message


@pytest.mark.medium
@pytest.mark.parametrize("inherited", ["wGV", None])
def test_execute_starts_series_and_watch_in_configured_workspace(
    repo: Path,
    execute_provider: _ExecuteProvider,
    herdr_log: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    inherited: str | None,
) -> None:
    """完了条件 1: 継承した ID が別の workspace でも、無くても、設定した ``w1`` に作る。"""
    draft_id = _plan(repo, capsys)
    assert _workspace_queries(herdr_log) == 0
    set_herdr_workspace(repo, '"kaji"')
    if inherited is None:
        monkeypatch.delenv("HERDR_WORKSPACE_ID")
    assert _execute(repo, draft_id) == 0, capsys.readouterr().err
    draft = load_draft(_artifacts(repo), draft_id)
    assert created_workspaces(herdr_log) == [
        (f"kaji-series-{draft.series_id}", "w1"),
        ("kaji-watch", "w1"),
    ]
    assert draft.receipts.herdr_workspace_id == "w1"
    store = WatchStore(_artifacts(repo))
    assert [store.load_issue_origin(issue) for issue in (101, 102)] == ["w1", "w1"]
    loop = [args[3] for args in read_calls(herdr_log) if args[:2] == ["pane", "run"]][-1]
    assert "--herdr-workspace w1" in loop
    # 1 回の操作で解決は 1 回だけ（シリーズと監視で同じ結果を使う）
    assert _workspace_queries(herdr_log) == 1


@pytest.mark.medium
@pytest.mark.parametrize("case", sorted(_FAILURES))
def test_execute_resolution_failure_changes_nothing(
    repo: Path,
    execute_provider: _ExecuteProvider,
    herdr_log: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
) -> None:
    draft_id = _plan(repo, capsys)
    before = load_draft(_artifacts(repo), draft_id).model_dump()
    head = _git(repo, "rev-parse", "HEAD")
    word = _inject(repo, monkeypatch, case)
    assert _execute(repo, draft_id) == 2
    _assert_guidance(capsys.readouterr().err, word)
    assert load_draft(_artifacts(repo), draft_id).model_dump() == before
    assert not (repo / ".kaji" / "series").exists()
    assert _git(repo, "rev-parse", "HEAD") == head
    assert _git(repo.parent / "remote.git", "rev-parse", "main") == head
    assert execute_provider.add_calls == []
    assert not (_artifacts(repo) / "_watch" / "origins").exists()
    assert [args for args in read_calls(herdr_log) if args[:2] != ["workspace", "list"]] == []


@pytest.mark.medium
def test_execute_rejects_changed_destination_and_resumes_when_restored(
    repo: Path,
    execute_provider: _ExecuteProvider,
    herdr_log: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """記録済みの draft は、設定を変えたら変更前に止め、戻せば同じ draft で続けられる。"""
    draft_id = _plan(repo, capsys)
    set_herdr_workspace(repo, '"kaji"')
    execute_provider.fail_after_edit = True
    assert _execute(repo, draft_id) == 3
    before = load_draft(_artifacts(repo), draft_id).model_dump()
    head = _git(repo, "rev-parse", "HEAD")
    labels = list(execute_provider.add_calls)
    capsys.readouterr()

    set_herdr_workspace(repo, '"charcuterie"')
    assert _execute(repo, draft_id) == 2
    message = capsys.readouterr().err
    _assert_guidance(message, draft_id)
    assert "w1" in message and "wGV" in message
    assert load_draft(_artifacts(repo), draft_id).model_dump() == before
    assert _git(repo, "rev-parse", "HEAD") == head
    assert execute_provider.add_calls == labels
    assert created_workspaces(herdr_log) == []

    set_herdr_workspace(repo, '"kaji"')
    assert _execute(repo, draft_id) == 0
    assert {workspace for _, workspace in created_workspaces(herdr_log)} == {"w1"}


@pytest.mark.medium
def test_watch_start_and_once_use_configured_workspace(repo: Path, herdr_log: Path) -> None:
    set_herdr_workspace(repo, '"charcuterie"', local=False)
    set_herdr_workspace(repo, '"kaji"')
    assert main(["watch", "start", "--workdir", str(repo)]) == 0
    assert created_workspaces(herdr_log) == [("kaji-watch", "w1")]
    assert main(["watch", "once", "--workdir", str(repo)]) == 0
    origin = WatchStore(_artifacts(repo)).load_origin()
    assert origin is not None and origin.herdr_workspace_id == "w1"


@pytest.mark.medium
@pytest.mark.parametrize("action", ["start", "once"])
@pytest.mark.parametrize("case", sorted(_FAILURES))
def test_watch_resolution_failure_writes_nothing(
    repo: Path,
    herdr_log: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: str,
    action: str,
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise AssertionError("must not run a poll")

    monkeypatch.setattr(service, "run_once", fail)
    word = _inject(repo, monkeypatch, case)
    assert main(["watch", action, "--workdir", str(repo)]) == 2
    _assert_guidance(capsys.readouterr().err, word)
    # lock ファイル・記録・タブを作らない
    assert not (_artifacts(repo) / "_watch").exists()
    assert [args for args in read_calls(herdr_log) if args[:2] != ["workspace", "list"]] == []


@pytest.mark.medium
def test_watch_start_while_running_keeps_its_origin(
    repo: Path, herdr_log: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_herdr_workspace(repo, '"kaji"')
    holder = WatchStore(_artifacts(repo))
    holder.acquire_lock("wGV:p9")
    holder.save_origin("wGV", "wGV:p9")
    try:
        assert main(["watch", "start", "--workdir", str(repo)]) == 0
    finally:
        holder.release_lock()
    assert "watch already running (pane wGV:p9)" in capsys.readouterr().out
    assert created_workspaces(herdr_log) == []
    origin = holder.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wGV"


@pytest.mark.medium
def test_watch_once_while_running_keeps_its_files(
    repo: Path, herdr_log: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_herdr_workspace(repo, '"kaji"')
    holder = WatchStore(_artifacts(repo))
    holder.acquire_lock("wGV:p9")
    holder.save_origin("wGV", "wGV:p9")

    def snapshot() -> dict[Path, bytes]:
        root = _artifacts(repo) / "_watch"
        return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

    before = snapshot()
    assert any(path.name == ORIGIN_FILE for path in before)
    try:
        assert main(["watch", "once", "--workdir", str(repo)]) == 2
        assert snapshot() == before
    finally:
        holder.release_lock()
    assert "watch is running" in capsys.readouterr().err
    assert created_workspaces(herdr_log) == []


# ---------------------------------------------------------------------------
# Medium: 起動先を新しく決めない操作は、未設定のまま動き、名前解決をしない
# ---------------------------------------------------------------------------


def _event(repo: Path, **overrides: Any) -> Path:
    fields: dict[str, Any] = {
        "key": "101:aborted:261115000000",
        "kind": "aborted",
        "issue": 101,
        "detected_at": "2026-11-15T03:00:00+00:00",
        "run_id": "261115000000",
        "workflow": "dev",
        "step": "implement",
        "attempt": 1,
        "failed_step": "implement",
        "anchor": "member:261115000000",
        "herdr_workspace_id": "wA",
    }
    return WatchStore(_artifacts(repo)).write_event(WatchEventFile(**{**fields, **overrides}))


@pytest.mark.medium
@pytest.mark.parametrize(
    "argv",
    [
        ["watch", "status"],
        ["watch", "events"],
        ["watch", "recoveries"],
        ["watch", "once", "--dry-run"],
    ],
)
def test_read_only_operations_do_not_need_the_setting(
    repo: Path, herdr_log: Path, argv: list[str]
) -> None:
    assert main([*argv, "--workdir", str(repo)]) == 0
    assert _workspace_queries(herdr_log) == 0


@pytest.mark.medium
def test_record_and_retry_do_not_need_the_setting(repo: Path, herdr_log: Path) -> None:
    idle = _event(repo, key="101:pane_idle:1", kind="pane_idle")
    argv = ["watch", "record", "--event", str(idle), "--outcome", "still-working"]
    assert main([*argv, "--workdir", str(repo)]) == 0
    event = _event(repo)
    argv = ["watch", "retry", "--event", str(event), "--reason", "x"]
    assert main([*argv, "--workdir", str(repo)]) == 0
    assert [workspace for _, workspace in created_workspaces(herdr_log)] == ["wA"]
    assert _workspace_queries(herdr_log) == 0


@pytest.mark.medium
def test_send_continue_does_not_need_the_setting(
    repo: Path, herdr_log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "send_continue", lambda deps, event: {"result": "sent"})
    argv = ["watch", "send-continue", "--event", str(_event(repo))]
    assert main([*argv, "--workdir", str(repo)]) == 0
    assert _workspace_queries(herdr_log) == 0


@pytest.mark.medium
def test_internal_loop_uses_its_argument(
    repo: Path, herdr_log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "POLL_INTERVAL_SECONDS", 0)
    assert watch_main.main(["--workdir", str(repo), "--herdr-workspace", "wA"]) == 0
    origin = WatchStore(_artifacts(repo)).load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wA"
    assert _workspace_queries(herdr_log) == 0
