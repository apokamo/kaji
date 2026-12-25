"""Tests for the terminal-backend independent helpers of the interactive terminal runner.

Covers the shared helpers in ``kaji_harness.interactive_terminal_common`` used by the Herdr
backend (Issue #474 / #515): abnormal-exit / Codex session resolution (Issue #403), the
``wrapper.sh`` shell contract, and terminal transcript diagnostics (provider error / sensitive
marker, Issue #296), plus the import boundary that keeps these helpers free of the dispatch
and Herdr modules.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kaji_harness import interactive_terminal_common
from kaji_harness.cli import _TRANSIENT_PATTERNS, is_transient_error_text
from kaji_harness.errors import CLIExecutionError, SessionResolution
from kaji_harness.interactive_terminal_common import (
    _build_wrapper_command,
    _codex_exit_session_id,
    _extract_codex_session_id,
    _format_terminal_exit_detail,
    _last_turn_was_interrupted,
    _resolve_abnormal_exit_session,
    _terminal_exit_detail,
    _unique_codex_session_id_from_store,
    _wrapper_skill_invocation,
    codex_rollout_interrupt_outcome,
    extract_terminal_diagnostic,
    read_terminal_diagnostic,
    shows_failure_after_interrupt,
    transcript_ends_with_agent_interrupt,
)
from kaji_harness.interactive_terminal_herdr import _agent_was_interrupted
from kaji_harness.models import Step
from kaji_harness.recovery import (
    FINGERPRINT_LIMIT,
    FailureEvent,
    FailureSnapshot,
    compute_signature,
    normalize_error_text,
)
from kaji_harness.recovery.handler import _sensitive_failure_text
from kaji_harness.recovery.models import FailureClassification
from kaji_harness.recovery.report import sanitize_evidence
from tests import codex_interrupt_samples as samples

_EXIT_PREFIX = "Herdr pane exited before writing verdict.yaml"

WRAPPER = (
    Path(__file__).resolve().parent.parent
    / "kaji_harness"
    / "assets"
    / "interactive-terminal"
    / "wrapper.sh"
)

_PASS_VERDICT = "status: PASS\nreason: ok\nevidence: e\nsuggestion: ''\n"


def _step(
    agent: str, *, step_id: str = "design", model: str | None = None, effort: str | None = None
) -> Step:
    return Step(id=step_id, skill="kaji-issue-design", agent=agent, model=model, effort=effort)


def _completed(
    stdout: str = "", stderr: str = "", returncode: int = 0
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


@pytest.mark.small
class TestResolveAbnormalExitSessionPureBranches:
    """Issue #403: 異常終了経路の session 解決のうち、store I/O を伴わない分岐。"""

    def _resolve(
        self,
        agent: str,
        *,
        resume_session_id: str | None = None,
        launch_session_id: str = "",
        pane_alive: bool = True,
    ) -> SessionResolution:
        return _resolve_abnormal_exit_session(
            agent,
            prompt_path=Path("/tmp/attempt-001/prompt.txt"),
            verdict_path=Path("/tmp/attempt-001/verdict.yaml"),
            resume_session_id=resume_session_id,
            launch_session_id=launch_session_id,
            pane_alive=pane_alive,
        )

    def test_claude_resume_returns_resume_input(self) -> None:
        # `claude --resume <id>` は同一 session を継続するため、resume 入力が当該 attempt の ID。
        assert self._resolve("claude", resume_session_id="parent-sess") == SessionResolution(
            "parent-sess"
        )
        assert self._resolve(
            "claude", resume_session_id="parent-sess", pane_alive=False
        ) == SessionResolution("parent-sess")

    def test_claude_fresh_timeout_returns_launch_session_id(self) -> None:
        assert self._resolve(
            "claude", launch_session_id="launch-uuid", pane_alive=True
        ) == SessionResolution("launch-uuid")

    def test_claude_fresh_pane_dead_returns_none(self) -> None:
        # pane 死亡は起動失敗を含むため、採番 UUID に対応する session が実在しない。
        assert self._resolve(
            "claude", launch_session_id="launch-uuid", pane_alive=False
        ) == SessionResolution(None)

    def test_antigravity_always_returns_none(self) -> None:
        assert self._resolve("antigravity", launch_session_id="x") == SessionResolution(None)

    def test_resolution_none_is_distinguishable_from_untried(self) -> None:
        # 「解決を試みて null」は確定値であり、「未試行（例外に載せない）」とは別物。
        resolved = self._resolve("antigravity")
        assert resolved is not None
        assert resolved.session_id is None


@pytest.mark.small
class TestWrapperSkillInvocationArgument:
    """Issue #408: wrapper の第 10 位置引数 ``skill_invocation``（codex のときだけ非空）。"""

    def _command_argv(self, **overrides: str) -> list[str]:
        import shlex

        kwargs = {
            "agent": "codex",
            "prompt_path": Path("/p/prompt.txt"),
            "verdict_path": Path("/p/verdict.yaml"),
            "workdir": Path("/w"),
            "resume_session_id": "",
            "launch_session_id": "",
            "model": "m",
            "effort": "e",
            "execution_policy": "auto",
        }
        kwargs.update(overrides)
        return shlex.split(_build_wrapper_command(Path("/pkg/wrapper.sh"), **kwargs))  # type: ignore[arg-type]

    def test_tenth_argument_is_invocation_line_for_codex(self) -> None:
        argv = self._command_argv(skill_invocation="$review — run this skill.")

        assert len(argv) == 11
        assert argv[10] == "$review — run this skill."

    def test_tenth_argument_defaults_to_empty_string(self) -> None:
        argv = self._command_argv(agent="claude")

        assert len(argv) == 11
        assert argv[10] == ""

    def test_wrapper_skill_invocation_is_codex_only(self) -> None:
        assert _wrapper_skill_invocation(_step("codex")) == "$kaji-issue-design — run this skill."
        assert _wrapper_skill_invocation(_step("claude")) == ""
        assert _wrapper_skill_invocation(_step("antigravity")) == ""


