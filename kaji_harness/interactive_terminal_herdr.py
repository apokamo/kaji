"""Herdr backend for the interactive terminal runner.

The backend uses the release-matched ``herdr`` CLI as a JSON request/response
wrapper. It never targets the UI-focused pane implicitly: the caller must be a
Herdr pane with ``HERDR_ENV=1`` and an explicit ``HERDR_PANE_ID``.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, NoReturn, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import continue_ledger, interactive_terminal_recorder
from .agents import AGENT_CAPABILITIES
from .errors import (
    AgentPaneInterruptedError,
    CLIExecutionError,
    CLINotFoundError,
    HerdrSessionRequiredError,
    SessionResolution,
    StepTimeoutError,
)
from .interactive_terminal_common import (
    _build_wrapper_command,
    _extract_codex_session_id,
    _format_terminal_exit_detail,
    _resolve_abnormal_exit_session,
    _wrapper_path,
    _wrapper_skill_invocation,
    read_resend_prompt_error,
    read_terminal_diagnostic,
    transcript_ends_with_agent_interrupt,
)
from .models import CLIResult, Step

_console = logging.getLogger("kaji.interactive_terminal")

_MIN_HERDR_VERSION = (0, 8, 2)
_VERDICT_POLL_INTERVAL_SECONDS = 2
_PROCESS_EXIT_CONFIRMATIONS = 3
# Issue #515: Herdr の agent screen manifest 名。recorder を挟むと foreground が python に
# なるため、HERDR_AGENT ヒントで検出対象を伝える。
_HERDR_AGENT_MANIFESTS = {"claude": "claude", "codex": "codex", "antigravity": "agy"}
_TRANSCRIPT_KIND = "raw_pty_recording"
_HERDR_CONTEXT_GUIDANCE = 'Run kaji inside a Herdr pane, or set agent_runner = "headless".'
_HERDR_METADATA_SOURCE = "kaji"
_MAX_VISIBLE_AGENT_PANES = 2
_HERDR_COMMAND_TIMEOUT_SECONDS = 10
_HERDR_LAUNCHER_START_TIMEOUT_SECONDS = 10
_HERDR_LAUNCHER_START_POLL_INTERVAL_SECONDS = 0.1
_HERDR_LAUNCHER_STARTED_FILENAME = "herdr-launcher-started"
# Issue #532: issue 単位の未追跡 session holder 記録（session-state.json と同じディレクトリ）。
HERDR_UNTRACKED_SESSIONS_FILENAME = "herdr-untracked-sessions.json"
# Issue #579: verdict 待ちで agent pane が消えたときの例外文言（transcript を載せない固定文）。
_AGENT_PANE_INTERRUPTED_DETAIL = (
    "Herdr agent pane disappeared after the agent was interrupted, before writing verdict.yaml"
)
_AGENT_PANE_VANISHED_DETAIL = (
    "Herdr agent pane disappeared before writing verdict.yaml "
    "(pane_not_found confirmed by pane get)"
)
# Issue #659: 古い HERDR_PANE_ID の診断文。pane ID 以外は固定文にし、同じ ID の再発が同じ
# incident fingerprint になるようにする（他の環境変数の値は載せない）。
_STALE_ORIGIN_PANE_CAUSE = (
    "The ID may be stale, for example inherited from a long-lived process such as "
    "Codex's shared app-server daemon."
)
_STALE_ORIGIN_PANE_WORKAROUNDS = (
    "Workarounds: run kaji from a shell in a Herdr pane, use Codex started with "
    "`codex --no-daemon`, or pass --agent-runner headless."
)
# Issue #661: provider error の再送待ちで止まった agent の検知と、上限付き再送・早期終了。
_PROVIDER_STALL_SECONDS = 120.0
_PROVIDER_STALL_PREFIX = (
    "Agent stayed stopped at a provider error after continue resends before writing verdict.yaml"
)
_HERDR_TIMEOUT_RETURNCODE = 124
_MAX_SHOWN_PANE_ID_CHARS = 64
_MAX_SHOWN_HERDR_RESPONSE_CHARS = 200
# Issue #659: 起動元 pane の配下判定で /proc の ppid をたどる回数の上限（循環・異常値で止める）。
_MAX_PROCESS_ANCESTRY_DEPTH = 64
_PROC_ROOT = Path("/proc")

OriginPaneRelation = Literal["descendant", "not_descendant", "unknown"]

UntrackedSessionReason = Literal[
    "marker_failed_close_failed",
    "ownership_changed",
    "close_failed_marker_failed",
    "abnormal_exit_close_failed",
]
SessionMarkerStatus = Literal["marked", "absent", "ownership_changed", "failed"]


class _AttemptDeadlineReachedError(Exception):
    """The attempt deadline passed while waiting for the Herdr launcher to start.

    Internal signal (Issue #421): distinguishes an attempt-budget exhaustion from a
    launcher failure (``CLIExecutionError``, exit 124) so the caller can route it through
    the regular timeout path.
    """


class _HerdrResultEnvelope(BaseModel):
    """Validated common fields for one Herdr CLI result."""

    model_config = ConfigDict(extra="allow", strict=True)

    type: str = Field(min_length=1)


class _HerdrResponseEnvelope(BaseModel):
    """Validated outer envelope for one Herdr CLI JSON response."""

    model_config = ConfigDict(extra="ignore", strict=True)

    result: _HerdrResultEnvelope


class _HerdrErrorDetail(BaseModel):
    """Validated ``error`` object of a failed Herdr CLI request (Issue #579)."""

    model_config = ConfigDict(extra="ignore", strict=True)

    code: str = Field(min_length=1)


class _HerdrErrorResponseEnvelope(BaseModel):
    """Validated outer envelope of a failed Herdr CLI request's stderr (Issue #579)."""

    model_config = ConfigDict(extra="ignore", strict=True)

    error: _HerdrErrorDetail


class HerdrWorkspace(BaseModel):
    """One element of ``herdr workspace list`` (Issue #705).

    ``label`` may be empty (it can never equal a configured name). ``workspace_id`` must not be
    blank: Herdr's schema allows it, but a tab cannot be created there.
    """

    model_config = ConfigDict(extra="ignore", frozen=True, strict=True)

    label: str
    workspace_id: str

    @field_validator("workspace_id")
    @classmethod
    def _require_nonblank_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty or blank")
        return value


class _HerdrWorkspaceList(BaseModel):
    """Validated result of ``herdr workspace list`` (Issue #705)."""

    model_config = ConfigDict(extra="ignore", strict=True)

    type: Literal["workspace_list"]
    workspaces: list[HerdrWorkspace]


class UntrackedSessionEntry(BaseModel):
    """One provider session whose holder pane may survive without a ``kaji_session`` token."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    session_id: str = Field(min_length=1)
    pane_id: str = Field(min_length=1)
    origin_pane: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    step_id: str = Field(min_length=1)
    reason: UntrackedSessionReason


class UntrackedSessionRegistry(BaseModel):
    """Persisted ``herdr-untracked-sessions.json`` content (Issue #532)."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    entries: list[UntrackedSessionEntry] = Field(default_factory=list)


@dataclass(frozen=True)
class SessionMarkerOutcome:
    """Result of re-reporting the session token after a Codex fresh verdict (Issue #532)."""

    status: SessionMarkerStatus
    error: str | None = None


@dataclass(frozen=True)
class UntrackedRecordOutcome:
    """Whether a possibly untracked session holder was persisted (Issue #532)."""

    recorded: bool
    error: str | None = None


@dataclass(frozen=True)
class HerdrManagedPane:
    """A kaji-owned Herdr pane ordered by its layout y-coordinate."""

    pane_id: str
    y: int
    run_id: str


@dataclass(frozen=True)
class HerdrPaneLaunch:
    """Placement and pruning outcome for one new Herdr agent pane."""

    pane_id: str
    split_target_pane: str
    direction: Literal["right", "down"]
    panes_before: list[str]
    panes_pruned: list[str]
    panes_skipped: list[str] = field(default_factory=list)
    session_panes_closed: list[str] = field(default_factory=list)


ProviderStallOutcome = Literal["none", "recovered_or_pending", "gave_up", "blocked_uncertain"]


@dataclass
class _ProviderStallMonitor:
    """Issue #661: detect an agent stopped at Claude Code's provider-error resend prompt.

    Wall-clock times (``time.time()``) are used because the send ledger is shared with
    ``kaji watch send-continue`` in another process. ``last_output_at`` changes only when
    the ``terminal.log`` size changes; ``next_check_at`` only spaces out the checks and is
    never used as evidence of output.
    """

    herdr: str
    pane_id: str
    origin_pane: str
    run_id: str
    agent: str
    terminal_log: Path
    attempt_dir: Path
    last_size: int | None = None
    last_output_at: float = 0.0
    next_check_at: float = 0.0
    resends: int = 0
    saw_uncertain: bool = False

    def start(self, now: float) -> None:
        """Take the current ``terminal.log`` size as the first observed output."""
        self.last_size = _terminal_log_size(self.terminal_log)
        self.last_output_at = now

    def observe(self, liveness: str, now: float) -> bool:
        """Record output progress and resend ``continue`` when the stall gate holds.

        Returns:
            True when the waiter should give up (the ledger allows it, the output is still
            stalled and the screen is still the resend prompt).
        """
        size = _terminal_log_size(self.terminal_log)
        if size != self.last_size:
            self.last_size, self.last_output_at = size, now
        if self.agent != "claude" or liveness != "active":
            return False
        stalled = now - self.last_output_at >= _PROVIDER_STALL_SECONDS
        if not (stalled and now >= self.next_check_at and self._gate_ok()):
            return False
        self.next_check_at = now + _PROVIDER_STALL_SECONDS
        try:
            view = continue_ledger.inspect(self.attempt_dir, now=now)
            self.saw_uncertain = self.saw_uncertain or view.has_uncertain
            if view.may_send:
                self._claim_and_send(now)
                return False
        except OSError as error:
            _console.warning("continue ledger unavailable: pane=%s detail=%s", self.pane_id, error)
            return False
        return view.may_give_up

    def metadata(self, outcome: ProviderStallOutcome | None = None) -> dict[str, object]:
        """Return the ``provider_stall`` entry of ``pane-metadata.json``."""
        if outcome is None:
            if self.saw_uncertain:
                outcome = "blocked_uncertain"
            elif self.resends:
                outcome = "recovered_or_pending"
            else:
                outcome = "none"
        return {"resends": self.resends, "outcome": outcome}

    def _gate_ok(self) -> bool:
        state, _error = interactive_terminal_recorder.read_recorder_state(self.terminal_log)
        if state != "recording":
            return False
        try:
            matched = read_resend_prompt_error(self.terminal_log)
        except OSError:
            return False
        if matched is None:
            return False
        status = _owned_pane_agent_status(
            self.herdr, self.pane_id, origin_pane=self.origin_pane, run_id=self.run_id
        )
        return status in continue_ledger.CONTINUE_SEND_ALLOWED_AGENT_STATUSES

    def _claim_and_send(self, now: float) -> None:
        number = continue_ledger.claim(self.attempt_dir, sender="runner", now=now)
        if number is None:
            return
        self.resends += 1
        result = send_continue_to_pane(self.herdr, self.pane_id)
        if result == "uncertain":
            self.saw_uncertain = True
        _console.warning(
            "agent stopped at a provider error; sent continue %d/%d: pane=%s result=%s",
            number,
            continue_ledger.CONTINUE_MAX_SENDS,
            self.pane_id,
            result,
        )
        continue_ledger.settle(self.attempt_dir, number, result, now=time.time())


def _terminal_log_size(terminal_log: Path) -> int | None:
    try:
        return terminal_log.stat().st_size
    except OSError:
        return None


def send_continue_to_pane(herdr: str, pane_id: str) -> continue_ledger.SettledResult:
    """Issue #661: type ``continue`` and Enter into a pane (the caller holds a ledger claim).

    Returns:
        ``sent`` when both requests succeeded, ``failed`` when ``send-text`` certainly did
        not run (an error response), and ``uncertain`` when ``send-text`` timed out (a
        timeout does not prove it did not run) or ``send-keys`` failed after the text was
        typed.
    """
    try:
        _run_herdr(herdr, ["pane", "send-text", pane_id, "continue"])
    except CLIExecutionError as error:
        return "uncertain" if error.returncode == _HERDR_TIMEOUT_RETURNCODE else "failed"
    except OSError:
        return "failed"
    try:
        _run_herdr(herdr, ["pane", "send-keys", pane_id, "Enter"])
    except (CLIExecutionError, OSError):
        return "uncertain"
    return "sent"


def owned_pane_agent_status(
    herdr: str, pane_id: str, *, origin_pane: str, run_id: str
) -> str | None:
    """Issue #661: return ``agent_status`` only for a pane whose ownership is confirmed.

    Unlike ``read_pane_agent_status`` a failure is never folded into ``unknown``: a failed
    query, a missing or mistyped field, or an ownership mismatch is ``None``.
    """
    return _owned_pane_agent_status(herdr, pane_id, origin_pane=origin_pane, run_id=run_id)


def _owned_pane_agent_status(
    herdr: str, pane_id: str, *, origin_pane: str, run_id: str
) -> str | None:
    try:
        pane = _get_herdr_pane(herdr, pane_id)
    except (CLIExecutionError, OSError):
        return None
    tokens = pane.get("tokens")
    if pane.get("pane_id") != pane_id or not isinstance(tokens, dict):
        return None
    if tokens.get("kaji_origin") != origin_pane or tokens.get("kaji_run") != run_id:
        return None
    status = pane.get("agent_status")
    return status if isinstance(status, str) and status else None


def execute_interactive_terminal_herdr(
    *,
    step: Step,
    prompt_path: Path,
    verdict_path: Path,
    workdir: Path,
    timeout: int,
    session_id: str | None = None,
    close_on_verdict: bool = True,
    execution_policy: str = "auto",
    env: Mapping[str, str] | None = None,
    deadline_monotonic: float | None = None,
    untracked_sessions_path: Path | None = None,
) -> CLIResult:
    """Start an interactive agent in a Herdr pane and wait for ``verdict.yaml``.

    Args:
        step: Workflow step with an interactive-terminal capable agent.
        prompt_path: Attempt-local prompt file.
        verdict_path: Artifact path whose appearance completes the step.
        workdir: Trusted cwd for the created pane and agent wrapper.
        timeout: Maximum seconds to wait for the verdict artifact.
        session_id: Previous provider session ID to resume.
        close_on_verdict: Close the owned pane after a verdict when true.
        execution_policy: Workflow execution policy passed to the wrapper.
        env: Variables set for the agent process (Issue #407), delivered through the
            ``env K=V ...`` prefix of the wrapper command. ``None`` adds nothing.
        deadline_monotonic: Absolute ``time.monotonic()`` hard deadline of the attempt
            (Issue #421), computed once by the runner so it matches the deadline shown in
            the prompt. ``None`` falls back to ``time.monotonic() + timeout`` measured
            after the launcher start confirmation.
        untracked_sessions_path: Issue-scoped ``herdr-untracked-sessions.json`` (Issue
            #532). Session holders that may survive without a ``kaji_session`` token are
            recorded here, and a resume step checks it before creating a pane. ``None``
            disables recording and checking.

    Returns:
        Empty-output CLI result with the resolved provider session ID.

    Raises:
        CLINotFoundError: Herdr is missing or its version is unsupported.
        HerdrSessionRequiredError: Caller context is not an explicit Herdr pane.
        CLIExecutionError: A Herdr operation fails, the agent exits early, or a resume
            step finds a pane holding its provider session that kaji cannot close.
        StepTimeoutError: The verdict artifact does not appear before timeout, or the
            attempt deadline was consumed before the pane launch / launcher start.
        ValueError: The step has no supported agent.
        FileNotFoundError: The prompt or packaged wrapper is missing.
    """
    _validate_step(step, prompt_path)
    herdr, origin_pane, herdr_version = _preflight_herdr()
    wrapper = _wrapper_path()
    if not wrapper.is_file():
        raise FileNotFoundError(f"interactive terminal wrapper not found: {wrapper}")
    recorder = _recorder_path()
    for required in (Path(sys.executable), recorder):
        if not required.is_file():
            raise FileNotFoundError(f"interactive terminal recorder not found: {required}")

    if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
        # Issue #421: attempt の期限を preflight で使い切った場合は pane を起動しない。
        # pane も agent session も存在しないため session 解決は試みない。
        raise StepTimeoutError(step.id, timeout, session_resolution=None)

    run_id = str(uuid.uuid4())
    launch_session_id = str(uuid.uuid4()) if step.agent == "claude" and session_id is None else ""
    launch = _launch_herdr_pane(
        herdr,
        origin_pane,
        workdir=workdir,
        resume_session_id=session_id,
        untracked_sessions_path=untracked_sessions_path,
    )
    pane_id = launch.pane_id
    metadata_path = prompt_path.parent / "pane-metadata.json"
    terminal_log = prompt_path.parent / "terminal.log"

    try:
        _mark_herdr_pane(
            herdr,
            pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
            step_id=step.id,
            session_id=session_id or launch_session_id or None,
        )
    except CLIExecutionError:
        _write_herdr_metadata(
            metadata_path,
            herdr_version=herdr_version,
            pane_id=pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
            close_on_verdict=close_on_verdict,
            marker_confirmed=False,
            layout=launch,
        )
        raise
    _register_continue_owner(
        prompt_path.parent, pane_id=pane_id, origin_pane=origin_pane, run_id=run_id
    )

    command = _build_recorded_command(
        _build_wrapper_command(
            wrapper,
            agent=cast(str, step.agent),
            prompt_path=prompt_path,
            verdict_path=verdict_path,
            workdir=workdir,
            resume_session_id=session_id or "",
            launch_session_id=launch_session_id,
            model=step.model or "",
            effort=step.effort or "",
            execution_policy=execution_policy,
            skill_invocation=_wrapper_skill_invocation(step),
        ),
        agent=cast(str, step.agent),
        recorder=recorder,
        terminal_log=terminal_log,
        env=env,
    )
    launcher_budget_exhausted = False
    try:
        launcher_path = prompt_path.parent / "herdr-launcher.sh"
        pane_command = _materialize_herdr_launcher(
            launcher_path,
            command,
        )
        _run_herdr_pane_command(herdr, pane_id, pane_command, workdir=workdir)
        _wait_for_herdr_launcher_start(
            herdr,
            pane_id,
            _herdr_launcher_started_path(launcher_path),
            attempt_deadline=deadline_monotonic,
        )
    except _AttemptDeadlineReachedError:
        # launcher 固有の失敗ではなく attempt の期限消費。verdict 待ちループの timeout
        # 経路と同じ後処理（session 解決 / pane close / metadata）へ進む。
        launcher_budget_exhausted = True
    except CLIExecutionError:
        close_error = _close_owned_herdr_pane_best_effort(
            herdr,
            pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
        )
        _write_herdr_metadata(
            metadata_path,
            herdr_version=herdr_version,
            pane_id=pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
            close_on_verdict=close_on_verdict,
            marker_confirmed=True,
            terminal_log=terminal_log,
            include_diagnostic=True,
            close_error=close_error,
            layout=launch,
        )
        raise

    if launcher_budget_exhausted:
        _raise_step_timeout(
            herdr,
            step=step,
            timeout=timeout,
            pane_id=pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
            herdr_version=herdr_version,
            metadata_path=metadata_path,
            terminal_log=terminal_log,
            prompt_path=prompt_path,
            verdict_path=verdict_path,
            session_id=session_id,
            launch_session_id=launch_session_id,
            close_on_verdict=close_on_verdict,
            layout=launch,
            untracked_sessions_path=untracked_sessions_path,
        )

    _console.info(
        "pane launched: step=%s agent=%s pane=%s timeout=%ds verdict=%s backend=herdr",
        step.id,
        step.agent,
        pane_id,
        timeout,
        verdict_path,
    )

    deadline = deadline_monotonic if deadline_monotonic is not None else time.monotonic() + timeout
    shell_only_observations = 0
    process_info: dict[str, object] | None = None
    stall = _ProviderStallMonitor(
        herdr=herdr,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        agent=cast(str, step.agent),
        terminal_log=terminal_log,
        attempt_dir=prompt_path.parent,
    )
    stall.start(time.time())
    try:
        while time.monotonic() < deadline:
            if verdict_path.is_file():
                result_session_id = _verdict_session_id(
                    step,
                    terminal_log=terminal_log,
                    prompt_path=prompt_path,
                    verdict_path=verdict_path,
                    session_id=session_id,
                    launch_session_id=launch_session_id,
                )
                # 既知 session の pane も ownership 変更で kaji_session を失いうるため、
                # session が分かる全 pane を追跡対象にする（PR #533 review point 1）。
                close_error, marker, tracking = _finish_verdict_pane(
                    herdr,
                    pane_id=pane_id,
                    origin_pane=origin_pane,
                    run_id=run_id,
                    step_id=step.id,
                    close_on_verdict=close_on_verdict,
                    tracked_session_id=result_session_id,
                    untracked_sessions_path=untracked_sessions_path,
                )
                _write_herdr_metadata(
                    metadata_path,
                    herdr_version=herdr_version,
                    pane_id=pane_id,
                    origin_pane=origin_pane,
                    run_id=run_id,
                    close_on_verdict=close_on_verdict,
                    marker_confirmed=True,
                    terminal_log=terminal_log,
                    close_error=close_error,
                    layout=launch,
                    session_marker=marker,
                    untracked=tracking,
                    provider_stall=stall.metadata(),
                )
                return CLIResult(full_output="", session_id=result_session_id)

            try:
                process_info = _get_herdr_process_info(herdr, pane_id)
            except CLIExecutionError as error:
                if not _is_herdr_pane_not_found(error):
                    raise
                absent = _confirm_herdr_pane_absent(herdr, pane_id)
                if absent is None:
                    # pane get でも確かめられない: 推測で分類せず現状どおり送出する。
                    raise
                if not absent:
                    # process-info の一時的な pane_not_found。消失として扱わない。
                    shell_only_observations = 0
                    time.sleep(_VERDICT_POLL_INTERVAL_SECONDS)
                    continue
                # Issue #579: verdict 公開 → agent 終了 → pane 消失が poll の間に起きうる。
                if verdict_path.is_file():
                    result_session_id = _verdict_session_id(
                        step,
                        terminal_log=terminal_log,
                        prompt_path=prompt_path,
                        verdict_path=verdict_path,
                        session_id=session_id,
                        launch_session_id=launch_session_id,
                    )
                    _write_herdr_metadata(
                        metadata_path,
                        herdr_version=herdr_version,
                        pane_id=pane_id,
                        origin_pane=origin_pane,
                        run_id=run_id,
                        close_on_verdict=close_on_verdict,
                        marker_confirmed=True,
                        terminal_log=terminal_log,
                        layout=launch,
                        provider_stall=stall.metadata(),
                    )
                    return CLIResult(full_output="", session_id=result_session_id)
                _raise_agent_pane_vanished(
                    step=step,
                    pane_id=pane_id,
                    origin_pane=origin_pane,
                    run_id=run_id,
                    herdr_version=herdr_version,
                    metadata_path=metadata_path,
                    terminal_log=terminal_log,
                    prompt_path=prompt_path,
                    verdict_path=verdict_path,
                    session_id=session_id,
                    launch_session_id=launch_session_id,
                    close_on_verdict=close_on_verdict,
                    process_info=process_info,
                    layout=launch,
                )
            liveness = _classify_herdr_process_liveness(process_info)
            if liveness == "confirmed_shell_only":
                shell_only_observations += 1
                if shell_only_observations >= _PROCESS_EXIT_CONFIRMATIONS:
                    resolved = _resolve_abnormal_exit_session(
                        cast(str, step.agent),
                        prompt_path=prompt_path,
                        verdict_path=verdict_path,
                        resume_session_id=session_id,
                        launch_session_id=launch_session_id,
                        pane_alive=False,
                    )
                    close_error = _close_owned_herdr_pane_best_effort(
                        herdr,
                        pane_id,
                        origin_pane=origin_pane,
                        run_id=run_id,
                    )
                    tracking = _track_abnormal_exit_holder(
                        step=step,
                        pane_id=pane_id,
                        origin_pane=origin_pane,
                        run_id=run_id,
                        resolved=resolved,
                        close_error=close_error,
                        untracked_sessions_path=untracked_sessions_path,
                    )
                    _write_herdr_metadata(
                        metadata_path,
                        herdr_version=herdr_version,
                        pane_id=pane_id,
                        origin_pane=origin_pane,
                        run_id=run_id,
                        close_on_verdict=close_on_verdict,
                        marker_confirmed=True,
                        process_info=process_info,
                        terminal_log=terminal_log,
                        include_diagnostic=True,
                        close_error=close_error,
                        layout=launch,
                        untracked=tracking,
                        provider_stall=stall.metadata(),
                    )
                    detail, kind = _recorded_exit_detail(
                        terminal_log,
                        prefix="Herdr pane returned to its shell before writing verdict.yaml",
                    )
                    # Issue #527: no_pattern の detail は原因行の要約を含むので切らずに載せる。
                    raise CLIExecutionError(
                        step.id,
                        1,
                        detail,
                        session_resolution=resolved,
                        summary=detail if kind == "no_pattern" else None,
                    )
            else:
                shell_only_observations = 0
                if stall.observe(liveness, time.time()):
                    _raise_provider_stall(
                        herdr,
                        step=step,
                        pane_id=pane_id,
                        origin_pane=origin_pane,
                        run_id=run_id,
                        herdr_version=herdr_version,
                        metadata_path=metadata_path,
                        terminal_log=terminal_log,
                        prompt_path=prompt_path,
                        verdict_path=verdict_path,
                        session_id=session_id,
                        launch_session_id=launch_session_id,
                        close_on_verdict=close_on_verdict,
                        layout=launch,
                        untracked_sessions_path=untracked_sessions_path,
                        provider_stall=stall.metadata("gave_up"),
                    )
            time.sleep(_VERDICT_POLL_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        # Preserve the live pane for inspection and leave enough ownership metadata for
        # recovery to report the orphan. Metadata failure must not mask Ctrl-C.
        try:
            _write_herdr_metadata(
                metadata_path,
                herdr_version=herdr_version,
                pane_id=pane_id,
                origin_pane=origin_pane,
                run_id=run_id,
                close_on_verdict=close_on_verdict,
                marker_confirmed=True,
                process_info=process_info,
                terminal_log=terminal_log,
                layout=launch,
            )
        except OSError as exc:
            _console.warning("orphan pane metadata snapshot failed: %s", exc)
        raise

    _raise_step_timeout(
        herdr,
        step=step,
        timeout=timeout,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        herdr_version=herdr_version,
        metadata_path=metadata_path,
        terminal_log=terminal_log,
        prompt_path=prompt_path,
        verdict_path=verdict_path,
        session_id=session_id,
        launch_session_id=launch_session_id,
        close_on_verdict=close_on_verdict,
        layout=launch,
        untracked_sessions_path=untracked_sessions_path,
        provider_stall=stall.metadata(),
    )


def _verdict_session_id(
    step: Step,
    *,
    terminal_log: Path,
    prompt_path: Path,
    verdict_path: Path,
    session_id: str | None,
    launch_session_id: str,
) -> str | None:
    """verdict を得た attempt の provider session ID を決める。"""
    result_session_id = session_id or launch_session_id or None
    if result_session_id is None and step.agent == "codex":
        result_session_id = _extract_codex_session_id(
            terminal_log,
            prompt_path=prompt_path,
            verdict_path=verdict_path,
        )
    return result_session_id


def _is_herdr_pane_not_found(error: CLIExecutionError) -> bool:
    """Herdr CLI の失敗が ``pane_not_found`` の応答かを返す（Issue #579）。

    Herdr 0.9.5 は存在しない pane に exit 1 と
    ``{"error":{"code":"pane_not_found",...},"id":"cli:pane:..."}`` を stderr で返し、
    ``_run_herdr`` はそれを ``CLIExecutionError.stderr`` に入れる。応答は成功応答と同じく
    Pydantic の envelope（``_HerdrErrorResponseEnvelope``）で検証し、JSON でない・形が違う応答は
    ``False``。
    """
    try:
        response = _HerdrErrorResponseEnvelope.model_validate_json(error.stderr)
    except ValidationError:
        return False
    return response.error.code == "pane_not_found"


def _confirm_herdr_pane_absent(herdr: str, pane_id: str) -> bool | None:
    """``pane get`` で pane の消失を確かめる（Issue #579）。

    Returns:
        pane が無い（``pane_not_found``）なら ``True``、pane があれば ``False``。
        それ以外の失敗で確かめられない場合は ``None``。
    """
    try:
        _get_herdr_pane(herdr, pane_id)
    except CLIExecutionError as error:
        return True if _is_herdr_pane_not_found(error) else None
    except OSError:
        return None
    return False


def _terminal_log_ends_with_agent_interrupt(terminal_log: Path) -> bool:
    """recorder が完了した ``terminal.log`` の末尾が agent の中断表示で終わるかを返す。

    recorder state が ``complete`` のときだけ判定する。``recording`` / ``incomplete`` /
    ``unknown``、ファイルが無い・読めない場合は ``False``（中断と判定しない）。``complete`` は
    子プロセスの relay を終えた後にだけ書かれるので、それ以外では末尾が確定しない。
    recorder の state を読むため、共用 helper module（recorder を import しない）ではなく
    本 module に置く。
    """
    state, _error = interactive_terminal_recorder.read_recorder_state(terminal_log)
    if state != "complete":
        return False
    try:
        text = terminal_log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return transcript_ends_with_agent_interrupt(text)


def _raise_agent_pane_vanished(
    *,
    step: Step,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    herdr_version: str,
    metadata_path: Path,
    terminal_log: Path,
    prompt_path: Path,
    verdict_path: Path,
    session_id: str | None,
    launch_session_id: str,
    close_on_verdict: bool,
    process_info: dict[str, object] | None,
    layout: HerdrPaneLaunch,
) -> NoReturn:
    """verdict 前に消えた agent pane を実際の step の失敗として後処理し送出する（Issue #579）。

    shell に戻る経路の後処理のうち、pane が無いと意味を持たない close と未追跡 holder の記録を
    除いて同じ順で行う。例外の文言は固定文と recorder state の付記だけにし、transcript 由来の
    文字列を載せない（文言は classifier の transient 判定と再開ゲートの sensitive 判定の入力に
    なるため）。transcript の診断は ``pane-metadata.json`` の ``terminal_diagnostic`` に残す。

    Raises:
        AgentPaneInterruptedError: ``terminal.log`` が agent の中断表示で終わる場合。
        CLIExecutionError: それ以外の消失。
    """
    resolved = _resolve_abnormal_exit_session(
        cast(str, step.agent),
        prompt_path=prompt_path,
        verdict_path=verdict_path,
        resume_session_id=session_id,
        launch_session_id=launch_session_id,
        pane_alive=False,
    )
    _write_herdr_metadata(
        metadata_path,
        herdr_version=herdr_version,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        close_on_verdict=close_on_verdict,
        marker_confirmed=True,
        process_info=process_info,
        terminal_log=terminal_log,
        include_diagnostic=True,
        layout=layout,
    )
    # 中断表示の判定は Codex の終了表示だけを対象にする（設計「制約・前提条件」）。他 agent の
    # step では子コマンド等が Codex 形式の表示を出しても中断と扱わず ``dispatch_failure`` に残す。
    interrupted = step.agent == "codex" and _terminal_log_ends_with_agent_interrupt(terminal_log)
    detail = _AGENT_PANE_INTERRUPTED_DETAIL if interrupted else _AGENT_PANE_VANISHED_DETAIL
    state, _error = interactive_terminal_recorder.read_recorder_state(terminal_log)
    if state in ("incomplete", "unknown"):
        detail += f"; transcript may be incomplete (recorder state: {state})"
    if interrupted:
        raise AgentPaneInterruptedError(step.id, 1, detail, session_resolution=resolved)
    raise CLIExecutionError(step.id, 1, detail, session_resolution=resolved)


def _finish_verdict_pane(
    herdr: str,
    *,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    step_id: str,
    close_on_verdict: bool,
    tracked_session_id: str | None,
    untracked_sessions_path: Path | None,
) -> tuple[str | None, SessionMarkerOutcome | None, UntrackedRecordOutcome | None]:
    """Close or keep the verdict pane and keep its provider session discoverable.

    ``tracked_session_id`` is the provider session the pane holds, whenever it is known.
    A Codex fresh pane's initial marker could not carry ``kaji_session``, and a pane started
    with a known session can lose that token when its ownership changes, so every known
    session is tracked. When the pane stays alive (close disabled or close failed), the
    token is re-reported only after the current ownership is confirmed (design review R1).
    A holder that may survive without the token is recorded in the untracked registry
    (design review R2). No branch replaces the verdict or the resolved session.

    Returns:
        ``(close_error, session_marker, untracked)`` diagnostics for ``pane-metadata.json``.
    """
    close_error: str | None = None
    marker: SessionMarkerOutcome | None = None
    reason: UntrackedSessionReason | None = None
    if close_on_verdict:
        close_error = _close_owned_herdr_pane_best_effort(
            herdr, pane_id, origin_pane=origin_pane, run_id=run_id
        )
        if close_error is not None and tracked_session_id:
            marker = _report_session_token_if_owned(
                herdr,
                pane_id,
                origin_pane=origin_pane,
                run_id=run_id,
                step_id=step_id,
                session_id=tracked_session_id,
            )
            if marker.status == "failed":
                reason = "close_failed_marker_failed"
            elif marker.status == "ownership_changed":
                reason = "ownership_changed"
    elif tracked_session_id:
        marker = _report_session_token_if_owned(
            herdr,
            pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
            step_id=step_id,
            session_id=tracked_session_id,
        )
        if marker.status == "failed":
            # 識別できない holder を残すと lock 待ちが再発するため、false でも閉じる。
            close_error = _close_owned_herdr_pane_best_effort(
                herdr, pane_id, origin_pane=origin_pane, run_id=run_id
            )
            if close_error is not None:
                reason = "marker_failed_close_failed"
        elif marker.status == "ownership_changed":
            reason = "ownership_changed"
    if marker is not None and marker.status in ("failed", "ownership_changed"):
        _console.warning(
            "Herdr session token was not reported: pane=%s status=%s detail=%s",
            pane_id,
            marker.status,
            marker.error,
        )
    untracked: UntrackedRecordOutcome | None = None
    if reason is not None and tracked_session_id:
        untracked = _record_untracked_session(
            untracked_sessions_path,
            UntrackedSessionEntry(
                session_id=tracked_session_id,
                pane_id=pane_id,
                origin_pane=origin_pane,
                run_id=run_id,
                step_id=step_id,
                reason=reason,
            ),
        )
    return close_error, marker, untracked


def _track_abnormal_exit_holder(
    *,
    step: Step,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    resolved: SessionResolution,
    close_error: str | None,
    untracked_sessions_path: Path | None,
) -> UntrackedRecordOutcome | None:
    """Record a holder left by a timeout / shell-return close failure.

    A Codex fresh pane has no ``kaji_session`` token, and a pane started with a known
    session may have lost it when its ownership changed (a likely reason the close failed),
    so every resolved session is recorded. A record for a pane that still carries the
    token is resolved by the token scan at the next resume.
    """
    if close_error is None or not resolved.session_id:
        return None
    return _record_untracked_session(
        untracked_sessions_path,
        UntrackedSessionEntry(
            session_id=resolved.session_id,
            pane_id=pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
            step_id=step.id,
            reason="abnormal_exit_close_failed",
        ),
    )


def _load_untracked_sessions(path: Path) -> UntrackedSessionRegistry:
    """Load the untracked holder registry, treating a missing file as empty.

    Raises:
        CLIExecutionError: The file cannot be read, is not UTF-8, or fails Pydantic
            validation. An unreadable record must not be ignored, otherwise the lock
            wait can recur. The full message is passed as ``summary`` so a long path
            does not cut off the cause (Issue #560).
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return UntrackedSessionRegistry()
    except (OSError, UnicodeDecodeError) as error:
        message = f"Herdr untracked session record cannot be read: {path}: {error}"
        raise CLIExecutionError("interactive_terminal", 1, message, summary=message) from error
    try:
        return UntrackedSessionRegistry.model_validate_json(text)
    except ValidationError as error:
        message = f"Herdr untracked session record is invalid: {path}: {error}"
        raise CLIExecutionError("interactive_terminal", 1, message, summary=message) from error


def _save_untracked_sessions(path: Path, registry: UntrackedSessionRegistry) -> None:
    """Atomically replace the untracked holder registry.

    Raises:
        OSError: The temporary file cannot be written or moved into place.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(
            registry.model_dump_json(indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def _record_untracked_session(
    path: Path | None, entry: UntrackedSessionEntry
) -> UntrackedRecordOutcome:
    """Append one possibly untracked holder without replacing the step outcome."""
    if path is None:
        return UntrackedRecordOutcome(recorded=False)
    try:
        registry = _load_untracked_sessions(path)
        _save_untracked_sessions(path, UntrackedSessionRegistry(entries=[*registry.entries, entry]))
    except (CLIExecutionError, OSError) as error:
        detail = str(error)
        _console.warning(
            "Herdr untracked session record failed: pane=%s session=%s detail=%s",
            entry.pane_id,
            entry.session_id,
            detail,
        )
        return UntrackedRecordOutcome(recorded=False, error=detail)
    _console.warning(
        "Herdr pane may still hold provider session: pane=%s session=%s reason=%s record=%s",
        entry.pane_id,
        entry.session_id,
        entry.reason,
        path,
    )
    return UntrackedRecordOutcome(recorded=True)


def _raise_step_timeout(
    herdr: str,
    *,
    step: Step,
    timeout: int,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    herdr_version: str,
    metadata_path: Path,
    terminal_log: Path,
    prompt_path: Path,
    verdict_path: Path,
    session_id: str | None,
    launch_session_id: str,
    close_on_verdict: bool,
    layout: HerdrPaneLaunch,
    untracked_sessions_path: Path | None = None,
    provider_stall: dict[str, object] | None = None,
) -> NoReturn:
    """Run the timeout cleanup (session resolution, pane close, metadata) and raise.

    Shared by the verdict-wait loop and the launcher start wait so that an attempt
    deadline reached in either place yields the same ``StepTimeoutError`` (Issue #403 /
    #421). The session is resolved once, before the pane is closed.

    Raises:
        StepTimeoutError: Always.
    """
    resolved = _cleanup_live_pane_failure(
        herdr,
        step=step,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        herdr_version=herdr_version,
        metadata_path=metadata_path,
        terminal_log=terminal_log,
        prompt_path=prompt_path,
        verdict_path=verdict_path,
        session_id=session_id,
        launch_session_id=launch_session_id,
        close_on_verdict=close_on_verdict,
        layout=layout,
        untracked_sessions_path=untracked_sessions_path,
        provider_stall=provider_stall,
    )
    raise StepTimeoutError(step.id, timeout, session_resolution=resolved)


def _raise_provider_stall(
    herdr: str,
    *,
    step: Step,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    herdr_version: str,
    metadata_path: Path,
    terminal_log: Path,
    prompt_path: Path,
    verdict_path: Path,
    session_id: str | None,
    launch_session_id: str,
    close_on_verdict: bool,
    layout: HerdrPaneLaunch,
    untracked_sessions_path: Path | None,
    provider_stall: dict[str, object],
) -> NoReturn:
    """Issue #661: give up on an agent left at the provider-error resend prompt.

    Runs the same cleanup as the timeout path and raises a ``CLIExecutionError`` whose
    detail carries the transcript's transient pattern, so the failure classifies as a
    recovery ``candidate``.

    Raises:
        CLIExecutionError: Always.
    """
    resolved = _cleanup_live_pane_failure(
        herdr,
        step=step,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        herdr_version=herdr_version,
        metadata_path=metadata_path,
        terminal_log=terminal_log,
        prompt_path=prompt_path,
        verdict_path=verdict_path,
        session_id=session_id,
        launch_session_id=launch_session_id,
        close_on_verdict=close_on_verdict,
        layout=layout,
        untracked_sessions_path=untracked_sessions_path,
        provider_stall=provider_stall,
    )
    detail, kind = _recorded_exit_detail(terminal_log, prefix=_PROVIDER_STALL_PREFIX)
    _console.warning(
        "agent stayed at a provider error after continue resends; ending step early: "
        "step=%s pane=%s resends=%s",
        step.id,
        pane_id,
        provider_stall.get("resends"),
    )
    raise CLIExecutionError(
        step.id,
        1,
        detail,
        session_resolution=resolved,
        summary=detail if kind == "no_pattern" else None,
    )


def _cleanup_live_pane_failure(
    herdr: str,
    *,
    step: Step,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    herdr_version: str,
    metadata_path: Path,
    terminal_log: Path,
    prompt_path: Path,
    verdict_path: Path,
    session_id: str | None,
    launch_session_id: str,
    close_on_verdict: bool,
    layout: HerdrPaneLaunch,
    untracked_sessions_path: Path | None,
    provider_stall: dict[str, object] | None,
) -> SessionResolution:
    """Resolve the session of a live pane, close it if owned, and write the metadata."""
    resolved = _resolve_abnormal_exit_session(
        cast(str, step.agent),
        prompt_path=prompt_path,
        verdict_path=verdict_path,
        resume_session_id=session_id,
        launch_session_id=launch_session_id,
        pane_alive=True,
    )
    close_error = _close_owned_herdr_pane_best_effort(
        herdr,
        pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
    )
    tracking = _track_abnormal_exit_holder(
        step=step,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        resolved=resolved,
        close_error=close_error,
        untracked_sessions_path=untracked_sessions_path,
    )
    _write_herdr_metadata(
        metadata_path,
        herdr_version=herdr_version,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        close_on_verdict=close_on_verdict,
        marker_confirmed=True,
        terminal_log=terminal_log,
        include_diagnostic=True,
        close_error=close_error,
        layout=layout,
        untracked=tracking,
        provider_stall=provider_stall,
    )
    return resolved


def _register_continue_owner(
    attempt_dir: Path, *, pane_id: str, origin_pane: str, run_id: str
) -> None:
    """Issue #661: publish the pane ownership for ``kaji watch send-continue``.

    Best effort: without it ``send-continue`` cannot confirm ownership and does not send.
    """
    try:
        continue_ledger.register_owner(
            attempt_dir,
            continue_ledger.LedgerOwner(pane_id=pane_id, origin_pane=origin_pane, kaji_run=run_id),
        )
    except OSError as error:
        _console.warning("continue ledger owner record failed: pane=%s detail=%s", pane_id, error)


def _validate_step(step: Step, prompt_path: Path) -> None:
    """Validate backend-independent interactive step inputs."""
    if step.agent is None:
        raise ValueError(f"interactive terminal runner requires step.agent (step={step.id})")
    capabilities = AGENT_CAPABILITIES.get(step.agent)
    if capabilities is None or not capabilities.supports_interactive_terminal:
        raise ValueError(f"interactive terminal runner does not support agent: {step.agent}")
    if not prompt_path.is_file():
        raise FileNotFoundError(f"prompt.txt not found: {prompt_path}")


def _resolve_herdr() -> str:
    """Resolve the installed Herdr CLI.

    Raises:
        CLINotFoundError: The ``herdr`` executable is not on ``PATH``.
    """
    configured_path = os.environ.get("HERDR_BIN_PATH")
    if configured_path:
        configured = Path(configured_path).expanduser()
        if configured.is_file() and os.access(configured, os.X_OK):
            return str(configured)
    herdr = shutil.which("herdr")
    if herdr is None:
        raise CLINotFoundError(
            "CLI 'herdr' not found. Install Herdr (>= 0.8.2) or use the headless runner "
            '(agent_runner = "headless").'
        )
    return herdr


def resolve_herdr_cli() -> str:
    """Resolve the installed Herdr CLI (public wrapper for monitoring tools, Issue #543).

    Raises:
        CLINotFoundError: The ``herdr`` executable is not on ``PATH``.
    """
    return _resolve_herdr()


def _resolve_herdr_origin() -> str:
    """Resolve the explicit caller pane from the Herdr environment.

    Raises:
        HerdrSessionRequiredError: The process is outside Herdr or lacks a pane ID.
    """
    if os.environ.get("HERDR_ENV") != "1":
        raise HerdrSessionRequiredError(
            "Herdr interactive terminal backend must run inside Herdr (HERDR_ENV=1). "
            f"{_HERDR_CONTEXT_GUIDANCE}"
        )
    origin_pane = os.environ.get("HERDR_PANE_ID")
    if not origin_pane:
        raise HerdrSessionRequiredError(
            "HERDR_PANE_ID is not set; cannot identify the caller pane safely. "
            f"{_HERDR_CONTEXT_GUIDANCE}"
        )
    return origin_pane


def _shown_pane_id(pane_id: str) -> str:
    """Return a quoted, length-bounded pane ID for diagnostics (no raw control characters)."""
    if len(pane_id) > _MAX_SHOWN_PANE_ID_CHARS:
        return repr(pane_id[:_MAX_SHOWN_PANE_ID_CHARS]) + "..."
    return repr(pane_id)


def _stale_origin_pane_message(origin_pane: str, *, herdr_response: str) -> str:
    """Build the one-line diagnostic for ``pane_not_found`` from ``pane current`` (Issue #659).

    Args:
        origin_pane: The ``HERDR_PANE_ID`` value the caller passed.
        herdr_response: Herdr's error response (stderr) for ``pane current --current``.

    Returns:
        English one-line message with the pane ID, the likely cause, the workarounds,
        and Herdr's response. Only ``HERDR_PANE_ID`` is included from the environment.
    """
    response = " ".join(herdr_response.split())[:_MAX_SHOWN_HERDR_RESPONSE_CHARS]
    return (
        f"Herdr could not find the caller pane HERDR_PANE_ID={_shown_pane_id(origin_pane)} "
        "(pane_not_found from `herdr pane current`). "
        f"{_STALE_ORIGIN_PANE_CAUSE} {_STALE_ORIGIN_PANE_WORKAROUNDS} "
        f"Herdr response: {response}"
    )


def _not_descendant_origin_pane_warning(origin_pane: str) -> str:
    """Build the warning for an existing origin pane that is not an ancestor (Issue #659)."""
    return (
        f"Herdr caller pane HERDR_PANE_ID={_shown_pane_id(origin_pane)} exists, but this kaji "
        "process does not run under that pane's shell; the agent pane will open next to that "
        f"pane. {_STALE_ORIGIN_PANE_CAUSE} {_STALE_ORIGIN_PANE_WORKAROUNDS}"
    )


def _parse_proc_stat_ppid(text: str) -> int | None:
    """Extract the parent PID (4th field) from ``/proc/<pid>/stat`` (Issue #659).

    ``comm`` (2nd field) may contain spaces and parentheses, so the text after the last
    ``)`` is split, the same as ``runstate.process.parse_proc_stat``.

    Args:
        text: Contents of ``/proc/<pid>/stat``.

    Returns:
        The non-negative parent PID, or ``None`` when the text cannot be parsed.
    """
    end = text.rfind(")")
    if end < 0:
        return None
    rest = text[end + 1 :].split()
    if len(rest) < 2:
        return None
    try:
        ppid = int(rest[1])
    except ValueError:
        return None
    return ppid if ppid >= 0 else None


def _read_process_stat(pid: int) -> str:
    """Return ``/proc/<pid>/stat`` (injection point for tests)."""
    return (_PROC_ROOT / str(pid) / "stat").read_text(encoding="utf-8")


def _proc_root_available() -> bool:
    """Return whether ``/proc`` can be used for the ancestry check."""
    return (_PROC_ROOT / "self" / "stat").exists()


def _process_ancestor_pids(pid: int) -> list[int] | None:
    """Return the parent PID chain of ``pid`` up to PID 1 (Issue #659).

    Args:
        pid: Process whose ancestors are listed (not included in the result).

    Returns:
        Parent PIDs from the nearest one, ending with a PID ``<= 1``. ``None`` when a stat
        file cannot be read or parsed, a cycle is found, or the depth limit is reached.
    """
    ancestors: list[int] = []
    current = pid
    for _ in range(_MAX_PROCESS_ANCESTRY_DEPTH):
        try:
            text = _read_process_stat(current)
        except (OSError, UnicodeDecodeError):
            return None
        ppid = _parse_proc_stat_ppid(text)
        if ppid is None or ppid == pid or ppid in ancestors:
            return None
        ancestors.append(ppid)
        if ppid <= 1:
            return ancestors
        current = ppid
    return None


def _origin_pane_relation(
    herdr: str, origin_pane: str, *, pid: int | None = None
) -> OriginPaneRelation:
    """Check whether this process runs under the origin pane's shell (Issue #659).

    ``pane current --current`` trusts ``HERDR_PANE_ID`` as given, so an existing but
    unrelated pane passes the exact-match check. The pane's ``shell_pid`` is compared with
    this process's ``/proc`` ancestry. This is a diagnostic: any failure yields
    ``"unknown"`` and never blocks the launch.

    Args:
        herdr: Resolved executable path.
        origin_pane: Caller pane from ``HERDR_PANE_ID``.
        pid: Process to check. ``None`` uses the current process.

    Returns:
        ``"descendant"`` when ``shell_pid`` is an ancestor, ``"not_descendant"`` when the
        complete ancestry lacks it, and ``"unknown"`` when it cannot be decided.
    """
    try:
        process_info = _get_herdr_process_info(herdr, origin_pane)
    except (CLIExecutionError, OSError) as error:
        _console.debug("origin pane ancestry check skipped: process-info failed: %s", error)
        return "unknown"
    shell_pid = process_info.get("shell_pid")
    if type(shell_pid) is not int:
        _console.debug("origin pane ancestry check skipped: shell_pid is not an int")
        return "unknown"
    if not _proc_root_available():
        _console.debug("origin pane ancestry check skipped: /proc is not available")
        return "unknown"
    ancestors = _process_ancestor_pids(os.getpid() if pid is None else pid)
    if ancestors is None:
        _console.debug("origin pane ancestry check skipped: process ancestry is unreadable")
        return "unknown"
    return "descendant" if shell_pid in ancestors else "not_descendant"


def _parse_herdr_version(text: str) -> tuple[int, int, int]:
    """Parse a semantic version tuple from ``herdr --version`` output.

    Raises:
        ValueError: No three-part numeric Herdr version is present.
    """
    match = re.search(r"\bherdr\s+(\d+)\.(\d+)\.(\d+)", text)
    if match is None:
        raise ValueError(f"unrecognized Herdr version output: {text!r}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def _preflight_herdr() -> tuple[str, str, str]:
    """Validate CLI version, caller context, and origin pane visibility.

    Issue #659: ``pane_not_found`` from ``pane current`` is re-raised with the passed
    ``HERDR_PANE_ID``, the likely cause (a stale ID), and the workarounds. An existing
    origin pane that this process does not run under only logs a warning.

    Returns:
        The Herdr executable, the origin pane ID, and the ``herdr --version`` output.

    Raises:
        HerdrSessionRequiredError: The process is outside Herdr or lacks a pane ID.
        CLINotFoundError: Herdr is missing or its version is unsupported.
        CLIExecutionError: A Herdr request fails, including a stale ``HERDR_PANE_ID``.
    """
    origin_pane = _resolve_herdr_origin()
    herdr = _resolve_herdr()
    completed = _run_herdr(herdr, ["--version"])
    try:
        version = _parse_herdr_version(completed.stdout)
    except ValueError as error:
        raise CLIExecutionError("interactive_terminal", 1, str(error)) from error
    if version < _MIN_HERDR_VERSION:
        raise CLINotFoundError(
            f"interactive terminal runner requires Herdr >= 0.8.2, got {completed.stdout.strip()}"
        )
    _run_herdr(herdr, ["status"])
    try:
        pane = _get_current_herdr_pane(herdr)
    except CLIExecutionError as error:
        if not _is_herdr_pane_not_found(error):
            raise
        raise CLIExecutionError(
            "interactive_terminal",
            error.returncode,
            error.stderr,
            summary=_stale_origin_pane_message(origin_pane, herdr_response=error.stderr),
        ) from error
    if pane.get("pane_id") != origin_pane:
        raise CLIExecutionError(
            "interactive_terminal", 1, "Herdr returned a different pane for HERDR_PANE_ID"
        )
    if _origin_pane_relation(herdr, origin_pane) == "not_descendant":
        _console.warning("%s", _not_descendant_origin_pane_warning(origin_pane))
    return herdr, origin_pane, completed.stdout.strip()


def _run_herdr(
    herdr: str, arguments: list[str], *, workdir: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Run one Herdr CLI request and require a successful exit status.

    Args:
        herdr: Resolved executable path.
        arguments: CLI arguments after the executable.
        workdir: Optional cwd for the client process.

    Returns:
        Successful completed process, including the command's response streams.

    Raises:
        CLIExecutionError: The command exits with a non-zero status.
    """
    try:
        completed = subprocess.run(
            [herdr, *arguments],
            text=True,
            capture_output=True,
            check=False,
            cwd=workdir,
            timeout=_HERDR_COMMAND_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        operation = " ".join(arguments[:2]) or "request"
        raise CLIExecutionError(
            "interactive_terminal",
            124,
            (
                f"Herdr command timed out after {_HERDR_COMMAND_TIMEOUT_SECONDS} seconds: "
                f"{operation}"
            ),
        ) from error
    if completed.returncode != 0:
        raise CLIExecutionError(
            "interactive_terminal", completed.returncode, completed.stderr or completed.stdout
        )
    return completed


def _run_herdr_json(
    herdr: str, arguments: list[str], *, workdir: Path | None = None
) -> dict[str, object]:
    """Run one Herdr CLI request and parse its required JSON response.

    Args:
        herdr: Resolved executable path.
        arguments: CLI arguments after the executable.
        workdir: Optional cwd for the client process.

    Returns:
        Parsed JSON response envelope.

    Raises:
        CLIExecutionError: The command fails or emits a non-object JSON response.
    """
    completed = _run_herdr(herdr, arguments, workdir=workdir)
    return _parse_herdr_json_response(completed.stdout)


def _parse_herdr_json_response(text: str) -> dict[str, object]:
    """Validate a Herdr JSON response with the common Pydantic envelope."""
    try:
        parsed = _HerdrResponseEnvelope.model_validate_json(text)
    except ValidationError as error:
        raise CLIExecutionError(
            "interactive_terminal",
            1,
            f"Herdr returned invalid JSON response: {error}",
        ) from error
    return cast(dict[str, object], parsed.model_dump(mode="python"))


def _run_herdr_optional_ok_json(
    herdr: str, arguments: list[str], *, workdir: Path | None = None
) -> None:
    """Run a Herdr mutation that may omit its successful JSON envelope.

    Herdr 0.8.2 emits empty stdout for successful ``pane report-metadata``,
    ``pane run``, and ``pane close`` requests. A non-empty response remains
    strict: it must be a typed ``ok`` envelope.

    Args:
        herdr: Resolved executable path.
        arguments: CLI arguments after the executable.
        workdir: Optional cwd for the client process.

    Raises:
        CLIExecutionError: The command fails or emits an unexpected response.
    """
    completed = _run_herdr(herdr, arguments, workdir=workdir)
    if not completed.stdout.strip():
        return
    _herdr_result(_parse_herdr_json_response(completed.stdout), "ok")


def _herdr_result(response: dict[str, object], expected_type: str) -> dict[str, object]:
    """Extract and validate the typed Herdr result object.

    Raises:
        CLIExecutionError: The response does not contain the expected result type.
    """
    result = response.get("result")
    if not isinstance(result, dict) or result.get("type") != expected_type:
        raise CLIExecutionError(
            "interactive_terminal",
            1,
            f"Herdr response type mismatch: expected {expected_type!r}",
        )
    return cast(dict[str, object], result)


def _get_herdr_pane(herdr: str, pane_id: str) -> dict[str, object]:
    """Return one explicitly identified Herdr pane."""
    result = _herdr_result(_run_herdr_json(herdr, ["pane", "get", pane_id]), "pane_info")
    pane = result.get("pane")
    if not isinstance(pane, dict):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr pane_info omitted pane")
    return cast(dict[str, object], pane)


def _get_current_herdr_pane(herdr: str) -> dict[str, object]:
    """Return the pane resolved from the calling process's Herdr context."""
    result = _herdr_result(
        _run_herdr_json(herdr, ["pane", "current", "--current"]),
        "pane_current",
    )
    pane = result.get("pane")
    if not isinstance(pane, dict):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr pane_current omitted pane")
    return cast(dict[str, object], pane)


def _build_herdr_split_argv(
    herdr: str,
    *,
    split_target_pane: str,
    direction: Literal["right", "down"],
    workdir: Path,
) -> list[str]:
    """Build an explicit split argv that preserves caller cwd, focus, and PATH."""
    arguments = [
        herdr,
        "pane",
        "split",
        split_target_pane,
        "--direction",
        direction,
        "--ratio",
        "0.5",
        "--cwd",
        str(workdir),
        "--no-focus",
    ]
    caller_path = os.environ.get("PATH")
    if caller_path:
        arguments.extend(["--env", f"PATH={caller_path}"])
    return arguments


def _launch_herdr_pane(
    herdr: str,
    origin_pane: str,
    *,
    workdir: Path,
    resume_session_id: str | None = None,
    untracked_sessions_path: Path | None = None,
) -> HerdrPaneLaunch:
    """Close resume-session holders, prune owned panes, split, and return launch metadata.

    Args:
        herdr: Resolved executable path.
        origin_pane: Caller pane that owns the managed panes.
        workdir: cwd for the new pane.
        resume_session_id: Provider session the new pane resumes (Issue #532). Panes
            still holding it are handled before the existing list / prune.
        untracked_sessions_path: Untracked holder registry checked for a resume step.

    Raises:
        CLIExecutionError: A Herdr operation fails, or a holder of
            ``resume_session_id`` cannot be closed safely (no pane is split then).
    """
    session_panes_closed: list[str] = []
    if resume_session_id:
        session_panes_closed = _close_resume_session_holders(
            herdr,
            origin_pane,
            resume_session_id=resume_session_id,
            untracked_sessions_path=untracked_sessions_path,
        )
    existing, skipped = _list_managed_herdr_panes(herdr, origin_pane)
    prune_count = max(0, len(existing) - (_MAX_VISIBLE_AGENT_PANES - 1))
    pruned = existing[:prune_count]
    remaining = existing[prune_count:]
    pruned_pane_ids: list[str] = []
    for pane in pruned:
        close_error = _close_owned_herdr_pane_best_effort(
            herdr,
            pane.pane_id,
            origin_pane=origin_pane,
            run_id=pane.run_id,
        )
        if close_error is None:
            pruned_pane_ids.append(pane.pane_id)
        else:
            skipped.append(pane.pane_id)

    selected_target, direction = _select_herdr_launch_placement(remaining)
    split_target_pane = selected_target or origin_pane
    argv = _build_herdr_split_argv(
        herdr,
        split_target_pane=split_target_pane,
        direction=direction,
        workdir=workdir,
    )
    result = _herdr_result(_run_herdr_json(herdr, argv[1:], workdir=workdir), "pane_info")
    new_pane = result.get("pane")
    if not isinstance(new_pane, dict) or not isinstance(new_pane.get("pane_id"), str):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr pane split omitted a pane ID")
    pane_id = cast(str, new_pane["pane_id"])
    if not pane_id or pane_id == origin_pane:
        raise CLIExecutionError(
            "interactive_terminal", 1, "Herdr pane split returned an invalid pane ID"
        )
    return HerdrPaneLaunch(
        pane_id=pane_id,
        split_target_pane=split_target_pane,
        direction=direction,
        panes_before=[pane.pane_id for pane in existing],
        panes_pruned=pruned_pane_ids,
        panes_skipped=skipped,
        session_panes_closed=session_panes_closed,
    )


def _list_all_herdr_panes(herdr: str) -> dict[str, dict[str, object]]:
    """Return every Herdr pane across workspaces keyed by pane ID.

    Raises:
        CLIExecutionError: The request fails or returns malformed pane entries.
    """
    pane_list = _herdr_result(_run_herdr_json(herdr, ["pane", "list"]), "pane_list")
    panes = pane_list.get("panes")
    if not isinstance(panes, list):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr pane_list omitted panes")
    listed: dict[str, dict[str, object]] = {}
    for item in cast(list[object], panes):
        if not isinstance(item, dict) or not isinstance(item.get("pane_id"), str):
            raise CLIExecutionError(
                "interactive_terminal", 1, "Herdr pane_list returned an invalid pane entry"
            )
        listed[cast(str, item["pane_id"])] = cast(dict[str, object], item)
    return listed


def _pane_tokens(pane: Mapping[str, object]) -> dict[str, object]:
    """Return the pane's token mapping, or an empty mapping when absent."""
    tokens = pane.get("tokens")
    return cast(dict[str, object], tokens) if isinstance(tokens, dict) else {}


def _session_holder_error(
    *,
    pane_id: str,
    session_id: str,
    detail: str,
    record_path: Path | None = None,
) -> CLIExecutionError:
    """Build the actionable error for a holder kaji must not or could not close."""
    record = f" (recorded in {record_path})" if record_path is not None else ""
    return CLIExecutionError(
        "interactive_terminal",
        1,
        (
            f"Herdr pane {pane_id} may still have provider session {session_id} open"
            f"{record}: {detail}; close it with `herdr pane close {pane_id}` and rerun "
            "the step."
        ),
    )


def _close_resume_session_holders(
    herdr: str,
    origin_pane: str,
    *,
    resume_session_id: str,
    untracked_sessions_path: Path | None,
) -> list[str]:
    """Close kaji-owned panes holding the resume session before a new pane starts.

    ``kaji_session`` only selects close candidates; ownership is still decided by
    ``_close_owned_herdr_pane`` (exact pane, origin / run re-check, removal confirmed).
    A holder from another origin, the origin pane itself, or one that cannot be closed
    fails the step before any pane is split. The untracked registry is checked next.

    Returns:
        Pane IDs closed for the resume, in close order.

    Raises:
        CLIExecutionError: A holder cannot be closed safely, or Herdr / the registry fails.
    """
    panes = _list_all_herdr_panes(herdr)
    closed: list[str] = []
    for pane_id, pane in panes.items():
        tokens = _pane_tokens(pane)
        if tokens.get("kaji_session") != resume_session_id:
            continue
        holder_origin = tokens.get("kaji_origin")
        holder_run = tokens.get("kaji_run")
        if (
            pane_id == origin_pane
            or holder_origin != origin_pane
            or not isinstance(holder_run, str)
            or not holder_run
        ):
            raise _session_holder_error(
                pane_id=pane_id,
                session_id=resume_session_id,
                detail=f"it is not owned by this kaji origin {origin_pane} "
                f"(kaji origin {holder_origin})",
            )
        _close_session_holder(
            herdr,
            pane_id,
            origin_pane=origin_pane,
            run_id=holder_run,
            session_id=resume_session_id,
        )
        closed.append(pane_id)

    if untracked_sessions_path is None:
        return closed
    registry = _load_untracked_sessions(untracked_sessions_path)
    matching = [entry for entry in registry.entries if entry.session_id == resume_session_id]
    if not matching:
        return closed
    resolved: list[UntrackedSessionEntry] = []
    for entry in matching:
        holder = None if entry.pane_id in closed else panes.get(entry.pane_id)
        if holder is None:
            resolved.append(entry)
            continue
        tokens = _pane_tokens(holder)
        if (
            entry.origin_pane != origin_pane
            or tokens.get("kaji_origin") != entry.origin_pane
            or tokens.get("kaji_run") != entry.run_id
        ):
            raise _session_holder_error(
                pane_id=entry.pane_id,
                session_id=resume_session_id,
                detail=f"its ownership could not be confirmed (reason: {entry.reason})",
                record_path=untracked_sessions_path,
            )
        _close_session_holder(
            herdr,
            entry.pane_id,
            origin_pane=origin_pane,
            run_id=entry.run_id,
            session_id=resume_session_id,
            record_path=untracked_sessions_path,
        )
        closed.append(entry.pane_id)
        resolved.append(entry)
    remaining = [entry for entry in registry.entries if entry not in resolved]
    try:
        _save_untracked_sessions(
            untracked_sessions_path, UntrackedSessionRegistry(entries=remaining)
        )
    except OSError as error:
        # pane が消えていることは確認済み。次回の検査も同じ判定になるので step は続ける。
        _console.warning(
            "Herdr untracked session record cleanup failed: path=%s detail=%s",
            untracked_sessions_path,
            error,
        )
    return closed


def _close_session_holder(
    herdr: str,
    pane_id: str,
    *,
    origin_pane: str,
    run_id: str,
    session_id: str,
    record_path: Path | None = None,
) -> None:
    """Close one session holder with the ownership-safe close or raise an actionable error.

    Raises:
        CLIExecutionError: Ownership was not confirmed or the close was not confirmed.
    """
    try:
        closed = _close_owned_herdr_pane(herdr, pane_id, origin_pane=origin_pane, run_id=run_id)
    except CLIExecutionError as error:
        raise _session_holder_error(
            pane_id=pane_id,
            session_id=session_id,
            detail=f"closing it failed ({error.stderr})",
            record_path=record_path,
        ) from error
    if not closed:
        raise _session_holder_error(
            pane_id=pane_id,
            session_id=session_id,
            detail="its ownership was not confirmed at close",
            record_path=record_path,
        )


def _select_herdr_launch_placement(
    managed_panes: list[HerdrManagedPane],
) -> tuple[str | None, Literal["right", "down"]]:
    """Choose origin-right or bottom-managed-pane-down placement."""
    if not managed_panes:
        return None, "right"
    bottom = max(managed_panes, key=lambda pane: pane.y)
    return bottom.pane_id, "down"


def _list_managed_herdr_panes(
    herdr: str, origin_pane: str
) -> tuple[list[HerdrManagedPane], list[str]]:
    """List valid marker-owned panes and stale candidates skipped from management."""
    origin = _get_herdr_pane(herdr, origin_pane)
    workspace_id = origin.get("workspace_id")
    if (
        origin.get("pane_id") != origin_pane
        or not isinstance(workspace_id, str)
        or not workspace_id
    ):
        raise CLIExecutionError(
            "interactive_terminal", 1, "Herdr origin pane omitted its workspace ID"
        )
    pane_list = _herdr_result(
        _run_herdr_json(herdr, ["pane", "list", "--workspace", workspace_id]),
        "pane_list",
    )
    panes = pane_list.get("panes")
    if not isinstance(panes, list):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr pane_list omitted panes")

    layout_result = _herdr_result(
        _run_herdr_json(herdr, ["pane", "layout", "--pane", origin_pane]),
        "pane_layout",
    )
    layout = layout_result.get("layout")
    if not isinstance(layout, dict) or not isinstance(layout.get("panes"), list):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr pane_layout omitted panes")
    pane_positions: dict[str, tuple[int, int]] = {}
    for item in cast(list[object], layout["panes"]):
        if not isinstance(item, dict):
            continue
        pane_id = item.get("pane_id")
        rect = item.get("rect")
        if (
            isinstance(pane_id, str)
            and isinstance(rect, dict)
            and isinstance(rect.get("x"), int)
            and isinstance(rect.get("y"), int)
        ):
            pane_positions[pane_id] = (cast(int, rect["x"]), cast(int, rect["y"]))
    origin_position = pane_positions.get(origin_pane)
    if origin_position is None:
        raise CLIExecutionError(
            "interactive_terminal", 1, "Herdr pane_layout omitted the origin pane position"
        )
    origin_x = origin_position[0]

    managed: list[HerdrManagedPane] = []
    skipped: list[str] = []
    for item in cast(list[object], panes):
        if not isinstance(item, dict):
            continue
        pane_id = item.get("pane_id")
        tokens = item.get("tokens")
        if not isinstance(pane_id, str) or not pane_id or not isinstance(tokens, dict):
            continue
        if tokens.get("kaji_origin") != origin_pane:
            continue
        run_id = tokens.get("kaji_run")
        position = pane_positions.get(pane_id)
        if not isinstance(run_id, str) or not run_id or position is None:
            _console.warning(
                "stale Herdr pane candidate skipped: pane=%s reason=missing run token or layout",
                pane_id,
            )
            skipped.append(pane_id)
            continue
        if position[0] <= origin_x:
            continue
        managed.append(HerdrManagedPane(pane_id=pane_id, y=position[1], run_id=run_id))
    managed.sort(key=lambda pane: pane.y)
    return managed, skipped


def _build_herdr_marker_argv(
    herdr: str,
    *,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    step_id: str,
    session_id: str | None = None,
) -> list[str]:
    """Build the source-scoped metadata request marking kaji pane ownership.

    The request deliberately omits ``--ttl-ms``. Herdr then retains these
    ownership tokens until they are replaced, explicitly cleared, or the pane
    closes, so a later cleanup request can re-read them safely. ``session_id`` adds
    ``kaji_session`` (Issue #532), which only selects resume-time close candidates.
    """
    session_tokens = ["--token", f"kaji_session={session_id}"] if session_id else []
    return [
        herdr,
        "pane",
        "report-metadata",
        pane_id,
        "--source",
        _HERDR_METADATA_SOURCE,
        "--token",
        f"kaji_origin={origin_pane}",
        "--token",
        f"kaji_run={run_id}",
        "--token",
        f"kaji_step={step_id}",
        *session_tokens,
    ]


def _expected_marker_tokens(
    *, origin_pane: str, run_id: str, step_id: str, session_id: str | None
) -> dict[str, str]:
    """Return the token values a confirmed marker must expose."""
    expected = {"kaji_origin": origin_pane, "kaji_run": run_id, "kaji_step": step_id}
    if session_id:
        expected["kaji_session"] = session_id
    return expected


def _mark_herdr_pane(
    herdr: str,
    pane_id: str,
    *,
    origin_pane: str,
    run_id: str,
    step_id: str,
    session_id: str | None = None,
) -> None:
    """Attach and independently confirm ownership of a newly created pane.

    Only for the initial marker; it writes before confirming, so it must not be reused
    on a pane whose ownership may have changed (see ``_report_session_token_if_owned``).
    """
    argv = _build_herdr_marker_argv(
        herdr,
        pane_id=pane_id,
        origin_pane=origin_pane,
        run_id=run_id,
        step_id=step_id,
        session_id=session_id,
    )
    _run_herdr_optional_ok_json(herdr, argv[1:])
    pane = _get_herdr_pane(herdr, pane_id)
    tokens = pane.get("tokens")
    expected_tokens = _expected_marker_tokens(
        origin_pane=origin_pane, run_id=run_id, step_id=step_id, session_id=session_id
    )
    if (
        pane.get("pane_id") != pane_id
        or not isinstance(tokens, dict)
        or any(tokens.get(name) != value for name, value in expected_tokens.items())
    ):
        raise CLIExecutionError(
            "interactive_terminal",
            1,
            f"Herdr pane ownership metadata was not confirmed: {pane_id}",
        )


def _report_session_token_if_owned(
    herdr: str,
    pane_id: str,
    *,
    origin_pane: str,
    run_id: str,
    step_id: str,
    session_id: str,
) -> SessionMarkerOutcome:
    """Re-report all ownership tokens plus ``kaji_session`` only on a still-owned pane.

    The current origin / run are checked before writing so a pane whose ownership
    changed is never claimed back (design review R1). The check-then-write window is the
    same one ``_close_owned_herdr_pane`` already accepts (Herdr has no compare-and-set).

    Returns:
        ``marked`` when all four tokens were confirmed, ``absent`` when the pane is gone,
        ``ownership_changed`` when its tokens are not ours (nothing written), otherwise
        ``failed`` (nothing confirmed).
    """
    try:
        pane = _get_herdr_pane(herdr, pane_id)
    except (CLIExecutionError, OSError) as error:
        try:
            listed = _list_all_herdr_panes(herdr)
        except (CLIExecutionError, OSError) as list_error:
            return SessionMarkerOutcome(
                "failed", f"{_herdr_error_detail(error)}; {_herdr_error_detail(list_error)}"
            )
        if pane_id not in listed:
            return SessionMarkerOutcome("absent")
        return SessionMarkerOutcome("failed", _herdr_error_detail(error))
    tokens = _pane_tokens(pane)
    if (
        pane.get("pane_id") != pane_id
        or tokens.get("kaji_origin") != origin_pane
        or tokens.get("kaji_run") != run_id
    ):
        return SessionMarkerOutcome(
            "ownership_changed",
            f"Herdr pane ownership changed before the session token was reported: {pane_id}",
        )
    try:
        _mark_herdr_pane(
            herdr,
            pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
            step_id=step_id,
            session_id=session_id,
        )
    except (CLIExecutionError, OSError) as error:
        # OSError (e.g. the Herdr executable vanished) must not replace the verdict either.
        return SessionMarkerOutcome("failed", _herdr_error_detail(error))
    return SessionMarkerOutcome("marked")


def _herdr_error_detail(error: CLIExecutionError | OSError) -> str:
    """Return a diagnostic string for a failed Herdr call."""
    if isinstance(error, CLIExecutionError):
        return error.stderr
    return str(error)


def _run_herdr_pane_command(herdr: str, pane_id: str, command: str, *, workdir: Path) -> None:
    """Run one short launcher command in an explicit Herdr pane."""
    _run_herdr_optional_ok_json(
        herdr,
        ["pane", "run", pane_id, command],
        workdir=workdir,
    )


def _materialize_herdr_launcher(launcher_path: Path, wrapper_command: str) -> str:
    """Publish a private launcher and return the short pane command.

    Herdr encodes ``pane run`` text according to terminal mode observed at request time.
    Keeping the long wrapper payload in a file avoids depending on fresh-shell input mode.

    Args:
        launcher_path: Executable path in a unique attempt directory. The uniqueness
            makes the fixed ``.tmp`` name safe with exclusive creation.
        wrapper_command: Shell-quoted packaged wrapper command.

    Returns:
        Short child command that runs the launcher without replacing the interactive shell.

    Raises:
        CLIExecutionError: The launcher cannot be written or published atomically.
    """
    caller_path = os.environ.get("PATH")
    environment_prefix = f"env {shlex.quote(f'PATH={caller_path}')} " if caller_path else ""
    started_path = _herdr_launcher_started_path(launcher_path)
    started_temporary_path = started_path.with_suffix(".tmp")
    content = (
        "#!/bin/sh\n"
        "set -eu\n"
        f"(umask 077; printf '%s\\n' \"$$\" > "
        f"{shlex.quote(str(started_temporary_path))})\n"
        f"mv -f {shlex.quote(str(started_temporary_path))} {shlex.quote(str(started_path))}\n"
        f"exec {environment_prefix}{wrapper_command}\n"
    )
    temporary_path = launcher_path.with_suffix(launcher_path.suffix + ".tmp")
    try:
        launcher_path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        descriptor = os.open(temporary_path, flags, 0o700)
        with os.fdopen(descriptor, "w", encoding="utf-8") as launcher:
            launcher.write(content)
            launcher.flush()
            os.fsync(launcher.fileno())
        os.replace(temporary_path, launcher_path)
    except OSError as error:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise CLIExecutionError(
            "interactive_terminal",
            1,
            f"Herdr launcher creation failed for {launcher_path}: {error}",
        ) from error
    return shlex.quote(str(launcher_path))


def _herdr_launcher_started_path(launcher_path: Path) -> Path:
    """Return the attempt-local launcher start marker path."""
    return launcher_path.with_name(_HERDR_LAUNCHER_STARTED_FILENAME)


def _wait_for_herdr_launcher_start(
    herdr: str,
    pane_id: str,
    started_path: Path,
    *,
    attempt_deadline: float | None = None,
) -> None:
    """Wait boundedly for proof that the dispatched launcher executed.

    Shell-only observations before the marker are startup state, not agent exit. Process
    information is sampled only to make timeout diagnostics actionable; the atomically
    published filesystem marker is the start authority.

    The wait is capped by ``min(launcher limit, attempt_deadline)`` (Issue #421). When the
    attempt deadline comes first the attempt budget is spent, which is not a launcher
    failure, so ``_AttemptDeadlineReachedError`` is raised instead.

    Raises:
        CLIExecutionError: The marker does not appear within the launcher's own limit.
        _AttemptDeadlineReachedError: The attempt deadline passed before the marker
            appeared and before the launcher's own limit.
    """
    launcher_deadline = time.monotonic() + _HERDR_LAUNCHER_START_TIMEOUT_SECONDS
    attempt_first = attempt_deadline is not None and attempt_deadline <= launcher_deadline
    limit = (
        attempt_deadline if attempt_first and attempt_deadline is not None else launcher_deadline
    )
    while True:
        if started_path.is_file():
            return
        now = time.monotonic()
        if now >= limit:
            break
        time.sleep(min(_HERDR_LAUNCHER_START_POLL_INTERVAL_SECONDS, limit - now))
    if attempt_first:
        raise _AttemptDeadlineReachedError

    last_process_state: str
    try:
        process_info = _get_herdr_process_info(herdr, pane_id)
        last_process_state = _classify_herdr_process_liveness(process_info)
    except CLIExecutionError as error:
        last_process_state = f"unavailable ({error.stderr})"
    raise CLIExecutionError(
        "interactive_terminal",
        124,
        (
            f"Herdr launcher start confirmation timed out for pane {pane_id} after "
            f"{_HERDR_LAUNCHER_START_TIMEOUT_SECONDS} seconds; "
            f"last process state: {last_process_state}"
        ),
    )


def _get_herdr_process_info(herdr: str, pane_id: str) -> dict[str, object]:
    """Return foreground process information for an explicit Herdr pane."""
    result = _herdr_result(
        _run_herdr_json(herdr, ["pane", "process-info", "--pane", pane_id]),
        "pane_process_info",
    )
    process_info = result.get("process_info")
    if not isinstance(process_info, dict):
        raise CLIExecutionError(
            "interactive_terminal", 1, "Herdr pane_process_info omitted process_info"
        )
    return cast(dict[str, object], process_info)


def _classify_herdr_process_liveness(
    process_info: dict[str, object],
) -> Literal["active", "confirmed_shell_only", "unknown"]:
    """Classify process liveness without treating optional-field absence as shell exit."""
    shell_pid = process_info.get("shell_pid")
    foreground_processes = process_info.get("foreground_processes")
    if type(shell_pid) is not int or not isinstance(foreground_processes, list):
        return "unknown"
    if not foreground_processes:
        return "unknown"

    process_pids: list[int] = []
    for process in foreground_processes:
        if not isinstance(process, dict):
            return "unknown"
        process_pid = process.get("pid")
        if type(process_pid) is not int:
            return "unknown"
        process_pids.append(process_pid)

    if any(process_pid != shell_pid for process_pid in process_pids):
        return "active"
    return "confirmed_shell_only"


AgentPaneState = Literal["active", "shell_only", "absent", "not_owned", "unknown"]


def _is_nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def inspect_agent_pane(
    pane_id: str, *, origin_pane: str | None, run_id: str | None
) -> AgentPaneState:
    """Issue #540: 失敗 step の pane に agent が残っているかを読み取り専用で照会する。

    ``pane get`` と ``pane process-info`` だけを呼び、pane を閉じたり印を付けたりしない。

    Args:
        pane_id: ``pane-metadata.json`` の ``pane_id``。
        origin_pane: 同 ``origin_pane``（所有確認に使う）。
        run_id: 同 ``kaji_run``（所有確認に使う）。

    Returns:
        ``active``（kaji 所有で前景に agent プロセス）/ ``shell_only`` / ``absent``（pane が
        無い）/ ``not_owned``（tokens が一致しない別の pane）/ ``unknown``（照会不能・判定不能）。
        ``not_owned`` は metadata 側と照会結果側の所有情報がともに有効な文字列で、
        それらが一致しないと確認できた場合だけ返す。どちらかの欠落・型不正は ``unknown``。
    """
    if not _is_nonempty_str(origin_pane) or not _is_nonempty_str(run_id):
        return "unknown"
    try:
        herdr = _resolve_herdr()
    except CLINotFoundError:
        return "unknown"
    try:
        pane = _get_herdr_pane(herdr, pane_id)
    except CLIExecutionError as exc:
        return "absent" if "not found" in str(exc).lower() else "unknown"
    except OSError:
        return "unknown"
    tokens = pane.get("tokens")
    actual_pane_id = pane.get("pane_id")
    if not _is_nonempty_str(actual_pane_id) or not isinstance(tokens, dict):
        return "unknown"
    actual_origin = tokens.get("kaji_origin")
    actual_run = tokens.get("kaji_run")
    if not _is_nonempty_str(actual_origin) or not _is_nonempty_str(actual_run):
        return "unknown"
    if actual_pane_id != pane_id or actual_origin != origin_pane or actual_run != run_id:
        return "not_owned"
    try:
        process_info = _get_herdr_process_info(herdr, pane_id)
    except (CLIExecutionError, OSError):
        return "unknown"
    liveness = _classify_herdr_process_liveness(process_info)
    if liveness == "active":
        return "active"
    if liveness == "confirmed_shell_only":
        return "shell_only"
    return "unknown"


def _herdr_result_object(response: dict[str, object]) -> dict[str, object]:
    """Extract the Herdr result object without pinning its ``type`` name."""
    result = response.get("result")
    if not isinstance(result, dict):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr response omitted result")
    return cast(dict[str, object], result)


def _herdr_id(value: object, key: str) -> str:
    if isinstance(value, dict):
        value = value.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if not isinstance(value, str) or not value:
        raise CLIExecutionError("interactive_terminal", 1, f"Herdr response omitted {key}")
    return value


def list_tabs(herdr: str) -> list[dict[str, object]]:
    """Issue #543: ``herdr tab list`` のタブを返す（読み取りのみ）。

    Raises:
        CLIExecutionError: 照会に失敗した、または応答を読めない場合。
    """
    tabs = _herdr_result_object(_run_herdr_json(herdr, ["tab", "list"])).get("tabs")
    if not isinstance(tabs, list):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr tab list omitted tabs")
    return [cast(dict[str, object], tab) for tab in tabs if isinstance(tab, dict)]


def list_workspaces(herdr: str) -> list[HerdrWorkspace]:
    """Issue #705: ``herdr workspace list`` の workspace を返す（読み取りのみ）。

    不正な要素は読み飛ばさず、一覧全体をエラーにする（読み飛ばすと同名の重複を見落とす）。

    Raises:
        CLIExecutionError: 照会に失敗した、または応答が不正な場合。
    """
    result = _herdr_result_object(_run_herdr_json(herdr, ["workspace", "list"]))
    try:
        return _HerdrWorkspaceList.model_validate(result).workspaces
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        raise CLIExecutionError(
            "interactive_terminal", 1, f"Herdr returned an invalid workspace list: {problems}"
        ) from error


def list_panes(herdr: str) -> list[dict[str, object]]:
    """Issue #543: ``herdr pane list`` の全 pane を返す（読み取りのみ）。

    Raises:
        CLIExecutionError: 照会に失敗した、または応答を読めない場合。
    """
    return list(_list_all_herdr_panes(herdr).values())


def create_tab(herdr: str, *, label: str, cwd: Path, workspace: str) -> tuple[str, str]:
    """Issue #543: focus を奪わずにタブを作り ``(tab_id, root_pane_id)`` を返す。

    Issue #627: 作り先 ``workspace`` を必ず ``--workspace`` で渡す（省略すると Herdr は画面で
    開いている workspace に作る）。

    Raises:
        CLIExecutionError: 作成に失敗した（``workspace_not_found`` を含む）、または応答を読めない場合。
    """
    result = _herdr_result_object(
        _run_herdr_json(
            herdr,
            [
                "tab",
                "create",
                "--workspace",
                workspace,
                "--cwd",
                str(cwd),
                "--label",
                label,
                "--no-focus",
            ],
        )
    )
    return _herdr_id(result.get("tab"), "tab_id"), _herdr_id(result.get("root_pane"), "pane_id")


def run_in_pane(herdr: str, pane_id: str, command: str) -> None:
    """Issue #543: pane で 1 行のコマンドを実行する（``herdr pane run``）。

    Raises:
        CLIExecutionError: 実行に失敗した場合。
    """
    _run_herdr(herdr, ["pane", "run", pane_id, command])


def close_tab(herdr: str, tab_id: str) -> None:
    """Issue #543: タブを閉じる。

    Raises:
        CLIExecutionError: 実行に失敗した場合。
    """
    _run_herdr(herdr, ["tab", "close", tab_id])


def pane_foreground(herdr: str, pane_id: str) -> tuple[str, list[str]]:
    """Issue #543: pane の前景の状態と、前景プロセスの argv（空白区切り）を返す。

    Returns:
        ``(active | shell_only | unknown, argv の列)``。照会できなければ ``("unknown", [])``。
    """
    try:
        info = _get_herdr_process_info(herdr, pane_id)
    except (CLIExecutionError, OSError):
        return "unknown", []
    liveness = _classify_herdr_process_liveness(info)
    commands: list[str] = []
    processes = info.get("foreground_processes")
    if isinstance(processes, list):
        for proc in processes:
            argv = proc.get("argv") if isinstance(proc, dict) else None
            if isinstance(argv, list):
                commands.append(" ".join(str(arg) for arg in argv))
    state = {"active": "active", "confirmed_shell_only": "shell_only"}.get(liveness, "unknown")
    return state, commands


def read_pane_agent_status(pane_id: str, *, origin_pane: str | None, run_id: str | None) -> str:
    """Issue #543: step の pane の ``agent_status`` を読み取り専用で返す。

    ``inspect_agent_pane`` と同じ所有の確認（tokens の ``kaji_run`` / ``kaji_origin``）を行い、
    所有が確認できない pane は ``unknown`` とする。

    Returns:
        ``working`` / ``idle`` / ``done`` / ``blocked`` 等の Herdr の値、または ``unknown``。
    """
    if not _is_nonempty_str(origin_pane) or not _is_nonempty_str(run_id):
        return "unknown"
    try:
        herdr = _resolve_herdr()
        pane = _get_herdr_pane(herdr, pane_id)
    except (CLINotFoundError, CLIExecutionError, OSError):
        return "unknown"
    tokens = pane.get("tokens")
    if not isinstance(tokens, dict):
        return "unknown"
    if tokens.get("kaji_origin") != origin_pane or tokens.get("kaji_run") != run_id:
        return "unknown"
    status = pane.get("agent_status")
    return status if isinstance(status, str) and status else "unknown"


def _close_owned_herdr_pane(
    herdr: str,
    pane_id: str,
    *,
    origin_pane: str,
    run_id: str,
) -> bool:
    """Close a pane only when its current tokens confirm exact kaji ownership.

    Returns:
        True when the owned pane was closed, otherwise false.
    """
    if not pane_id or not origin_pane or not run_id:
        return False
    try:
        pane = _get_herdr_pane(herdr, pane_id)
    except CLIExecutionError:
        return False
    tokens = pane.get("tokens")
    if pane.get("pane_id") != pane_id or not isinstance(tokens, dict):
        return False
    if tokens.get("kaji_origin") != origin_pane or tokens.get("kaji_run") != run_id:
        return False
    workspace_id = pane.get("workspace_id")
    if not isinstance(workspace_id, str) or not workspace_id:
        raise CLIExecutionError(
            "interactive_terminal",
            1,
            f"Herdr owned pane omitted its workspace ID: {pane_id}",
        )
    _run_herdr_optional_ok_json(herdr, ["pane", "close", pane_id])
    _confirm_herdr_pane_closed(
        herdr,
        pane_id,
        workspace_id=workspace_id,
    )
    return True


def _close_owned_herdr_pane_best_effort(
    herdr: str,
    pane_id: str,
    *,
    origin_pane: str,
    run_id: str,
) -> str | None:
    """Try an ownership-safe close without replacing the caller's main outcome.

    Returns:
        None when close was confirmed, otherwise a diagnostic error string.
    """
    try:
        closed = _close_owned_herdr_pane(
            herdr,
            pane_id,
            origin_pane=origin_pane,
            run_id=run_id,
        )
    except (CLIExecutionError, OSError) as error:
        detail = str(error)
    else:
        if closed:
            return None
        detail = f"Herdr pane ownership was not confirmed at cleanup: {pane_id}"
    _console.warning("Herdr pane cleanup failed: pane=%s detail=%s", pane_id, detail)
    return detail


def _confirm_herdr_pane_closed(herdr: str, pane_id: str, *, workspace_id: str) -> None:
    """Confirm that one closed pane ID is absent from its exact workspace."""
    pane_list = _herdr_result(
        _run_herdr_json(herdr, ["pane", "list", "--workspace", workspace_id]),
        "pane_list",
    )
    panes = pane_list.get("panes")
    if not isinstance(panes, list):
        raise CLIExecutionError("interactive_terminal", 1, "Herdr pane_list omitted panes")
    for item in cast(list[object], panes):
        if not isinstance(item, dict) or not isinstance(item.get("pane_id"), str):
            raise CLIExecutionError(
                "interactive_terminal",
                1,
                "Herdr pane_list returned an invalid pane entry",
            )
        if item["pane_id"] == pane_id:
            raise CLIExecutionError(
                "interactive_terminal",
                1,
                f"Herdr pane close was not confirmed: {pane_id}",
            )


def _recorder_path() -> Path:
    """Return the packaged PTY recorder started by path inside the pane (Issue #515)."""
    return Path(interactive_terminal_recorder.__file__).resolve()


def _build_recorded_command(
    wrapper_command: str,
    *,
    agent: str,
    recorder: Path,
    terminal_log: Path,
    env: Mapping[str, str] | None,
) -> str:
    """Prefix the wrapper command with the PTY recorder that writes ``terminal_log``.

    The order is attempt env (Issue #407) → ``HERDR_AGENT`` → recorder → wrapper argv.
    ``HERDR_AGENT`` tells Herdr which agent screen manifest to use although the pane's
    foreground process is the recorder; the recorder removes it before exec'ing the
    wrapper so it does not leak into the agent or nested kaji panes.

    Raises:
        ValueError: ``agent`` has no Herdr manifest.
    """
    manifest = _HERDR_AGENT_MANIFESTS.get(agent)
    if manifest is None:
        raise ValueError(f"no Herdr agent manifest for agent: {agent}")
    assignments = [f"{key}={value}" for key, value in (env or {}).items()]
    prefix = shlex.join(
        [
            "env",
            *assignments,
            f"{interactive_terminal_recorder.HERDR_AGENT_ENV}={manifest}",
            sys.executable,
            "-I",
            str(recorder),
            str(terminal_log),
            "--",
        ]
    )
    return f"{prefix} {wrapper_command}"


def _recorded_exit_detail(terminal_log: Path, *, prefix: str) -> tuple[str, str]:
    """Early-exit detail from the recording, flagging recordings of unknown completeness.

    Returns:
        ``(detail, kind)``. ``kind`` is the transcript diagnostic kind the detail was built
        from (read once), so the caller can tell the ``no_pattern`` path (Issue #527).
    """
    diagnostic = read_terminal_diagnostic(terminal_log)
    detail = _format_terminal_exit_detail(diagnostic, log_name=terminal_log.name, prefix=prefix)
    state, _error = interactive_terminal_recorder.read_recorder_state(terminal_log)
    if state in ("incomplete", "unknown"):
        detail += f"; transcript may be incomplete (recorder state: {state})"
    return detail, diagnostic.kind


def _transcript_metadata(terminal_log: Path) -> dict[str, object]:
    """Describe the recorder's ``terminal.log`` without raising (Issue #515)."""
    try:
        available = terminal_log.is_file()
        size = terminal_log.stat().st_size if available else None
    except OSError:
        available, size = False, None
    state, error = interactive_terminal_recorder.read_recorder_state(terminal_log)
    metadata: dict[str, object] = {
        "transcript_kind": _TRANSCRIPT_KIND,
        "transcript_available": available,
        "transcript_recorder_state": state,
    }
    if available:
        truncated: bool | None = None
        if state in ("recording", "complete"):
            truncated = False
        elif state == "incomplete":
            truncated = True
        metadata["transcript_truncated"] = truncated
        metadata["transcript_revision"] = None
        metadata["transcript_bytes"] = size
    if state == "incomplete" and error is not None:
        metadata["transcript_error"] = error
    return metadata


def _os_error_name(error: OSError) -> str:
    """``OSError`` を errno 名（不明なら例外型名）で返す。path 等の実行環境の値は載せない。"""
    if error.errno is not None and error.errno in errno.errorcode:
        return errno.errorcode[error.errno]
    return type(error).__name__


def _write_herdr_metadata(
    destination: Path,
    *,
    herdr_version: str,
    pane_id: str,
    origin_pane: str,
    run_id: str,
    close_on_verdict: bool,
    marker_confirmed: bool,
    process_info: dict[str, object] | None = None,
    layout: HerdrPaneLaunch | None = None,
    terminal_log: Path | None = None,
    include_diagnostic: bool = False,
    close_error: str | None = None,
    session_marker: SessionMarkerOutcome | None = None,
    untracked: UntrackedRecordOutcome | None = None,
    provider_stall: dict[str, object] | None = None,
) -> None:
    """Write a structured Herdr pane diagnostic snapshot.

    ``terminal_log`` adds the transcript metadata of the recorder's log; it is omitted
    when the wrapper never started. ``include_diagnostic`` additionally records the
    early-exit ``terminal_diagnostic`` (launcher failure, shell return, timeout).
    """
    metadata: dict[str, object] = {
        "backend": "herdr",
        "herdr_version": herdr_version,
        "pane_id": pane_id,
        "origin_pane": origin_pane,
        "kaji_run": run_id,
        "marker_confirmed": marker_confirmed,
        "close_on_verdict": close_on_verdict,
        "untracked_session_recorded": untracked is not None and untracked.recorded,
    }
    if untracked is not None and untracked.error is not None:
        metadata["untracked_record_error"] = untracked.error
    if session_marker is not None:
        metadata["session_marker"] = {
            "status": session_marker.status,
            "error": session_marker.error,
        }
    if terminal_log is not None:
        metadata.update(_transcript_metadata(terminal_log))
    if process_info is not None:
        metadata["process_info"] = process_info
    if terminal_log is not None and include_diagnostic:
        try:
            diagnostic = read_terminal_diagnostic(terminal_log)
        except OSError as error:
            # Issue #579: transcript が読めなくても metadata と実 step の失敗記録は残す。
            # 診断の 4 値（``TerminalDiagnostic.kind``）とは別の key に読取失敗の errno 名を置く。
            metadata["terminal_diagnostic_error"] = _os_error_name(error)
        else:
            metadata["terminal_diagnostic"] = {
                "kind": diagnostic.kind,
                "matched_pattern": diagnostic.matched_pattern,
                "clean_excerpt": diagnostic.clean_excerpt,
                "clean_tail": diagnostic.clean_tail,
            }
    if close_error is not None:
        metadata["close_error"] = close_error
    if provider_stall is not None:
        metadata["provider_stall"] = provider_stall
    if layout is not None:
        metadata["layout_target_pane"] = origin_pane
        metadata["split_target_pane"] = layout.split_target_pane
        metadata["split_direction"] = layout.direction
        metadata["kaji_agent_panes_before"] = layout.panes_before
        metadata["kaji_agent_panes_pruned"] = layout.panes_pruned
        metadata["kaji_agent_panes_skipped"] = layout.panes_skipped
        metadata["kaji_session_panes_closed"] = layout.session_panes_closed
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
