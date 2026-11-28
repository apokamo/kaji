"""Failure snapshot collection (Issue #288).

失敗 run の artifact（``run.log`` / ``result.json`` / ``session-state.json`` /
``recovery-chain.json``）と git state を読み、classifier / decision planner が
参照する不変の ``FailureSnapshot`` を組み立てる。

artifact が第一根拠であり、agent の会話内記憶は入力にしない（Issue #288 決定 5）。
読めない artifact は例外にせず ``artifact_read_errors`` として記録し、classifier が
``kaji_bug_suspected`` に落とす。
"""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..runstate.runlog import find_unterminated_step, required_result_problems
from ..state import STATE_FILE
from .models import (
    RECOVERY_CHAIN_FILE,
    RECOVERY_FILE,
    read_recovery_chain,
    read_recovery_json,
    recovery_budget_consumed,
    select_newer_run_ids,
)
from .report import sanitize_evidence

_logger = logging.getLogger(__name__)

_GIT_TIMEOUT = 15
#: evidence に載せる ``git status --porcelain`` の先頭行数。
_PORCELAIN_PREVIEW_LINES = 3


@dataclass(frozen=True)
class FailureEvent:
    """runner が ``run.log`` に emit した構造化 failure record。"""

    kind: str
    step_id: str | None = None
    exception_type: str | None = None
    cycle_name: str | None = None
    synthetic: bool = True


@dataclass(frozen=True)
class GitStateSummary:
    """再開先 worktree の git state 要約。

    ``available`` は worktree ディレクトリが実在し ``git`` 照会に成功したことを示す。
    未コミット変更自体は safety gate にしない（implement 系 step の失敗では正常）ため、
    件数と先頭数行のみを evidence 用に保持する。
    """

    branch: str | None = None
    porcelain_preview: tuple[str, ...] = ()
    changed_files: int = 0
    available: bool = False


@dataclass(frozen=True)
class FailureSnapshot:
    """failure triage の入力一式（pure data）。"""

    run_id: str
    run_dir: Path
    run_log_schema_version: int | None = None
    workflow_end_status: str | None = None
    workflow_end_error: str | None = None
    failure_event: FailureEvent | None = None
    failed_step: str | None = None
    attempt_error: str | None = None
    attempt_result_present: bool = False
    attempt_synthetic: bool | None = None
    #: Issue #403: 異常終了 attempt の ``result.json`` に残った診断用 session ID。
    #: 人手 resume の判断材料であり、auto-resume の入力にはしない。
    attempt_session_id: str | None = None
    #: Issue #403: 割込みで kill せずに残した pane の ``pane_id``。
    orphan_pane_id: str | None = None
    state_loaded: bool = True
    state_last_completed_step: str | None = None
    state_worktree_dir: str | None = None
    state_branch_name: str | None = None
    git: GitStateSummary = field(default_factory=GitStateSummary)
    is_recovery_child: bool = False
    recovery_root_run_id: str | None = None
    recovery_parent_run_id: str | None = None
    budget_consumed: bool = False
    prior_recovery_child_run_id: str | None = None
    provider_available: bool = True
    artifact_read_errors: tuple[str, ...] = ()
    #: Issue #540: 文字列 / 真偽値であるべき artifact 項目の型不正 ``(path, message)``。
    #: 値は ``None`` に倒して snapshot に入れ、``runstate.facts`` が blocking read error にする。
    artifact_type_errors: tuple[tuple[Path, str], ...] = ()
    newer_run_ids: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    #: Issue #304: 過去の handler 実行で記録済みの incident 参照（再入ガード）。
    prior_incident_ref: str | None = None
    #: Issue #304: 過去の handler 実行で記録済みの incident action（再入スキップ時に復元）。
    prior_incident_action: str | None = None
    #: Issue #540: ``allow_unterminated=True`` で収集し、``workflow_end`` の無い run だった。
    unterminated: bool = False

    @property
    def failure_error_text(self) -> str:
        """sensitive pattern 判定に使うエラー文字列（attempt 優先。失敗 step の ID は除く）。"""
        return "\n".join(
            self._without_failed_step_id(t)
            for t in (self.attempt_error, self.workflow_end_error)
            if t
        )

    @property
    def attempt_error_signal_text(self) -> str | None:
        """transient 判定に使う ``attempt_error``（失敗 step の ID は除く）。"""
        if self.attempt_error is None:
            return None
        return self._without_failed_step_id(self.attempt_error)

    def _without_failed_step_id(self, text: str) -> str:
        """例外文言の ``Step '<failed_step>'`` から step ID を除く（Issue #579）。

        ``CLIExecutionError`` / ``StepTimeoutError`` 等は文言の先頭に実 step ID を載せる。
        step ID は利用者が付けた名前で障害の信号ではないため、``refresh-token`` や
        ``check-overloaded-queue`` のような ID が sensitive / transient 判定に当たらないよう、
        文字列判定の入力からだけ除く。``result.json`` / ``run.log`` の記録と fingerprint の
        入力（``attempt_error``）はそのまま残す。
        """
        if not self.failed_step:
            return text
        return text.replace(f"Step '{self.failed_step}'", "Step")

    @property
    def emits_failure_events(self) -> bool:
        """この run.log が ``failure_event`` 契約（Issue #288）下で書かれたか。

        契約以前の run では ABORT 終端に ``failure_event`` が無いのが正常であり、
        その不在を harness の矛盾と断定してはならない。
        """
        return self.run_log_schema_version is not None and self.run_log_schema_version >= 1

    @property
    def workflow_end_exception_type(self) -> str | None:
        """``workflow_end.error`` の ``"<Type>: <message>"`` から型名を取り出す。"""
        if not self.workflow_end_error:
            return None
        head = self.workflow_end_error.split(":", 1)[0].strip()
        return head or None


