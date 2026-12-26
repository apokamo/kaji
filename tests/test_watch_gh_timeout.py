"""Medium: ``gh`` が返らないときの ``kaji watch``（Issue #783）。

常駐監視は次の周が読み直すので、周の中ではやり直さない。1 周で終わる入口（``status`` / ``once``）は、
次の周がないので 1 回やり直し、書き込みを確かめられなければ失敗にする。provider は本物を使い、
``gh`` の起動だけを代役に替える。
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from kaji_harness.commands.main import main
from kaji_harness.watch import __main__ as watch_main
from kaji_harness.watch import service
from kaji_harness.watch.constants import CONTRACT_LABELS
from kaji_harness.watch.loop import PollResult, WatchDeps, run_once
from tests.gh_helpers import HangingGh
from tests.runstate_helpers import end, start, step_start, write_config
from tests.test_watch_loop import FakeHerdr, _write_ended_run

pytestmark = pytest.mark.medium

_REAL_RUN = subprocess.run
#: 1 周の最初の読み取り。
FIRST_SEARCH = "labels=state%3Aplanned"


ADD_LABEL = "--add-label state:planned"
REMOVE_LABEL = "--remove-label state:running"
REPORT = "issue comment 101"
MAYBE_DONE = "The change may already be done on GitHub"


@dataclass
class FakeGitHub:
    """Issue #101 だけがある GitHub。

    Attributes:
        hung_writes_land: 時間切れになった書き込みが、GitHub では済んでいるか。
        fail_once: この文字列を含む ``gh`` を、1 回だけ終了コード 1 で失敗させる。
    """

    hung_writes_land: bool = False
    fail_once: str | None = None
    labels: set[str] = field(default_factory=lambda: {"state:running"})
    comments: list[str] = field(default_factory=list)

    def respond(self, args: list[str]) -> str:
        labels = [{"name": name} for name in sorted(self.labels)]
        issue = {"number": 101, "title": "t", "body": "", "labels": labels}
        if args[:2] == ["label", "list"]:
            return json.dumps([{"name": name} for name in CONTRACT_LABELS])
        if args[0] == "api" and "/issues/101/comments" in args[-1]:
            return json.dumps([[{"body": body} for body in self.comments]])
        if args[0] == "api":
            wanted = [name for name in self.labels if name.replace(":", "%3A") in args[-1]]
            return json.dumps([[{**issue, "state": "open"}] if wanted else []])
        if args[:2] == ["issue", "view"]:
            return json.dumps({**issue, "state": "OPEN"})
        if args[:2] == ["issue", "comment"]:
            self.comments.append(args[args.index("--body") + 1])
            return "https://github.com/owner/name/issues/101#issuecomment-1\n"
        assert args[:2] == ["issue", "edit"], args
        for option, value in zip(args, args[1:], strict=False):
            if option == "--add-label":
                self.labels.add(value)
            elif option == "--remove-label":
                self.labels.discard(value)
        return ""


@pytest.fixture
def repo(outside_project_tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = write_config(outside_project_tmp_path)
    path.write_text(path.read_text(encoding="utf-8") + "\n[watch]\n", encoding="utf-8")
    (path.parent / "config.local.toml").write_text(
        '[execution]\nherdr_workspace = "kaji"\n', encoding="utf-8"
    )
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_PANE_ID", "p_1")
    monkeypatch.setenv("HERDR_WORKSPACE_ID", "w1")
    monkeypatch.setattr("kaji_harness.watch.preflight.resolve_herdr_cli", lambda: "/usr/bin/herdr")
    monkeypatch.setattr(
        "kaji_harness.watch.preflight.resolve_configured_workspace", lambda *_a, **_k: "w1"
    )
    monkeypatch.setattr(service, "default_herdr", lambda context: FakeHerdr())
    monkeypatch.setattr(watch_main, "default_herdr", lambda context: FakeHerdr())
    return outside_project_tmp_path


def _install(
    monkeypatch: pytest.MonkeyPatch, hang: dict[str, int], github: FakeGitHub | None = None
) -> HangingGh:
    github = github or FakeGitHub()
    gh = HangingGh(github.respond, hang)

    # Any にする理由: 本物の subprocess.run にもそのまま渡すので、値の型が引数ごとに違う
    def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        # worktree の解決に使う git は、本物を起動する
        if argv[0] != "gh":
            return _REAL_RUN(argv, **kwargs)
        if github.fail_once and github.fail_once in " ".join(argv):
            github.fail_once = None
            return subprocess.CompletedProcess(argv, 1, "", "HTTP 502")
        try:
            return gh(argv, **kwargs)
        except subprocess.TimeoutExpired:
            if github.hung_writes_land:
                github.respond(argv[1:])
            raise

    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("subprocess.run", run)
    return gh


def _stop_the_run(repo: Path) -> None:
    """#101 の run を失敗で終わらせる（ラベルが ``aborted`` になり、停止の報告が投稿される）。"""
    events = [start(), step_start("implement"), end("ERROR")]
    _write_ended_run(repo / ".kaji-artifacts", "261115000000", events)


