"""Triage report rendering (Issue #288).

Issue コメント本文と stderr サマリを、``RecoveryDecision`` から機械生成する純関数群。
LLM は使わない（決定 6）。自由記述は cause ごとの固定文面に限定し、可変部は構造化
フィールドの埋め込みだけにする。

引用文字列は必ず ``sanitize_evidence()`` を通す。credential 形跡を伏字化し、
``EVIDENCE_LIMIT`` 文字で切ることで、stderr に混入した token を Issue へ転写しない。
本文は auto-close hazard pattern（``Fixes #N`` 等）を含まない
（docs/dev/shared_skill_rules.md § auto close keyword 回避規約）。
"""

from __future__ import annotations

import re

from .models import RECOVERY_BUDGET, RECOVERY_WAIT_SECONDS, RecoveryDecision

#: 各根拠の引用上限（文字数）。
EVIDENCE_LIMIT = 500

_MASK = "***"

#: credential 形跡の伏字化ルール。順に適用する。
_CREDENTIAL_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{4,}"), _MASK),
    (re.compile(r"github_pat_[A-Za-z0-9_]{4,}"), _MASK),
    (re.compile(r"(?i)\bbearer\s+\S+"), f"Bearer {_MASK}"),
    (
        re.compile(r"(?i)\b(authorization|api[-_]?key|secret|token|password)\b(\s*[:=]\s*)\S+"),
        rf"\1\2{_MASK}",
    ),
]

_CAUSE_DESCRIPTIONS: dict[str, str] = {
    "dispatch_failure": (
        "The step dispatch ended abnormally (CLI / script process failure, or timeout)."
        " The attempt-level retries are already used up."
    ),
    "verdict_resolution_failure": (
        "The dispatch succeeded, but the verdict could not be resolved from the artifact,"
        " a comment, or stdout."
    ),
    "cycle_exhausted": (
        "The cycle reached `max_iterations`. This is the safety valve working as intended,"
        " so it is not resumed automatically. It is not a failure, so no incident is filed."
    ),
    "agent_declared_abort": (
        "The agent returned a proper ABORT verdict. This is a safe stop or a request for a"
        " manual check, so it is not resumed automatically. It is not a failure, so no"
        " incident is filed."
    ),
    "user_interrupted": (
        "The user interrupted the run (Ctrl-C). It is not a harness bug, so no incident is"
        " filed. A human decides whether to resume by looking at the remaining artifacts and"
        " the worktree."
    ),
    "agent_pane_interrupted": (
        "The Herdr agent pane disappeared after the agent was interrupted (the shell in the"
        " agent pane exited, the pane was closed, and so on). It is not a harness bug, so no"
        " incident is filed. A manual resume (`kaji recover --retry-failed-step` /"
        " `kaji run-series --resume`) is not refused because of this cause."
    ),
    "ambiguous_worktree_abort": (
        "More than one worktree matched the same Issue, so the runner stopped before the dispatch."
    ),
    "config_or_definition_error": (
        "The run ended because of a problem in the config, the workflow definition, the"
        " workdir, or the resume session. Rerunning gives the same result unless the input is"
        " fixed."
    ),
    "kaji_bug_suspected": (
        "A deterministic contradiction was detected between the run artifacts and the runner"
        " events. A bug in the kaji harness is suspected."
    ),
    "runtime_error": "The run ended with an exception that matches none of the above.",
    "unknown_external_error": (
        "The run ended with an opaque error that can be traced to an external CLI / provider"
        " but matches no known pattern. The error text is quoted as-is without interpretation."
    ),
    "user_precondition_error": (
        "The run was started without meeting its preconditions (a known user mistake). The"
        " error text contains the cause and the fix and needs no failure investigation, so no"
        " incident is filed. Meeting the preconditions and rerunning resolves it."
    ),
    "external_upstream_anomaly": "External upstream anomaly (reserved classification).",
}


def mask_secrets(text: str) -> str:
    """credential 形跡を伏字化する。"""
    masked = text
    for pattern, replacement in _CREDENTIAL_RULES:
        masked = pattern.sub(replacement, masked)
    return masked


def truncate(text: str, limit: int = EVIDENCE_LIMIT) -> str:
    """``limit`` 文字を超える場合は切り詰めて省略記号を付ける。"""
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


def sanitize_evidence(text: str, limit: int = EVIDENCE_LIMIT) -> str:
    """masking → truncation の順で引用文字列を整形する。

    truncation を後段にするのは、切り詰めで壊れた token の断片が伏字化を素通り
    しないようにするため。
    """
    return truncate(mask_secrets(text), limit)


def _na(value: str | None) -> str:
    return value if value else "n/a"


def _auto_recovery_cell(decision: RecoveryDecision) -> str:
    attempted = "true" if decision.auto_recovery_attempted else "false"
    return f"attempted: {attempted}, attempt_no: {decision.auto_recovery_attempt_no}"


