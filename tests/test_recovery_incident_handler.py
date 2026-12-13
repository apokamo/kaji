"""Medium tests: incident 記録の handler 統合（Issue #304 第1層）.

FakeProvider + 失敗 run artifact で新規起票 / 再発追記 / crash window / 再入ガード /
fail-open / backfill / transient 即クローズ / 非 GitHub provider を検証する。
"""

from __future__ import annotations

import io
import json
import subprocess as _sp
from pathlib import Path

import pytest

from kaji_harness.config import IncidentConfig
from kaji_harness.models import Step, Workflow
from kaji_harness.providers.models import Comment, Issue, Label
from kaji_harness.recovery.handler import RecoveryHandler
from kaji_harness.recovery.incident import (
    occurrences_path,
    parse_occurrence_markers,
    read_occurrences,
    render_identity_marker,
)
from kaji_harness.recovery.models import RECOVERY_FILE, RECOVERY_WAIT_SECONDS, read_recovery_json
from kaji_harness.recovery.signature import compute_signature
from kaji_harness.recovery.snapshot import collect_snapshot

pytestmark = pytest.mark.medium

_ISSUE = "304"


# 既存 test_recovery_handler.py と同型の run 構築（verdict_exception / VerdictNotFound = candidate）。
def _workflow() -> Workflow:
    return Workflow(
        name="dev",
        description="",
        execution_policy="auto",
        steps=[
            Step(
                id="implement",
                skill="kaji-issue-implement",
                agent="claude",
                on={"PASS": "review-code"},
            ),
            Step(
                id="review-code", skill="kaji-issue-review-code", agent="codex", on={"PASS": "end"}
            ),
        ],
    )


def _git_repo(tmp_path: Path, branch: str = "feat/304") -> Path:
    wt = tmp_path / "worktree"
    wt.mkdir()
    _sp.run(["git", "init", "-q", f"--initial-branch={branch}", str(wt)], check=True)
    return wt


def _seed_state(tmp_path: Path, worktree: Path, branch: str = "feat/304") -> None:
    d = tmp_path / ".kaji-artifacts" / _ISSUE
    d.mkdir(parents=True, exist_ok=True)
    (d / "session-state.json").write_text(
        json.dumps(
            {
                "issue_number": _ISSUE,
                "sessions": {},
                "step_history": [],
                "cycle_counts": {},
                "last_completed_step": "implement",
                "last_transition_verdict": None,
                "worktree_dir": str(worktree),
                "branch_name": branch,
            }
        ),
        encoding="utf-8",
    )


_ERROR = "VerdictNotFound: No verdict delimiter found in output. Last 500 chars: unique-tail-260712010000"


def _build_run(tmp_path: Path, run_id: str = "260712010000", *, error: str = _ERROR) -> Path:
    run_dir = tmp_path / ".kaji-artifacts" / _ISSUE / "runs" / run_id
    run_dir.mkdir(parents=True)
    events = [
        {"event": "workflow_start", "issue": _ISSUE, "workflow": "dev", "schema_version": 1},
        {
            "event": "failure_event",
            "kind": "verdict_exception",
            "step_id": "review-code",
            "exception_type": "VerdictNotFound",
            "cycle_name": None,
            "synthetic": True,
        },
        {"event": "workflow_end", "status": "ERROR", "error": error},
    ]
    (run_dir / "run.log").write_text(
        "".join(json.dumps(e) + "\n" for e in events), encoding="utf-8"
    )
    attempt = run_dir / "steps" / "review-code" / "attempt-001"
    attempt.mkdir(parents=True)
    (attempt / "result.json").write_text(
        json.dumps(
            {
                "step_id": "review-code",
                "attempt": 1,
                "status": "ABORT",
                "error": error,
                "synthetic": True,
            }
        ),
        encoding="utf-8",
    )
    return run_dir


