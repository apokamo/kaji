"""Medium tests: ``kaji watch`` observes the pane of a running step (Issue #709).

runner と同じ関数で書いた artifact と、実際の token の形（pane の ``kaji_run`` は run ディレクトリの
ID とは別の UUID）を使う。Herdr は CLI の境界（``_run_herdr``）だけを差し替え、``CliHerdrClient`` は
実物を通す。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from kaji_harness import continue_ledger
from kaji_harness.errors import StepTimeoutError
from kaji_harness.interactive_terminal_herdr import (
    _register_continue_owner,
    execute_interactive_terminal_herdr,
)
from kaji_harness.models import Step
from kaji_harness.runstate.process import current_process_record
from kaji_harness.runstate.query import collect_status
from kaji_harness.watch.herdr import CliHerdrClient
from kaji_harness.watch.loop import WatchDeps, run_once
from kaji_harness.watch.models import WatchRecord
from tests.runstate_helpers import end, start, step_start, write_run
from tests.test_interactive_terminal_herdr_session import _HERDR, _ORIGIN, FakeHerdr
from tests.test_watch_loop import DEAD_PID, NOW, FakeIssue, FakeProvider

pytestmark = pytest.mark.medium

RUN_ID = "261223192100"
RUN_TOKEN = "29b4037f-d5d6-43a7-8ef4-bab17e84b17f"
OTHER_TOKEN = "7c9f3a52-4c3e-4b0e-9d0f-0a4a4c1f5e11"
PANE = "w1:p16Z"
STEP = "question"


@dataclass
class WatchHerdrCli(FakeHerdr):
    """``agent_status`` とタブの操作を足した fake の ``herdr`` CLI。"""

    agent_status: str | None = "idle"
    tabs: list[dict[str, str]] = field(default_factory=list)

    def _info(self, pane: Any) -> dict[str, object]:
        info = super()._info(pane)
        if self.agent_status is not None:
            info["agent_status"] = self.agent_status
        return info

    def _dispatch(self, arguments: list[str]) -> str:
        command = arguments[:2]
        if command == ["tab", "list"]:
            return json.dumps({"result": {"type": "tab_list", "tabs": self.tabs}})
        if command == ["tab", "create"]:
            label = arguments[arguments.index("--label") + 1]
            tab = {"tab_id": f"w1:t{len(self.tabs) + 1}", "label": label, "workspace_id": "w1"}
            self.tabs.append(tab)
            root = {"pane_id": f"w1:triage{len(self.tabs)}"}
            return json.dumps({"result": {"type": "tab_created", "tab": tab, "root_pane": root}})
        return super()._dispatch(arguments)


@pytest.fixture
def cli() -> Iterator[WatchHerdrCli]:
    herdr = WatchHerdrCli()
    herdr.add(PANE, tokens={"kaji_origin": _ORIGIN, "kaji_run": RUN_TOKEN})
    with patch(f"{_HERDR}._run_herdr", side_effect=herdr):
        yield herdr


class Watch:
    """1 件の実行中の Issue を監視する ``kaji watch``。"""

    def __init__(self, root: Path) -> None:
        self.now = NOW
        self.artifacts = root / ".kaji-artifacts"
        self.deps = WatchDeps(
            provider=FakeProvider({101: FakeIssue(labels={"state:running"})}),
            artifacts_dir=self.artifacts,
            repo_root=root,
            repo="o/r",
            notify_command=None,
            herdr=CliHerdrClient("herdr"),
            now=lambda: self.now,
            herdr_workspace="w1",
        )

    def poll(self, *, minutes: int = 3) -> list[str]:
        """1 周回して、これまでに出た event の種類を返す。"""
        run_once(self.deps)
        self.now += timedelta(minutes=minutes)
        return self.kinds()

    def kinds(self) -> list[str]:
        return [event.kind for event in self.deps.store.load_state().events.values()]

    def event(self, kind: str) -> dict[str, Any]:
        """``kind`` の event ファイル。"""
        found = [e for e in self.deps.store.load_state().events.values() if e.kind == kind]
        assert len(found) == 1
        return dict(json.loads(Path(found[0].event_file).read_text(encoding="utf-8")))

    def idle_polls(self) -> int | None:
        counter = self.deps.store.load_state().pane_idle.get("101")
        return counter.idle_polls if counter is not None else None


def _running_run(artifacts: Path) -> Path:
    """runner が step の実行中に残す artifact（``pane-metadata.json`` はまだ無い）を作る。"""
    run_dir = write_run(
        artifacts,
        "101",
        RUN_ID,
        [start(), step_start(STEP)],
        process=current_process_record("run", run_id=RUN_ID),
    )
    attempt = run_dir / "steps" / STEP / "attempt-001"
    attempt.mkdir(parents=True)
    _register_continue_owner(attempt, pane_id=PANE, origin_pane=_ORIGIN, run_id=RUN_TOKEN)
    return attempt


@pytest.fixture
def watch(tmp_path: Path, cli: WatchHerdrCli) -> Watch:
    watcher = Watch(tmp_path)
    _running_run(watcher.artifacts)
    return watcher


@pytest.mark.parametrize("status", ["idle", "done", "blocked", "unknown"])
def test_waiting_step_pane_raises_pane_idle_on_second_poll(
    watch: Watch, cli: WatchHerdrCli, status: str
) -> None:
    cli.agent_status = status
    assert watch.poll() == []
    assert watch.poll() == ["pane_idle"]
    event = watch.event("pane_idle")
    assert event["key"] == f"101:pane_idle:{RUN_ID}:{STEP}:1:0"
    assert event["pane"] == {
        "backend": "herdr",
        "pane_id": PANE,
        "origin_pane": _ORIGIN,
        "kaji_run": RUN_TOKEN,
    }
    assert [tab["label"] for tab in cli.tabs] == ["watch-triage-101"]


def test_working_step_pane_raises_nothing(watch: Watch, cli: WatchHerdrCli) -> None:
    cli.agent_status = "working"
    for _ in range(4):
        assert watch.poll() == []
    assert watch.idle_polls() == 0


def _foreign(cli: WatchHerdrCli) -> None:
    cli.panes[PANE].tokens["kaji_run"] = OTHER_TOKEN


def _gone(cli: WatchHerdrCli) -> None:
    del cli.panes[PANE]


def _no_status(cli: WatchHerdrCli) -> None:
    cli.agent_status = None


@pytest.mark.parametrize("unconfirmed", [_foreign, _gone, _no_status])
def test_unconfirmed_pane_is_not_counted(
    watch: Watch, cli: WatchHerdrCli, unconfirmed: Any
) -> None:
    """別の run の pane・消えた pane・状態の無い応答は、自分の step の pane として扱わない。"""
    unconfirmed(cli)
    for _ in range(4):
        assert watch.poll() == []
    assert watch.idle_polls() == 0


def test_temporary_query_failure_keeps_the_count(watch: Watch, cli: WatchHerdrCli) -> None:
    assert watch.poll() == []
    pane = cli.panes.pop(PANE)
    assert watch.poll() == []
    assert watch.idle_polls() == 1
    cli.panes[PANE] = pane
    assert watch.poll() == ["pane_idle"]


@pytest.mark.parametrize("at_deadline", ["working", "idle"])
def test_ledger_read_failure_does_not_revive_an_expired_wait(
    watch: Watch, cli: WatchHerdrCli, monkeypatch: pytest.MonkeyPatch, at_deadline: str
) -> None:
    """台帳を 1 周読めなくても、作業の再開で失効した ``wait`` の ``pane_idle`` を出し直さない。"""
    assert watch.poll() == []
    assert watch.poll() == ["pane_idle"]
    tracked = next(iter(watch.deps.store.load_state().events.values()))
    # ``record`` は実時刻で期限を検証するので、``wait`` の行は store に直接書く
    watch.deps.store.append_record(
        WatchRecord(
            event_key=tracked.key,
            outcome="wait",
            recorded_at=watch.now.isoformat(),
            until=(NOW + timedelta(minutes=30)).isoformat(),
            judge="test",
        )
    )
    cli.tabs.clear()

    with monkeypatch.context() as broken:
        broken.setattr(continue_ledger, "peek_owner", _unreadable)
        assert watch.poll() == ["pane_idle"]
    assert watch.idle_polls() == 2

    cli.agent_status = "working"
    while watch.now < NOW + timedelta(minutes=30):
        assert watch.poll() == ["pane_idle"]
    cli.agent_status = at_deadline
    assert watch.poll() == ["pane_idle"]
    assert cli.tabs == []


def _unreadable(attempt_dir: Path) -> None:
    raise OSError("temporary read failure")


@pytest.mark.parametrize("unconfirmed", [_foreign, _gone])
def test_log_stall_with_unconfirmed_pane_has_no_pane(
    watch: Watch, cli: WatchHerdrCli, unconfirmed: Any
) -> None:
    """``log_stall`` は出すが、所有を確認できない pane は triage に渡さない。"""
    unconfirmed(cli)
    assert watch.poll(minutes=90) == []
    assert watch.poll() == ["log_stall"]
    event = watch.event("log_stall")
    assert event["pane"] is None
    # 検知時点の ``kaji status`` の記録はそのまま写す
    assert event["status_document"]["issues"][0]["latest_run"]["pane"]["pane_id"] == PANE


def test_log_stall_with_confirmed_pane_keeps_the_pane(watch: Watch, cli: WatchHerdrCli) -> None:
    cli.agent_status = "working"
    assert watch.poll(minutes=90) == []
    assert watch.poll() == ["log_stall"]
    pane = watch.event("log_stall")["pane"]
    assert (pane["pane_id"], pane["kaji_run"]) == (PANE, RUN_TOKEN)


def test_aborted_event_keeps_the_pane_without_query(tmp_path: Path, cli: WatchHerdrCli) -> None:
    """``aborted`` の ``pane`` は、所有を確認しなくても今までどおり写す。"""
    watcher = Watch(tmp_path)
    write_run(
        watcher.artifacts,
        "101",
        RUN_ID,
        [start(), step_start(STEP), end("ERROR")],
        process=current_process_record("run", run_id=RUN_ID).model_copy(update={"pid": DEAD_PID}),
        panes={(STEP, 1): {"pane_id": PANE, "origin_pane": _ORIGIN, "kaji_run": RUN_TOKEN}},
    )
    assert watcher.poll() == ["aborted"]
    assert watcher.event("aborted")["pane"]["pane_id"] == PANE
    assert cli.calls_of("get") == []


class _Clock:
    """``sleep`` で進み、待機の途中で観測を 1 回だけ行う fake の ``time``。"""

    def __init__(self, observe: Any) -> None:
        self.now = 0.0
        self.observe = observe
        self.observed: list[Any] = []

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        if not self.observed:
            self.observed.append(self.observe())


def test_status_shows_the_pane_while_the_runner_waits(tmp_path: Path) -> None:
    """runner の待機中（verdict の前）に、runner が付けた token と同じ値が見える。"""
    artifacts = tmp_path / ".kaji-artifacts"
    run_dir = write_run(
        artifacts,
        "101",
        RUN_ID,
        [start(), step_start(STEP)],
        process=current_process_record("run", run_id=RUN_ID),
    )
    attempt = run_dir / "steps" / STEP / "attempt-001"
    attempt.mkdir(parents=True)
    prompt = attempt / "prompt.txt"
    prompt.write_text("do work", encoding="utf-8")
    herdr = WatchHerdrCli(agent_status="working")

    def observe() -> tuple[Any, dict[str, dict[str, str]], bool]:
        run = collect_status(artifacts, ["101"])["issues"][0]["latest_run"]
        tokens = {pane.pane_id: dict(pane.tokens) for pane in herdr.panes.values()}
        return run, tokens, (attempt / "pane-metadata.json").exists()

    clock = _Clock(observe)
    with (
        patch(f"{_HERDR}._run_herdr", side_effect=herdr),
        patch(f"{_HERDR}._preflight_herdr", return_value=("herdr", _ORIGIN, "herdr 0.9.5")),
        patch(f"{_HERDR}._wait_for_herdr_launcher_start"),
        patch(f"{_HERDR}.time", clock),
        pytest.raises(StepTimeoutError),
    ):
        execute_interactive_terminal_herdr(
            step=Step(id=STEP, skill="implement", agent="claude"),
            prompt_path=prompt,
            verdict_path=attempt / "verdict.yaml",
            workdir=tmp_path,
            timeout=30,
        )
    run, tokens, metadata_exists = clock.observed[0]
    assert metadata_exists is False
    assert run["termination"] == "running"
    pane = run["pane"]
    assert pane["backend"] == "herdr"
    assert tokens[pane["pane_id"]]["kaji_origin"] == pane["origin_pane"] == _ORIGIN
    assert tokens[pane["pane_id"]]["kaji_run"] == pane["kaji_run"] != run["run_id"]