def probe_git_state(worktree_dir: Path) -> GitStateSummary:
    """worktree の現在 branch と ``git status --porcelain`` 要約を best-effort で取る。

    ディレクトリ不在 / 非 git / ``git`` CLI 不在 / timeout は ``available=False``。
    handler の safety gate は「取得できなかった = 再開しない」に倒す。
    """
    if not worktree_dir.is_dir():
        return GitStateSummary()
    # ``rev-parse`` は detached HEAD でも ``HEAD`` を返すが、commit の無い repo では
    # 失敗する。``symbolic-ref`` はその逆なので、両者を fallback で組み合わせる。
    branch = _git_output(worktree_dir, ["rev-parse", "--abbrev-ref", "HEAD"]) or _git_output(
        worktree_dir, ["symbolic-ref", "--short", "HEAD"]
    )
    if branch is None:
        return GitStateSummary()
    porcelain = _git_output(worktree_dir, ["status", "--porcelain"])
    if porcelain is None:
        return GitStateSummary(branch=branch, available=True)
    lines = [line for line in porcelain.splitlines() if line.strip()]
    return GitStateSummary(
        branch=branch,
        porcelain_preview=tuple(lines[:_PORCELAIN_PREVIEW_LINES]),
        changed_files=len(lines),
        available=True,
    )


def _git_output(cwd: Path, args: list[str]) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _logger.debug("git %s failed in %s: %s", " ".join(args), cwd, exc)
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def read_run_log_events(run_log: Path) -> list[dict[str, Any]]:
    """``run.log``（JSONL）を読み、parse できた event のみを順序どおり返す。"""
    events: list[dict[str, Any]] = []
    for line in run_log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict):
            events.append(entry)
    return events


