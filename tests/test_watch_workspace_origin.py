"""Tests: tabs are created in the workspace of the launching pane (Issue #627).

``kaji watch`` のタブ（``kaji-watch``・triage・再試行）が、画面で開いている workspace ではなく
記録された起動元 workspace に作られることを、Herdr を偽物に差し替えて確かめる。
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from kaji_harness.errors import CLIExecutionError, WatchPreconditionError
from kaji_harness.watch import __main__ as watch_main
from kaji_harness.watch import service
from kaji_harness.watch.herdr import TabRef
from kaji_harness.watch.loop import WatchDeps, run_once
from kaji_harness.watch.models import (
    EventOrigin,
    IssueOrigin,
    WatchEventFile,
    WatchOrigin,
)
from kaji_harness.watch.store import RECORDS_FILE, WatchStore
from tests.runstate_helpers import end, start, step_start
from tests.test_watch_loop import (
    FakeHerdr,
    FakeIssue,
    FakeProvider,
    _context,
    _deps,
    _write_ended_run,
)

EVENT_KEY = "101:aborted:261115000000"


def _artifacts(tmp_path: Path) -> Path:
    return tmp_path / ".kaji-artifacts"


def _aborted(tmp_path: Path, workspace: str | None = "wA") -> tuple[FakeHerdr, WatchDeps]:
    _write_ended_run(
        _artifacts(tmp_path), "261115000000", [start(), step_start("implement"), end("ERROR")]
    )
    herdr = FakeHerdr()
    provider = FakeProvider({101: FakeIssue(labels={"state:running"})})
    return herdr, _deps(tmp_path, provider, herdr, workspace=workspace)


def _workflow(tmp_path: Path) -> None:
    path = tmp_path / ".kaji" / "wf" / "official" / "feature.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("name: dev\nsteps: []\n", encoding="utf-8")


def _legacy_event(tmp_path: Path) -> Path:
    """作り先を持たない旧 event（この修正より前の kaji が書いた event）。"""
    event = WatchEventFile(
        key=EVENT_KEY,
        kind="aborted",
        issue=101,
        detected_at="2026-11-15T03:00:00+00:00",
        run_id="261115000000",
        workflow="dev",
        step="implement",
        attempt=1,
        failed_step="implement",
        anchor="member:261115000000",
    )
    return WatchStore(_artifacts(tmp_path)).write_event(event)


# ---------------------------------------------------------------------------
# Small: models
# ---------------------------------------------------------------------------


@pytest.mark.small
def test_origin_models_are_strict() -> None:
    origin = WatchOrigin(herdr_workspace_id="w1", pane_id="w1:p1", recorded_at="t")
    assert origin.schema_version == 1
    with pytest.raises(ValidationError):
        WatchOrigin.model_validate({"herdr_workspace_id": "w1", "recorded_at": "t", "x": 1})
    with pytest.raises(ValidationError):
        IssueOrigin(issue=101, herdr_workspace_id="", recorded_at="t")
    with pytest.raises(ValidationError):
        EventOrigin.model_validate(
            {"event_key": "k", "herdr_workspace_id": "w1", "source": "env", "recorded_at": "t"}
        )


@pytest.mark.small
def test_legacy_event_file_without_workspace_still_parses() -> None:
    legacy = {
        "schema_version": 1,
        "key": EVENT_KEY,
        "kind": "aborted",
        "issue": 101,
        "detected_at": "2026-11-15T03:00:00+00:00",
    }
    event = WatchEventFile.model_validate_json(json.dumps(legacy))
    assert event.herdr_workspace_id is None


# ---------------------------------------------------------------------------
# Medium: store
# ---------------------------------------------------------------------------


@pytest.mark.medium
def test_store_origin_round_trip_and_missing_or_broken(tmp_path: Path) -> None:
    store = WatchStore(_artifacts(tmp_path))
    assert store.load_origin() is None
    assert store.load_issue_origin(101) is None
    store.save_origin("wA", "wA:p1")
    store.save_issue_origin(101, "wB", "s101")
    origin = store.load_origin()
    assert origin is not None and (origin.herdr_workspace_id, origin.pane_id) == ("wA", "wA:p1")
    assert store.load_issue_origin(101) == "wB"
    record = store.load_issue_origin_record(101)
    assert record is not None and record.series_id == "s101"
    store.issue_origin_path(101).write_text("{broken", encoding="utf-8")
    assert store.load_issue_origin(101) is None


@pytest.mark.medium
def test_claim_event_origin_is_written_once(tmp_path: Path) -> None:
    store = WatchStore(_artifacts(tmp_path))
    assert store.load_event_origin(EVENT_KEY) is None
    calls: list[str] = []

    def first() -> tuple[str, str]:
        calls.append("first")
        return "wA", "loop_origin"

    def second() -> tuple[str, str]:
        calls.append("second")
        return "wB", "issue_origin"

    assert store.claim_event_origin(EVENT_KEY, first) == "wA"  # type: ignore[arg-type]
    assert store.claim_event_origin(EVENT_KEY, second) == "wA"  # type: ignore[arg-type]
    assert calls == ["first"]
    assert store.load_event_origin(EVENT_KEY) == "wA"
    assert store.claim_event_origin("other", lambda: None) is None
    assert not store.event_origin_path("other").exists()


# ---------------------------------------------------------------------------
# Medium: kaji watch start / loop / once
# ---------------------------------------------------------------------------


@pytest.mark.medium
def test_start_creates_watch_tab_in_caller_workspace_and_passes_it_to_loop(
    outside_project_tmp_path: Path,
) -> None:
    context = _context(outside_project_tmp_path)
    herdr = FakeHerdr()
    assert service.start(context, herdr) == "watch started (pane p_1)"  # type: ignore[arg-type]
    assert herdr.created_in == [("kaji-watch", "wA")]
    command = herdr.runs[0][1]
    assert "--herdr-workspace wA" in command
    store = WatchStore(outside_project_tmp_path / ".kaji-artifacts")
    # start 自身は origin.json を書かない（lock を取った loop だけが書く）
    assert store.load_origin() is None


@pytest.mark.medium
def test_start_while_locked_writes_nothing(outside_project_tmp_path: Path) -> None:
    context = _context(outside_project_tmp_path)
    holder = WatchStore(outside_project_tmp_path / ".kaji-artifacts")
    holder.acquire_lock("wA:p9")
    holder.save_origin("wA", "wA:p9")
    try:
        other = replace(context, herdr_workspace_id="wB")
        herdr = FakeHerdr()
        line = service.start(other, herdr)  # type: ignore[arg-type]
    finally:
        holder.release_lock()
    assert line == "watch already running (pane wA:p9)"
    assert herdr.created_in == [] and herdr.runs == []
    origin = holder.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wA"


@pytest.mark.medium
def test_start_without_workspace_is_precondition_error(outside_project_tmp_path: Path) -> None:
    context = replace(_context(outside_project_tmp_path), herdr_workspace_id=None)
    herdr = FakeHerdr()
    with pytest.raises(WatchPreconditionError):
        service.start(context, herdr)  # type: ignore[arg-type]
    assert herdr.created_in == []


@pytest.mark.medium
def test_start_reuses_shell_tab_only_in_caller_workspace(outside_project_tmp_path: Path) -> None:
    """#627 D6: 別 workspace のシェル待ち ``kaji-watch`` タブは再利用しない。"""
    context = _context(outside_project_tmp_path)
    herdr = FakeHerdr()
    herdr.tabs = [TabRef("w4:t1", "w4:p1", "kaji-watch", "w4")]
    herdr.foreground["w4:p1"] = ("shell_only", ["bash"])
    service.start(context, herdr)  # type: ignore[arg-type]
    assert herdr.created_in == [("kaji-watch", "wA")]
    assert herdr.runs[0][0] != "w4:p1"
    # 起動元にあるシェル待ちのタブは再利用する
    herdr2 = FakeHerdr()
    herdr2.tabs = [
        TabRef("w4:t1", "w4:p1", "kaji-watch", "w4"),
        TabRef("wA:t2", "wA:p2", "kaji-watch", "wA"),
    ]
    herdr2.foreground["w4:p1"] = ("shell_only", ["bash"])
    herdr2.foreground["wA:p2"] = ("shell_only", ["bash"])
    assert service.start(context, herdr2) == "watch started (pane wA:p2)"  # type: ignore[arg-type]
    assert herdr2.created_in == []