@pytest.mark.medium
class TestInteractiveTerminalWrapper:
    """Wrapper shell contract: cwd, arg order, and agent command lines (10 positions)."""

    def test_wrapper_syntax_is_valid(self) -> None:
        result = subprocess.run(
            ["bash", "-n", str(WRAPPER)], capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stderr

    def _fake_agent_recording_argv(self, tmp_path: Path, name: str) -> tuple[Path, Path]:
        """Create a fake agent on PATH that records its argv and cwd."""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir(exist_ok=True)
        args_path = tmp_path / f"{name}-args.txt"
        cwd_path = tmp_path / f"{name}-cwd.txt"
        agent = fake_bin / name
        agent.write_text(
            "#!/usr/bin/env bash\n"
            'pwd > "$CWD_PATH"\n'
            'printf "%s\\n" "$@" > "$ARGS_PATH"\n'
            'printf "status: PASS\\nreason: ok\\nevidence: e\\nsuggestion: \x27\x27\\n" > "$FAKE_VERDICT_PATH"\n',
            encoding="utf-8",
        )
        agent.chmod(0o755)
        return args_path, cwd_path

    def _run_wrapper(
        self,
        tmp_path: Path,
        agent: str,
        wrapper_args: list[str],
        *,
        path_prefix: Path,
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        verdict = tmp_path / "verdict.yaml"
        env = dict(os.environ)
        env["PATH"] = f"{path_prefix}:{os.environ['PATH']}"
        env["FAKE_VERDICT_PATH"] = str(verdict)
        env["ARGS_PATH"] = str(tmp_path / f"{agent}-args.txt")
        env["CWD_PATH"] = str(tmp_path / f"{agent}-cwd.txt")
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [str(WRAPPER), *wrapper_args],
            cwd=tmp_path,
            text=True,
            capture_output=True,
            check=False,
            env=env,
        )

    def _base_args(self, tmp_path: Path, agent: str) -> list[str]:
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("prompt", encoding="utf-8")
        workdir = tmp_path / "work"
        workdir.mkdir(exist_ok=True)
        # 9-position contract prefix: agent prompt verdict workdir ...
        return [agent, str(prompt), str(tmp_path / "verdict.yaml"), str(workdir)]

    def test_wrapper_cds_into_workdir_before_agent(self, tmp_path: Path) -> None:
        workdir = tmp_path / "work"
        workdir.mkdir()
        _, cwd_path = self._fake_agent_recording_argv(tmp_path, "claude")
        fake_bin = tmp_path / "bin"
        (tmp_path / "prompt.txt").write_text("prompt", encoding="utf-8")
        result = self._run_wrapper(
            tmp_path,
            "claude",
            ["claude", str(tmp_path / "prompt.txt"), str(tmp_path / "verdict.yaml"), str(workdir)],
            path_prefix=fake_bin,
        )
        assert result.returncode == 0, result.stderr
        recorded_cwd = Path(cwd_path.read_text(encoding="utf-8").strip())
        assert recorded_cwd.resolve() == workdir.resolve()

    def test_wrapper_enables_truecolor_for_agent(self, tmp_path: Path) -> None:
        env_path = tmp_path / "claude-env.txt"
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir(exist_ok=True)
        fake_claude = fake_bin / "claude"
        fake_claude.write_text(
            "#!/usr/bin/env bash\n"
            'printf "NO_COLOR=%s\\n" "${NO_COLOR-<unset>}" > "$ENV_PATH"\n'
            'printf "COLORTERM=%s\\n" "${COLORTERM-<unset>}" >> "$ENV_PATH"\n'
            'printf "status: PASS\\nreason: ok\\nevidence: e\\nsuggestion: \x27\x27\\n" > "$FAKE_VERDICT_PATH"\n',
            encoding="utf-8",
        )
        fake_claude.chmod(0o755)
        result = self._run_wrapper(
            tmp_path,
            "claude",
            self._base_args(tmp_path, "claude"),
            path_prefix=fake_bin,
            extra_env={"NO_COLOR": "1", "COLORTERM": "falsecolor", "ENV_PATH": str(env_path)},
        )
        assert result.returncode == 0, result.stderr
        assert env_path.read_text(encoding="utf-8").splitlines() == [
            "NO_COLOR=<unset>",
            "COLORTERM=truecolor",
        ]

    def test_claude_fresh_command_matches_contract(self, tmp_path: Path) -> None:
        args_path, _ = self._fake_agent_recording_argv(tmp_path, "claude")
        fake_bin = tmp_path / "bin"
        wrapper_args = self._base_args(tmp_path, "claude") + ["", "launch-uuid", "haiku", "low"]
        result = self._run_wrapper(tmp_path, "claude", wrapper_args, path_prefix=fake_bin)
        assert result.returncode == 0, result.stderr
        args = args_path.read_text(encoding="utf-8").splitlines()
        assert args[:6] == [
            "--dangerously-skip-permissions",
            "--model",
            "haiku",
            "--effort",
            "low",
            "--session-id",
        ]
        assert args[6] == "launch-uuid"

    def test_claude_resume_command_matches_contract(self, tmp_path: Path) -> None:
        args_path, _ = self._fake_agent_recording_argv(tmp_path, "claude")
        fake_bin = tmp_path / "bin"
        wrapper_args = self._base_args(tmp_path, "claude") + ["resume-uuid", "", "haiku", "low"]
        result = self._run_wrapper(tmp_path, "claude", wrapper_args, path_prefix=fake_bin)
        assert result.returncode == 0, result.stderr
        args = args_path.read_text(encoding="utf-8").splitlines()
        assert args[:6] == [
            "--dangerously-skip-permissions",
            "--model",
            "haiku",
            "--effort",
            "low",
            "--resume",
        ]
        assert args[6] == "resume-uuid"

    def test_codex_fresh_command_matches_contract(self, tmp_path: Path) -> None:
        args_path, _ = self._fake_agent_recording_argv(tmp_path, "codex")
        fake_bin = tmp_path / "bin"
        wrapper_args = self._base_args(tmp_path, "codex") + ["", "", "gpt-5.4-mini", "low"]
        result = self._run_wrapper(tmp_path, "codex", wrapper_args, path_prefix=fake_bin)
        assert result.returncode == 0, result.stderr
        args = args_path.read_text(encoding="utf-8").splitlines()
        assert args[:7] == [
            "--cd",
            str(tmp_path / "work"),
            "--dangerously-bypass-approvals-and-sandbox",
            "--model",
            "gpt-5.4-mini",
            "--config",
            'model_reasoning_effort="low"',
        ]

    def test_codex_resume_command_matches_contract(self, tmp_path: Path) -> None:
        args_path, _ = self._fake_agent_recording_argv(tmp_path, "codex")
        fake_bin = tmp_path / "bin"
        wrapper_args = self._base_args(tmp_path, "codex") + [
            "33333333-3333-4333-8333-333333333333",
            "",
            "gpt-5.4-mini",
            "low",
        ]
        result = self._run_wrapper(tmp_path, "codex", wrapper_args, path_prefix=fake_bin)
        assert result.returncode == 0, result.stderr
        args = args_path.read_text(encoding="utf-8").splitlines()
        assert args[:4] == [
            "resume",
            "--cd",
            str(tmp_path / "work"),
            "--dangerously-bypass-approvals-and-sandbox",
        ]
        assert args[4:9] == [
            "--model",
            "gpt-5.4-mini",
            "--config",
            'model_reasoning_effort="low"',
            "33333333-3333-4333-8333-333333333333",
        ]

    @pytest.mark.parametrize(
        ("policy", "expected_flag"),
        [
            ("auto", "--dangerously-skip-permissions"),
            ("sandbox", "--sandbox"),
            ("interactive", None),
        ],
    )
    def test_antigravity_policy_command_matches_contract(
        self,
        tmp_path: Path,
        policy: str,
        expected_flag: str | None,
    ) -> None:
        """AGY interactive argv に 3 policy を同じ意味で写像する。"""
        args_path, _ = self._fake_agent_recording_argv(tmp_path, "agy")
        fake_bin = tmp_path / "bin"
        wrapper_args = self._base_args(tmp_path, "antigravity") + [
            "",
            "",
            "gemini-3-pro",
            "high",
            policy,
        ]

        result = self._run_wrapper(
            tmp_path,
            "agy",
            wrapper_args,
            path_prefix=fake_bin,
        )

        assert result.returncode == 0, result.stderr
        args = args_path.read_text(encoding="utf-8").splitlines()
        prompt_index = args.index("-i")
        assert args[prompt_index + 1].startswith("Read the full task prompt from:")
        assert "--model" in args
        assert "gemini-3-pro" in args
        assert "--effort" in args
        assert "high" in args
        for policy_flag in ("--dangerously-skip-permissions", "--sandbox"):
            assert (policy_flag in args) is (policy_flag == expected_flag)

    def test_antigravity_resume_is_rejected_by_wrapper(self, tmp_path: Path) -> None:
        """validation を迂回した AGY resume を wrapper でも拒否する。"""
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir(exist_ok=True)
        wrapper_args = self._base_args(tmp_path, "antigravity") + [
            "unsupported-session",
            "",
            "",
            "",
            "auto",
        ]

        result = self._run_wrapper(
            tmp_path,
            "agy",
            wrapper_args,
            path_prefix=fake_bin,
        )

        assert result.returncode == 2
        assert "does not support resume" in result.stderr


def _ansi_noisy_capacity_line() -> str:
    """One physical transcript line with capacity + shutdown + Token usage, each
    character wrapped in a truecolor ANSI escape (Issue #296 real-artifact shape:
    the OB terminal.log has these three phrases connected on a single physical
    line via TUI redraw cursor-movement/color codes).
    """
    raw = (
        "⚠ Selected model is at capacity. Please try a different model. "
        "› Shutting down... Token usage: total=32,386 input=31,159 output=1,227"
    )
    chars = []
    for i, ch in enumerate(raw):
        r, g, b = (i * 7) % 256, (i * 13) % 256, (i * 19) % 256
        chars.append(f"\x1b[38;2;{r};{g};{b};49m{ch}")
    chars.append("\x1b[39m\n")
    return "".join(chars)


def _buried_capacity_transcript() -> str:
    """A large TUI transcript with the capacity line buried well before the
    ``_TERMINAL_LOG_TAIL_CHARS`` (2000-char) tail window, matching the real
    298KB OB artifact where the capacity line was near the head and the tail
    was pure ANSI redraw noise.
    """
    header = "assistant is thinking...\n" * 60
    capacity_line = _ansi_noisy_capacity_line()
    footer = ("\x1b[2K\x1b[1A" * 400) + "\n"
    return header + capacity_line + footer


@pytest.mark.small
class TestExtractTerminalDiagnostic:
    """`extract_terminal_diagnostic` (Issue #296): full-transcript transient scan."""

    def test_detects_capacity_line_buried_before_tail_window(self) -> None:
        text = _buried_capacity_transcript()
        # Regression demonstration: the pre-#296 tail-only extraction
        # (`text[-2000:]`) does not contain the capacity phrase at all.
        assert "at capacity" not in text[-2000:].lower()

        diagnostic = extract_terminal_diagnostic(text)
        assert diagnostic.kind == "provider_error"
        assert diagnostic.matched_pattern == "at capacity"

    def test_kind_no_pattern_for_transient_free_transcript(self) -> None:
        diagnostic = extract_terminal_diagnostic("let me proceed with the next step\n")
        assert diagnostic.kind == "no_pattern"
        assert diagnostic.matched_pattern is None

    def test_kind_empty_for_blank_text(self) -> None:
        diagnostic = extract_terminal_diagnostic("   \n\t  ")
        assert diagnostic.kind == "empty"
        assert diagnostic.clean_tail == ""

    @pytest.mark.parametrize("phrase", ["rate limit", "overloaded"])
    def test_reuses_cli_transient_patterns_consistently(self, phrase: str) -> None:
        diagnostic = extract_terminal_diagnostic(f"provider said: {phrase} exceeded\n")
        assert diagnostic.kind == "provider_error"
        assert diagnostic.matched_pattern == phrase

    def test_ansi_escape_fragments_are_removed_from_excerpt_and_tail(self) -> None:
        diagnostic = extract_terminal_diagnostic(_buried_capacity_transcript())
        assert diagnostic.clean_excerpt is not None
        assert "\x1b" not in diagnostic.clean_excerpt
        assert "\x1b" not in diagnostic.clean_tail
        assert "at capacity" in diagnostic.clean_excerpt.lower()


@pytest.mark.small
class TestSensitiveSafeFocusedMessage:
    """Canonical-only focalization keeps ``Token usage`` out of the gate input."""

    def test_capacity_message_is_transient_but_not_sensitive(self, tmp_path: Path) -> None:
        # This is the core regression guard for review-design 指摘 1: the same
        # physical line carries both "at capacity" and "Token usage", but the
        # CLIExecutionError message built by `_terminal_exit_detail` must only
        # ever surface the canonical pattern literal.
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text(_buried_capacity_transcript(), encoding="utf-8")

        message = _terminal_exit_detail(terminal_log, prefix=_EXIT_PREFIX)

        assert "at capacity" in message
        assert "Token usage" not in message
        assert is_transient_error_text(message) is True
        assert _sensitive_failure_text(message) is False

    def test_no_pattern_message_keeps_raw_tail_but_is_not_a_candidate(self, tmp_path: Path) -> None:
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text("agent failed at launch\n", encoding="utf-8")

        message = _terminal_exit_detail(terminal_log, prefix=_EXIT_PREFIX)

        assert "agent failed at launch" in message
        assert is_transient_error_text(message) is False

    def test_no_transient_pattern_is_ever_sensitive(self) -> None:
        # Canonical-only healthiness (review-design 指摘 1): every literal
        # `_TRANSIENT_PATTERNS` can produce must never trip the sensitive gate,
        # independent of any single sample. Breaks loudly if a future pattern
        # addition collides with `_SENSITIVE_FAILURE_PATTERNS`.
        for pattern in _TRANSIENT_PATTERNS:
            message = f"{_EXIT_PREFIX}; transient provider error detected (pattern: '{pattern}')"
            assert _sensitive_failure_text(message) is False, pattern


def _ansi_noisy_capacity_and_401_line() -> str:
    """One physical transcript line combining a transient capacity phrase with a
    genuine auth marker (PR #300 review: providers can emit ``rate limit ... 401``
    / ``try again ... invalid token`` style lines where transient and sensitive
    markers share one line).
    """
    raw = (
        "⚠ Selected model is at capacity. Please try a different model. "
        "› upstream returned 401 status"
    )
    chars = []
    for i, ch in enumerate(raw):
        r, g, b = (i * 7) % 256, (i * 13) % 256, (i * 19) % 256
        chars.append(f"\x1b[38;2;{r};{g};{b};49m{ch}")
    chars.append("\x1b[39m\n")
    return "".join(chars)


def _buried_capacity_and_401_transcript() -> str:
    header = "assistant is thinking...\n" * 60
    line = _ansi_noisy_capacity_and_401_line()
    footer = ("\x1b[2K\x1b[1A" * 400) + "\n"
    return header + line + footer


@pytest.mark.small
class TestSensitiveMarkerCoexistsWithTransient:
    """PR #300 review (P2): a transcript carrying both a transient literal and a
    high-confidence auth marker (401/403/credential/permission denied/unauthorized/
    authentication failed) must let the sensitive marker reach the message that
    becomes ``result.json.error``, so ``_safety_gates`` can still trip
    ``sensitive_failure_pattern`` instead of being structurally bypassed.
    """

    def test_diagnostic_records_high_confidence_sensitive_marker(self) -> None:
        diagnostic = extract_terminal_diagnostic(_buried_capacity_and_401_transcript())
        assert diagnostic.kind == "provider_error"
        assert diagnostic.matched_pattern == "at capacity"
        assert diagnostic.sensitive_marker == "401"

    def test_exit_detail_message_trips_sensitive_gate(self, tmp_path: Path) -> None:
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text(_buried_capacity_and_401_transcript(), encoding="utf-8")

        message = _terminal_exit_detail(terminal_log, prefix=_EXIT_PREFIX)

        assert "at capacity" in message
        assert is_transient_error_text(message) is True
        assert _sensitive_failure_text(message) is True

    def test_exit_detail_message_trips_sensitive_gate_for_invalid_token(
        self, tmp_path: Path
    ) -> None:
        # PR #300 review: reproduces the reported gap directly — a transcript
        # whose only sensitive marker is a compound "invalid token" phrase (no
        # 401/403/credential/etc alongside it) must still trip the gate, even
        # though bare `token` is excluded to avoid "Token usage" telemetry noise.
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text("Please try again: invalid token\n", encoding="utf-8")

        message = _terminal_exit_detail(terminal_log, prefix=_EXIT_PREFIX)

        assert "try again" in message
        assert is_transient_error_text(message) is True
        assert _sensitive_failure_text(message) is True


@pytest.mark.small
class TestFalsePositiveBoundary:
    """review-design 指摘 3: generic pattern の transcript 全体走査の境界。"""

    def test_benign_transcript_without_transient_words_is_no_pattern(self) -> None:
        # negative: prose with no transient vocabulary must not be misclassified
        # as a candidate, even though the scan covers the entire transcript.
        benign = "let me proceed with the next step and finish up the review.\n" * 5
        diagnostic = extract_terminal_diagnostic(benign)
        assert diagnostic.kind == "no_pattern"
        message = _format_terminal_exit_detail(
            diagnostic, log_name="terminal.log", prefix=_EXIT_PREFIX
        )
        assert is_transient_error_text(message) is False

    def test_generic_try_again_phrase_is_characterized_as_provider_error(self) -> None:
        # characterization: `try again` is a generic transient pattern shared
        # with headless (cli.py single source of truth). This scan only runs on
        # the verdict-not-written abnormal pane-death path, and the blast radius
        # of a false positive is bounded by RECOVERY_BUDGET=1 (one extra resume).
        diagnostic = extract_terminal_diagnostic("connection reset, please try again\n")
        assert diagnostic.kind == "provider_error"
        assert diagnostic.matched_pattern == "try again"


@pytest.mark.small
class TestReadTerminalDiagnostic:
    """`read_terminal_diagnostic` extraction-failure kinds (no_log / empty)."""

    def test_missing_file_is_no_log(self, tmp_path: Path) -> None:
        diagnostic = read_terminal_diagnostic(tmp_path / "missing-terminal.log")
        assert diagnostic.kind == "no_log"

    def test_empty_file_is_empty(self, tmp_path: Path) -> None:
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text("", encoding="utf-8")
        assert read_terminal_diagnostic(terminal_log).kind == "empty"

    def test_missing_file_message_is_diagnostic_unavailable(self, tmp_path: Path) -> None:
        message = _terminal_exit_detail(tmp_path / "missing-terminal.log", prefix=_EXIT_PREFIX)
        assert "diagnostic unavailable" in message
        assert is_transient_error_text(message) is False


_UUID_A = "11111111-1111-4111-8111-111111111111"
_UUID_B = "22222222-2222-4222-8222-222222222222"


def _write_rollout(
    sessions: Path, session_id: str, body: str, *, mtime: float | None = None
) -> Path:
    day = sessions / "2026" / "10" / "17"
    day.mkdir(parents=True, exist_ok=True)
    rollout = day / f"rollout-2026-10-17T00-00-00-{session_id}.jsonl"
    rollout.write_text(body, encoding="utf-8")
    if mtime is not None:
        os.utime(rollout, (mtime, mtime))
    return rollout


@pytest.fixture()
def codex_attempt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    """CODEX_HOME を tmp_path に向け、(sessions dir, prompt.txt, verdict.yaml) を返す。"""
    codex_home = tmp_path / "codex-home"
    sessions = codex_home / "sessions"
    sessions.mkdir(parents=True)
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    attempt = tmp_path / "attempt-001"
    attempt.mkdir()
    prompt = attempt / "prompt.txt"
    prompt.write_text("do the step", encoding="utf-8")
    return sessions, prompt, attempt / "verdict.yaml"


@pytest.mark.medium
class TestResolveAbnormalExitSessionCodexStore:
    """Issue #474: Codex session store の一意性規則（#403）を helper 直接で検証する。"""

    def _resolve(self, prompt: Path, verdict: Path) -> SessionResolution:
        return _resolve_abnormal_exit_session(
            "codex",
            prompt_path=prompt,
            verdict_path=verdict,
            resume_session_id="parent-session",
            launch_session_id="",
            pane_alive=True,
        )

    def test_single_marker_match_is_adopted(self, codex_attempt: tuple[Path, Path, Path]) -> None:
        sessions, prompt, verdict = codex_attempt
        _write_rollout(sessions, _UUID_A, f"read {prompt}\n")

        assert self._resolve(prompt, verdict).session_id == _UUID_A
        assert _unique_codex_session_id_from_store(prompt_path=prompt, verdict_path=verdict) == (
            _UUID_A
        )

    def test_two_marker_matches_resolve_to_none(
        self, codex_attempt: tuple[Path, Path, Path]
    ) -> None:
        sessions, prompt, verdict = codex_attempt
        _write_rollout(sessions, _UUID_A, f"read {prompt}\n")
        _write_rollout(sessions, _UUID_B, f"write {verdict}\n")

        assert self._resolve(prompt, verdict).session_id is None

    def test_no_marker_match_resolves_to_none_without_parent_fallback(
        self, codex_attempt: tuple[Path, Path, Path]
    ) -> None:
        sessions, prompt, verdict = codex_attempt
        _write_rollout(sessions, _UUID_A, "unrelated\n")

        assert self._resolve(prompt, verdict).session_id is None

    def test_missing_sessions_dir_resolves_to_none(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("CODEX_HOME", str(tmp_path / "absent"))
        prompt = tmp_path / "prompt.txt"
        prompt.write_text("x", encoding="utf-8")

        assert self._resolve(prompt, tmp_path / "verdict.yaml").session_id is None

    def test_rollout_older_than_prompt_is_excluded(
        self, codex_attempt: tuple[Path, Path, Path]
    ) -> None:
        sessions, prompt, verdict = codex_attempt
        prompt_mtime = prompt.stat().st_mtime
        _write_rollout(sessions, _UUID_A, f"read {prompt}\n", mtime=prompt_mtime - 100)

        assert self._resolve(prompt, verdict).session_id is None


@pytest.mark.medium
class TestExtractCodexSessionIdDirect:
    """Issue #474: ``terminal.log`` / session store からの Codex session 抽出を helper 直接で検証する。"""

    def test_last_resume_line_in_terminal_log_wins(
        self, tmp_path: Path, codex_attempt: tuple[Path, Path, Path]
    ) -> None:
        _, prompt, verdict = codex_attempt
        log = tmp_path / "terminal.log"
        log.write_text(f"codex resume {_UUID_A}\nlater\ncodex resume {_UUID_B}\n", encoding="utf-8")

        assert _extract_codex_session_id(log, prompt_path=prompt, verdict_path=verdict) == _UUID_B

    def test_store_is_used_when_log_has_no_resume_line(
        self, tmp_path: Path, codex_attempt: tuple[Path, Path, Path]
    ) -> None:
        sessions, prompt, verdict = codex_attempt
        log = tmp_path / "terminal.log"
        log.write_text("no resume line here\n", encoding="utf-8")
        _write_rollout(sessions, _UUID_A, f"read {prompt}\n")

        assert _extract_codex_session_id(log, prompt_path=prompt, verdict_path=verdict) == _UUID_A

    def test_store_is_used_when_terminal_log_is_absent(
        self, tmp_path: Path, codex_attempt: tuple[Path, Path, Path]
    ) -> None:
        sessions, prompt, verdict = codex_attempt
        _write_rollout(sessions, _UUID_B, f"write {verdict}\n")

        assert (
            _extract_codex_session_id(
                tmp_path / "missing.log", prompt_path=prompt, verdict_path=verdict
            )
            == _UUID_B
        )

    def test_no_markers_and_no_resume_line_returns_none(
        self, tmp_path: Path, codex_attempt: tuple[Path, Path, Path]
    ) -> None:
        assert _extract_codex_session_id(tmp_path / "missing.log") is None


_COMMON_MODULE = (
    Path(__file__).resolve().parent.parent / "kaji_harness" / "interactive_terminal_common.py"
)
_HERDR_MODULE = (
    Path(__file__).resolve().parent.parent / "kaji_harness" / "interactive_terminal_herdr.py"
)
_RECORDER_MODULE = (
    Path(__file__).resolve().parent.parent / "kaji_harness" / "interactive_terminal_recorder.py"
)


def _runtime_imports(path: Path) -> set[str]:
    """``path`` の runtime import 先を絶対 module 名で返す（関数内 import を含み、TYPE_CHECKING guard 内は除く）。"""
    package = "kaji_harness"
    tree = ast.parse(path.read_text(encoding="utf-8"))

    def is_type_checking(test: ast.expr) -> bool:
        return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
            isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
        )

    found: set[str] = set()

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.If) and is_type_checking(node.test):
            for child in node.orelse:
                visit(child)
            return
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package if node.module is None else f"{package}.{node.module}"
                found.add(base)
                if node.module is None:
                    found.update(f"{package}.{alias.name}" for alias in node.names)
            elif node.module:
                found.add(node.module)
                found.update(f"{node.module}.{alias.name}" for alias in node.names)
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return found