class _IncidentProvider:
    """search / comment / create / edit / close を記録する incident-capable FakeProvider。"""

    is_readonly = False

    def __init__(
        self, *, issues: list[Issue] | None = None, search_error: Exception | None = None
    ) -> None:
        self._issues = issues or []
        self._comments: dict[str, list[Comment]] = {}
        self.created: list[tuple[str, str, list[str]]] = []
        self.comments_posted: list[tuple[str, str]] = []
        self.edits: list[tuple[str, list[str], list[str]]] = []
        self.closed: list[tuple[str, str | None]] = []
        self.searches: list[list[str]] = []
        self.comment_lists: list[str] = []
        self._search_error = search_error
        self._next_id = 900

    def preload_comments(self, issue_id: str, comments: list[Comment]) -> None:
        self._comments[issue_id] = list(comments)

    def comment_issue(self, issue_id: str, body: str) -> Comment:
        self.comments_posted.append((issue_id, body))
        c = Comment(
            author="", body=body, created_at="", ref=f"https://x/c/{len(self.comments_posted)}"
        )
        self._comments.setdefault(issue_id, []).append(c)
        return c

    def create_issue(
        self, *, title: str, body: str, labels: list[str] | None = None, slug: str | None = None
    ) -> Issue:
        self._next_id += 1
        iid = str(self._next_id)
        self.created.append((title, body, list(labels or [])))
        return Issue(
            id=iid,
            title=title,
            body=body,
            state="open",
            labels=[Label(name=x) for x in (labels or [])],
        )

    def search_issues_all(self, *, labels: list[str], state: str = "all") -> list[Issue]:
        self.searches.append(list(labels))
        if self._search_error is not None:
            raise self._search_error
        # GitHub の labels 絞り込みは AND。要求ラベルをすべて持つ Issue だけ返す。
        return [
            issue
            for issue in self._issues
            if all(want in {lb.name for lb in issue.labels} for want in labels)
        ]

    def list_issue_comments_all(self, issue_id: str) -> list[Comment]:
        self.comment_lists.append(issue_id)
        return list(self._comments.get(issue_id, []))

    def edit_issue(
        self, issue_id: str, *, title=None, body=None, add_labels=None, remove_labels=None
    ) -> Issue:
        self.edits.append((issue_id, list(add_labels or []), list(remove_labels or [])))
        return Issue(id=issue_id, title="", body="", state="open")

    def close_issue(self, issue_id: str, reason: str | None = None) -> Issue:
        self.closed.append((issue_id, reason))
        return Issue(id=issue_id, title="", body="", state="closed")


def _handler(
    tmp_path: Path,
    run_dir: Path,
    *,
    provider: object,
    auto_recover: bool = False,
    child_launcher=None,
    stderr=None,
    incident: IncidentConfig | None = None,
) -> RecoveryHandler:
    return RecoveryHandler(
        workflow=_workflow(),
        workflow_path=Path("dev.yaml"),
        issue_id=_ISSUE,
        issue_ref="#304",
        artifacts_dir=tmp_path / ".kaji-artifacts",
        run_dir=run_dir,
        workdir=tmp_path,
        provider=provider,  # type: ignore[arg-type]
        auto_recover=auto_recover,
        incident=incident or IncidentConfig(),
        wait_seconds=0,
        sleep=lambda _s: None,
        child_launcher=child_launcher or (lambda _a, _c: 0),
        stderr=stderr or io.StringIO(),
    )


def _occurrence_comments(provider: _IncidentProvider) -> list[tuple[str, str]]:
    return [(i, b) for i, b in provider.comments_posted if "kaji-incident-occurrence" in b]


def _existing_incident_issue(
    tmp_path: Path,
    run_dir: Path,
    *,
    issue_id: str = "800",
    state: str = "open",
    labels: tuple[str, ...] = ("kaji:incident",),
) -> Issue:
    """当該 run の署名と同一の identity marker を持つ既存 incident issue を構築する。"""
    snap = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        provider_available=True,
    )
    from kaji_harness.recovery.classify import classify_failure

    sig = compute_signature(snap, classify_failure(snap))
    body = render_identity_marker(sig) + "\n\n```kaji-fingerprint\n" + sig.fingerprint + "\n```\n"
    return Issue(
        id=issue_id,
        title="incident",
        body=body,
        state=state,
        labels=[Label(name=x) for x in labels],
    )


# --- 新規起票経路 ---