def _last_event(events: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for entry in reversed(events):
        if entry.get("event") == name:
            return entry
    return None


def _run_log_schema_version(events: list[dict[str, Any]]) -> int | None:
    """``workflow_start`` に記録された run.log の event 契約バージョンを返す。"""
    entry = _last_event(events, "workflow_start")
    if entry is None:
        return None
    version = entry.get("schema_version")
    return version if isinstance(version, int) else None


def _prior_recovery_state(run_dir: Path) -> tuple[bool, str | None, list[str]]:
    """同一 run に対する過去の handler 実行痕跡から budget 消費状況を読む。

    Returns:
        ``(budget_consumed, child_run_id, evidence)``。``recovery.json`` が存在するのに
        読めない場合は fail-closed で消費済みとして扱う（読めないことを理由に二重起動を
        許すと「1 chain 1 回」の契約が壊れるため）。
    """
    path = run_dir / RECOVERY_FILE
    if not path.is_file():
        return False, None, []
    try:
        prior = read_recovery_json(path)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        return (
            True,
            None,
            [f"{RECOVERY_FILE}: unreadable ({exc}); recovery budget treated as spent"],
        )
    if not recovery_budget_consumed(prior):
        return False, prior.recovery_child_run_id, []
    evidence = [
        f"{RECOVERY_FILE}: prior decision={prior.decision} "
        f"auto_recovery_attempted={str(prior.auto_recovery_attempted).lower()} "
        f"attempt_no={prior.auto_recovery_attempt_no} "
        f"child_run_id={prior.recovery_child_run_id}"
    ]
    return True, prior.recovery_child_run_id, evidence


def _prior_incident_state(run_dir: Path) -> tuple[str | None, str | None]:
    """過去の handler 実行が ``recovery.json`` に残した incident 参照を読む（Issue #304）。

    incident 記録の再入ガード用。``(incident_ref, incident_action)`` を返す。ファイル不在 /
    破損は ``(None, None)``（= 未記録扱い）。同一 run への handler 再入（``kaji recover`` の
    再実行）で remote への二重投稿を避ける。再入スキップ時に両フィールドを復元し、
    ``recovery.json`` 上のガードが失われないようにする。
    """
    path = run_dir / RECOVERY_FILE
    if not path.is_file():
        return None, None
    try:
        prior = read_recovery_json(path)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None, None
    return prior.incident_ref, prior.incident_action


def _typed_str(
    data: dict[str, Any] | None,
    key: str,
    path: Path,
    type_errors: list[tuple[Path, str]],
) -> str | None:
    """``data[key]`` を ``str | None`` に絞る（Issue #540）。

    artifact の値は外部入力であり、型不正の値を分類・ゲート評価へ渡すと例外になる。
    ``None`` / 欠落はそのまま ``None``、``str`` 以外は ``None`` に倒し ``type_errors`` に
    ``(artifact path, message)`` を記録する（破損を黙って正常扱いにしない）。
    """
    if data is None:
        return None
    value = data.get(key)
    if value is None or isinstance(value, str):
        return value
    type_errors.append((path, f"{key} is not a string ({type(value).__name__})"))
    return None


def _parse_failure_event(
    entry: dict[str, Any] | None,
    path: Path | None = None,
    type_errors: list[tuple[Path, str]] | None = None,
) -> FailureEvent | None:
    if entry is None:
        return None
    kind = entry.get("kind")
    if not isinstance(kind, str):
        return None
    errors = type_errors if type_errors is not None else []
    source = path if path is not None else Path("run.log")
    return FailureEvent(
        kind=kind,
        step_id=_typed_str(entry, "step_id", source, errors),
        exception_type=_typed_str(entry, "exception_type", source, errors),
        cycle_name=_typed_str(entry, "cycle_name", source, errors),
        synthetic=bool(entry.get("synthetic", True)),
    )


def _latest_attempt_dir(run_dir: Path, step_id: str | None) -> Path | None:
    if not step_id:
        return None
    steps_dir = run_dir / "steps" / step_id
    attempts = sorted(p for p in steps_dir.glob("attempt-*") if p.is_dir())
    return attempts[-1] if attempts else None


def _latest_attempt_result(run_dir: Path, step_id: str | None) -> dict[str, Any] | None:
    attempt_dir = _latest_attempt_dir(run_dir, step_id)
    if attempt_dir is None:
        return None
    path = attempt_dir / "result.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _orphan_pane_id(attempt_dir: Path | None) -> str | None:
    """割込みで残した pane の ``pane_id`` を ``pane-metadata.json`` から読む（Issue #403）。

    ``result.json`` を持つ attempt は完了済みで pane も cleanup 済みなので採用しない。
    ``WorkflowRunner`` は ``_StepExecutor.execute()`` の *前* に ``in_flight_step_id`` を
    設定するため、新 attempt directory 作成前に割り込まれると最新 attempt が同 step の
    直前の完了済み attempt になり、殺し済み pane を孤児と誤報しうる。割込み時に
    進行中 attempt の ``result.json`` を作らない契約（``runner.run()`` の
    ``KeyboardInterrupt`` ハンドラ）により、``result.json`` の実在で両者を判別できる。

    silent best-effort とし、不在 / 破損を ``artifact_read_errors`` に入れない
    （入れると pane metadata を持たない headless run で ``kaji_bug_suspected`` に倒れ、
    bug issue を誤起票する）。
    """
    if attempt_dir is None:
        return None
    if (attempt_dir / "result.json").is_file():
        return None
    path = attempt_dir / "pane-metadata.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    pane_id = data.get("pane_id")
    return pane_id if isinstance(pane_id, str) and pane_id else None


def _load_state(state_path: Path) -> dict[str, Any] | None:
    if not state_path.is_file():
        return None
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or "step_history" not in data:
        return None
    return data


def _list_run_ids(runs_dir: Path) -> list[str]:
    if not runs_dir.is_dir():
        return []
    return [p.name for p in runs_dir.iterdir() if p.is_dir()]


def collect_snapshot(
    *,
    run_dir: Path,
    artifacts_dir: Path,
    issue_id: str,
    provider_available: bool,
    allow_unterminated: bool = False,
    probe_git: bool = True,
) -> FailureSnapshot:
    """失敗 run の artifact / state / git state を収集して ``FailureSnapshot`` を返す。

    Args:
        run_dir: 対象 run の ``runs/<run_id>/``。
        artifacts_dir: ``paths.artifacts_dir`` の resolve 値。
        issue_id: canonical Issue ID（``session-state.json`` の所在）。
        provider_available: handler 起動時点で provider / Issue context が解決できたか。
        allow_unterminated: Issue #540。``workflow_end`` の無い run（kill / OOM 推定）を
            read error にせず、未終了 step を失敗 step とする。必須 artifact の判定は
            ``runstate.runlog`` の規則に従い、``session-state.json`` の欠落は正常とする。
            既定（``False``）は従来どおりの triage 経路。
        probe_git: ``False`` なら git を照会しない（読み取り専用の ``kaji status``）。

    Returns:
        分類・判定に必要な入力を持つ不変 snapshot。読めない artifact は
        ``artifact_read_errors`` に記録し、例外にしない。
    """
    run_id = run_dir.name
    runs_dir = run_dir.parent
    read_errors: list[str] = []
    type_errors: list[tuple[Path, str]] = []
    evidence: list[str] = []

    events: list[dict[str, Any]] = []
    run_log = run_dir / "run.log"
    try:
        events = read_run_log_events(run_log)
    except (OSError, UnicodeDecodeError) as exc:
        read_errors.append(f"run.log: unreadable ({exc})")
    if not events and not read_errors:
        read_errors.append("run.log: no parsable events")

    end_entry = _last_event(events, "workflow_end")
    end_status = _typed_str(end_entry, "status", run_log, type_errors)
    end_error = _typed_str(end_entry, "error", run_log, type_errors)
    unterminated = allow_unterminated and end_entry is None and bool(events)
    if end_entry is None and not read_errors and not unterminated:
        read_errors.append("run.log: workflow_end event missing")
    if allow_unterminated:
        for problem in required_result_problems(run_dir, events):
            read_errors.append(f"{problem.path}: {problem.error} ({problem.message})")

    failure_event = _parse_failure_event(_last_event(events, "failure_event"), run_log, type_errors)
    failed_step = failure_event.step_id if failure_event else None
    if unterminated and failure_event is None:
        pending = find_unterminated_step(events)
        failed_step = pending[0] if pending else None

    attempt_dir = _latest_attempt_dir(run_dir, failed_step)
    result = _latest_attempt_result(run_dir, failed_step)
    result_path = (attempt_dir if attempt_dir is not None else run_dir) / "result.json"
    attempt_error = _typed_str(result, "error", result_path, type_errors)
    raw_synthetic = result.get("synthetic") if result else None
    attempt_synthetic: bool | None = None
    if isinstance(raw_synthetic, bool):
        attempt_synthetic = raw_synthetic
    elif raw_synthetic is not None:
        type_errors.append(
            (result_path, f"synthetic is not a boolean ({type(raw_synthetic).__name__})")
        )
    raw_session_id = result.get("session_id") if result else None
    attempt_session_id = raw_session_id if isinstance(raw_session_id, str) else None
    interrupted = failure_event is not None and failure_event.kind == "interrupted"
    orphan_pane_id = _orphan_pane_id(attempt_dir) if interrupted else None

    state_path = artifacts_dir / issue_id / STATE_FILE
    state = _load_state(state_path)
    state_loaded = state is not None
    worktree_dir = _typed_str(state, "worktree_dir", state_path, type_errors)
    branch_name = _typed_str(state, "branch_name", state_path, type_errors)
    last_completed_step = _typed_str(state, "last_completed_step", state_path, type_errors)
    # Issue #540: triage 外の経路では、初回 step で kill された run の state 未作成を正常とする。
    if not state_loaded and not (allow_unterminated and not state_path.exists()):
        read_errors.append(f"{STATE_FILE}: missing or unreadable")

    git = probe_git_state(Path(worktree_dir)) if worktree_dir and probe_git else GitStateSummary()

    chain = read_recovery_chain(run_dir / RECOVERY_CHAIN_FILE)
    root_run_id, parent_run_id = chain if chain else (None, None)

    # budget guard の入力は 2 系統。(1) 過去の recovery.json、(2) この run を parent と
    # する child run dir の実在。(2) は recovery.json の書き込みが失敗した場合の裏取り。
    budget_consumed, prior_child, budget_evidence = _prior_recovery_state(run_dir)
    prior_incident_ref, prior_incident_action = _prior_incident_state(run_dir)
    launched_child = find_child_run_id(runs_dir, run_id) if runs_dir.is_dir() else None
    if launched_child is not None:
        budget_consumed = True
        prior_child = prior_child or launched_child
        budget_evidence.append(f"runs/: recovery child run already launched: {launched_child}")

    newer = select_newer_run_ids(_list_run_ids(runs_dir), run_id)

    for path, message in type_errors:
        label = path.relative_to(run_dir) if path.is_relative_to(run_dir) else path.name
        read_errors.append(f"{label}: invalid ({message})")

    # --- evidence（すべて sanitize 済み。credential 形跡を伏字化し 500 文字で切る） ---
    evidence.append(
        sanitize_evidence(f"run.log: workflow_end status={end_status} error={end_error}")
    )
    if failure_event is not None:
        evidence.append(
            sanitize_evidence(
                f"run.log: failure_event kind={failure_event.kind} "
                f"step_id={failure_event.step_id} exception_type={failure_event.exception_type} "
                f"synthetic={failure_event.synthetic}"
            )
        )
    if result is not None and failed_step:
        evidence.append(sanitize_evidence(f"steps/{failed_step}/result.json error={attempt_error}"))
    if attempt_session_id and failed_step:
        # Issue #403: 人手 resume の判断材料。auto-resume の入力にはしない。
        evidence.append(
            sanitize_evidence(f"steps/{failed_step}/result.json session_id={attempt_session_id}")
        )
    if orphan_pane_id and failed_step and attempt_dir is not None:
        evidence.append(
            sanitize_evidence(
                f"steps/{failed_step}/{attempt_dir.name}/pane-metadata.json: "
                f"orphan pane pane_id={orphan_pane_id} (not killed)"
            )
        )
    if state is not None:
        evidence.append(
            sanitize_evidence(
                f"{STATE_FILE}: last_completed_step={last_completed_step} branch_name={branch_name}"
            )
        )
    if git.available:
        preview = "; ".join(git.porcelain_preview) or "clean"
        evidence.append(
            sanitize_evidence(
                f"git: branch {git.branch}; porcelain: {git.changed_files} changed [{preview}]"
            )
        )
    for item in budget_evidence:
        evidence.append(sanitize_evidence(item))
    for err in read_errors:
        evidence.append(sanitize_evidence(f"artifact: {err}"))
    if newer:
        evidence.append(f"runs/: newer run dirs detected: {', '.join(newer)}")

    return FailureSnapshot(
        run_id=run_id,
        run_dir=run_dir,
        run_log_schema_version=_run_log_schema_version(events),
        workflow_end_status=end_status,
        workflow_end_error=end_error,
        failure_event=failure_event,
        failed_step=failed_step,
        attempt_error=attempt_error,
        attempt_result_present=result is not None,
        attempt_synthetic=attempt_synthetic,
        attempt_session_id=attempt_session_id,
        orphan_pane_id=orphan_pane_id,
        state_loaded=state_loaded,
        state_last_completed_step=last_completed_step,
        state_worktree_dir=worktree_dir,
        state_branch_name=branch_name,
        git=git,
        is_recovery_child=chain is not None,
        recovery_root_run_id=root_run_id,
        recovery_parent_run_id=parent_run_id,
        budget_consumed=budget_consumed,
        prior_recovery_child_run_id=prior_child,
        provider_available=provider_available,
        artifact_read_errors=tuple(read_errors),
        artifact_type_errors=tuple(type_errors),
        newer_run_ids=tuple(newer),
        evidence=tuple(evidence),
        prior_incident_ref=prior_incident_ref,
        prior_incident_action=prior_incident_action,
        unterminated=unterminated,
    )


def find_child_run_id(runs_dir: Path, parent_run_id: str) -> str | None:
    """``recovery-chain.json.parent_run_id`` が ``parent_run_id`` の run dir を探す。

    複数該当した場合は辞書順で最新（= 最後に作られた run）を返す。
    """
    matches = [
        p.name
        for p in runs_dir.iterdir()
        if p.is_dir()
        and (read_recovery_chain(p / RECOVERY_CHAIN_FILE) or ("", ""))[1] == parent_run_id
    ]
    return max(matches) if matches else None


def list_newer_run_ids(runs_dir: Path, run_id: str) -> list[str]:
    """``runs/`` を再走査して ``run_id`` より新しい run dir を返す。"""
    return select_newer_run_ids(_list_run_ids(runs_dir), run_id)