_HERDR_SHARED_HELPERS = (
    "_build_wrapper_command",
    "_extract_codex_session_id",
    "_resolve_abnormal_exit_session",
    "_terminal_exit_detail",
    "_wrapper_path",
    "_wrapper_skill_invocation",
    "read_terminal_diagnostic",
)


@pytest.mark.small
class TestInteractiveTerminalImportBoundary:
    """Issue #474: Herdr / 共用 helper / recorder の import 境界を機械検査する。"""

    def test_herdr_does_not_import_dispatch_module(self) -> None:
        imports = _runtime_imports(_HERDR_MODULE)

        assert "kaji_harness.interactive_terminal" not in imports
        assert "kaji_harness.interactive_terminal_common" in imports

    def test_common_does_not_import_other_interactive_terminal_modules(self) -> None:
        imports = _runtime_imports(_COMMON_MODULE)

        assert "kaji_harness.interactive_terminal" not in imports
        assert "kaji_harness.interactive_terminal_herdr" not in imports

    def test_recorder_imports_only_the_standard_library(self) -> None:
        # Issue #515: recorder は ``-I`` で path 起動されるため kaji の module を import できない
        imports = _runtime_imports(_RECORDER_MODULE)

        assert imports
        assert not any(name.startswith("kaji_harness") for name in imports)
        assert all(name.split(".")[0] in sys.stdlib_module_names for name in imports)

    def test_common_does_not_import_subprocess(self) -> None:
        assert "subprocess" not in _runtime_imports(_COMMON_MODULE)

    @pytest.mark.parametrize("name", _HERDR_SHARED_HELPERS)
    def test_herdr_shared_helpers_are_defined_in_common(self, name: str) -> None:
        assert getattr(interactive_terminal_common, name).__module__ == (
            "kaji_harness.interactive_terminal_common"
        )

    def test_import_scanner_detects_deferred_and_relative_imports(self, tmp_path: Path) -> None:
        sample = tmp_path / "sample.py"
        sample.write_text(
            "from typing import TYPE_CHECKING\n"
            "from . import interactive_terminal_recorder\n"
            "if TYPE_CHECKING:\n"
            "    from .interactive_terminal_herdr import X\n"
            "def f():\n"
            "    from .interactive_terminal import execute_interactive_terminal\n",
            encoding="utf-8",
        )

        imports = _runtime_imports(sample)

        assert "kaji_harness.interactive_terminal_recorder" in imports
        assert "kaji_harness.interactive_terminal" in imports
        assert "kaji_harness.interactive_terminal_herdr" not in imports