@pytest.mark.medium
def test_run_loop_records_origin_after_lock(tmp_path: Path) -> None:
    deps = _deps(tmp_path, FakeProvider({}), FakeHerdr(), workspace="wA")
    assert service.run_loop(deps, pane_id="wA:p1", sleep=lambda _: None) == "watch finished"
    origin = deps.store.load_origin()
    assert origin is not None and (origin.herdr_workspace_id, origin.pane_id) == ("wA", "wA:p1")


@pytest.mark.medium
def test_run_loop_that_loses_the_lock_writes_no_origin(tmp_path: Path) -> None:
    winner = _deps(tmp_path, FakeProvider({}), FakeHerdr(), workspace="wA")
    loser = _deps(tmp_path, FakeProvider({}), FakeHerdr(), workspace="wB")
    holder = WatchStore(_artifacts(tmp_path))
    holder.acquire_lock("wA:p1")
    holder.save_origin("wA", "wA:p1")
    try:
        line = service.run_loop(loser, pane_id="wB:p1", sleep=lambda _: None)
    finally:
        holder.release_lock()
    assert "watch already running" in line
    origin = winner.store.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wA"


@pytest.mark.medium
def test_competing_starts_keep_winner_origin_equal_to_its_tab_workspace(
    outside_project_tmp_path: Path,
) -> None:
    """A と B の ``start`` がどちらも未 lock を見る → lock を取った子 loop の起動元＝そのタブの workspace。"""
    artifacts = outside_project_tmp_path / ".kaji-artifacts"
    context = _context(outside_project_tmp_path)
    herdr = FakeHerdr()
    service.start(context, herdr)  # type: ignore[arg-type]
    service.start(replace(context, herdr_workspace_id="wB"), herdr)  # type: ignore[arg-type]
    assert herdr.created_in == [("kaji-watch", "wA"), ("kaji-watch", "wB")]
    command_a, command_b = herdr.runs[0][1], herdr.runs[1][1]
    assert "--herdr-workspace wA" in command_a and "--herdr-workspace wB" in command_b
    for first, second in (("wA", "wB"), ("wB", "wA")):
        store = WatchStore(artifacts)
        winner_store = WatchStore(artifacts)
        winner_store.acquire_lock(f"{first}:p")
        winner_store.save_origin(first, f"{first}:p")
        try:
            loser = replace(
                _deps(outside_project_tmp_path, FakeProvider({}), FakeHerdr()),
                herdr_workspace=second,
            )
            assert "already running" in service.run_loop(loser, pane_id=f"{second}:p")
            origin = store.load_origin()
            assert origin is not None and origin.herdr_workspace_id == first
        finally:
            winner_store.release_lock()


