"""Failure classification (Issue #288).

``classify_failure()`` は ``FailureSnapshot`` を cause 軸の ``FailureClassification`` に
写す純関数。判定の一次入力は runner が emit した構造化 ``failure_event`` であり、
reason 文字列マッチには依存しない。

transient 判定は ``cli.py`` の attempt retry と単一情報源を共有する
（``is_transient_error_text``）。分類不能な外部エラーは解釈せず
``unknown_external_error`` として opaque に扱う（決定 7）。
"""

from __future__ import annotations

from ..cli import is_transient_error_text
from .models import FailureClassification
from .snapshot import FailureSnapshot

#: runner の dispatch/verdict except 節が捕捉する dispatch 系例外。
_DISPATCH_EXCEPTIONS = frozenset(
    {"StepTimeoutError", "CLIExecutionError", "ScriptExecutionError", "CLINotFoundError"}
)

#: 入力不備として決定論的に再発する例外（run を終わらせた型で判定する）。
_DEFINITION_EXCEPTIONS = frozenset(
    {
        "WorkflowValidationError",
        "MissingResumeSessionError",
        "SessionAgentMismatchError",
        "InvalidTransition",
        "WorkdirNotFoundError",
    }
)

#: 調査を要さない既知のユーザー前提エラー（Issue #322）。incident 記録の対象外になる。
#: live class ではなく ``run.log`` に記録された型名文字列で判定する（既存 2 集合と同じ設計）。
#: ``TmuxSessionRequiredError`` は Issue #515 で削除した tmux backend の型名で、過去 run の
#: artifact を再 triage したときに分類が変わらないよう文字列として残す。
_USER_PRECONDITION_EXCEPTIONS = frozenset({"HerdrSessionRequiredError", "TmuxSessionRequiredError"})
#: Issue #579: agent の中断後に Herdr の agent pane が消えた（``CLIExecutionError`` のサブクラス）。
_AGENT_PANE_INTERRUPTED_EXCEPTIONS = frozenset({"AgentPaneInterruptedError"})

#: verdict 解決失敗のうち、新セッションでの再実行に意味がある例外。
_RECOVERABLE_VERDICT_EXCEPTIONS = frozenset({"VerdictNotFound", "VerdictParseError"})

#: ``failure_event.kind`` のうち、対応する attempt の ``result.json`` を伴うはずのもの。
#: Issue #403 の ``interrupted`` は **含めない**: 中断では進行中 attempt の ``result.json``
#: を意図的に作らないため、含めると ``kaji_bug_suspected`` として bug issue を誤起票する。
_ATTEMPT_BACKED_KINDS = frozenset({"dispatch_exception", "verdict_exception", "agent_abort"})


def _bug_suspected() -> FailureClassification:
    return FailureClassification(
        cause="kaji_bug_suspected",
        synthetic=True,
        source="runner",
        recoverability_hint="no",
    )


def _detect_contradiction(snapshot: FailureSnapshot) -> bool:
    """artifact / state / runner event の決定論的矛盾を検出する。

    推測ではなく「必ず存在するはずのものが無い」ケースのみを対象にする
    （bug issue 起票の入力になるため、疑わしいだけでは true にしない）。
    """
    if snapshot.artifact_read_errors:
        return True
    if not snapshot.state_loaded:
        return True
    event = snapshot.failure_event
    if event is not None and event.step_id and event.kind in _ATTEMPT_BACKED_KINDS:
        if not snapshot.attempt_result_present:
            return True
    # ABORT 終端は必ず agent_abort / cycle_exhausted / ambiguous_worktree のいずれかを伴う。
    # ただしこれは failure_event 契約下で書かれた run.log に限った不変条件であり、契約以前の
    # run（``kaji recover`` の調査対象になりうる）に適用すると harness バグでないものを
    # bug issue に仕立ててしまう。schema version を確認できた run にだけ適用する。
    if not snapshot.emits_failure_events:
        return False
    return snapshot.workflow_end_status == "ABORT" and event is None