# --- Issue #527: Herdr no_pattern の原因行要約 -------------------------------------------

_HERDR_SHELL_PREFIX = "Herdr pane returned to its shell before writing verdict.yaml"
_BANNER_END = "The agent must read prompt_path and write a pure YAML verdict to verdict_path."
_MISSING_DEP = (
    "Error: Missing optional dependency @openai/codex-linux-x64. "
    "Reinstall Codex: npm install -g @openai/codex@latest"
)
_NODE_HOME = "/home/aki/.nvm/versions/node/v26.10.0"


def _banner(
    *,
    run_id: str = "261031204817",
    workdir: str = "/home/aki/dev/kamo2",
    model: str = "gpt-6.1-sol",
    effort: str = "high",
) -> str:
    """wrapper.sh が agent 起動前に出す banner（apokamo/kamo2#2018 の形）。"""
    attempt = f"{workdir}/.kaji/artifacts/2017/runs/{run_id}/steps/review-ready/attempt-001"
    return (
        "kaji interactive terminal runner\n"
        "agent: codex\nmodel: test-model\neffort: medium\n"
        f"workdir: {workdir}\n"
        f"prompt_path: {attempt}/prompt.txt\n"
        f"verdict_path: {attempt}/verdict.yaml\n"
        f"model: {model}\n"
        f"effort: {effort}\n"
        "execution_policy: auto\n"
        "\n"
        f"{_BANNER_END}\n"
        "\n"
    )


def _node_crash(cause: str = _MISSING_DEP, *, node_home: str = _NODE_HOME) -> str:
    """Node の uncaught exception（最終行は ``Node.js vX``）。"""
    codex_js = f"file://{node_home}/lib/node_modules/@openai/codex/bin/codex.js"
    return (
        f"{codex_js}:108\n"
        "  throw new Error(\n"
        "        ^\n"
        "\n"
        f"{cause}\n"
        f"    at findCodexExecutable ({codex_js}:108:9)\n"
        f"    at {codex_js}:1:1\n"
        "    at ModuleJob.run (node:internal/modules/esm/module_job:271:25)\n"
        "    at async asyncRunEntryPointWithESMLoader (node:internal/modules/run_main:116:5)\n"
        "\n"
        "Node.js v26.10.0\n"
    )


def _ob_transcript(**banner: str) -> str:
    return _banner(**banner) + _node_crash()


def _herdr_error(transcript: str) -> CLIExecutionError:
    """Herdr の no_pattern 送出と同じ組み立てで例外を作る。"""
    detail = _format_terminal_exit_detail(
        extract_terminal_diagnostic(transcript), log_name="terminal.log", prefix=_HERDR_SHELL_PREFIX
    )
    return CLIExecutionError("review-ready", 1, detail, summary=detail)


def _attempt_error(transcript: str) -> str:
    """runner が ``result.json.error`` に書く形（``runner.py``）。"""
    exc = _herdr_error(transcript)
    return f"{type(exc).__name__}: {exc}"


def _hash(transcript: str) -> str:
    snapshot = FailureSnapshot(
        run_id="261031204817",
        run_dir=Path("/nonexistent/runs/261031204817"),
        attempt_error=_attempt_error(transcript),
        failure_event=FailureEvent(kind="dispatch_exception", exception_type="CLIExecutionError"),
    )
    classification = FailureClassification(
        cause="dispatch_failure", synthetic=True, source="runner", recoverability_hint="no"
    )
    return compute_signature(snapshot, classification).fingerprint_hash


def _summary(transcript: str) -> str:
    diagnostic = extract_terminal_diagnostic(transcript)
    assert diagnostic.kind == "no_pattern"
    assert diagnostic.cause_summary is not None
    return diagnostic.cause_summary


def _rust_panic(body: str, *, thread_id: str | None = None) -> str:
    thread = "thread 'main'" if thread_id is None else f"thread 'main' ({thread_id})"
    return (
        f"{thread} panicked at src/main.rs:2:5:\n"
        f"{body}\n"
        "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace\n"
    )


@pytest.mark.small
class TestNoPatternCauseLineInMessage:
    """Issue #527 (a): 短い transcript の末尾の原因行がメッセージに入る（EB 1）。"""

    def test_ob_cause_line_is_in_message_not_banner(self) -> None:
        transcript = _ob_transcript()
        assert len(transcript) < 2000

        message = str(_herdr_error(transcript))

        assert "Error: Missing optional dependency @openai/codex-linux-x64" in message
        assert "last error line: " in message
        assert "kaji interactive terminal runner" not in message
        assert "Node.js v" not in message
        assert "\n" not in message
        assert message.startswith(
            "Step 'review-ready' CLI exited with code 1: "
            f"{_HERDR_SHELL_PREFIX}; no known provider error pattern in transcript; "
        )

    def test_crlf_transcript_keeps_cause_line(self) -> None:
        transcript = _ob_transcript().replace("\n", "\r\n")

        message = str(_herdr_error(transcript))

        assert "Missing optional dependency @openai/codex-linux-x64" in message
        assert "\r" not in message

    def test_cause_line_survives_terminal_log_path(self, tmp_path: Path) -> None:
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text(_ob_transcript(), encoding="utf-8")

        detail = _terminal_exit_detail(terminal_log, prefix=_HERDR_SHELL_PREFIX)

        assert "Missing optional dependency @openai/codex-linux-x64" in detail
        assert "log tail" not in detail

    def test_incident_evidence_keeps_cause_line(self) -> None:
        attempt_error = _attempt_error(_ob_transcript())

        evidence = sanitize_evidence(f"steps/review-ready/result.json error={attempt_error}")

        assert "Missing optional dependency" in evidence


@pytest.mark.small
class TestNoPatternFingerprint:
    """Issue #527 (b)(c): 別原因は別 hash、実行ごとの値だけの違いは同 hash（EB 2 / EB 4）。"""

    def test_different_causes_have_different_hashes(self) -> None:
        banner = _banner()
        hashes = {
            _hash(banner + _node_crash()),
            _hash(banner + "Killed\n"),
            _hash(banner + _node_crash("Error: other")),
        }

        assert len(hashes) == 3

    def test_run_specific_values_share_hash(self) -> None:
        first = _banner() + _node_crash(
            "Error: Missing optional dependency at /home/aki/x/y.js (2026-10-31T20:48:17Z)"
        )
        second = _banner(
            run_id="261101093011",
            workdir="/srv/work/much/longer/workspace/kamo2",
            model="claude-opus-5-5",
            effort="max",
        ) + _node_crash(
            "Error: Missing optional dependency at /tmp/other/longer/dir/y.js (2026-11-01T01:02:03Z)",
            node_home="/opt/node/v27.0.0",
        )

        assert _hash(first) == _hash(second)

    def test_long_leading_output_shares_hash(self) -> None:
        cause = _node_crash()
        first = "x" * 2500 + "\n" + _banner() + cause
        second = "progress line " * 300 + "\n" + _banner(run_id="261101093011") + cause
        assert len(first) > 2000
        assert len(second) > 2000

        assert _hash(first) == _hash(second)