def test_new_incident_is_created_with_labels_and_first_occurrence(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    provider = _IncidentProvider()

    result = _handler(tmp_path, run_dir, provider=provider).run()

    assert len(provider.created) == 1
    _title, _body, labels = provider.created[0]
    assert labels == ["kaji:incident", "kaji:incident:investigating"]
    occ = _occurrence_comments(provider)
    assert len(occ) == 1  # 起票直後の初回 occurrence コメント
    assert "`1`" in occ[0][1]  # N=1
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_action == "created"
    assert persisted.incident_ref == "901"
    # ローカル occurrence 記録が残る。
    assert occurrences_path(tmp_path / ".kaji-artifacts").is_file()
    events = [json.loads(x) for x in (run_dir / "run.log").read_text().splitlines()]
    assert any(e["event"] == "incident_recorded" for e in events)
    # triage decision / comment は不変。
    assert result.decision.decision == "comment_only"


# --- 再発経路 ---


def test_recurrence_appends_occurrence_without_reopen(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    existing = _existing_incident_issue(tmp_path, run_dir, issue_id="800")
    provider = _IncidentProvider(issues=[existing])
    # 既存 incident には過去 run の occurrence コメントが 1 件あるとする。
    from kaji_harness.recovery.classify import classify_failure

    snap = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        provider_available=True,
    )
    sig = compute_signature(snap, classify_failure(snap))
    from kaji_harness.recovery.incident import render_occurrence_marker

    provider.preload_comments(
        "800",
        [
            Comment(
                author="",
                body=render_occurrence_marker(sig, run_id="r_prev", source_issue="304"),
                created_at="",
            )
        ],
    )

    _handler(tmp_path, run_dir, provider=provider).run()

    assert provider.created == []  # 新規起票しない
    assert provider.closed == []  # reopen しない（そもそも open）
    occ = _occurrence_comments(provider)
    assert len(occ) == 1
    assert occ[0][0] == "800"
    assert "`2`" in occ[0][1]  # N=2（r_prev + 今回）
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_action == "recurred"


# --- crash window の再実行 ---


def test_crash_window_reexec_does_not_inflate_count(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    existing = _existing_incident_issue(tmp_path, run_dir, issue_id="800")
    provider = _IncidentProvider(issues=[existing])
    from kaji_harness.recovery.classify import classify_failure
    from kaji_harness.recovery.incident import render_occurrence_marker

    snap = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        provider_available=True,
    )
    sig = compute_signature(snap, classify_failure(snap))
    # remote には既に「今回 run」の marker が投稿済み（recovery.json 保存前に中断した想定）。
    provider.preload_comments(
        "800",
        [
            Comment(
                author="",
                body=render_occurrence_marker(sig, run_id=run_dir.name, source_issue="304"),
                created_at="",
            )
        ],
    )

    _handler(tmp_path, run_dir, provider=provider).run()

    occ = _occurrence_comments(provider)
    # 再投稿はされうるが、ユニーク run_id 件数（N）は 1 のまま。
    assert "`1`" in occ[0][1]


# --- 再入ガード ---


def test_reentry_guard_skips_remote_when_incident_ref_present(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    # 1 回目: 新規起票。
    provider1 = _IncidentProvider()
    _handler(tmp_path, run_dir, provider=provider1).run()
    assert len(provider1.created) == 1
    # 2 回目: recovery.json に incident_ref が残っている → remote スキップ。
    provider2 = _IncidentProvider()
    _handler(tmp_path, run_dir, provider=provider2).run()
    assert provider2.created == []
    assert _occurrence_comments(provider2) == []
    # 再入スキップ後も recovery.json のガード（incident_ref/action）は保持される。
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_ref == "901"
    assert persisted.incident_action == "created"
    # 3 回目: 2 回目がガードを消していない限り、ここでも remote 起票は起きない。
    provider3 = _IncidentProvider()
    _handler(tmp_path, run_dir, provider=provider3).run()
    assert provider3.created == []
    assert _occurrence_comments(provider3) == []


# --- fail-open ---


def test_search_failure_is_fail_open(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    stderr = io.StringIO()
    provider = _IncidentProvider(search_error=RuntimeError("gh api down"))

    result = _handler(tmp_path, run_dir, provider=provider, stderr=stderr).run()

    # triage decision / comment は不変。
    assert result.decision.decision == "comment_only"
    assert provider.created == []
    # ローカル occurrence 記録は残る。
    assert occurrences_path(tmp_path / ".kaji-artifacts").is_file()
    assert "incident recording failed" in stderr.getvalue()
    events = [json.loads(x) for x in (run_dir / "run.log").read_text().splitlines()]
    assert any(e["event"] == "incident_recording_failed" for e in events)


# --- backfill ---


def test_backfill_includes_prior_run_id_after_create_failure(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    # 1 回目: create_issue が失敗 → ローカル記録のみ。
    run1 = _build_run(tmp_path, "260712010000")

    class _FailCreate(_IncidentProvider):
        def create_issue(self, **kw):  # type: ignore[override]
            raise RuntimeError("create failed")

    _handler(tmp_path, run1, provider=_FailCreate()).run()
    assert read_occurrences(tmp_path / ".kaji-artifacts")  # ローカル記録あり

    # 2 回目: 同一署名の別 run。今度は create 成功 → 初回 occurrence に過去 run_id を backfill。
    run2 = _build_run(tmp_path, "260712020000")
    provider = _IncidentProvider()
    _handler(tmp_path, run2, provider=provider).run()

    occ = _occurrence_comments(provider)
    markers = parse_occurrence_markers(occ[0][1])
    run_ids = {m.run_id for m in markers}
    assert "260712020000" in run_ids  # 今回
    assert "260712010000" in run_ids  # backfill された過去 run


def test_backfill_marker_preserves_original_source_issue(tmp_path: Path) -> None:
    """別 Issue の過去 run を backfill しても marker は元の source_issue を保持する。"""
    from kaji_harness.recovery.classify import classify_failure
    from kaji_harness.recovery.incident import (
        OCCURRENCE_SCHEMA_VERSION,
        OccurrenceRecord,
        append_occurrence,
    )

    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)  # 今回 = Issue #304 の run

    # 別 Issue #296 の過去 run を、同一署名でローカル occurrence 記録へ事前 seed。
    snap = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        provider_available=True,
    )
    sig = compute_signature(snap, classify_failure(snap))
    append_occurrence(
        tmp_path / ".kaji-artifacts",
        OccurrenceRecord(
            schema_version=OCCURRENCE_SCHEMA_VERSION,
            signature=sig,
            run_id="260711000000",
            source_issue="296",
            failed_step="implement",
            workflow_path="dev.yaml",
            recorded_at="t",
        ),
    )

    provider = _IncidentProvider()
    _handler(tmp_path, run_dir, provider=provider).run()

    occ = _occurrence_comments(provider)
    markers = parse_occurrence_markers(occ[0][1])
    by_run = {m.run_id: m.source_issue for m in markers}
    assert by_run["260712010000"] == "304"  # 今回 run は現在 Issue
    assert by_run["260711000000"] == "296"  # backfill 元 run は元の source_issue を保持


def test_backfill_excludes_hash_collision_different_cause(tmp_path: Path) -> None:
    """同一 hash でも cause が異なる過去 run は別インシデントとして backfill から除外する。"""
    from dataclasses import replace as _replace

    from kaji_harness.recovery.classify import classify_failure
    from kaji_harness.recovery.incident import (
        OCCURRENCE_SCHEMA_VERSION,
        OccurrenceRecord,
        append_occurrence,
    )

    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)  # 今回 = Issue #304 の run

    snap = collect_snapshot(
        run_dir=run_dir,
        artifacts_dir=tmp_path / ".kaji-artifacts",
        issue_id=_ISSUE,
        provider_available=True,
    )
    sig = compute_signature(snap, classify_failure(snap))
    # 同一 fingerprint_hash だが cause が異なる別インシデントの過去 run。
    other_sig = _replace(sig, cause="environment")
    assert other_sig.fingerprint_hash == sig.fingerprint_hash
    append_occurrence(
        tmp_path / ".kaji-artifacts",
        OccurrenceRecord(
            schema_version=OCCURRENCE_SCHEMA_VERSION,
            signature=other_sig,
            run_id="260711000000",
            source_issue="296",
            failed_step="implement",
            workflow_path="dev.yaml",
            recorded_at="t",
        ),
    )

    provider = _IncidentProvider()
    _handler(tmp_path, run_dir, provider=provider).run()

    occ = _occurrence_comments(provider)
    markers = parse_occurrence_markers(occ[0][1])
    run_ids = {m.run_id for m in markers}
    assert "260712010000" in run_ids  # 今回のみ
    assert "260711000000" not in run_ids  # 別 cause の同一 hash run は混入しない


# --- transient 即クローズ ---


def test_transient_close_on_created_and_child_complete(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    provider = _IncidentProvider()

    def _launch(_argv, _cwd) -> int:
        return 0  # COMPLETE

    handler = RecoveryHandler(
        workflow=_workflow(),
        workflow_path=Path("dev.yaml"),
        issue_id=_ISSUE,
        issue_ref="#304",
        artifacts_dir=tmp_path / ".kaji-artifacts",
        run_dir=run_dir,
        workdir=tmp_path,
        provider=provider,  # type: ignore[arg-type]
        auto_recover=True,
        incident=IncidentConfig(),
        wait_seconds=RECOVERY_WAIT_SECONDS,
        sleep=lambda _s: None,
        child_launcher=_launch,
        stderr=io.StringIO(),
    )
    result = handler.run()

    assert result.decision.decision == "resume"
    incident_id = provider.created and "901"
    # transient ラベル付与 + investigating 除去 + close。
    assert provider.edits, "transient label edit expected"
    eid, add, remove = provider.edits[0]
    assert eid == incident_id
    assert "kaji:incident:cause:transient" in add
    assert "kaji:incident:investigating" in remove
    assert provider.closed and provider.closed[0][0] == incident_id
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_transient_closed is True


def test_recurred_incident_is_not_transient_closed(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    existing = _existing_incident_issue(tmp_path, run_dir, issue_id="800")
    provider = _IncidentProvider(issues=[existing])

    handler = RecoveryHandler(
        workflow=_workflow(),
        workflow_path=Path("dev.yaml"),
        issue_id=_ISSUE,
        issue_ref="#304",
        artifacts_dir=tmp_path / ".kaji-artifacts",
        run_dir=run_dir,
        workdir=tmp_path,
        provider=provider,  # type: ignore[arg-type]
        auto_recover=True,
        incident=IncidentConfig(),
        wait_seconds=RECOVERY_WAIT_SECONDS,
        sleep=lambda _s: None,
        child_launcher=lambda _a, _c: 0,
        stderr=io.StringIO(),
    )
    result = handler.run()

    assert result.decision.incident_action == "recurred"
    # recurred は集約先の履歴が transient とは限らないため close しない。
    assert provider.closed == []
    assert provider.edits == []


# --- 非 GitHub provider ---


# --- incident 除外経路（Issue #322: tmux セッション外の interactive runner 起動） ---
# Issue #515 で tmux backend は削除済み。過去 run の artifact に残る型名の互換として維持する。

_TMUX_ERROR = (
    "interactive terminal runner requires tmux. Run `kaji run` inside tmux "
    "or use agent_runner='headless'."
)


def _build_dispatch_run(
    tmp_path: Path,
    *,
    exception_type: str,
    run_id: str = "260714000453",
    error: str = _TMUX_ERROR,
) -> Path:
    """#316 と同型の run artifact（dispatch_exception で ERROR 終端）を組む。"""
    run_dir = tmp_path / ".kaji-artifacts" / _ISSUE / "runs" / run_id
    run_dir.mkdir(parents=True)
    events = [
        {"event": "workflow_start", "issue": _ISSUE, "workflow": "dev", "schema_version": 1},
        {"event": "step_start", "step_id": "implement", "agent": "claude", "attempt": 1},
        {
            "event": "failure_event",
            "kind": "dispatch_exception",
            "step_id": "implement",
            "exception_type": exception_type,
            "cycle_name": None,
            "synthetic": True,
        },
        {"event": "workflow_end", "status": "ERROR", "error": f"{exception_type}: {error}"},
    ]
    (run_dir / "run.log").write_text(
        "".join(json.dumps(e) + "\n" for e in events), encoding="utf-8"
    )
    attempt = run_dir / "steps" / "implement" / "attempt-001"
    attempt.mkdir(parents=True)
    (attempt / "result.json").write_text(
        json.dumps(
            {
                "step_id": "implement",
                "attempt": 1,
                "status": "ABORT",
                "error": error,
                "synthetic": True,
            }
        ),
        encoding="utf-8",
    )
    return run_dir


def test_tmux_session_required_keeps_triage_but_suppresses_incident(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_dispatch_run(tmp_path, exception_type="TmuxSessionRequiredError")
    provider = _IncidentProvider()

    result = _handler(tmp_path, run_dir, provider=provider).run()

    # triage コメントは維持（1 件）。occurrence コメントは投稿しない。
    assert len(provider.comments_posted) == 1
    assert _occurrence_comments(provider) == []
    # incident 起票経路の provider 呼び出しに一切到達しない。
    assert provider.searches == []
    assert provider.created == []
    assert provider.comment_lists == []
    # ローカル occurrence 記録も作らない。
    assert not occurrences_path(tmp_path / ".kaji-artifacts").exists()
    # run.log に抑止の構造化 event が 1 件。
    events = [json.loads(x) for x in (run_dir / "run.log").read_text().splitlines()]
    suppressed = [e for e in events if e["event"] == "incident_suppressed"]
    assert len(suppressed) == 1
    assert suppressed[0]["cause"] == "user_precondition_error"
    assert suppressed[0]["exception_type"] == "TmuxSessionRequiredError"
    assert suppressed[0]["failed_step"] == "implement"
    assert suppressed[0]["reason"]
    assert not any(e["event"] == "incident_recorded" for e in events)
    # recovery.json に抑止の痕跡が残り、incident 参照は付かない。
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_suppressed is True
    assert persisted.incident_suppression_reason == suppressed[0]["reason"]
    assert persisted.incident_ref is None
    assert persisted.incident_action is None
    assert persisted.decision == "not_resumable"
    assert result.decision.decision == "not_resumable"


def _build_agent_abort_run(
    tmp_path: Path, *, run_id: str = "260716025951", step_id: str = "design"
) -> Path:
    """agent が正規の ABORT verdict を返した run（Issue #405 OB-1 と同型）。"""
    run_dir = tmp_path / ".kaji-artifacts" / _ISSUE / "runs" / run_id
    run_dir.mkdir(parents=True)
    events = [
        {"event": "workflow_start", "issue": _ISSUE, "workflow": "dev", "schema_version": 1},
        {"event": "step_start", "step_id": step_id, "agent": "claude", "attempt": 1},
        {
            "event": "failure_event",
            "kind": "agent_abort",
            "step_id": step_id,
            "exception_type": None,
            "cycle_name": None,
            "synthetic": False,
        },
        {"event": "workflow_end", "status": "ABORT", "error": None},
    ]
    (run_dir / "run.log").write_text(
        "".join(json.dumps(e) + "\n" for e in events), encoding="utf-8"
    )
    attempt = run_dir / "steps" / step_id / "attempt-001"
    attempt.mkdir(parents=True)
    (attempt / "result.json").write_text(
        json.dumps(
            {"step_id": step_id, "attempt": 1, "status": "ABORT", "error": None, "synthetic": False}
        ),
        encoding="utf-8",
    )
    return run_dir


def _build_cycle_exhausted_run(
    tmp_path: Path, *, run_id: str = "260824014705", step_id: str = "fix-design"
) -> Path:
    """cycle が ``max_iterations`` に到達した run（Issue #405 OB-2 の実運用と同型）。"""
    run_dir = tmp_path / ".kaji-artifacts" / _ISSUE / "runs" / run_id
    run_dir.mkdir(parents=True)
    events = [
        {"event": "workflow_start", "issue": _ISSUE, "workflow": "dev", "schema_version": 1},
        {
            "event": "failure_event",
            "kind": "cycle_exhausted",
            "step_id": step_id,
            "exception_type": None,
            "cycle_name": "review_fix_loop",
            "synthetic": True,
        },
        {"event": "workflow_end", "status": "ABORT", "error": None},
    ]
    (run_dir / "run.log").write_text(
        "".join(json.dumps(e) + "\n" for e in events), encoding="utf-8"
    )
    return run_dir


def test_agent_declared_abort_keeps_triage_but_suppresses_incident(tmp_path: Path) -> None:
    # Issue #405 EB-1: agent ABORT の署名は定数へ退化するため incident 記録の対象外にする。
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_agent_abort_run(tmp_path)
    provider = _IncidentProvider()
    stderr = io.StringIO()

    result = _handler(tmp_path, run_dir, provider=provider, stderr=stderr).run()

    # triage コメントは 1 件投稿され、§ 方針 2 の契約表どおり cause 説明 1 行だけが改訂される。
    assert len(provider.comments_posted) == 1
    triage_body = provider.comments_posted[0][1]
    assert triage_body.startswith("## Workflow failure triage")
    assert "| classification | `agent_declared_abort` |" in triage_body
    assert "no incident is filed" in triage_body
    assert "### Evidence" in triage_body
    assert "### Next actions" in triage_body
    # occurrence コメントは 0 件、起票経路の provider 呼び出しに一切到達しない。
    assert _occurrence_comments(provider) == []
    assert provider.searches == []
    assert provider.created == []
    assert provider.comment_lists == []
    # ローカル occurrence 記録も作らない（将来の backfill 入力を残さない）。
    assert not occurrences_path(tmp_path / ".kaji-artifacts").exists()
    # run.log に抑止の構造化 event が 1 件。
    events = [json.loads(x) for x in (run_dir / "run.log").read_text().splitlines()]
    suppressed = [e for e in events if e["event"] == "incident_suppressed"]
    assert len(suppressed) == 1
    assert suppressed[0]["cause"] == "agent_declared_abort"
    assert suppressed[0]["failed_step"] == "design"
    assert suppressed[0]["reason"]
    assert not any(e["event"] == "incident_recorded" for e in events)
    # recovery.json に抑止の痕跡が残り、incident 参照は付かない。
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_suppressed is True
    assert persisted.incident_suppression_reason == suppressed[0]["reason"]
    assert persisted.incident_ref is None
    assert persisted.incident_action is None
    assert result.decision.decision == "comment_only"
    # stderr サマリ（抑止対象は incident 記録のみで、triage 表示は維持される）。
    assert "--- failure triage ---" in stderr.getvalue()
    assert "classification: agent_declared_abort" in stderr.getvalue()


def test_cycle_exhausted_keeps_triage_but_suppresses_incident(tmp_path: Path) -> None:
    # Issue #405 EB-2: cycle_exhausted も同様に対象外。`--reset-cycle` の次アクションは維持。
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_cycle_exhausted_run(tmp_path)
    provider = _IncidentProvider()
    stderr = io.StringIO()

    result = _handler(tmp_path, run_dir, provider=provider, stderr=stderr).run()

    assert len(provider.comments_posted) == 1
    triage_body = provider.comments_posted[0][1]
    assert "| classification | `cycle_exhausted` |" in triage_body
    assert "no incident is filed" in triage_body
    assert "--reset-cycle" in triage_body
    assert _occurrence_comments(provider) == []
    assert provider.searches == []
    assert provider.created == []
    assert provider.comment_lists == []
    assert not occurrences_path(tmp_path / ".kaji-artifacts").exists()
    events = [json.loads(x) for x in (run_dir / "run.log").read_text().splitlines()]
    suppressed = [e for e in events if e["event"] == "incident_suppressed"]
    assert len(suppressed) == 1
    assert suppressed[0]["cause"] == "cycle_exhausted"
    assert suppressed[0]["failed_step"] == "fix-design"
    assert not any(e["event"] == "incident_recorded" for e in events)
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_suppressed is True
    assert persisted.incident_suppression_reason == suppressed[0]["reason"]
    assert persisted.incident_ref is None
    assert persisted.incident_action is None
    assert result.decision.decision == "not_resumable"
    assert "--- failure triage ---" in stderr.getvalue()
    assert "classification: cycle_exhausted" in stderr.getvalue()


def test_cli_not_found_dispatch_still_records_incident(tmp_path: Path) -> None:
    # 除外境界の回帰: 同じ fixture の例外型だけを差し替えると incident 記録が従来どおり動く。
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_dispatch_run(
        tmp_path, exception_type="CLINotFoundError", error="CLI 'claude' not found."
    )
    provider = _IncidentProvider()

    _handler(tmp_path, run_dir, provider=provider).run()

    assert len(provider.created) == 1
    assert len(provider.searches) == 1
    records = read_occurrences(tmp_path / ".kaji-artifacts")
    assert len(records) == 1
    assert records[0].signature.exception_type == "CLINotFoundError"
    events = [json.loads(x) for x in (run_dir / "run.log").read_text().splitlines()]
    assert any(e["event"] == "incident_recorded" for e in events)
    assert not any(e["event"] == "incident_suppressed" for e in events)
    persisted = read_recovery_json(run_dir / RECOVERY_FILE)
    assert persisted.incident_suppressed is False
    assert persisted.incident_action == "created"


class _PlainProvider:
    """search 能力を持たない最小 provider（= 非 GitHub）。"""

    is_readonly = False

    def __init__(self) -> None:
        self.created: list = []
        self.comments: list = []

    def comment_issue(self, issue_id: str, body: str) -> Comment:
        self.comments.append(body)
        return Comment(author="", body=body, created_at="", ref="")

    def create_issue(self, *, title, body, labels=None, slug=None) -> Issue:
        self.created.append(title)
        return Issue(id="1", title=title, body=body, state="open")


def test_non_github_provider_records_locally_only(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    provider = _PlainProvider()

    _handler(tmp_path, run_dir, provider=provider).run()

    assert provider.created == []  # 起票 no-op
    assert occurrences_path(tmp_path / ".kaji-artifacts").is_file()  # ローカル記録のみ


# --- ラベル名の設定化（Issue #434） ---

_LEGACY = IncidentConfig(
    kind_label="incident",
    initial_status_label="incident:investigating",
    transient_label="incident:cause:transient",
)
_CUSTOM = IncidentConfig(
    kind_label="ops:kaji-incident",
    initial_status_label="ops:kaji-investigating",
    transient_label="ops:kaji-transient",
    labels_guide_path="docs/ops/incident-guide.md",
)


def test_custom_incident_config_drives_create_and_search_labels(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    provider = _IncidentProvider()

    _handler(tmp_path, run_dir, provider=provider, incident=_CUSTOM).run()

    assert provider.searches == [["ops:kaji-incident"]]
    assert len(provider.created) == 1
    _title, body, labels = provider.created[0]
    assert labels == ["ops:kaji-incident", "ops:kaji-investigating"]
    assert "[`docs/ops/incident-guide.md`](docs/ops/incident-guide.md)" in body


def test_default_incident_config_uses_kaji_prefixed_labels_and_guide(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    provider = _IncidentProvider()

    _handler(tmp_path, run_dir, provider=provider).run()

    assert provider.searches == [["kaji:incident"]]
    _title, body, labels = provider.created[0]
    assert labels == ["kaji:incident", "kaji:incident:investigating"]
    assert "[`docs/dev/incident-labels.md`](docs/dev/incident-labels.md)" in body


def test_custom_transient_labels_used_on_transient_close(tmp_path: Path) -> None:
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    provider = _IncidentProvider()

    handler = _handler(
        tmp_path,
        run_dir,
        provider=provider,
        auto_recover=True,
        incident=_CUSTOM,
    )
    # auto_recover の待機は固定値。_handler は wait_seconds=0 で注入済み。
    result = handler.run()

    assert result.decision.decision == "resume"
    assert provider.edits == [("901", ["ops:kaji-transient"], ["ops:kaji-investigating"])]
    assert provider.closed and provider.closed[0][0] == "901"


def test_legacy_named_incident_is_not_found_with_default_config(tmp_path: Path) -> None:
    """旧名 ``incident`` だけを持つ既存 incident は二重検索しないため、新規起票になる。"""
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    legacy = _existing_incident_issue(tmp_path, run_dir, issue_id="800", labels=("incident",))
    provider = _IncidentProvider(issues=[legacy])

    result = _handler(tmp_path, run_dir, provider=provider).run()

    assert provider.searches == [["kaji:incident"]]
    assert len(provider.created) == 1
    assert result.decision.incident_action == "created"


def test_legacy_named_incident_recurs_with_legacy_config(tmp_path: Path) -> None:
    """旧名を設定で指定すれば、同じ既存 incident を見つけて recur になる（kaji 自身の運用）。"""
    wt = _git_repo(tmp_path)
    _seed_state(tmp_path, wt)
    run_dir = _build_run(tmp_path)
    legacy = _existing_incident_issue(tmp_path, run_dir, issue_id="800", labels=("incident",))
    provider = _IncidentProvider(issues=[legacy])

    result = _handler(tmp_path, run_dir, provider=provider, incident=_LEGACY).run()

    assert provider.searches == [["incident"]]
    assert provider.created == []
    assert result.decision.incident_action == "recurred"
    assert result.decision.incident_ref is not None