def _next_action_lines(decision: RecoveryDecision) -> list[str]:
    """cause / decision 別の固定次アクション候補。"""
    cause = decision.classification.cause
    command = decision.resume_command
    lines: list[str] = []
    match decision.decision:
        case "resume":
            wait_minutes = RECOVERY_WAIT_SECONDS // 60
            lines.append(
                f"- An automatic resume is scheduled. The child run starts at"
                f" `{decision.resume_scheduled_at}` (decision time + {wait_minutes} minutes)."
            )
            lines.append(
                "- If `kaji run` is started manually first, the automatic resume is cancelled."
            )
        case "exhausted":
            lines.append(
                f"- This recovery chain has used up its automatic resume budget"
                f" ({RECOVERY_BUDGET} per chain). Check manually whether the classification is"
                " wrong."
            )
        case "cancelled_newer_run_detected":
            lines.append(
                "- The automatic resume was cancelled because a newer run has started. Check its result."
            )
        case "cancelled_interrupted":
            lines.append("- Interrupted while waiting. Run the resume command manually if needed.")
        case "bug_issue_created":
            lines.append("- Track the harness bug in the filed bug issue.")
        case _:
            pass

    if cause == "cycle_exhausted":
        lines.append(
            "- Only if lifting the cycle limit is justified, run "
            "`kaji run <workflow> <issue> --from <step> --reset-cycle` manually"
            " (it is never added automatically)."
        )
    if command and decision.decision != "resume":
        lines.append(f"- Manual resume command candidate: `{command}`")
    if decision.discarded_resume_session:
        lines.append(
            "- Discard the session handoff of the `resume:` step and resume from the step that created the session."
        )
    if not lines:
        lines.append("- Check the run artifacts, resolve the cause, and rerun manually.")
    if cause not in ("cycle_exhausted",):
        lines.append(
            "- If the remaining cycle budget is not enough, decide manually whether"
            " `--reset-cycle` is needed (the handler never adds it automatically)."
        )
    return lines


def render_triage_comment(*, decision: RecoveryDecision, issue_ref: str) -> str:
    """Issue に投稿する機械生成 triage report を返す。

    kaji-verdict マーカーは付与しない（step verdict ではないため、``kaji-issue-design``
    Step 1.6 の BACK 検出母集団を汚さない）。
    """
    classification = decision.classification
    rows = [
        ("workflow", f"`{_na(decision.workflow_path)}`"),
        ("issue", f"`{issue_ref}`"),
        ("run_id", f"`{decision.run_id}`"),
        ("recovery_root_run_id", f"`{_na(decision.recovery_root_run_id)}`"),
        ("recovery_parent_run_id", f"`{_na(decision.recovery_parent_run_id)}`"),
        ("failed_step", f"`{_na(decision.failed_step)}`"),
        ("classification", f"`{classification.cause}`"),
        ("synthetic", f"`{str(classification.synthetic).lower()}`"),
        ("decision", f"`{decision.decision}`"),
        ("auto_recovery", f"`{_auto_recovery_cell(decision)}`"),
        ("resume_command", f"`{_na(decision.resume_command)}`"),
        ("resume_scheduled_at", f"`{_na(decision.resume_scheduled_at)}`"),
        ("discarded_resume_session", f"`{str(decision.discarded_resume_session).lower()}`"),
        ("child_run_status", f"`{decision.recovery_child_final_status or 'pending'}`"),
    ]

    lines = ["## Workflow failure triage", "", "| Item | Value |", "|------|-------|"]
    lines += [f"| {key} | {value} |" for key, value in rows]

    lines += ["", "### Cause (machine-classified)", ""]
    lines.append(_CAUSE_DESCRIPTIONS[classification.cause])
    if decision.reason:
        lines += ["", f"Reason: {sanitize_evidence(decision.reason)}"]
    if decision.bug_issue:
        bug_id = decision.bug_issue.get("id", "")
        bug_url = decision.bug_issue.get("url", "")
        suffix = f" ({bug_url})" if bug_url else ""
        lines += ["", f"Filed bug issue: `{bug_id}`{suffix}"]

    lines += ["", "### Evidence", ""]
    if decision.evidence:
        lines += [f"- {sanitize_evidence(item)}" for item in decision.evidence]
    else:
        lines.append("- Could not collect evidence artifacts.")

    lines += ["", "### Next actions", ""]
    lines += _next_action_lines(decision)
    return "\n".join(lines) + "\n"


def render_child_result_comment(*, decision: RecoveryDecision, issue_ref: str) -> str:
    """自動再開した child run の終了結果を報告する follow-up コメントを返す。

    triage コメントは child 起動前に投稿するため ``child_run_status`` が常に ``pending``
    になる。Issue から自動再開の成否を追跡できるよう、child 終了後にこの 1 通を足す。
    """
    rows = [
        ("issue", f"`{issue_ref}`"),
        ("run_id", f"`{decision.run_id}`"),
        ("recovery_root_run_id", f"`{_na(decision.recovery_root_run_id)}`"),
        ("child_run_id", f"`{_na(decision.recovery_child_run_id)}`"),
        ("child_run_status", f"`{_na(decision.recovery_child_final_status)}`"),
        ("resume_started_at", f"`{_na(decision.resume_started_at)}`"),
    ]
    lines = ["## Workflow auto recovery result", "", "| Item | Value |", "|------|-------|"]
    lines += [f"| {key} | {value} |" for key, value in rows]
    lines += [
        "",
        "The automatic resume budget"
        f" ({RECOVERY_BUDGET} per recovery chain) is used up. Decide any further resume manually.",
    ]
    return "\n".join(lines) + "\n"


def render_stderr_summary(decision: RecoveryDecision) -> str:
    """既存終端表示の直後に出す数行の failure triage サマリを返す。"""
    classification = decision.classification
    lines = [
        "--- failure triage ---",
        f"failed_step:    {_na(decision.failed_step)}",
        f"classification: {classification.cause} "
        f"(synthetic={str(classification.synthetic).lower()})",
        f"decision:       {decision.decision}",
        f"comment:        {_na(decision.triage_comment_ref)}",
    ]
    if decision.resume_scheduled_at:
        lines.append(f"resume_scheduled_at: {decision.resume_scheduled_at}")
    action = decision.resume_command or "check the run artifacts and rerun manually"
    lines.append(f"next action:    {action}")
    return "\n".join(lines) + "\n"