@pytest.mark.small
class TestCauseSummaryErrorLines:
    """Issue #527: エラー行パターンの代表形と Rust panic 本文の連結。"""

    def test_python_traceback_selects_exception_line(self) -> None:
        transcript = (
            _banner()
            + "Traceback (most recent call last):\n"
            + '  File "/usr/lib/python3/app.py", line 3, in <module>\n'
            + "    import foo\n"
            + "ModuleNotFoundError: No module named 'foo'\n"
        )

        assert _summary(transcript) == "last error line: ModuleNotFoundError: No module named 'foo'"

    @pytest.mark.parametrize(
        "line",
        [
            "error: unexpected argument '--foo' found",
            "error[E0433]: failed to resolve: use of undeclared type",
            "fatal: not a git repository (or any of the parent directories): .git",
            "FATAL ERROR: Reached heap limit Allocation failed - JavaScript heap out of memory",
            "panic: runtime error: invalid memory address or nil pointer dereference",
            "OSError: [Errno 30] Read-only file system",
            "java.io.IOException: Broken pipe",
            "Error [ERR_MODULE_NOT_FOUND]: Cannot find package 'x'",
        ],
    )
    def test_representative_error_lines_match(self, line: str) -> None:
        transcript = _banner() + line + "\n" + "    at something (node:internal/x:1:1)\n"

        assert _summary(transcript).startswith("last error line: ")
        assert line.split(":")[0].split("[")[0].strip() in _summary(transcript)

    def test_last_of_multiple_error_lines_wins(self) -> None:
        transcript = _banner() + "error: first problem\nsome output\nerror: second problem\n"

        assert _summary(transcript) == "last error line: error: second problem"

    def test_node_frames_and_version_line_are_not_error_lines(self) -> None:
        transcript = _banner() + "    at findCodexExecutable (node:x:1:1)\nNode.js v26.10.0\n"

        assert _summary(transcript).startswith("last output line: ")

    def test_rust_panic_body_is_joined_and_note_excluded(self) -> None:
        summary = _summary(_banner() + _rust_panic("failed to open config"))

        assert summary == (
            "last error line: thread 'main' panicked at src/main.rs:2:5: | failed to open config"
        )
        assert "RUST_BACKTRACE" not in summary

    def test_rust_panic_bodies_have_different_hashes(self) -> None:
        banner = _banner()

        assert _hash(banner + _rust_panic("failed to open config")) != _hash(
            banner + _rust_panic("failed to connect socket")
        )

    def test_rust_panic_thread_id_is_matched_and_ignored(self) -> None:
        banner = _banner()
        with_id = _summary(banner + _rust_panic("failed to open config", thread_id="6018279"))

        assert "failed to open config" in with_id
        assert "6018279" not in with_id
        assert (
            _hash(banner + _rust_panic("failed to open config", thread_id="6018279"))
            == _hash(banner + _rust_panic("failed to open config", thread_id="123"))
            == _hash(banner + _rust_panic("failed to open config"))
        )

    @pytest.mark.parametrize(
        "stop", ["stack backtrace:\n   0: rust_begin_unwind\n", "\nunrelated trailing output\n"]
    )
    def test_rust_panic_body_stops_at_backtrace_or_blank_line(self, stop: str) -> None:
        transcript = (
            _banner() + "thread 'main' panicked at src/main.rs:2:5:\nfailed to open config\n" + stop
        )

        summary = _summary(transcript)

        assert summary == (
            "last error line: thread 'main' panicked at src/main.rs:2:5: | failed to open config"
        )

    def test_legacy_single_line_panic_keeps_heading_only(self) -> None:
        transcript = (
            _banner()
            + "thread 'main' panicked at 'crash and burn', src/main.rs:2:5\n"
            + "note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace\n"
        )

        assert _summary(transcript) == (
            "last error line: thread 'main' panicked at 'crash and burn', src/main.rs:2:5"
        )


@pytest.mark.small
class TestCauseSummaryFileUri:
    """Issue #527 review-design R2: file URI の path は実行ごとの値として除く（EB 4）。"""

    def test_file_uri_path_difference_shares_hash(self) -> None:
        banner = _banner()
        first = banner + "Error: cannot load module file:///home/aki/a/module.js\n"
        second = banner + "Error: cannot load module file:///tmp/other/longer/module.js\n"

        assert "file://<PATH>" in _summary(first)
        assert _hash(first) == _hash(second)

    def test_file_uri_position_or_message_difference_splits_hash(self) -> None:
        banner = _banner()
        base = _hash(banner + "Error: cannot load module file:///home/aki/a/module.js:3:4\n")

        assert base != _hash(
            banner + "Error: cannot load module file:///home/aki/a/module.js:5:4\n"
        )
        assert base != _hash(
            banner + "Error: cannot parse module file:///home/aki/a/module.js:3:4\n"
        )


@pytest.mark.small
class TestCauseSummaryFallbackAndBoundaries:
    """Issue #527: パターン不一致の fallback、banner・候補行数の境界、長さの上限。"""

    def test_fallback_is_last_output_line(self) -> None:
        assert _summary(_banner() + "Killed\n\n   \n") == "last output line: Killed"

    def test_banner_only_has_no_agent_output_line(self) -> None:
        assert _summary(_banner()) == "no agent output line in transcript tail"

    def test_without_banner_all_lines_are_candidates(self) -> None:
        transcript = "/path/to/wrapper.sh: line 3: cd: /missing: No such file or directory\n"

        assert _summary(transcript).startswith("last output line: ")
        assert "No such file or directory" in _summary(transcript)

    def test_leading_output_beyond_old_window_does_not_hide_cause(self) -> None:
        # 原因行が 1 行で 2000 文字を超え、その前に長い出力があっても完全な行として選ぶ（DR1）。
        transcript = "z" * 5000 + "\nerror: whole line " + "x" * 2500 + "\n"

        assert _summary(transcript).startswith("last error line: error: whole line")

    @pytest.mark.parametrize(
        ("trailing", "label"), [(39, "last error line"), (40, "last output line")]
    )
    def test_candidates_are_last_cause_tail_lines(self, trailing: int, label: str) -> None:
        # 候補は banner 後の末尾 40 行。原因行の後に 39 行なら候補内、40 行なら候補外。
        assert interactive_terminal_common._CAUSE_TAIL_LINES == 40
        after = "".join(f"progress output {index}\n" for index in range(trailing))
        transcript = _banner() + "error: boom\n" + after

        summary = _summary(transcript)

        assert summary.startswith(f"{label}: ")
        if label == "last error line":
            assert summary == "last error line: error: boom"
        else:
            assert summary == f"last output line: progress output {trailing - 1}"

    @pytest.mark.parametrize("length", [1900, 100_000])
    def test_long_single_line_summary_is_bounded(self, length: int) -> None:
        transcript = _banner() + "Error: " + "y" * length + "\n"

        message = str(_herdr_error(transcript))

        assert len(_summary(transcript)) <= len("last error line: ") + 2000
        assert "\n" not in message


@pytest.mark.small
class TestCauseSummaryTransientInvariant:
    """Issue #527 完了条件 3: no_pattern 経路のメッセージは transient にならない。"""

    @pytest.mark.parametrize(
        "tail",
        [
            _node_crash(),
            "Killed\n",
            "Error: please try\tagain later\n",
            "rate  limit reached\n",
            "Error: please try again\n",
            "again we failed\n",
            "Error: we will try\n",
            "thread 'main' panicked at src/main.rs:2:5:\nplease try\nagain\nnote: x\n",
            "Error: try\tagain, then try  again\n",
        ],
    )
    def test_no_pattern_message_is_never_transient(self, tail: str) -> None:
        transcript = _banner() + tail
        assert extract_terminal_diagnostic(transcript).kind == "no_pattern"

        attempt_error = _attempt_error(transcript)

        assert is_transient_error_text(attempt_error) is False

    @pytest.mark.parametrize(
        ("tail", "expected"),
        [
            (
                "Error: please try\tagain later\n",
                "last error line: Error: please try<WS>again later",
            ),
            ("rate  limit reached\n", "last output line: rate<WS>limit reached"),
            ("Error: please try\u00a0again\n", "last error line: Error: please try<WS>again"),
            (
                "Error: try\tagain, then try  again\n",
                "last error line: Error: try<WS>again, then try<WS>again",
            ),
        ],
    )
    def test_whitespace_normalization_breaks_match_with_ws_marker(
        self, tail: str, expected: str
    ) -> None:
        # guard B(S): 正規化済み要約の一致箇所の空白だけを <WS> に置き換える（review-design DR1）。
        assert _summary(_banner() + tail) == expected

    def test_panic_body_lines_are_joined_with_separator(self) -> None:
        summary = _summary(
            _banner() + "thread 'main' panicked at src/main.rs:2:5:\nplease try\nagain\nnote: x\n"
        )

        assert summary.endswith("please try | again")


_GUARD_TAIL = "please try\tagain"


def _long_uri_cause(components: int, cause: str = "cannot load module") -> str:
    """URI の component 数で原因行の長さだけを変える（review-design DR1 の反例の形）。"""
    uri = "file:///tmp" + "/segment123" * components + "/module.js"
    return f"Error: {cause} {uri}; {_GUARD_TAIL}\n"


@pytest.mark.small
class TestCauseSummaryGuardKeepsRunSpecificStripping:
    """Issue #527 review-code R1: guard 分岐でも実行固有値で hash が分かれない（EB 4）。"""

    def test_file_uri_path_difference_shares_hash(self) -> None:
        banner = _banner()
        first = banner + f"Error: cannot load module file:///home/aki/a/module.js; {_GUARD_TAIL}\n"
        second = (
            banner
            + f"Error: cannot load module file:///tmp/other/longer/module.js; {_GUARD_TAIL}\n"
        )

        summary = _summary(first)

        assert "file://<PATH>" in summary
        assert "file:///" not in summary
        assert "<WS>" in summary
        assert _hash(first) == _hash(second)
        assert is_transient_error_text(_attempt_error(first)) is False
        assert is_transient_error_text(_attempt_error(second)) is False

    def test_rust_panic_thread_id_difference_shares_hash(self) -> None:
        banner = _banner()
        first = banner + _rust_panic(_GUARD_TAIL, thread_id="123")
        second = banner + _rust_panic(_GUARD_TAIL, thread_id="456")

        summary = _summary(first)

        assert "(123)" not in summary
        assert "please try<WS>again" in summary
        assert _hash(first) == _hash(second)
        assert is_transient_error_text(_attempt_error(first)) is False
        assert is_transient_error_text(_attempt_error(second)) is False

    def test_absolute_path_and_timestamp_difference_shares_hash(self) -> None:
        banner = _banner()
        first = banner + (
            f"Error: cannot open /home/aki/x/y.js at 2026-10-31T20:48:17Z; {_GUARD_TAIL}\n"
        )
        second = banner + (
            f"Error: cannot open /tmp/other/longer/dir/y.js at 2026-11-01T01:02:03Z; {_GUARD_TAIL}\n"
        )

        assert _hash(first) == _hash(second)
        assert is_transient_error_text(_attempt_error(first)) is False

    def test_different_cause_under_guard_splits_hash(self) -> None:
        banner = _banner()
        first = banner + f"Error: cannot load module file:///home/aki/a/module.js; {_GUARD_TAIL}\n"
        second = banner + f"Error: cannot open socket file:///home/aki/a/module.js; {_GUARD_TAIL}\n"

        assert _hash(first) != _hash(second)