def test_loop_skips_the_round_and_decides_in_the_next(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gh = _install(monkeypatch, {FIRST_SEARCH: 1, "label list": 1})
    rounds: list[tuple[PollResult, int]] = []

    def two_rounds(deps: WatchDeps, *, pane_id: str | None) -> str:
        for _ in range(2):
            rounds.append((run_once(deps), gh.count(FIRST_SEARCH)))
        return "watch finished"

    monkeypatch.setattr(watch_main, "run_loop", two_rounds)
    assert watch_main.main(["--workdir", str(repo), "--herdr-workspace", "w1"]) == 0
    # 起動時のラベルの確認には次の周がないので、やり直す
    assert gh.count("label list") == 2
    (skipped, launches), (decided, _) = rounds
    assert (skipped.exit, skipped.plan, launches) == (False, {}, 1)
    assert [entry["issue"] for entry in decided.plan["issues"]] == [101]
    # ラベルの追加と削除は別の書き込みで、それぞれ 1 回だけ送る
    assert gh.count("issue edit 101") == 2
    assert gh.count(ADD_LABEL) == gh.count(REMOVE_LABEL) == 1


@pytest.mark.parametrize("hung_writes_land", [True, False])
@pytest.mark.parametrize("write", [ADD_LABEL, REMOVE_LABEL, REPORT])
def test_loop_checks_a_hung_write_in_the_next_round(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    write: str,
    hung_writes_land: bool,
) -> None:
    if write == REPORT:
        _stop_the_run(repo)
    github = FakeGitHub(hung_writes_land=hung_writes_land)
    gh = _install(monkeypatch, {write: 1}, github)
    rounds: list[PollResult] = []

    def two_rounds(deps: WatchDeps, *, pane_id: str | None) -> str:
        rounds.extend(run_once(deps) for _ in range(2))
        return "watch finished"

    monkeypatch.setattr(watch_main, "run_loop", two_rounds)
    assert watch_main.main(["--workdir", str(repo), "--herdr-workspace", "w1"]) == 0
    assert [(r.exit, r.unconfirmed) for r in rounds] == [(False, (101,)), (False, ())]
    assert MAYBE_DONE in capsys.readouterr().err
    assert gh.count(write) == (1 if hung_writes_land else 2)
    assert len(github.comments) == (write == REPORT)


@pytest.mark.parametrize("hang", ["label list", FIRST_SEARCH])
@pytest.mark.parametrize(
    "argv", [["status", "--json"], ["once", "--dry-run"], ["once"]], ids=" ".join
)
def test_single_round_gives_the_same_result_after_one_hang(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    hang: str,
) -> None:
    documents = []
    for hangs in ({}, {hang: 1}):
        gh = _install(monkeypatch, hangs)
        assert main(["watch", *argv, "--workdir", str(repo)]) == 0
        assert gh.count(hang) == 1 + len(hangs)
        document = json.loads(capsys.readouterr().out)
        document.pop("generated_at")
        documents.append(document)
    assert [entry["issue"] for entry in documents[0]["issues"]] == [101]
    assert documents[0] == documents[1]


def _assert_unconfirmed(capsys: pytest.CaptureFixture[str]) -> None:
    """計画を出したうえで、確かめられなかった Issue と、次にすることを示している。"""
    out, err = capsys.readouterr()
    assert [entry["issue"] for entry in json.loads(out)["issues"]] == [101]
    assert "Error: GitHub updates were not confirmed for #101. They may already be done." in err
    assert "Run 'kaji watch once' again" in err


@pytest.mark.parametrize("hung_writes_land", [True, False])
@pytest.mark.parametrize("write", [ADD_LABEL, REMOVE_LABEL, REPORT])
def test_once_fails_when_a_hung_write_is_not_confirmed(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    write: str,
    hung_writes_land: bool,
) -> None:
    if write == REPORT:
        _stop_the_run(repo)
    github = FakeGitHub(hung_writes_land=hung_writes_land)
    gh = _install(monkeypatch, {write: 1}, github)
    once = ["watch", "once", "--workdir", str(repo)]
    assert main(once) == 3
    _assert_unconfirmed(capsys)
    assert gh.count(write) == 1
    # もう一度実行すると、GitHub で済んでいない分だけを送る
    assert main(once) == 0
    assert gh.count(write) == (1 if hung_writes_land else 2)
    assert github.labels == {"state:aborted" if write == REPORT else "state:planned"}
    assert len(github.comments) == (write == REPORT)


def test_once_fails_when_the_read_after_a_write_fails(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """時間切れでない失敗でも、書き込みが済んだかどうかは例外から決められない。"""
    github = FakeGitHub(fail_once="issue view 101")
    gh = _install(monkeypatch, {}, github)
    once = ["watch", "once", "--workdir", str(repo)]
    assert main(once) == 3
    _assert_unconfirmed(capsys)
    assert main(once) == 0
    assert gh.count(ADD_LABEL) == gh.count(REMOVE_LABEL) == 1
    assert github.labels == {"state:planned"}
