"""One poll of ``kaji watch`` (Issue #543).

1 周 = 事実の収集 → 目標の計算 → 検知 → 処理意図の保存（M4）→ ラベルの付け替え →
triage の起動 → ``aborted`` の報告 → 終了判定。純粋関数（``labels`` / ``detect``）の
結果だけを副作用に写す。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from ..providers import Comment, Issue
from ..runstate.query import collect_status, list_series, locate_step_artifacts
from .constants import (
    MANAGED_LABELS,
    MAX_LAUNCH_ATTEMPTS,
    STATE_ABORTED,
    STATE_DONE,
    STATE_LABEL_PREFIX,
    STATE_PLANNED,
    STATE_RUNNING,
)
from .detect import (
    DetectedEvent,
    DetectTracking,
    Ledger,
    PaneIdleCounter,
    RecordEntry,
    StallTracker,
    decide_launch,
    detect_events,
)
from .herdr import (
    HerdrClient,
    TabRef,
    find_tab,
    foreground_has,
    open_triage_tabs,
    triage_command,
    triage_tab_label,
)
from .labels import (
    Anchor,
    Target,
    TargetBasis,
    WatchIssue,
    compute_target,
    count_active,
    resolve_anchor,
    should_exit,
)
from .models import (
    EventState,
    PaneIdleState,
    ReportState,
    StallState,
    StepArtifactsModel,
    WatchEventFile,
    WatchState,
)
from .notify import build_payload, send_notification
from .store import OriginSource, WatchStore

# 値は JSON の値（#540 schema v1 の文書）
JsonDict = dict[str, Any]

ABORTED_MARKER = "<!-- kaji-watch: aborted key={key} -->"
_console = logging.getLogger("kaji.watch")


class WatchProvider(Protocol):
    """watch が使う GitHub provider の操作（``GitHubProvider`` が満たす）。"""

    def search_issues_all(self, *, labels: list[str], state: str = "all") -> list[Issue]:
        """label で絞った Issue の全件。"""
        ...

    def view_issue(self, issue_id: str) -> Issue:
        """1 Issue。"""
        ...

    def edit_issue(
        self,
        issue_id: str,
        *,
        title: str | None = None,
        body: str | None = None,
        add_labels: list[str] | None = None,
        remove_labels: list[str] | None = None,
    ) -> Issue:
        """ラベル等を変更する。"""
        ...

    def comment_issue(self, issue_id: str, body: str) -> Comment:
        """コメントを投稿する。"""
        ...

    def list_issue_comments_all(self, issue_id: str) -> list[Comment]:
        """全コメント。"""
        ...


@dataclass
class WatchDeps:
    """1 周に必要な依存。

    Attributes:
        provider: GitHub provider。
        artifacts_dir: ``resolve_artifacts_dir`` の値。
        repo_root: repo root（通知・タブの cwd）。
        repo: provider の repo（通知に載せる）。
        notify_command: ``[watch].notify_command``。
        herdr: Herdr の操作（``None`` は Herdr の外の ``--dry-run``）。
        now: 現在時刻（テスト用）。
        herdr_workspace: この watch の起動元 workspace（#627。member の起動元が無い Issue の
            event の作り先。loop の間は変えない）。
    """

    provider: WatchProvider
    artifacts_dir: Path
    repo_root: Path
    repo: str | None
    notify_command: tuple[str, ...] | None
    herdr: HerdrClient | None
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    herdr_workspace: str | None = None

    @property
    def store(self) -> WatchStore:
        """``_watch/`` の store。"""
        return WatchStore(self.artifacts_dir)


@dataclass
class Facts:
    """1 周分の事実。"""

    issues: list[WatchIssue]
    series: list[JsonDict]
    tabs: list[TabRef] | None
    #: 所有を確認できた step の pane の ``agent_status``（確認できなければ ``None``。#709）
    pane_status: dict[int, str | None]
    generated_at: str


@dataclass
class PollResult:
    """1 周の結果。

    Attributes:
        exit: 監視を終えてよいか。
        plan: 周の計画（``kaji watch once`` の出力）。
        open_triage: 開いている triage タブ。
        suppressed: 進捗があるまで event を出さない Issue。
        unconfirmed: ラベルの更新か停止の報告を確かめられなかった Issue。GitHub では済んでいる
            かもしれない。次の周が確かめるので、次の周がない ``once`` だけが失敗にする（#783）。
    """

    exit: bool
    plan: JsonDict
    open_triage: dict[int, TabRef] = field(default_factory=dict)
    suppressed: frozenset[int] = frozenset()
    unconfirmed: tuple[int, ...] = ()


def _state_labels(labels: list[str]) -> tuple[str, ...]:
    return tuple(sorted(name for name in labels if name.startswith(STATE_LABEL_PREFIX)))


def _owned_pane_status(herdr: HerdrClient, pane: JsonDict) -> str | None:
    """所有を確認できた step の pane の ``agent_status`` を返す（#709）。

    ``kaji_run`` は pane の token（attempt ごとの UUID）で、run ディレクトリの ID ではない。
    所有の確認に要る値が欠けていれば照会せず、確認できない pane と同じく ``None`` にする。
    """
    values = [pane.get(key) for key in ("pane_id", "origin_pane", "kaji_run")]
    pane_id, origin_pane, kaji_run = (v if isinstance(v, str) else "" for v in values)
    if not (pane_id and origin_pane and kaji_run):
        return None
    return herdr.owned_agent_status(pane_id, origin_pane, kaji_run)


def collect_facts(deps: WatchDeps, state: WatchState) -> Facts:
    """GitHub・runstate・Herdr から事実を集める（読むだけ）。"""
    provider = deps.provider
    by_id: dict[int, tuple[str, str, tuple[str, ...]]] = {}
    for label in (STATE_PLANNED, STATE_RUNNING, STATE_ABORTED):
        for found in provider.search_issues_all(labels=[label], state="all"):
            by_id[int(found.id)] = (
                found.state,
                found.state_reason,
                _state_labels([lb.name for lb in found.labels]),
            )
    for found in provider.search_issues_all(labels=[STATE_DONE], state="open"):
        by_id[int(found.id)] = (
            found.state,
            found.state_reason,
            _state_labels([lb.name for lb in found.labels]),
        )
    extra = set(state.pending_labels) | set(state.pending_reports)
    extra |= {
        str(event.issue)
        for event in state.events.values()
        if event.launch_status in ("detected", "launching")
    }
    for raw in sorted(extra, key=int):
        number = int(raw)
        if number in by_id:
            continue
        viewed = provider.view_issue(raw)
        by_id[number] = (
            viewed.state,
            viewed.state_reason,
            _state_labels([lb.name for lb in viewed.labels]),
        )
    numbers = sorted(by_id)
    document = collect_status(deps.artifacts_dir, [str(n) for n in numbers])
    statuses = {int(entry["issue"]): entry for entry in document["issues"]}
    issues = [
        WatchIssue(
            issue=number,
            github_state=by_id[number][0].lower(),
            state_reason=by_id[number][1] or None,
            state_labels=by_id[number][2],
            status=statuses[number],
        )
        for number in numbers
    ]
    tabs: list[TabRef] | None = None
    pane_status: dict[int, str | None] = {}
    if deps.herdr is not None:
        tabs = deps.herdr.list_tabs()
        for issue in issues:
            run = issue.latest_run
            pane = run.get("pane") if run is not None else None
            if run is None or run.get("termination") != "running" or not isinstance(pane, dict):
                continue
            pane_status[issue.issue] = _owned_pane_status(deps.herdr, pane)
    return Facts(
        issues=issues,
        series=list_series(deps.artifacts_dir),
        tabs=tabs,
        pane_status=pane_status,
        generated_at=str(document["generated_at"]),
    )


def _in_series(issue: int, series: list[JsonDict]) -> bool:
    return any(
        isinstance(member, dict) and member.get("issue") == issue
        for entry in series
        for member in (entry.get("members") or [])
    )


def update_baselines(facts: Facts, state: WatchState) -> None:
    """``baselines`` / ``reopen_baselines`` を初めて見た周の run_id で埋める。"""
    for issue in facts.issues:
        key = str(issue.issue)
        run = issue.latest_run
        run_id = run.get("run_id") if run is not None else None
        latest = run_id if isinstance(run_id, str) else ""
        if (
            issue.current_label == STATE_PLANNED
            and key not in state.baselines
            and not _in_series(issue.issue, facts.series)
        ):
            state.baselines[key] = latest
        if issue.is_open and issue.current_label == STATE_DONE:
            state.reopen_baselines.setdefault(key, latest)
        else:
            state.reopen_baselines.pop(key, None)


def compute_targets(facts: Facts, state: WatchState) -> dict[int, Target]:
    """全 Issue の目標を計算する。"""
    targets: dict[int, Target] = {}
    for issue in facts.issues:
        key = str(issue.issue)
        anchor = resolve_anchor(issue.issue, facts.series, state.baselines)
        targets[issue.issue] = compute_target(
            issue,
            anchor,
            state.reopen_baselines.get(key),
            pending=key in state.pending_labels,
        )
    return targets


def label_diff(issue: WatchIssue, target: Target) -> tuple[list[str], list[str]]:
    """``(付けるラベル, 外すラベル)`` を返す（書き換えない Issue は空）。"""
    if not target.write:
        return [], []
    add = [target.label] if target.label and target.label not in issue.state_labels else []
    remove = [
        name for name in issue.state_labels if name in MANAGED_LABELS and name != target.label
    ]
    return add, remove


def _ledger(state: WatchState, store: WatchStore) -> Ledger:
    progress_by_key: dict[str, Any] = {}
    for key, event in state.events.items():
        try:
            progress_by_key[key] = store.read_event(Path(event.event_file)).progress
        except (OSError, ValueError):
            progress_by_key[key] = None
    records: list[RecordEntry] = []
    for record in store.read_records():
        issue_text = record.event_key.split(":", 1)[0]
        if not issue_text.isdigit():
            continue
        try:
            recorded_at = datetime.fromisoformat(record.recorded_at)
            until = datetime.fromisoformat(record.until) if record.until else None
        except ValueError:
            continue
        records.append(
            RecordEntry(
                event_key=record.event_key,
                issue=int(issue_text),
                outcome=record.outcome,
                recorded_at=recorded_at,
                progress=progress_by_key.get(record.event_key),
                until=until,
            )
        )
    return Ledger(event_keys=frozenset(state.events), records=tuple(records))


def _tracking(state: WatchState) -> DetectTracking:
    return DetectTracking(
        pane_idle={
            int(k): PaneIdleCounter(
                v.run_id,
                v.step,
                v.attempt,
                v.idle_polls,
                v.episode,
                datetime.fromisoformat(v.recovered_seen_at) if v.recovered_seen_at else None,
            )
            for k, v in state.pane_idle.items()
        },
        stall={
            int(k): StallTracker(tuple(v.signature), datetime.fromisoformat(v.since))
            for k, v in state.stall.items()
        },
    )


def _store_tracking(state: WatchState, tracking: DetectTracking) -> None:
    state.pane_idle = {
        str(k): PaneIdleState(
            run_id=v.run_id,
            step=v.step,
            attempt=v.attempt,
            idle_polls=v.idle_polls,
            episode=v.episode,
            recovered_seen_at=v.recovered_seen_at.isoformat() if v.recovered_seen_at else None,
        )
        for k, v in tracking.pane_idle.items()
    }
    state.stall = {
        str(k): StallState(signature=list(v.signature), since=v.since.isoformat())
        for k, v in tracking.stall.items()
    }


def anchor_text(anchor: Anchor) -> str:
    """event ファイルの ``anchor``（``member:<run_id>`` / ``baseline:<run_id>`` / ``none``）。"""
    if anchor.run_id is None:
        return "none"
    return f"{'member' if anchor.inclusive else 'baseline'}:{anchor.run_id}"


def build_event_file(
    event: DetectedEvent,
    issue: WatchIssue,
    deps: WatchDeps,
    now: datetime,
    generated_at: str,
    anchor: str | None = None,
    *,
    pane_confirmed: bool,
) -> WatchEventFile:
    """検知時点の事実を event ファイルに固定する。

    ``pane_confirmed`` は、その周に step の pane の所有を確認できたか。triage は ``pane_idle`` /
    ``log_stall`` の ``pane`` の画面を読むので、確認できなければ ``None`` にする（#709）。
    """
    run = issue.latest_run or {}
    located = locate_step_artifacts(
        deps.artifacts_dir, str(issue.issue), event.run_id, event.step, event.attempt
    )
    return WatchEventFile(
        key=event.key,
        kind=event.kind,
        issue=event.issue,
        detected_at=now.isoformat(),
        run_id=event.run_id,
        workflow=run.get("workflow"),
        step=event.step,
        attempt=event.attempt,
        failed_step=run.get("failed_step"),
        failure=run.get("failure"),
        pane=run.get("pane") if event.kind == "aborted" or pane_confirmed else None,
        artifacts=StepArtifactsModel(
            run_dir=str(located.run_dir) if located.run_dir else None,
            attempt_dir=str(located.attempt_dir) if located.attempt_dir else None,
        ),
        status_document={
            "schema_version": 1,
            "generated_at": generated_at,
            "series": None,
            "issues": [issue.status],
        },
        progress=event.progress,
        anchor=anchor,
        waited_until=event.waited_until.astimezone(UTC).isoformat() if event.waited_until else None,
        herdr_workspace_id=deps.store.load_issue_origin(event.issue) or deps.herdr_workspace,
    )


def _plan(facts: Facts, targets: dict[int, Target], events: list[DetectedEvent]) -> JsonDict:
    issues = []
    for issue in facts.issues:
        target = targets[issue.issue]
        add, remove = label_diff(issue, target)
        run = issue.latest_run
        issues.append(
            {
                "issue": issue.issue,
                "github_state": issue.github_state,
                "current_label": issue.current_label,
                "target_label": target.label if target.write else None,
                "hold_reason": target.hold_reason,
                "run_id": run.get("run_id") if run is not None else None,
                "add": add,
                "remove": remove,
            }
        )
    return {
        "schema_version": 1,
        "generated_at": facts.generated_at,
        "herdr": "unavailable" if facts.tabs is None else "available",
        "issues": issues,
        "events": [
            {"key": event.key, "kind": event.kind, "issue": event.issue, "run_id": event.run_id}
            for event in events
        ],
    }


def run_once(deps: WatchDeps, *, dry_run: bool = False) -> PollResult:
    """1 周分を実行する。``dry_run`` なら計算結果だけを返し、何も書かない。"""
    store = deps.store
    state = store.load_state() if not dry_run else _peek_state(store)
    now = deps.now()
    try:
        facts = collect_facts(deps, state)
    except Exception as exc:  # noqa: BLE001 — 収集の失敗は周を飛ばして監視を続ける契約
        _console.warning("failed to collect facts: %s: %s", type(exc).__name__, exc)
        if dry_run:
            raise
        state.empty_polls = 0
        store.save_state(state)
        return PollResult(exit=False, plan={})

    update_baselines(facts, state)
    targets = compute_targets(facts, state)
    open_tabs = open_triage_tabs(facts.tabs or [])
    ledger = _ledger(state, store)
    result = detect_events(
        facts.issues,
        targets,
        facts.pane_status,
        _tracking(state),
        ledger,
        now,
        open_triage=frozenset(open_tabs),
    )
    plan = _plan(facts, targets, result.events)
    if dry_run:
        if facts.tabs is None:
            plan["events"] = [e for e in plan["events"] if e["kind"] != "pane_idle"]
        return PollResult(
            exit=False, plan=plan, open_triage=open_tabs, suppressed=result.suppressed
        )

    issues_by_id = {issue.issue: issue for issue in facts.issues}
    # M4: 処理意図（付け替え・新しい event・報告）をラベル操作より前に 1 回で保存する
    for issue in facts.issues:
        add, remove = label_diff(issue, targets[issue.issue])
        if add or remove:
            state.pending_labels[str(issue.issue)] = targets[issue.issue].label
        elif str(issue.issue) in state.pending_labels:
            state.pending_labels.pop(str(issue.issue))
    for event in result.events:
        anchor = anchor_text(resolve_anchor(event.issue, facts.series, state.baselines))
        event_file = build_event_file(
            event,
            issues_by_id[event.issue],
            deps,
            now,
            facts.generated_at,
            anchor,
            pane_confirmed=facts.pane_status.get(event.issue) is not None,
        )
        path = store.write_event(event_file)
        state.events[event.key] = EventState(
            key=event.key,
            kind=event.kind,
            issue=event.issue,
            run_id=event.run_id,
            detected_at=now.isoformat(),
            event_file=str(path),
            herdr_workspace_id=_stored_event_workspace(store, path),
        )
        # ``wait`` の後の出し直し（``:w<n>``）は報告を出し直さない（報告は run ごとに 1 回。#545）
        if event.kind == "aborted" and event.waited_until is None:
            state.pending_reports[str(event.issue)] = event.key
    _store_tracking(state, result.tracking)
    store.save_state(state)

    unconfirmed = _apply_labels(deps, store, state, issues_by_id, targets)
    if deps.herdr is not None:
        _launch_triage(
            deps,
            store,
            state,
            facts.tabs or [],
            issues=issues_by_id,
            ledger=ledger,
            waiting=frozenset(result.waiting),
        )
    unconfirmed += _report_aborted(deps, store, state, targets)

    active = count_active(facts.issues, targets)
    state.empty_polls = state.empty_polls + 1 if active == 0 else 0
    has_pending = bool(state.pending_labels or state.pending_reports) or any(
        event.launch_status in ("detected", "launching") for event in state.events.values()
    )
    store.save_state(state)
    finished = should_exit(empty_polls=state.empty_polls, has_pending=has_pending)
    if finished:
        send_notification(
            deps.notify_command,
            build_payload("watch_exit", repo=deps.repo, issue=None, summary="kaji watch finished"),
            cwd=deps.repo_root,
        )
    return PollResult(exit=finished, plan=plan, unconfirmed=tuple(unconfirmed))


def _peek_state(store: WatchStore) -> WatchState:
    """状態ファイルを退避せずに読む（``--dry-run`` は何も書かない）。"""
    path = store.root / "state.json"
    if not path.is_file():
        return WatchState()
    try:
        return WatchState.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return WatchState()


def _apply_labels(
    deps: WatchDeps,
    store: WatchStore,
    state: WatchState,
    issues: dict[int, WatchIssue],
    targets: dict[int, Target],
) -> list[int]:
    """付ける → 外す の 2 段で付け替え、済んだら ``pending_labels`` から消す。

    Returns:
        更新を確かめられなかった Issue。
    """
    unconfirmed: list[int] = []
    for key in list(state.pending_labels):
        number = int(key)
        issue = issues.get(number)
        target = targets.get(number)
        if issue is None or target is None or not target.write:
            continue
        add, remove = label_diff(issue, target)
        try:
            if add:
                deps.provider.edit_issue(key, add_labels=add)
                store.append_label_log(number, add, [])
            if remove:
                deps.provider.edit_issue(key, remove_labels=remove)
                store.append_label_log(number, [], remove)
        except Exception as exc:  # noqa: BLE001 — 書き込みの失敗は次の周で直す（冪等）
            _console.warning("label update failed for #%s: %s: %s", key, type(exc).__name__, exc)
            unconfirmed.append(number)
            continue
        state.pending_labels.pop(key, None)
        store.save_state(state)
    return unconfirmed


def _owns_tab(state: WatchState, event: EventState, tab: TabRef) -> bool:
    """label ``watch-triage-<issue>`` のタブが、この event の未完了の起動のものか。

    保存した ``triage_tab`` が一致すれば自分のタブ。``triage_tab`` が未保存（``create_tab``
    の応答喪失、または ``launching`` のまま中断）のときは、他の event が保存していない
    タブで、この event が起動を試みたことがある場合だけ自分のタブとみなす。
    """
    if event.triage_tab == tab.tab_id:
        return True
    claimed = any(
        other.key != event.key and other.triage_tab == tab.tab_id for other in state.events.values()
    )
    return not claimed and (event.launch_status == "launching" or event.launch_attempts > 0)


def _launch_triage(
    deps: WatchDeps,
    store: WatchStore,
    state: WatchState,
    tabs: list[TabRef],
    *,
    issues: dict[int, WatchIssue],
    ledger: Ledger,
    waiting: frozenset[int] = frozenset(),
) -> None:
    """``detected`` / ``launching`` の event の triage タブを起動する（M4 の照合付き）。

    同じ周に同じ Issue の event が複数あっても、起動を試みるのは Issue ごとに 1 回だけ。
    作ったタブは周の中の一覧に反映し、後続の event には抑止 1 を適用する。
    検知から起動までの間に停止が解決していれば、起動せずに ``skipped`` にする（#737）。
    """
    herdr = deps.herdr
    if herdr is None:
        return
    current = list(tabs)
    attempted: set[int] = set()
    for event in list(state.events.values()):
        if event.launch_status not in ("detected", "launching"):
            continue
        if event.issue in attempted:
            continue
        if event.issue in waiting:
            # ``wait`` の予定時刻の前は起動しない（予定時刻の後の周で起動する。#545）
            continue
        label = triage_tab_label(event.issue)
        tab = find_tab(current, label)
        if tab is not None:
            if not _owns_tab(state, event, tab):
                # 抑止 1: 別の event の triage タブが開いている間は起動しない
                continue
            pane_id = tab.pane_id
            if pane_id is None and event.triage_tab == tab.tab_id:
                pane_id = event.triage_pane
            if pane_id is None:
                continue
            foreground, commands = herdr.pane_foreground(pane_id)
            if foreground == "active" and foreground_has(commands, "claude"):
                event.launch_status = "launched"
                event.triage_tab, event.triage_pane = tab.tab_id, pane_id
                store.save_state(state)
                continue
            if foreground != "shell_only":
                continue
            # 自分の起動が pane run の前で止まったタブ: 閉じて起動し直す
            try:
                herdr.close_tab(tab.tab_id)
            except Exception as exc:  # noqa: BLE001 — Herdr の失敗は次の周でやり直す
                _console.warning(
                    "triage tab close failed for %s: %s", event.key, type(exc).__name__
                )
                continue
            current = [t for t in current if t.tab_id != tab.tab_id]
            event.triage_tab, event.triage_pane = None, None
            store.save_state(state)
        # タブの照合の後に判定する: 起動済みの triage を skipped と記録せず、
        # 自分のシェルだけのタブも残さない（#737）
        event_file = _event_file(event, store)
        decision = decide_launch(
            event.key,
            issues.get(event.issue),
            ledger,
            event_file.progress if event_file is not None else None,
        )
        if decision.action == "skip":
            event.launch_status = "skipped"
            store.save_state(state)
            _console.info("triage launch cancelled for %s: %s", event.key, decision.reason)
            continue
        if decision.action == "hold":
            _console.warning("triage launch held for %s: %s", event.key, decision.reason)
            continue
        workspace = _triage_workspace(deps, store, event)
        if workspace is None:
            # 起動元を解決できない（画面依存の作り先には戻さない。#627 D5）
            _console.warning("triage launch skipped for %s: no recorded workspace", event.key)
            continue
        if event.herdr_workspace_id != workspace:
            event.herdr_workspace_id = workspace
            store.save_state(state)
        attempted.add(event.issue)
        event.launch_status = "launching"
        event.launch_attempts += 1
        store.save_state(state)
        try:
            tab_id, pane_id = herdr.create_tab(label, deps.repo_root, workspace)
            event.triage_tab, event.triage_pane = tab_id, pane_id
            store.save_state(state)
            current.append(
                TabRef(tab_id=tab_id, pane_id=pane_id, label=label, workspace_id=workspace)
            )
            herdr.run_in_pane(pane_id, triage_command(Path(event.event_file)))
        except Exception as exc:  # noqa: BLE001 — Herdr の失敗は次の周でやり直す
            _console.warning("triage launch failed for %s: %s", event.key, type(exc).__name__)
            event.launch_status = (
                "launch_failed" if event.launch_attempts >= MAX_LAUNCH_ATTEMPTS else "detected"
            )
            store.save_state(state)
            continue
        event.launch_status = "launched"
        store.save_state(state)


def _stored_event_workspace(store: WatchStore, path: Path) -> str | None:
    """保存済み event file の作り先（#627 D4）。

    ``write_event`` は既存の event file を上書きしないので、再検知（event file を書いた後・
    ``state.json`` 保存前の中断からの再開や、旧 event の再検知）では今回組み立てた値ではなく
    ファイルの値が正本になる。値の無い旧 event や読めない event file は ``None`` を返し、
    triage が ``event-origins/`` に一度だけ確定する（retry と同じ記録を使う）。
    """
    try:
        return store.read_event(path).herdr_workspace_id
    except (OSError, ValueError) as exc:
        _console.warning("failed to read event file %s: %s", path, type(exc).__name__)
        return None


def _triage_workspace(deps: WatchDeps, store: WatchStore, event: EventState) -> str | None:
    """triage タブの作り先（#627 D4）。

    event ファイルで確定した値を使う。旧 event（値が無い）は ``event-origins/`` に一度だけ確定する
    （member の起動元 → この loop の起動元の順で解決。既にあればその値）。プロセスの環境変数も
    ``origin.json`` も読まない。
    """
    if event.herdr_workspace_id:
        return event.herdr_workspace_id

    def resolve() -> tuple[str, OriginSource] | None:
        member = store.load_issue_origin(event.issue)
        if member is not None:
            return member, "issue_origin"
        if deps.herdr_workspace:
            return deps.herdr_workspace, "loop_origin"
        return None

    return store.claim_event_origin(event.key, resolve)


def _report_aborted(
    deps: WatchDeps, store: WatchStore, state: WatchState, targets: dict[int, Target]
) -> list[int]:
    """ラベルが ``aborted`` に揃った Issue に 1 回だけ報告する（marker で重複を防ぐ）。

    Returns:
        報告を確かめられなかった Issue。
    """
    unconfirmed: list[int] = []
    for issue_key, event_key in list(state.pending_reports.items()):
        number = int(issue_key)
        target = targets.get(number)
        if target is None or target.basis is not TargetBasis.FAILED_RUN:
            state.pending_reports.pop(issue_key)
            store.save_state(state)
            continue
        if issue_key in state.pending_labels:
            continue
        marker = ABORTED_MARKER.format(key=event_key)
        event = state.events.get(event_key)
        try:
            # 一覧で読んだコメントには ref がないので、投稿済みかどうかは marker だけで決める
            report = next(
                (
                    comment
                    for comment in deps.provider.list_issue_comments_all(issue_key)
                    if comment.body.splitlines()[:1] == [marker]
                ),
                None,
            )
            if report is None:
                report = deps.provider.comment_issue(issue_key, _aborted_body(marker, event, store))
        except Exception as exc:  # noqa: BLE001 — 結果不明は次の周に marker 確認からやり直す
            _console.warning(
                "aborted report failed for #%s: %s: %s", issue_key, type(exc).__name__, exc
            )
            unconfirmed.append(number)
            continue
        state.reports[event_key] = ReportState(comment_url=report.ref or None, notified=True)
        state.pending_reports.pop(issue_key)
        store.save_state(state)
        send_notification(
            deps.notify_command,
            build_payload(
                "aborted",
                repo=deps.repo,
                issue=number,
                summary=_summary(event, store),
                comment_url=report.ref or None,
                pane_id=event.triage_pane if event is not None else None,
                event_key=event_key,
            ),
            cwd=deps.repo_root,
        )
    return unconfirmed


def _event_file(event: EventState | None, store: WatchStore) -> WatchEventFile | None:
    if event is None:
        return None
    try:
        return store.read_event(Path(event.event_file))
    except (OSError, ValueError):
        return None


def _summary(event: EventState | None, store: WatchStore) -> str:
    data = _event_file(event, store)
    if data is None:
        return "run ended"
    run = (data.status_document.get("issues") or [{}])[0].get("latest_run") or {}
    end = run.get("end_status") or run.get("termination")
    return f"run {data.run_id} ended {end} at step {data.failed_step or data.step}"


def _aborted_body(marker: str, event: EventState | None, store: WatchStore) -> str:
    data = _event_file(event, store)
    lines = [marker, "## kaji watch: the run stopped", ""]
    if data is not None:
        run = (data.status_document.get("issues") or [{}])[0].get("latest_run") or {}
        cause = (data.failure or {}).get("cause")
        lines += [
            f"- run_id: `{data.run_id}`",
            f"- end_status: `{run.get('end_status') or run.get('termination')}`",
            f"- failed_step: `{data.failed_step}`",
            f"- failure.cause: `{cause}`",
            f"- event: `{data.key}`",
        ]
    return "\n".join(lines)