@pytest.mark.small
class TestCauseSummaryCharacterBoundary:
    """Issue #527 review-design DR1: 実行固有値の長さで原因行が候補から落ちない（EB 2 / EB 4）。"""

    def test_cause_line_length_across_old_window_shares_hash(self) -> None:
        banner = _banner()
        transcripts = [banner + _long_uri_cause(components) for components in (170, 180, 1000)]
        lengths = [len(_long_uri_cause(components).rstrip("\n")) for components in (170, 180)]
        assert lengths[0] < 2000 < lengths[1]

        hashes = {_hash(transcript) for transcript in transcripts}

        assert len(hashes) == 1
        for transcript in transcripts:
            diagnostic = extract_terminal_diagnostic(transcript)
            assert diagnostic.kind == "no_pattern"
            assert _summary(transcript) == (
                "last error line: Error: cannot load module file://<PATH>; please try<WS>again"
            )
            assert is_transient_error_text(_attempt_error(transcript)) is False

    def test_long_cause_line_with_different_cause_splits_hash(self) -> None:
        banner = _banner()

        assert _hash(banner + _long_uri_cause(180)) != _hash(
            banner + _long_uri_cause(180, "cannot open socket")
        )

    def test_node_install_path_length_across_old_window_shares_hash(self) -> None:
        homes = ["/tmp" + "/segment123" * components for components in (70, 80, 500)]
        transcripts = [_banner() + _node_crash(node_home=home) for home in homes]
        spans = [
            len(transcript.strip()) - transcript.strip().index(_MISSING_DEP)
            for transcript in transcripts[:2]
        ]
        assert spans[0] < 2000 < spans[1]

        hashes = {_hash(transcript) for transcript in transcripts}

        assert hashes == {_hash(_ob_transcript())}
        for transcript in transcripts:
            summary = _summary(transcript)
            assert summary == f"last error line: {_MISSING_DEP}"
            assert "Node.js v" not in summary
            assert is_transient_error_text(_attempt_error(transcript)) is False

    def test_message_length_is_bounded_for_long_cause_lines(self) -> None:
        for components in (180, 10_000):
            transcript = _banner() + _long_uri_cause(components)

            message = str(_herdr_error(transcript))

            fixed = message[: message.index("last error line: ")]
            assert len(message) <= len(fixed) + len("last error line: ") + 2000
            assert "\n" not in message


@pytest.mark.small
class TestCauseSummaryGuardLengthBound:
    """Issue #527 review-code R2: guard の ``<WS>`` 置換後も要約は ``FINGERPRINT_LIMIT`` 以下。"""

    @staticmethod
    def _repeated_guard_cause(path: str, repeats: int) -> str:
        return f"Error: cannot load module file://{path}; " + "please try\tagain; " * repeats + "\n"

    @pytest.mark.parametrize("repeats", [150, 2000])
    def test_summary_and_message_are_bounded_after_guard(self, repeats: int) -> None:
        cause = self._repeated_guard_cause("/home/aki/a/module.js", repeats)
        transcript = _banner() + cause
        # 正規化だけで上限に達し、guard の <WS> 置換で伸びる入力（review-code R2 の再現形）。
        assert len(normalize_error_text(cause)) == FINGERPRINT_LIMIT

        summary = _summary(transcript)
        message = str(_herdr_error(transcript))

        assert summary.startswith("last error line: Error: cannot load module file://<PATH>; ")
        assert "please try<WS>again" in summary
        assert len(summary) <= len("last error line: ") + FINGERPRINT_LIMIT
        fixed = message[: message.index("last error line: ")]
        assert len(message) <= len(fixed) + len("last error line: ") + FINGERPRINT_LIMIT
        assert "\n" not in message
        assert is_transient_error_text(_attempt_error(transcript)) is False

    def test_run_specific_difference_shares_hash_after_bounded_guard(self) -> None:
        banner = _banner()
        first = banner + self._repeated_guard_cause("/home/aki/a/module.js", 150)
        second = banner + self._repeated_guard_cause("/tmp/other/longer/dir/module.js", 150)
        different = banner + self._repeated_guard_cause("/home/aki/a/module.js", 150).replace(
            "cannot load module", "cannot open socket"
        )

        assert _hash(first) == _hash(second)
        assert _hash(first) != _hash(different)
        for transcript in (first, second, different):
            assert is_transient_error_text(_attempt_error(transcript)) is False


@pytest.mark.small
class TestOtherDiagnosticKindsUnchanged:
    """Issue #527: provider_error / no_log / empty の detail は変えない。"""

    def test_provider_error_detail_unchanged(self, tmp_path: Path) -> None:
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text("upstream is at capacity\n", encoding="utf-8")

        detail = _terminal_exit_detail(terminal_log, prefix=_HERDR_SHELL_PREFIX)

        assert detail == (
            f"{_HERDR_SHELL_PREFIX}; transient provider error detected (pattern: 'at capacity')"
        )
        assert extract_terminal_diagnostic("upstream is at capacity\n").cause_summary is None

    def test_provider_error_with_sensitive_marker_unchanged(self, tmp_path: Path) -> None:
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_text("Please try again: invalid token\n", encoding="utf-8")

        detail = _terminal_exit_detail(terminal_log, prefix=_HERDR_SHELL_PREFIX)

        assert detail == (
            f"{_HERDR_SHELL_PREFIX}; transient provider error detected (pattern: 'try again'); "
            "sensitive marker also detected in transcript (pattern: 'invalid token')"
        )

    def test_no_log_and_empty_detail_unchanged(self, tmp_path: Path) -> None:
        missing = tmp_path / "missing.log"
        empty = tmp_path / "terminal.log"
        empty.write_text("  \n", encoding="utf-8")

        assert _terminal_exit_detail(missing, prefix=_HERDR_SHELL_PREFIX) == (
            f"{_HERDR_SHELL_PREFIX}; diagnostic unavailable: no missing.log"
        )
        assert _terminal_exit_detail(empty, prefix=_HERDR_SHELL_PREFIX) == (
            f"{_HERDR_SHELL_PREFIX}; diagnostic unavailable: terminal.log empty"
        )


@pytest.mark.small
def test_wrapper_echoes_banner_end_constant() -> None:
    """banner 終端行の文言は wrapper.sh と module 定数の契約（Issue #527）。"""
    assert interactive_terminal_common._WRAPPER_BANNER_END == _BANNER_END
    assert f'echo "{_BANNER_END}"' in WRAPPER.read_text(encoding="utf-8")


# --- Issue #579: agent の中断で終わる transcript の判定 --------------------------------------

_CODEX_SESSION = "01a1de49-001e-7fa1-97da-f3b71c1443d9"


def _ansi(text: str) -> str:
    """Wrap ``text`` in the color / cursor codes a TUI redraw scatters around it."""
    return f"\x1b[2K\x1b[1G\x1b[38;5;245m{text}\x1b[39m"


def _interrupted_shutdown_transcript(
    *, usage: str = "total=25,773 input=24,917 (+ 18,048 cached) output=856 (reasoning 512)"
) -> str:
    """Real run ``261115171806`` tail shape (kamo2#2292 quote 3) with ANSI control codes.

    ``■ Conversation interrupted - use /feedback ...`` → ``› Shutting down...`` →
    ``Token usage: ...`` → ``To continue this session, run: codex resume <id>``.
    """
    return (
        _ansi("• Running the staging deploy plan skill...") + "\r\n\r\n"
        + _ansi("■ Conversation interrupted - use /feedback if something went wrong") + "\r\n"
        + _ansi("› ") + _ansi("Shutting down...") + "\r\n"
        + _ansi(f"Token usage: {usage}") + "\r\n"
        + _ansi(f"To continue this session, run: codex resume {_CODEX_SESSION}") + "\r\n"
    )  # fmt: skip


def _interrupted_redraw_transcript() -> str:
    """Real run ``260822045554`` tail shape: wrapped notice, prompt redraw, same-line hint."""
    return (
        "スキル指示と prompt を全文確認し、最後に指定パスへ純粋な YAML だけを書き込みます。\n\n"
        "\x1b[31m■ Conversation interrupted - tell the model what to do differently. "
        "Something went wrong? Hit `/\nfeedback` to report the issue.\x1b[0m\n\n\n\n\n"
        "  › Ask Codex to do anything   gpt-5.6-sol medium · ~/dev/kaji/main · main · "
        "Context 100% left · weekly 65% left · Full Access ·…  \x1b[1G› Shutting down... "
        "To continue this session, run codex resume 01a025e4-edb2-71d3-a17c-864c51aa2c09\n"
    )