def _classify_dispatch(
    snapshot: FailureSnapshot, exception_type: str | None
) -> FailureClassification:
    if exception_type in _USER_PRECONDITION_EXCEPTIONS:
        # ``CLINotFoundError`` のサブクラスだが、原因と対処が確定している操作ミスであり、
        # dispatch が壊れたわけではない。判定は型名のみで、message には依存しない。
        return FailureClassification(
            cause="user_precondition_error",
            synthetic=True,
            source="config",
            recoverability_hint="no",
        )
    if exception_type in _AGENT_PANE_INTERRUPTED_EXCEPTIONS:
        # ``_DISPATCH_EXCEPTIONS`` に無い型名なので、この判定より後ろでは
        # ``unknown_external_error`` になる。判定は型名のみで、message には依存しない。
        return FailureClassification(
            cause="agent_pane_interrupted",
            synthetic=True,
            source="external",
            recoverability_hint="no",
        )
    if exception_type not in _DISPATCH_EXCEPTIONS:
        # runner の except 節が捕捉しない型が記録された = 解釈不能な外部エラー。
        return FailureClassification(
            cause="unknown_external_error",
            synthetic=True,
            source="external",
            recoverability_hint="no",
        )
    candidate = exception_type == "StepTimeoutError" or (
        exception_type == "CLIExecutionError"
        and is_transient_error_text(snapshot.attempt_error_signal_text)
    )
    return FailureClassification(
        cause="dispatch_failure",
        synthetic=True,
        source="external",
        recoverability_hint="candidate" if candidate else "no",
    )


def _classify_verdict(exception_type: str | None) -> FailureClassification:
    candidate = exception_type in _RECOVERABLE_VERDICT_EXCEPTIONS
    return FailureClassification(
        cause="verdict_resolution_failure",
        synthetic=True,
        source="agent",
        recoverability_hint="candidate" if candidate else "no",
    )


def classify_failure(snapshot: FailureSnapshot) -> FailureClassification:
    """``FailureSnapshot`` を cause 軸で分類する。

    判定順:

    1. artifact / state / event の決定論的矛盾 → ``kaji_bug_suspected``
    2. ``workflow_end.error`` の例外型が定義エラー → ``config_or_definition_error``
       （ABORT verdict に遷移先が無く ``InvalidTransition`` で ERROR 終端した場合など、
       run を終わらせたのは定義エラーであって直前の failure_event ではない）
    3. ``failure_event.kind`` による mapping
    4. ERROR 終端の fallback → ``runtime_error``
    5. それ以外 → ``unknown_external_error``（opaque）

    予約値 ``external_upstream_anomaly`` は emit しない。

    Issue #540: ``allow_unterminated`` で収集した ``workflow_end`` も ``failure_event`` も
    無い snapshot は、必須 artifact の破損が無ければ ``process_vanished``（kill / OOM 等の
    推定）に分類する。既定の triage 経路の snapshot はこの分岐に到達しない。
    """
    if snapshot.unterminated and snapshot.failure_event is None:
        if snapshot.artifact_read_errors:
            return _bug_suspected()
        return FailureClassification(
            cause="process_vanished",
            synthetic=True,
            source="external",
            recoverability_hint="unknown",
        )

    if _detect_contradiction(snapshot):
        return _bug_suspected()

    if (
        snapshot.workflow_end_status == "ERROR"
        and snapshot.workflow_end_exception_type in _DEFINITION_EXCEPTIONS
    ):
        return FailureClassification(
            cause="config_or_definition_error",
            synthetic=True,
            source="config",
            recoverability_hint="no",
        )

    event = snapshot.failure_event
    if event is not None:
        match event.kind:
            case "dispatch_exception":
                return _classify_dispatch(snapshot, event.exception_type)
            case "verdict_exception":
                return _classify_verdict(event.exception_type)
            case "cycle_exhausted":
                return FailureClassification(
                    cause="cycle_exhausted",
                    synthetic=True,
                    source="runner",
                    recoverability_hint="no",
                )
            case "ambiguous_worktree":
                return FailureClassification(
                    cause="ambiguous_worktree_abort",
                    synthetic=True,
                    source="runner",
                    recoverability_hint="no",
                )
            case "agent_abort":
                return FailureClassification(
                    cause="agent_declared_abort",
                    synthetic=False,
                    source="agent",
                    recoverability_hint="no",
                )
            case "interrupted":
                # Issue #403: Ctrl-C は kaji のプロセス境界の外から届く signal であり、
                # harness のバグでも agent の判断でも config 不備でもない。再開は人手の
                # 判断で行うため auto-resume 候補にしない。
                return FailureClassification(
                    cause="user_interrupted",
                    synthetic=True,
                    source="external",
                    recoverability_hint="no",
                )

    if snapshot.workflow_end_status == "ERROR":
        return FailureClassification(
            cause="runtime_error",
            synthetic=True,
            source="runner",
            recoverability_hint="no",
        )

    return FailureClassification(
        cause="unknown_external_error",
        synthetic=True,
        source="external",
        recoverability_hint="no",
    )