@pytest.mark.medium
def test_once_records_caller_origin_after_lock(tmp_path: Path) -> None:
    deps = _deps(tmp_path, FakeProvider({}), FakeHerdr(), workspace="wA")
    service.once(deps, dry_run=False, pane_id="wA:p1")
    origin = deps.store.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wA"
    service.once(replace(deps, herdr_workspace="wB"), dry_run=True, pane_id="wB:p1")
    origin = deps.store.load_origin()
    assert origin is not None and origin.herdr_workspace_id == "wA"


@pytest.mark.medium
def test_loop_entrypoint_without_workspace_exits_2_before_lock(
    outside_project_tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = watch_main.main(["--workdir", str(outside_project_tmp_path)])
    assert code == 2
    assert "--herdr-workspace" in capsys.readouterr().err
    store = WatchStore(outside_project_tmp_path / ".kaji-artifacts")
    assert store.lock_holder_pane() is None
    assert store.load_origin() is None


# ---------------------------------------------------------------------------
# Medium: event の作り先と triage
# ---------------------------------------------------------------------------


@pytest.mark.medium
def test_event_and_triage_use_loop_origin_not_process_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HERDR_WORKSPACE_ID", "wC")
    herdr, deps = _aborted(tmp_path, workspace="wA")
    run_once(deps)
    event = deps.store.read_event(deps.store.events_dir / "101-aborted-261115000000.json")
    assert event.herdr_workspace_id == "wA"
    state = deps.store.load_state().events[EVENT_KEY]
    assert (state.herdr_workspace_id, state.launch_status) == ("wA", "launched")
    assert herdr.created_in == [("watch-triage-101", "wA")]


@pytest.mark.medium
def test_event_uses_member_origin_when_recorded(tmp_path: Path) -> None:
    herdr, deps = _aborted(tmp_path, workspace="wA")
    deps.store.save_issue_origin(101, "wB", "s101")
    run_once(deps)
    state = deps.store.load_state().events[EVENT_KEY]
    assert state.herdr_workspace_id == "wB"
    assert herdr.created_in == [("watch-triage-101", "wB")]


@pytest.mark.medium
def test_detected_event_workspace_is_fixed_after_origin_changes(tmp_path: Path) -> None:
    herdr, deps = _aborted(tmp_path, workspace="wA")
    herdr.create_error = CLIExecutionError("herdr", 1, "transient")
    run_once(deps)
    assert deps.store.load_state().events[EVENT_KEY].herdr_workspace_id == "wA"
    # 周の途中で origin.json やループの起動元が変わっても、検知済み event の作り先は変わらない
    deps.store.save_origin("wB", "wB:p1")
    herdr.create_error = None
    run_once(replace(deps, herdr_workspace="wB"))
    assert [ws for _, ws in herdr.created_in] == ["wA", "wA"]


@pytest.mark.medium
def test_closed_origin_workspace_reaches_launch_failed_without_fallback(tmp_path: Path) -> None:
    """起動元 workspace が閉じられていた: 画面依存で作り直さず、既存の起動失敗の扱いに乗る。"""
    herdr, deps = _aborted(tmp_path, workspace="wGONE")
    herdr.create_error = CLIExecutionError(
        "herdr", 1, '{"error":{"code":"workspace_not_found","message":"workspace wGONE not found"}}'
    )
    for _ in range(3):
        run_once(deps)
    state = deps.store.load_state().events[EVENT_KEY]
    assert (state.launch_status, state.launch_attempts) == ("launch_failed", 3)
    assert {ws for _, ws in herdr.created_in} == {"wGONE"}


@pytest.mark.medium
def test_legacy_event_triage_claims_origin_once_and_retry_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """旧 event E → loop(wA) が triage を起動 → loop(wB) に替わる → retry(環境 wC) は wA に作る。"""
    from kaji_harness.watch.models import EventState

    monkeypatch.setenv("HERDR_WORKSPACE_ID", "wC")
    _workflow(tmp_path)
    path = _legacy_event(tmp_path)
    herdr, deps = _aborted(tmp_path, workspace="wA")
    store = deps.store
    state = store.load_state()
    state.events[EVENT_KEY] = EventState(
        key=EVENT_KEY,
        kind="aborted",
        issue=101,
        run_id="261115000000",
        detected_at="2026-11-15T03:00:00+00:00",
        event_file=str(path),
    )
    store.save_state(state)
    from kaji_harness.watch import loop as loop_mod

    facts = loop_mod.collect_facts(deps, state)
    issues = {issue.issue: issue for issue in facts.issues}
    ledger = loop_mod._ledger(state, store)
    loop_mod._launch_triage(deps, store, state, [], issues=issues, ledger=ledger)
    assert herdr.created_in == [("watch-triage-101", "wA")]
    assert store.load_event_origin(EVENT_KEY) == "wA"
    # 別の起動元 wB の新しい loop が同じ旧 event を扱っても、確定済みの値は変わらない
    store.save_origin("wB", "wB:p1")
    state.events[EVENT_KEY].herdr_workspace_id = None
    state.events[EVENT_KEY].launch_status = "detected"
    herdr.tabs = []
    loop_mod._launch_triage(
        replace(deps, herdr_workspace="wB"), store, state, [], issues=issues, ledger=ledger
    )
    assert [ws for _, ws in herdr.created_in] == ["wA", "wA"]
    assert store.load_event_origin(EVENT_KEY) == "wA"
    retry_herdr = FakeHerdr()
    result = service.retry(replace(deps, herdr=retry_herdr), path, "provider at capacity")
    assert retry_herdr.created_in == [("kaji-retry-101", "wA")]
    assert result["record"]["outcome"] == "retry-sent"


@pytest.mark.medium
def test_redetected_event_after_crash_keeps_stored_event_workspace(tmp_path: Path) -> None:
    """event file 保存後・state 保存前に止まり、別 workspace の loop で再検知しても作り先は file の値。"""
    from unittest.mock import patch

    _workflow(tmp_path)
    herdr, deps = _aborted(tmp_path, workspace="wA")
    with (
        patch.object(WatchStore, "save_state", side_effect=RuntimeError("crash")),
        pytest.raises(RuntimeError, match="crash"),
    ):
        run_once(deps)
    path = deps.store.events_dir / "101-aborted-261115000000.json"
    assert deps.store.read_event(path).herdr_workspace_id == "wA"
    assert EVENT_KEY not in deps.store.load_state().events
    run_once(replace(deps, herdr_workspace="wB"))
    assert deps.store.read_event(path).herdr_workspace_id == "wA"
    assert deps.store.load_state().events[EVENT_KEY].herdr_workspace_id == "wA"
    assert herdr.created_in == [("watch-triage-101", "wA")]
    assert deps.store.load_event_origin(EVENT_KEY) is None
    retry_herdr = FakeHerdr()
    service.retry(replace(deps, herdr=retry_herdr), path, "provider at capacity")
    assert retry_herdr.created_in == [("kaji-retry-101", "wA")]


@pytest.mark.medium
def test_redetected_legacy_event_claims_origin_and_retry_uses_it(tmp_path: Path) -> None:
    """旧 event file を新しい loop(wB) が再検知: state は値なし → sidecar を一度だけ確定し retry も同じ。"""
    _workflow(tmp_path)
    path = _legacy_event(tmp_path)
    herdr, deps = _aborted(tmp_path, workspace="wB")
    run_once(deps)
    # event file は不変（旧 event のまま）
    assert deps.store.read_event(path).herdr_workspace_id is None
    assert deps.store.load_event_origin(EVENT_KEY) == "wB"
    assert herdr.created_in == [("watch-triage-101", "wB")]
    # 確定後に別の起動元の loop が来ても sidecar は変わらない
    run_once(replace(deps, herdr_workspace="wC"))
    assert deps.store.load_event_origin(EVENT_KEY) == "wB"
    retry_herdr = FakeHerdr()
    result = service.retry(replace(deps, herdr=retry_herdr), path, "provider at capacity")
    assert retry_herdr.created_in == [("kaji-retry-101", "wB")]
    assert result["record"]["outcome"] == "retry-sent"


# ---------------------------------------------------------------------------
# Medium: kaji watch retry
# ---------------------------------------------------------------------------


@pytest.mark.medium
def test_retry_uses_event_workspace_not_process_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HERDR_WORKSPACE_ID", "wC")
    _workflow(tmp_path)
    store = WatchStore(_artifacts(tmp_path))
    event = WatchEventFile.model_validate(
        {
            "key": EVENT_KEY,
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
    )
    path = store.write_event(event)
    herdr = FakeHerdr()
    deps = _deps(tmp_path, FakeProvider({101: FakeIssue()}), herdr, workspace="wC")
    service.retry(deps, path, "provider at capacity")
    assert herdr.created_in == [("kaji-retry-101", "wA")]


@pytest.mark.medium
def test_retry_without_recorded_workspace_is_rejected_before_quota(tmp_path: Path) -> None:
    _workflow(tmp_path)
    path = _legacy_event(tmp_path)
    store = WatchStore(_artifacts(tmp_path))
    # origin.json や member の起動元があっても、retry はそれで補わない
    store.save_origin("wB", "wB:p1")
    store.save_issue_origin(101, "wB", "s101")
    herdr = FakeHerdr()
    deps = _deps(tmp_path, FakeProvider({101: FakeIssue()}), herdr, workspace="wC")
    with pytest.raises(WatchPreconditionError) as exc:
        service.retry(deps, path, "provider at capacity")
    assert exc.value.reason == "origin"
    assert not (store.root / RECORDS_FILE).exists()
    assert herdr.created_in == []


@pytest.mark.medium
def test_retry_to_closed_workspace_fails_without_fallback(tmp_path: Path) -> None:
    _workflow(tmp_path)
    path = _legacy_event(tmp_path)
    store = WatchStore(_artifacts(tmp_path))
    store.claim_event_origin(EVENT_KEY, lambda: ("wGONE", "loop_origin"))
    herdr = FakeHerdr()
    herdr.create_error = CLIExecutionError("herdr", 1, "workspace_not_found")
    deps = _deps(tmp_path, FakeProvider({101: FakeIssue()}), herdr)
    with pytest.raises(CLIExecutionError):
        service.retry(deps, path, "provider at capacity")
    assert herdr.created_in == [("kaji-retry-101", "wGONE")]
    assert herdr.tabs == [] and herdr.runs == []