class _TranscriptInterruptCases:
    """Issue #579: 中断表示 → 終了表示 → 終了案内で終わる transcript だけを中断とみなす。

    サイズの marker は継承した側に付ける。画面だけの判定は Small、ファイルを読む最終的な判定は
    Medium であり、ここに付けると両方に付く。
    """

    def test_real_failure_shape_with_ansi_is_interrupt(self) -> None:
        assert transcript_ends_with_agent_interrupt(_interrupted_shutdown_transcript())

    def test_redraw_shape_with_same_line_resume_hint_is_interrupt(self) -> None:
        assert transcript_ends_with_agent_interrupt(_interrupted_redraw_transcript())

    def test_usage_numbers_like_http_status_are_not_sensitive(self) -> None:
        text = _interrupted_shutdown_transcript(usage="total=401 input=403 output=401").replace(
            _CODEX_SESSION, "01a1de49-0401-7fa1-97da-f3b71c140301"
        )
        assert transcript_ends_with_agent_interrupt(text)

    def test_usage_with_parenthesized_details_is_interrupt(self) -> None:
        text = _interrupted_shutdown_transcript(
            usage="total=1,200 input=1,000 (+ 800 cached) output=200 (reasoning 50)"
        )
        assert transcript_ends_with_agent_interrupt(text)

    def test_quoted_marker_mid_transcript_with_other_tail_is_not_interrupt(self) -> None:
        # run 261128140031 の形: agent が Issue 本文を読み語が途中に何度も出るが、末尾は verdict 公開。
        quoted = "› Shutting down... ■ Conversation interrupted を含む Issue 本文の引用\n" * 11
        text = quoted + "verdict published: /tmp/verdict.yaml\n"
        assert not transcript_ends_with_agent_interrupt(text)

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "Token usage: total=10\n",
            "■ Conversation interrupted - use /feedback if something went wrong\n",
            (
                "■ Conversation interrupted - use /feedback if something went wrong\n"
                "› Shutting down...\nToken usage: total=10\nsome later output\n"
            ),
        ],
    )
    def test_missing_marker_shutdown_or_extra_tail_is_not_interrupt(self, text: str) -> None:
        assert not transcript_ends_with_agent_interrupt(text)

    def test_new_turn_after_interrupt_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted - use /feedback if something went wrong\n\n"
            "• Continuing with the review as requested.\n"
            "› Shutting down...\nToken usage: total=10 output=2\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_capacity_failure_after_interrupt_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted - use /feedback if something went wrong\n\n"
            + _ansi_noisy_capacity_line()
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_error_item_between_interrupt_and_shutdown_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted - use /feedback if something went wrong\n\n"
            "■ stream disconnected before completion\n"
            "› Shutting down...\nToken usage: total=10\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_plain_error_line_after_blank_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted - use /feedback if something went wrong\n\n"
            "error: connection reset by peer\n"
            "› Shutting down...\nToken usage: total=10\n"
            f"To continue this session, run: codex resume {_CODEX_SESSION}\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_plain_error_line_without_blank_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted - use /feedback if something went wrong\n"
            "error: connection reset by peer\n"
            "› Shutting down...\nToken usage: total=10\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_capacity_joined_to_usage_line_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted - use /feedback if something went wrong\n"
            "› Shutting down...\n"
            "Token usage: total=400 input=300 output=100\x1b[0m\x1b[33m"
            "⚠ Selected model is at capacity. Please try a different model.\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_unknown_word_after_usage_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted - use /feedback if something went wrong\n"
            "› Shutting down...\n"
            "Token usage: total=400 output=100 error: stream closed\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_notice_wrapped_right_after_marker_is_interrupt(self) -> None:
        # 指摘 4（Issue #579 review）: マーカーの直後で折り返すと、マーカー行の残りは空になる。
        # それを最初の空行に数えず、続く折り返し行を中断表示の続きとして受理する。
        text = (
            "• Reading the skill instructions\n\n"
            "■ Conversation interrupted\n"
            "- use /feedback if something went wrong\n"
            "› Shutting down...\nToken usage: total=10 output=2\n"
            f"To continue this session, run: codex resume {_CODEX_SESSION}\n"
        )
        assert transcript_ends_with_agent_interrupt(text)

    def test_notice_wrapped_right_after_marker_with_ansi_is_interrupt(self) -> None:
        text = (
            _ansi("■ Conversation interrupted") + "\r\n"
            + _ansi("- use /feedback if something went wrong") + "\r\n"
            + _ansi("› Shutting down...") + "\r\n"
        )  # fmt: skip
        assert transcript_ends_with_agent_interrupt(text)

    def test_failure_after_true_blank_following_wrapped_marker_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted\n"
            "- use /feedback if something went wrong\n\n"
            "stream disconnected before completion\n"
            "› Shutting down...\nToken usage: total=10\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    def test_failure_after_blank_right_after_marker_is_not_interrupt(self) -> None:
        text = (
            "■ Conversation interrupted\n\n"
            "upstream returned an unexpected response\n"
            "› Shutting down...\nToken usage: total=10\n"
        )
        assert not transcript_ends_with_agent_interrupt(text)

    @pytest.mark.parametrize(
        "tail",
        [
            "",
            "\r\n",
            "\nToken usage: total=1\n",
            "\nTo continue this session, run codex resume abc\n",
            "\nToken usage: total=1 \n  \nTo continue this session, run: codex resume abc  \n\n",
            "Token usage: total=1To continue this session, run: codex resume a",
        ],
    )
    def test_shutdown_tail_accepts_optional_usage_and_resume_hint(self, tail: str) -> None:
        text = "■ Conversation interrupted - use /feedback\n› Shutting down..." + tail
        assert transcript_ends_with_agent_interrupt(text)

    @pytest.mark.parametrize(
        "tail",
        [
            "\nTo continue this session, run: codex resume abc\nToken usage: total=1\n",
            " " * 5000 + "x",
            "\nToken usage: total=1" + " " * 5000 + "x",
            "\n" + "\t \n" * 2500 + "To continue this session, run: codex resume abc x",
        ],
    )
    def test_shutdown_tail_mismatch_with_long_whitespace_is_rejected(self, tail: str) -> None:
        # 指摘 5（Issue #579 review）: 省略可能な要素の前後の空白を複数の ``\s*`` が分け合うと、
        # 不一致の入力で空白長の 3 乗に比例して backtrack した（空白 800 文字で約 0.22 秒、
        # 5000 文字では数十秒）。空白を要素と組にした照合は線形で、結果だけを確かめる。
        text = "■ Conversation interrupted - use /feedback\n› Shutting down..." + tail
        assert not transcript_ends_with_agent_interrupt(text)


@pytest.mark.small
class TestTranscriptEndsWithAgentInterrupt(_TranscriptInterruptCases):
    """画面の文字列だけの判定。"""


# --- Issue #770: Codex の rollout による中断の判定 --------------------------------------------


@pytest.mark.medium
@pytest.mark.parametrize("has_rollout", [True, False], ids=["rollout", "no-rollout"])
class TestScreenCasesInFinalDecision(_TranscriptInterruptCases):
    """Issue #770: 画面の判定の全ケースは、rollout の有無によらず最終的な判定でも結果が同じ。

    rollout がある場合は、再開案内のどの UUID にも、中断で終わる当該 attempt の rollout を置く。
    """

    @pytest.fixture(autouse=True)
    def _use_final_decision(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, has_rollout: bool
    ) -> None:
        codex_home = tmp_path / "codex-home"
        monkeypatch.setenv("CODEX_HOME", str(codex_home))
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        terminal_log = tmp_path / "terminal.log"
        (tmp_path / "terminal.log.state").write_bytes(b"complete".ljust(31) + b"\n")

        def final_decision(text: str) -> bool:
            session_id = _codex_exit_session_id(text)
            if has_rollout and session_id is not None:
                rollout = samples.rollout_text(samples.TURN_ABORTED, marker=str(prompt_path))
                samples.write_rollout(codex_home, rollout, session_id=session_id)
            terminal_log.write_text(text, encoding="utf-8")
            return _agent_was_interrupted(
                terminal_log, prompt_path=prompt_path, verdict_path=tmp_path / "verdict.yaml"
            )

        monkeypatch.setitem(globals(), "transcript_ends_with_agent_interrupt", final_decision)


_PLAIN = samples.FAILURES["plain-sentence"]


