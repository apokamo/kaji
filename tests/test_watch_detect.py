"""Small tests: ``kaji_harness.watch.detect`` (Issue #543)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from kaji_harness.watch.detect import (
    DetectTracking,
    Ledger,
    PaneIdleCounter,
    Progress,
    RecordEntry,
    decide_launch,
    detect_events,
)
from kaji_harness.watch.labels import Anchor, Target, WatchIssue, compute_target

pytestmark = pytest.mark.small

NOW = datetime(2026, 11, 15, 3, 0, tzinfo=UTC)
NO_ANCHOR = Anchor(run_id=None, inclusive=False, pending_member=False)


def _issue(
    *,
    run_id: str = "261115000000",
    termination: str = "running",
    end_status: str | None = None,
    pane: bool = True,
    step: str = "implement",
    attempt: int = 1,
    labels: tuple[str, ...] = ("state:running",),
) -> WatchIssue:
    run: dict[str, Any] = {
        "run_id": run_id,
        "termination": termination,
        "end_status": end_status,
        "last_step": {"id": step, "attempt": attempt},
        "pane": {"backend": "herdr", "pane_id": "p_9", "origin_pane": "p_1"} if pane else None,
    }
    return WatchIssue(
        issue=101,
        github_state="open",
        state_reason=None,
        state_labels=labels,
        status={
            "issue": "101",
            "latest_run": run,
            "any_run_alive": termination == "running",
            "launching": False,
            "read_errors": [],
        },
    )


def _targets(issue: WatchIssue) -> dict[int, Target]:
    return {issue.issue: compute_target(issue, NO_ANCHOR)}


def _detect(
    issue: WatchIssue,
    *,
    pane: str | None = None,
    tracking: DetectTracking | None = None,
    ledger: Ledger | None = None,
    now: datetime = NOW,
    open_triage: frozenset[int] = frozenset(),
) -> Any:
    return detect_events(
        [issue],
        _targets(issue),
        {issue.issue: pane},
        tracking or DetectTracking(),
        ledger or Ledger(),
        now,
        open_triage=open_triage,
    )


def _record(key: str, outcome: Any, at: datetime, progress: Any = None) -> RecordEntry:
    return RecordEntry(event_key=key, issue=101, outcome=outcome, recorded_at=at, progress=progress)


def test_aborted_event_for_failed_run() -> None:
    result = _detect(_issue(termination="ended", end_status="ERROR"))
    assert [e.key for e in result.events] == ["101:aborted:261115000000"]
    assert result.events[0].kind == "aborted"


def test_aborted_event_not_repeated_when_in_ledger() -> None:
    ledger = Ledger(event_keys=frozenset({"101:aborted:261115000000"}))
    assert _detect(_issue(termination="ended", end_status="ERROR"), ledger=ledger).events == []


def test_aborted_event_for_new_failed_run_while_already_aborted() -> None:
    # M5: run A で既に aborted、retry した run B も失敗 → B の event が出る
    ledger = Ledger(event_keys=frozenset({"101:aborted:261115000000"}))
    issue = _issue(
        run_id="261115010000", termination="ended", end_status="ABORT", labels=("state:aborted",)
    )
    assert [e.key for e in _detect(issue, ledger=ledger).events] == ["101:aborted:261115010000"]


def test_complete_open_has_no_event() -> None:
    assert _detect(_issue(termination="ended", end_status="COMPLETE")).events == []


def test_pane_idle_after_two_polls() -> None:
    first = _detect(_issue(), pane="idle")
    assert first.events == []
    second = _detect(_issue(), pane="idle", tracking=first.tracking)
    assert [e.key for e in second.events] == ["101:pane_idle:261115000000:implement:1:0"]


def test_pane_idle_not_for_headless() -> None:
    first = _detect(_issue(pane=False), pane="idle")
    second = _detect(_issue(pane=False), pane="idle", tracking=first.tracking)
    assert second.events == []


def test_pane_idle_episode_increments_after_working() -> None:
    tracking = _detect(_issue(), pane="idle").tracking
    tracking = _detect(_issue(), pane="working", tracking=tracking).tracking
    tracking = _detect(_issue(), pane="blocked", tracking=tracking).tracking
    result = _detect(_issue(), pane="unknown", tracking=tracking)
    assert [e.key for e in result.events] == ["101:pane_idle:261115000000:implement:1:1"]


def test_pane_idle_counter_resets_on_new_attempt() -> None:
    tracking = _detect(_issue(), pane="idle").tracking
    result = _detect(_issue(attempt=2), pane="idle", tracking=tracking)
    assert result.events == []


def test_still_working_snooze_then_recheck() -> None:
    key = "101:pane_idle:261115000000:implement:1:0"
    tracking = _detect(_issue(), pane="idle").tracking
    ledger = Ledger(event_keys=frozenset({key}), records=(_record(key, "still-working", NOW),))
    soon = _detect(_issue(), pane="idle", tracking=tracking, ledger=ledger, now=NOW)
    assert soon.events == []
    later = NOW + timedelta(seconds=1200)
    result = _detect(_issue(), pane="idle", tracking=tracking, ledger=ledger, now=later)
    assert [e.key for e in result.events] == [f"{key}:r1"]


def test_log_stall_after_threshold_and_not_stalled_recheck() -> None:
    tracking = _detect(_issue(), now=NOW).tracking
    assert _detect(_issue(), tracking=tracking, now=NOW + timedelta(seconds=5399)).events == []
    at = NOW + timedelta(seconds=5400)
    result = _detect(_issue(), tracking=tracking, now=at)
    key = "101:log_stall:261115000000:implement:1:0"
    assert [e.key for e in result.events] == [key]
    ledger = Ledger(event_keys=frozenset({key}), records=(_record(key, "not-stalled", at),))
    assert _detect(_issue(), tracking=tracking, ledger=ledger, now=at).events == []
    recheck = _detect(_issue(), tracking=tracking, ledger=ledger, now=at + timedelta(seconds=5400))
    assert [e.key for e in recheck.events] == ["101:log_stall:261115000000:implement:1:1"]


def test_log_stall_resets_on_progress() -> None:
    tracking = _detect(_issue(), now=NOW).tracking
    moved = _detect(_issue(step="review"), tracking=tracking, now=NOW + timedelta(seconds=5400))
    assert moved.events == []


def test_open_triage_tab_still_detects_aborted() -> None:
    # 抑止 1 は triage の起動だけ。新しい失敗の event（M5 の記録・報告）は出す
    result = _detect(_issue(termination="ended", end_status="ERROR"), open_triage=frozenset({101}))
    assert [e.key for e in result.events] == ["101:aborted:261115000000"]


def test_open_triage_tab_suppresses_pane_idle_and_log_stall() -> None:
    tracking = _detect(_issue(), now=NOW).tracking
    later = NOW + timedelta(seconds=5400)
    idle = DetectTracking(
        pane_idle={101: PaneIdleCounter("261115000000", "implement", 1, idle_polls=5)},
        stall=tracking.stall,
    )
    opened = _detect(_issue(), pane="idle", tracking=idle, now=later, open_triage=frozenset({101}))
    assert opened.events == []
    closed = _detect(_issue(), pane="idle", tracking=idle, now=later)
    assert {e.kind for e in closed.events} == {"pane_idle", "log_stall"}


def test_suppressed_reports_handoff_until_progress_or_recovered() -> None:
    key = "101:pane_idle:261115000000:implement:1:0"
    progress = ("state:running", "261115000000", "implement", 1, 0)
    handoff = _record(key, "handoff", NOW, progress)
    ledger = Ledger(event_keys=frozenset({key}), records=(handoff,))
    assert _detect(_issue(), ledger=ledger).suppressed == frozenset({101})
    recovered = Ledger(
        event_keys=frozenset({key}),
        records=(handoff, _record(key, "recovered", NOW + timedelta(seconds=1), progress)),
    )
    assert _detect(_issue(), ledger=recovered).suppressed == frozenset()
    # 進み具合が変われば（run が失敗して aborted）抑止中ではない
    failed = _detect(_issue(termination="ended", end_status="ERROR"), ledger=ledger)
    assert failed.suppressed == frozenset()


def test_handoff_suppresses_until_progress_changes() -> None:
    key = "101:pane_idle:261115000000:implement:1:0"
    progress = ("state:running", "261115000000", "implement", 1, 0)
    ledger = Ledger(event_keys=frozenset({key}), records=(_record(key, "handoff", NOW, progress),))
    tracking = _detect(_issue(), now=NOW).tracking
    # 同じ進み具合の log_stall は抑止される（event の種類によらない）
    stalled = _detect(_issue(), tracking=tracking, ledger=ledger, now=NOW + timedelta(seconds=5400))
    assert stalled.events == []
    # run が失敗して進み具合が変われば解除
    failed = _detect(_issue(termination="ended", end_status="ERROR"), ledger=ledger)
    assert [e.kind for e in failed.events] == ["aborted"]


# #709: 所有を確認できない周（``agent_status`` が ``None``）


def test_unconfirmed_poll_keeps_idle_count_and_episode() -> None:
    first = _detect(_issue(), pane="idle")
    gap = _detect(_issue(), pane=None, tracking=first.tracking)
    assert gap.events == []
    assert gap.tracking.pane_idle == first.tracking.pane_idle
    second = _detect(_issue(), pane="idle", tracking=gap.tracking)
    assert [e.key for e in second.events] == ["101:pane_idle:261115000000:implement:1:0"]


def test_poll_without_pane_record_keeps_idle_count_and_episode() -> None:
    """同じ attempt の ``pane`` の記録を一時的に読めない周でも、回数と episode を失わない。"""
    tracking = _detect(_issue(), pane="idle").tracking
    tracking = _detect(_issue(), pane="working", tracking=tracking).tracking
    tracking = _detect(_issue(), pane="idle", tracking=tracking).tracking
    gap = _detect(_issue(pane=False), tracking=tracking)
    assert gap.events == []
    assert gap.tracking.pane_idle == tracking.pane_idle
    second = _detect(_issue(), pane="idle", tracking=gap.tracking)
    assert [e.key for e in second.events] == ["101:pane_idle:261115000000:implement:1:1"]


def test_poll_without_pane_record_drops_count_of_another_attempt() -> None:
    tracking = _detect(_issue(), pane="idle").tracking
    gap = _detect(_issue(attempt=2, pane=False), tracking=tracking)
    assert gap.tracking.pane_idle == {}


def test_unconfirmed_poll_after_threshold_raises_no_pane_idle() -> None:
    """2 周に達した後（triage タブが開いていて出なかった場合など）でも、確認できるまで出さない。"""
    tracking = _detect(_issue(), pane="idle").tracking
    tracking = _detect(
        _issue(), pane="idle", tracking=tracking, open_triage=frozenset({101})
    ).tracking
    assert tracking.pane_idle[101].idle_polls == 2
    gap = _detect(_issue(), pane=None, tracking=tracking)
    assert gap.events == []
    confirmed = _detect(_issue(), pane="idle", tracking=gap.tracking)
    assert [e.kind for e in confirmed.events] == ["pane_idle"]


def test_unconfirmed_poll_delays_still_working_recheck() -> None:
    base = "101:pane_idle:261115000000:implement:1:0"
    tracking = _detect(_issue(), pane="idle").tracking
    tracking = _detect(_issue(), pane="idle", tracking=tracking).tracking
    ledger = Ledger(
        event_keys=frozenset({base}),
        records=(_record(base, "still-working", NOW),),
    )
    later = NOW + timedelta(days=1)
    gap = _detect(_issue(), pane=None, tracking=tracking, ledger=ledger, now=later)
    assert [e for e in gap.events if e.kind == "pane_idle"] == []
    confirmed = _detect(_issue(), pane="idle", tracking=gap.tracking, ledger=ledger, now=later)
    assert f"{base}:r1" in [e.key for e in confirmed.events]


def test_unconfirmed_poll_still_detects_aborted_and_log_stall() -> None:
    aborted = _detect(_issue(termination="ended", end_status="ERROR"), pane=None)
    assert [e.kind for e in aborted.events] == ["aborted"]
    tracking = _detect(_issue(), pane=None).tracking
    stalled = _detect(_issue(), pane=None, tracking=tracking, now=NOW + timedelta(minutes=90))
    assert [e.kind for e in stalled.events] == ["log_stall"]


def test_confirmed_unknown_status_is_counted_as_idle() -> None:
    first = _detect(_issue(), pane="unknown")
    second = _detect(_issue(), pane="unknown", tracking=first.tracking)
    assert [e.kind for e in second.events] == ["pane_idle"]


# ---------------------------------------------------------------------------
# 保留中の event の起動の可否（Issue #737。行の番号は設計書の判定表）
# ---------------------------------------------------------------------------

RUN = "261115000000"
ABORTED = f"101:aborted:{RUN}"
IDLE = f"101:pane_idle:{RUN}:implement:1:0"
STALL = f"101:log_stall:{RUN}:implement:1:0"
ABORTED_PROGRESS: Progress = ("state:aborted", RUN, "implement", 1, 0)
RUNNING_PROGRESS: Progress = ("state:running", RUN, "implement", 1, 0)


def _failed_issue(**overrides: Any) -> WatchIssue:
    return _issue(termination="ended", end_status="ERROR", **overrides)


def _changed(issue: WatchIssue, **run: Any) -> WatchIssue:
    """``latest_run`` の項目だけを変えた事実。"""
    assert issue.latest_run is not None
    return replace(issue, status={**issue.status, "latest_run": {**issue.latest_run, **run}})


def _handoff_on(key: str, progress: Progress | None, *more: RecordEntry) -> Ledger:
    return Ledger(records=(_record(key, "handoff", NOW, progress), *more))


@pytest.mark.parametrize(
    ("key", "issue"),
    [(ABORTED, _failed_issue()), (IDLE, _issue()), (STALL, _issue())],
)
def test_decide_launch_when_still_stopped(key: str, issue: WatchIssue) -> None:
    # 保存済みの event key だけでは解決済みとみなさない（行 1・12）
    ledger = Ledger(event_keys=frozenset({key}))
    assert decide_launch(key, issue, ledger, RUNNING_PROGRESS).action == "launch"


@pytest.mark.parametrize("outcome", ["handoff", "recovered", "still-working", "retry-sent"])
def test_decide_launch_skips_event_with_any_record(outcome: str) -> None:
    ledger = Ledger(records=(_record(IDLE, outcome, NOW),))
    # 行 1 は事実がない周（行 2）より先に見る
    assert decide_launch(IDLE, None, ledger, None).action == "skip"


@pytest.mark.parametrize(
    ("row", "key", "issue", "expected"),
    [
        (2, ABORTED, None, "hold"),
        (3, ABORTED, replace(_failed_issue(), github_state="closed"), "skip"),
        (4, ABORTED, replace(_issue(), status={"latest_run": None}), "hold"),
        (5, ABORTED, _failed_issue(run_id="261115010000"), "skip"),
        (6, IDLE, _failed_issue(), "skip"),
        (6, STALL, _issue(termination="vanished"), "skip"),
        (7, IDLE, _issue(termination="unknown"), "hold"),
        (7, STALL, _changed(_issue(), termination=None), "hold"),
        (8, STALL, _changed(_issue(), last_step=None), "hold"),
        (9, IDLE, _issue(step="review"), "skip"),
        (9, STALL, _issue(attempt=2), "skip"),
    ],
)
def test_decide_launch_table(row: int, key: str, issue: WatchIssue | None, expected: str) -> None:
    decision = decide_launch(key, issue, Ledger(), RUNNING_PROGRESS)
    assert decision.action == expected, f"row {row}"
    assert decision.reason


def test_decide_launch_does_not_apply_step_rows_to_aborted() -> None:
    # 行 6〜9 は aborted では見ない（終わった run が対象で、step も key にない）
    for issue in (
        _failed_issue(step="review", attempt=2),
        _changed(_failed_issue(), last_step=None),
        _issue(termination="vanished"),
        _issue(termination="unknown"),
    ):
        assert decide_launch(ABORTED, issue, Ledger(), ABORTED_PROGRESS).action == "launch"


def test_decide_launch_stall_before_first_step() -> None:
    # step が始まる前の log_stall: key の step も last_step もない
    key = f"101:log_stall:{RUN}:None:None:0"
    issue = _changed(_issue(), last_step=None)
    assert decide_launch(key, issue, Ledger(), None).action == "launch"
    # その後に step が始まったら、進んだとみなす
    assert decide_launch(key, _issue(), Ledger(), None).action == "skip"


def test_decide_launch_step_named_none_is_not_confused_with_unstarted() -> None:
    # ID が文字列 "None" の step: attempt があるので、始まる前の key（None:None）とは区別できる
    key = f"101:log_stall:{RUN}:None:1:0"
    unreadable = _changed(_issue(), last_step=None)
    assert decide_launch(key, unreadable, Ledger(), None).action == "hold"
    assert decide_launch(key, _issue(step="None"), Ledger(), None).action == "launch"
    assert decide_launch(key, _issue(step="None", attempt=2), Ledger(), None).action == "skip"
    # 始まる前の event の後に step "None" が始まったら、進んだとみなす
    unstarted = f"101:log_stall:{RUN}:None:None:0"
    assert decide_launch(unstarted, _issue(step="None"), Ledger(), None).action == "skip"


def test_decide_launch_reads_step_from_rerun_and_waited_keys() -> None:
    for suffix in (":r1", ":w1", ":w1:r1"):
        assert decide_launch(IDLE + suffix, _issue(), Ledger(), None).action == "launch"
        assert decide_launch(IDLE + suffix, _issue(attempt=2), Ledger(), None).action == "skip"


@pytest.mark.parametrize("step", ["build:linux", "build:1:0", "build:r1"])
@pytest.mark.parametrize("kind", ["pane_idle", "log_stall"])
def test_decide_launch_keeps_colons_in_step_id(kind: str, step: str) -> None:
    # validate_workflow() は ":" を含む step ID も受け付ける（PR #748）
    base = f"101:{kind}:{RUN}:{step}:1:0"
    for key in (base, f"{base}:r1", f"{base}:w1", f"{base}:w1:r1"):
        assert decide_launch(key, _issue(step=step), Ledger(), None).action == "launch"
        assert decide_launch(key, _issue(step=step, attempt=2), Ledger(), None).action == "skip"
        assert decide_launch(key, _issue(step="build"), Ledger(), None).action == "skip"


def test_decide_launch_compares_active_handoff_progress() -> None:
    ledger = _handoff_on(IDLE, RUNNING_PROGRESS)
    assert decide_launch(STALL, _issue(), ledger, RUNNING_PROGRESS).action == "skip"  # 行 11
    assert decide_launch(STALL, _issue(), ledger, None).action == "hold"  # 行 10
    # 進み具合が違う
    changed: Progress = (*RUNNING_PROGRESS[:4], 1)
    assert decide_launch(STALL, _issue(), ledger, changed).action == "launch"
    # handoff を記録した event の進み具合を読めない: 検知側と同じく抑止なし
    unreadable = _handoff_on(IDLE, None)
    assert decide_launch(STALL, _issue(), unreadable, RUNNING_PROGRESS).action == "launch"
    assert decide_launch(STALL, _issue(), unreadable, None).action == "launch"


def test_decide_launch_ignores_handoff_followed_by_recovered() -> None:
    recovered = _record(IDLE, "recovered", NOW + timedelta(minutes=1), RUNNING_PROGRESS)
    ledger = _handoff_on(IDLE, RUNNING_PROGRESS, recovered)
    assert decide_launch(STALL, _issue(), ledger, RUNNING_PROGRESS).action == "launch"


def test_recovered_ends_handoff_even_when_clock_went_back() -> None:
    # 新旧は記録の順番で決める（#821）。時計が戻ると、後から書いた recovered の時刻が前になる
    recovered = _record(IDLE, "recovered", NOW - timedelta(milliseconds=5), RUNNING_PROGRESS)
    ledger = _handoff_on(IDLE, RUNNING_PROGRESS, recovered)
    assert _detect(_issue(), ledger=ledger).suppressed == frozenset()
    assert decide_launch(STALL, _issue(), ledger, RUNNING_PROGRESS).action == "launch"


@pytest.mark.parametrize("offset_ms", [-5, 0])
def test_handoff_after_recovered_suppresses_regardless_of_time(offset_ms: int) -> None:
    # 復旧の後の handoff は、時刻が recovered より前でも同じでも有効（#821）
    recovered_at = NOW + timedelta(milliseconds=10)
    again_at = recovered_at + timedelta(milliseconds=offset_ms)
    ledger = _handoff_on(
        IDLE,
        RUNNING_PROGRESS,
        _record(IDLE, "recovered", recovered_at, RUNNING_PROGRESS),
        _record(IDLE, "handoff", again_at, RUNNING_PROGRESS),
    )
    assert _detect(_issue(), ledger=ledger).suppressed == frozenset({101})
    assert decide_launch(STALL, _issue(), ledger, RUNNING_PROGRESS).action == "skip"


def test_decide_launch_ignores_unrelated_read_errors() -> None:
    issue = _issue()
    errors = [{"path": "101/session-state.json", "kind": "invalid", "message": "broken"}]
    issue = replace(issue, status={**issue.status, "read_errors": errors})
    assert decide_launch(IDLE, issue, Ledger(), RUNNING_PROGRESS).action == "launch"
