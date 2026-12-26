"""Medium: ``gh`` が返らないときの ``kaji watch``（Issue #783）。

常駐監視は次の周が読み直すので、周の中ではやり直さない。1 周で終わる入口（``status`` / ``once``）は、
次の周がないので 1 回やり直す。provider は本物を使い、``gh`` の起動だけを代役に替える。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from kaji_harness.commands.main import main
from kaji_harness.watch import __main__ as watch_main
from kaji_harness.watch import service
from kaji_harness.watch.constants import CONTRACT_LABELS
from kaji_harness.watch.loop import PollResult, WatchDeps, run_once
from tests.gh_helpers import HangingGh
from tests.runstate_helpers import write_config
from tests.test_watch_loop import FakeHerdr

pytestmark = pytest.mark.medium

_REAL_RUN = subprocess.run
#: 1 周の最初の読み取り。
FIRST_SEARCH = "labels=state%3Aplanned"


def _respond(args: list[str]) -> str:
    issue = {"number": 101, "title": "t", "body": "", "labels": [{"name": "state:running"}]}
    if args[:2] == ["label", "list"]:
        return json.dumps([{"name": name} for name in CONTRACT_LABELS])
    if args[0] == "api":
        found = [{**issue, "state": "open"}] if "labels=state%3Arunning" in args[-1] else []
        return json.dumps([found])
    if args[:2] == ["issue", "view"]:
        return json.dumps({**issue, "state": "OPEN"})
    assert args[:2] == ["issue", "edit"], args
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
    monkeypatch.setattr(service, "default_herdr", lambda context: FakeHerdr())
    monkeypatch.setattr(watch_main, "default_herdr", lambda context: FakeHerdr())
    return outside_project_tmp_path


def _install(monkeypatch: pytest.MonkeyPatch, hang: dict[str, int]) -> HangingGh:
    gh = HangingGh(_respond, hang)

    def run(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        # worktree の解決に使う git は、本物を起動する
        return gh(argv, **kwargs) if argv[0] == "gh" else _REAL_RUN(argv, **kwargs)

    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("subprocess.run", run)
    return gh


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
    assert gh.count("--add-label state:planned") == gh.count("--remove-label state:running") == 1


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
    monkeypatch.setattr(
        "kaji_harness.watch.preflight.resolve_configured_workspace", lambda *_a, **_k: "w1"
    )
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