@pytest.mark.small
class TestShowsFailureAfterInterrupt:
    """Issue #770: 最初の中断の通知より後に障害の表示があれば、中断の根拠にしない。"""

    @pytest.mark.parametrize("shape", samples.SHAPES)
    def test_interrupted_shapes_show_no_failure(self, shape: str) -> None:
        assert not shows_failure_after_interrupt(samples.SHAPES[shape]())

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(_interrupted_shutdown_transcript(usage="total=401"), id="usage-401"),
            pytest.param(
                "■ Conversation interrupted\n- use /feedback if something\nwent wrong\n"
                f"› Shutting down...\nTo continue this session, run: codex resume {_CODEX_SESSION}\n",
                id="wrapped-notice",
            ),
            pytest.param(
                f"{samples.QUOTED_FAILURE}{samples.NOTICE}\n\n› \n"
                f"{samples.history_redraw(quoted=f'The log says {_PLAIN}')}{samples.NOTICE}\n"
                "› Shutting down...\n"
                f"To continue this session, run: codex resume {_CODEX_SESSION}\n",
                id="quote-only-in-redrawn-history",
            ),
        ],
    )
    def test_screen_text_that_is_not_a_failure(self, text: str) -> None:
        assert not shows_failure_after_interrupt(text)

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("", id="empty"),
            pytest.param("› Shutting down...\n", id="no-notice"),
            pytest.param(f"{samples.NOTICE}\n", id="no-shutdown"),
            pytest.param(f"› Shutting down...\n{samples.NOTICE}\n", id="shutdown-before-notice"),
        ],
    )
    def test_undecidable_region_counts_as_failure(self, text: str) -> None:
        assert shows_failure_after_interrupt(text)

    @pytest.mark.parametrize("notice_redrawn", [False, True])
    @pytest.mark.parametrize("shape", samples.SHAPES)
    @pytest.mark.parametrize(
        "failure",
        [
            "■ Connection lost",
            "⚠ Selected model is at capacity.",
            "invalid token",
            "error: connection reset by peer",
            "ERROR: app server connection lost",
            "TypeError: x is not a function",
            "fatal: unable to access the remote",
            "panic: runtime error",
            "thread 'main' panicked at src/main.rs:1:1",
        ],
    )
    def test_failure_mark_joined_to_the_screen(
        self, failure: str, shape: str, notice_redrawn: bool
    ) -> None:
        redraw = samples.NOTICE if notice_redrawn else ""
        text = samples.SHAPES[shape](before_shutdown=f"{failure} {redraw}")
        assert shows_failure_after_interrupt(text)

    @pytest.mark.parametrize("notice_redrawn", [False, True])
    @pytest.mark.parametrize("shape", samples.SHAPES)
    @pytest.mark.parametrize(
        "line", [_PLAIN, f"  {_PLAIN}", f"• {_PLAIN}", "the terminal was closed by the host"]
    )
    def test_separate_line_without_failure_mark(
        self, line: str, shape: str, notice_redrawn: bool
    ) -> None:
        redraw = samples.NOTICE if notice_redrawn else ""
        text = samples.SHAPES[shape](before_shutdown=f"\r\n{line}\r\n{redraw}")
        assert shows_failure_after_interrupt(text)

    @pytest.mark.parametrize("shape", samples.SHAPES)
    @pytest.mark.parametrize("line", [*samples.FAILURES.values(), "ERROR: x", "invalid token"])
    def test_failure_between_shutdown_and_resume_hint(self, line: str, shape: str) -> None:
        text = samples.SHAPES[shape](before_hint=f"\r\n{line}\r\n")
        assert shows_failure_after_interrupt(text)

    @pytest.mark.parametrize("shape", samples.SHAPES)
    @pytest.mark.parametrize(
        "failure", ["■ Connection lost", "ERROR: x", "Selected model is at capacity", "401"]
    )
    def test_failure_mark_joined_to_the_exit_screen(self, failure: str, shape: str) -> None:
        text = samples.SHAPES[shape]().replace("Shutting down...", f"Shutting down... {failure} ")
        assert shows_failure_after_interrupt(text)

    @pytest.mark.parametrize(
        "screen",
        [
            pytest.param("■ Conversation interrupted\n\n", id="blank-ends-notice"),
            pytest.param("■ Conversation interrupted\n› \n", id="input-box-ends-notice"),
            pytest.param(f"{samples.NOTICE}\n", id="notice-text-ends"),
            pytest.param(f"{samples.OLD_NOTICE}\n", id="old-notice-text-ends"),
        ],
    )
    def test_line_after_the_wrapped_notice_is_not_part_of_it(self, screen: str) -> None:
        exit_screen = f"› Shutting down...\ncodex resume {_CODEX_SESSION}\n"
        assert not shows_failure_after_interrupt(f"{screen}{exit_screen}")
        assert shows_failure_after_interrupt(f"{screen}{_PLAIN}\n{exit_screen}")

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param(
                samples.failure_after_blank(_PLAIN, before=samples.QUOTED_FAILURE), id="no-redraw"
            ),
            pytest.param(
                samples.notice_redrawn_after(_PLAIN, before=samples.QUOTED_FAILURE),
                id="notice-redrawn",
            ),
            pytest.param(
                samples.notice_redrawn_after(f"  {_PLAIN}", before=samples.QUOTED_FAILURE),
                id="indented",
            ),
            pytest.param(
                samples.failure_after_blank(
                    f"{_PLAIN}{samples.NOTICE}", before=samples.QUOTED_FAILURE
                ),
                id="joined-to-notice",
            ),
            pytest.param(
                samples.notice_redrawn_after(
                    f"{_PLAIN}\n{samples.history_redraw()}", before=samples.QUOTED_FAILURE
                ),
                id="history-redrawn",
            ),
            pytest.param(
                samples.notice_redrawn_after(
                    f"{_PLAIN}{samples.history_redraw()}", before=samples.QUOTED_FAILURE
                ),
                id="joined-to-history",
            ),
            pytest.param(
                samples.notice_redrawn_after(
                    f"{samples.history_redraw()}{_PLAIN}", before=samples.QUOTED_FAILURE
                ),
                id="inside-history",
            ),
        ],
    )
    def test_failure_already_quoted_before_the_interrupt(self, text: str) -> None:
        """中断の前に引用された文でも、独立した行でもう一度出れば障害とする。"""
        assert shows_failure_after_interrupt(text)


@pytest.mark.small
class TestCodexExitSessionId:
    """Issue #770: 終了案内から attempt の session を知る。"""

    @pytest.mark.parametrize("shape", samples.SHAPES)
    def test_reads_uuid_after_the_last_shutdown(self, shape: str) -> None:
        text = f"codex resume {samples.OTHER_SESSION_ID}\n" + samples.SHAPES[shape]()
        assert _codex_exit_session_id(text) == samples.SESSION_ID

    def test_first_uuid_wins_over_the_session_title(self) -> None:
        text = samples.codex_0180() + f"select codex resume {samples.OTHER_SESSION_ID}.\n"
        assert _codex_exit_session_id(text) == samples.SESSION_ID

    @pytest.mark.parametrize(
        "text",
        [
            f"To continue this session, run: codex resume {samples.SESSION_ID}\n",
            f"codex resume {samples.SESSION_ID}\n› Shutting down...\nToken usage: total=1\n",
        ],
    )
    def test_no_shutdown_or_no_hint_is_unknown(self, text: str) -> None:
        assert _codex_exit_session_id(text) is None


@pytest.mark.small
class TestLastTurnWasInterrupted:
    """Issue #770: rollout の最後のターンイベントで中断を決める。"""

    @pytest.mark.parametrize(
        ("records", "expected"),
        [
            ([samples.TURN_ABORTED], True),
            ([samples.TURN_ABORTED, samples.ITEM_COMPLETED, samples.RESPONSE_ITEM], True),
            ([samples.event("turn_aborted", reason="interrupted", error=None)], True),
            ([samples.event("turn_aborted", reason="replaced")], False),
            ([samples.event("turn_aborted")], False),
            ([samples.event("turn_aborted", reason="interrupted", error={"message": "x"})], False),
            ([samples.TURN_ABORTED, samples.event("task_started")], False),
            ([samples.TURN_ABORTED, samples.event("turn_started")], False),
            ([samples.TURN_ABORTED, samples.event("task_complete")], False),
            ([samples.TURN_ABORTED, samples.event("turn_complete")], False),
            ([samples.ITEM_COMPLETED], None),
        ],
    )
    def test_last_turn_event_decides(
        self, records: list[dict[str, object]], expected: bool | None
    ) -> None:
        rollout = samples.rollout_text(samples.TASK_STARTED, *records)
        if expected is None:
            rollout = samples.rollout_text(*records)
        assert _last_turn_was_interrupted(rollout.encode()) is expected

    @pytest.mark.parametrize(
        "last_line",
        [
            b'{"type":"event_msg","payload":{"type":"task_sta',
            b'{"type":"event_msg","payload":{"type":"task_\xfftarted"}}',
            b'{"type":"event_\xffmsg","payload":{"type":"task_started"}}',
            b'{"type":"event_msg"}',
            b'{"type":"event_msg","payload":{"type":1}}',
            b'{"payload":{}}',
            b"[]",
        ],
    )
    def test_malformed_line_after_the_turn_event_is_unknown(self, last_line: bytes) -> None:
        rollout = samples.rollout_text(samples.TURN_ABORTED).encode() + last_line
        assert _last_turn_was_interrupted(rollout) is None

    def test_unicode_line_separator_does_not_split_a_record(self) -> None:
        item = samples.event("item_completed", text="first\u2028second\u0085third")
        rollout = samples.rollout_text(samples.TURN_ABORTED, item)
        assert "\u2028" in rollout
        assert _last_turn_was_interrupted(rollout.encode()) is True


@pytest.mark.medium
class TestCodexRolloutInterruptOutcome:
    """Issue #770: 当該 attempt の rollout を 1 件に決め、決まらなければ不明とする。"""

    @pytest.fixture
    def codex_home(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        home = tmp_path / "codex-home"
        monkeypatch.setenv("CODEX_HOME", str(home))
        (tmp_path / "prompt.txt").write_text("do work", encoding="utf-8")
        return home

    def _outcome(self, tmp_path: Path) -> bool | None:
        return codex_rollout_interrupt_outcome(
            samples.codex_0180(),
            prompt_path=tmp_path / "prompt.txt",
            verdict_path=tmp_path / "verdict.yaml",
        )

    @pytest.mark.parametrize("marker", ["prompt.txt", "verdict.yaml"])
    def test_matching_rollout_decides(self, tmp_path: Path, codex_home: Path, marker: str) -> None:
        text = samples.rollout_text(samples.TURN_ABORTED, marker=str(tmp_path / marker))
        samples.write_rollout(codex_home, text)
        assert self._outcome(tmp_path) is True

    def test_other_rollout_with_the_attempt_path_is_ignored(
        self, tmp_path: Path, codex_home: Path
    ) -> None:
        marker = str(tmp_path / "prompt.txt")
        samples.write_rollout(codex_home, samples.rollout_text(samples.TURN_ABORTED, marker=marker))
        samples.write_rollout(
            codex_home,
            samples.rollout_text(samples.TASK_STARTED, marker=marker),
            session_id=samples.OTHER_SESSION_ID,
        )
        assert self._outcome(tmp_path) is True

    def test_no_rollout_is_unknown(self, tmp_path: Path, codex_home: Path) -> None:
        assert self._outcome(tmp_path) is None
        (codex_home / "sessions").mkdir(parents=True)
        assert self._outcome(tmp_path) is None

    def test_two_rollouts_with_the_same_uuid_are_unknown(
        self, tmp_path: Path, codex_home: Path
    ) -> None:
        text = samples.rollout_text(samples.TURN_ABORTED, marker=str(tmp_path / "prompt.txt"))
        samples.write_rollout(codex_home, text)
        samples.write_rollout(codex_home, text, day="2026/12/24")
        assert self._outcome(tmp_path) is None

    def test_rollout_older_than_the_prompt_is_unknown(
        self, tmp_path: Path, codex_home: Path
    ) -> None:
        text = samples.rollout_text(samples.TURN_ABORTED, marker=str(tmp_path / "prompt.txt"))
        prompt_mtime = (tmp_path / "prompt.txt").stat().st_mtime
        samples.write_rollout(codex_home, text, mtime=prompt_mtime - 10)
        assert self._outcome(tmp_path) is None

    def test_rollout_without_the_attempt_path_is_unknown(
        self, tmp_path: Path, codex_home: Path
    ) -> None:
        text = samples.rollout_text(samples.TURN_ABORTED, marker="/elsewhere/prompt.txt")
        samples.write_rollout(codex_home, text)
        assert self._outcome(tmp_path) is None

    def test_read_error_is_unknown(
        self, tmp_path: Path, codex_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        text = samples.rollout_text(samples.TURN_ABORTED, marker=str(tmp_path / "prompt.txt"))
        samples.write_rollout(codex_home, text)

        def deny(self: Path) -> bytes:
            raise PermissionError(13, "Permission denied", str(self))

        monkeypatch.setattr(Path, "read_bytes", deny)
        assert self._outcome(tmp_path) is None
