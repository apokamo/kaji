"""Tests for the Herdr interactive-terminal backend (Issue #396)."""

from __future__ import annotations

import json
import logging
import os
import shlex
import stat
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import cast
from unittest.mock import MagicMock, patch

import pytest

from kaji_harness.cli import is_transient_error_text
from kaji_harness.errors import (
    AgentPaneInterruptedError,
    CLIExecutionError,
    CLINotFoundError,
    HerdrSessionRequiredError,
    SessionResolution,
    StepTimeoutError,
)
from kaji_harness.fsio import atomic_publish_new
from kaji_harness.interactive_terminal_herdr import (
    HerdrManagedPane,
    HerdrPaneLaunch,
    _agent_was_interrupted,
    _AttemptDeadlineReachedError,
    _build_herdr_marker_argv,
    _build_herdr_split_argv,
    _build_recorded_command,
    _classify_herdr_process_liveness,
    _close_owned_herdr_pane,
    _get_herdr_process_info,
    _herdr_launcher_started_path,
    _is_herdr_pane_not_found,
    _launch_herdr_pane,
    _list_managed_herdr_panes,
    _mark_herdr_pane,
    _materialize_herdr_launcher,
    _origin_pane_relation,
    _parse_herdr_version,
    _parse_proc_stat_ppid,
    _preflight_herdr,
    _process_ancestor_pids,
    _recorded_exit_detail,
    _recorder_path,
    _resolve_herdr,
    _resolve_herdr_origin,
    _run_herdr,
    _run_herdr_json,
    _run_herdr_pane_command,
    _select_herdr_launch_placement,
    _stale_origin_pane_message,
    _wait_for_herdr_launcher_start,
    _write_herdr_metadata,
    execute_interactive_terminal_herdr,
)
from kaji_harness.models import CLIResult, Step
from kaji_harness.recovery.gates import is_sensitive_failure_text
from tests import codex_interrupt_samples as samples


@pytest.mark.small
class TestHerdrPreflight:
    """Herdr backend fails before pane operations when prerequisites are absent."""

    def test_requires_installed_herdr(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HERDR_BIN_PATH", raising=False)
        with patch("kaji_harness.interactive_terminal_herdr.shutil.which", return_value=None):
            with pytest.raises(CLINotFoundError, match="CLI 'herdr' not found") as exc_info:
                _resolve_herdr()
        assert "tmux" not in str(exc_info.value)
        assert "headless" in str(exc_info.value)

    def test_prefers_executable_herdr_bin_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        configured = tmp_path / "herdr-custom"
        configured.write_text("#!/bin/sh\n", encoding="utf-8")
        configured.chmod(0o755)
        monkeypatch.setenv("HERDR_BIN_PATH", str(configured))

        with patch("kaji_harness.interactive_terminal_herdr.shutil.which") as which:
            assert _resolve_herdr() == str(configured)

        which.assert_not_called()

    def test_requires_herdr_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("HERDR_ENV", raising=False)
        monkeypatch.setenv("HERDR_PANE_ID", "w1:p1")
        with pytest.raises(HerdrSessionRequiredError, match="inside Herdr") as exc_info:
            _resolve_herdr_origin()
        assert "tmux" not in str(exc_info.value)
        assert "Run kaji inside a Herdr pane" in str(exc_info.value)
        assert 'agent_runner = "headless"' in str(exc_info.value)

    def test_requires_explicit_origin_pane(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HERDR_ENV", "1")
        monkeypatch.delenv("HERDR_PANE_ID", raising=False)
        with pytest.raises(HerdrSessionRequiredError, match="HERDR_PANE_ID") as exc_info:
            _resolve_herdr_origin()
        assert "tmux" not in str(exc_info.value)
        assert 'agent_runner = "headless"' in str(exc_info.value)

    def test_preflight_checks_caller_context_before_binary(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("HERDR_ENV", raising=False)
        monkeypatch.delenv("HERDR_PANE_ID", raising=False)
        with (
            patch("kaji_harness.interactive_terminal_herdr._resolve_herdr") as resolve,
            pytest.raises(HerdrSessionRequiredError, match="inside Herdr"),
        ):
            _preflight_herdr()

        resolve.assert_not_called()

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("herdr 0.8.2", (0, 8, 2)),
            ("herdr 1.2.3 stable", (1, 2, 3)),
            ("herdr 0.9.0-beta.1", (0, 9, 0)),
        ],
    )
    def test_parse_version(self, text: str, expected: tuple[int, int, int]) -> None:
        assert _parse_herdr_version(text) == expected

    def test_preflight_checks_status_and_exact_current_pane(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("HERDR_ENV", "1")
        monkeypatch.setenv("HERDR_PANE_ID", "w1:p1")
        monkeypatch.delenv("HERDR_BIN_PATH", raising=False)
        responses = [
            subprocess.CompletedProcess(["herdr"], 0, stdout="herdr 0.8.2\n", stderr=""),
            subprocess.CompletedProcess(["herdr"], 0, stdout="server compatible\n", stderr=""),
            subprocess.CompletedProcess(
                ["herdr"],
                0,
                stdout=json.dumps(
                    {
                        "result": {
                            "type": "pane_current",
                            "pane": {"pane_id": "w1:p1"},
                        }
                    }
                ),
                stderr="",
            ),
            # Issue #659: 照合の後に起動元 pane の配下判定のため process-info を 1 回呼ぶ。
            subprocess.CompletedProcess(
                ["herdr"],
                0,
                stdout=json.dumps(
                    {
                        "result": {
                            "type": "pane_process_info",
                            "process_info": {"pane_id": "w1:p1", "shell_pid": 4242},
                        }
                    }
                ),
                stderr="",
            ),
        ]
        with (
            patch("kaji_harness.interactive_terminal_herdr.shutil.which", return_value="/herdr"),
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                side_effect=responses,
            ) as run,
            patch(
                "kaji_harness.interactive_terminal_herdr._proc_root_available", return_value=False
            ),
        ):
            assert _preflight_herdr() == ("/herdr", "w1:p1", "herdr 0.8.2")

        assert [call.args[0] for call in run.call_args_list] == [
            ["/herdr", "--version"],
            ["/herdr", "status"],
            ["/herdr", "pane", "current", "--current"],
            ["/herdr", "pane", "process-info", "--pane", "w1:p1"],
        ]


@pytest.mark.small
class TestHerdrCommandContract:
    """Command builders use explicit pane IDs and argv tokens."""

    def test_split_argv_preserves_cwd_focus_and_caller_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "/experiment/fake-bin:/usr/bin")
        assert _build_herdr_split_argv(
            "/usr/bin/herdr",
            split_target_pane="w1:p4",
            direction="down",
            workdir=tmp_path,
        ) == [
            "/usr/bin/herdr",
            "pane",
            "split",
            "w1:p4",
            "--direction",
            "down",
            "--ratio",
            "0.5",
            "--cwd",
            str(tmp_path),
            "--no-focus",
            "--env",
            "PATH=/experiment/fake-bin:/usr/bin",
        ]

    def test_marker_argv_contains_durable_ownership_tokens(self) -> None:
        argv = _build_herdr_marker_argv(
            "/usr/bin/herdr",
            pane_id="w1:p2",
            origin_pane="w1:p1",
            run_id="run-123",
            step_id="design",
        )
        assert argv == [
            "/usr/bin/herdr",
            "pane",
            "report-metadata",
            "w1:p2",
            "--source",
            "kaji",
            "--token",
            "kaji_origin=w1:p1",
            "--token",
            "kaji_run=run-123",
            "--token",
            "kaji_step=design",
        ]
        assert "--ttl-ms" not in argv

    def test_launcher_moves_long_payload_out_of_pane_command(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "/a/very/long/path:" + "x" * 1200)
        launcher_path = tmp_path / "attempt with spaces" / "herdr-launcher.sh"
        wrapper_command = "/wrapper codex '/prompt with spaces' /verdict /work '' '' '' '' auto"

        pane_command = _materialize_herdr_launcher(launcher_path, wrapper_command)

        launcher = launcher_path.read_text(encoding="utf-8")
        assert launcher.startswith("#!/bin/sh\nset -eu\n(umask 077; printf ")
        assert "herdr-launcher-started.tmp" in launcher
        assert "herdr-launcher-started" in launcher
        assert launcher.index("herdr-launcher-started") < launcher.index("exec env ")
        assert "PATH=/a/very/long/path:" in launcher
        assert wrapper_command in launcher
        assert pane_command == shlex.quote(str(launcher_path))
        assert not pane_command.startswith("exec ")
        assert "PATH=" not in pane_command
        assert "/prompt" not in pane_command
        assert len(pane_command) < 200
        assert stat.S_IMODE(launcher_path.stat().st_mode) == 0o700

    def test_launcher_is_published_atomically(self, tmp_path: Path) -> None:
        launcher_path = tmp_path / "herdr-launcher.sh"

        with patch("kaji_harness.interactive_terminal_herdr.os.replace") as replace:
            _materialize_herdr_launcher(launcher_path, "/wrapper codex")

        temporary_path, published_path = replace.call_args.args
        assert Path(temporary_path).name == "herdr-launcher.sh.tmp"
        assert published_path == launcher_path
        assert stat.S_IMODE(Path(temporary_path).stat().st_mode) == 0o700

    def test_launcher_creation_wraps_filesystem_failure(self, tmp_path: Path) -> None:
        launcher_path = tmp_path / "herdr-launcher.sh"

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr.os.open",
                side_effect=OSError("disk unavailable"),
            ),
            pytest.raises(CLIExecutionError, match="Herdr launcher creation failed") as exc_info,
        ):
            _materialize_herdr_launcher(launcher_path, "/wrapper codex")

        assert "disk unavailable" in exc_info.value.stderr
        assert str(launcher_path) in exc_info.value.stderr

    def test_launcher_cleanup_failure_does_not_replace_creation_error(self, tmp_path: Path) -> None:
        launcher_path = tmp_path / "herdr-launcher.sh"

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr.os.replace",
                side_effect=OSError("publish failed"),
            ),
            patch.object(Path, "unlink", side_effect=OSError("cleanup failed")) as unlink,
            pytest.raises(CLIExecutionError, match="Herdr launcher creation failed") as exc_info,
        ):
            _materialize_herdr_launcher(launcher_path, "/wrapper codex")

        # str(exc) is truncated to 200 chars, so inspect stderr / __cause__ instead of the message.
        unlink.assert_called_once()
        assert "publish failed" in exc_info.value.stderr
        assert "cleanup failed" not in exc_info.value.stderr
        assert isinstance(exc_info.value.__cause__, OSError)
        assert str(exc_info.value.__cause__) == "publish failed"

    def test_launcher_start_wait_ignores_shell_only_until_marker(self, tmp_path: Path) -> None:
        started_path = tmp_path / "herdr-launcher-started"
        polls = 0

        def create_marker(*args: object, **kwargs: object) -> None:
            nonlocal polls
            polls += 1
            if polls == 3:
                started_path.write_text("123\n", encoding="utf-8")

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
            ) as process_info,
            patch("kaji_harness.interactive_terminal_herdr.time.monotonic", return_value=0.0),
            patch("kaji_harness.interactive_terminal_herdr.time.sleep", side_effect=create_marker),
        ):
            _wait_for_herdr_launcher_start("/usr/bin/herdr", "w1:p2", started_path)

        assert polls == 3
        process_info.assert_not_called()

    def test_launcher_start_timeout_reports_last_process_state(self, tmp_path: Path) -> None:
        started_path = tmp_path / "herdr-launcher-started"
        shell_only = {"shell_pid": 100, "foreground_processes": [{"pid": 100}]}

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
                return_value=shell_only,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0, 11.0],
            ),
            patch("kaji_harness.interactive_terminal_herdr.time.sleep"),
            pytest.raises(CLIExecutionError, match="start confirmation timed out") as exc_info,
        ):
            _wait_for_herdr_launcher_start("/usr/bin/herdr", "w1:p2", started_path)

        assert exc_info.value.returncode == 124
        assert "last process state: confirmed_shell_only" in exc_info.value.stderr
        assert "pane w1:p2" in exc_info.value.stderr

    def test_launcher_start_timeout_survives_process_info_failure(self, tmp_path: Path) -> None:
        started_path = tmp_path / "herdr-launcher-started"

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
                side_effect=CLIExecutionError("herdr", 1, "pane disappeared"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0, 11.0],
            ),
            patch("kaji_harness.interactive_terminal_herdr.time.sleep"),
            pytest.raises(CLIExecutionError, match="start confirmation timed out") as exc_info,
        ):
            _wait_for_herdr_launcher_start("/usr/bin/herdr", "w1:p2", started_path)

        assert exc_info.value.returncode == 124
        assert "last process state: unavailable (pane disappeared)" in exc_info.value.stderr

    def test_marker_accepts_empty_success_then_confirms_exact_tokens(self) -> None:
        completed = subprocess.CompletedProcess(["herdr"], 0, stdout="", stderr="")
        pane = {
            "pane_id": "w1:p2",
            "tokens": {
                "kaji_origin": "w1:p1",
                "kaji_run": "run-123",
                "kaji_step": "design",
            },
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                return_value=completed,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=pane,
            ) as get_pane,
        ):
            _mark_herdr_pane(
                "/usr/bin/herdr",
                "w1:p2",
                origin_pane="w1:p1",
                run_id="run-123",
                step_id="design",
            )

        get_pane.assert_called_once_with("/usr/bin/herdr", "w1:p2")

    def test_marker_rejects_unconfirmed_tokens_after_empty_success(self) -> None:
        completed = subprocess.CompletedProcess(["herdr"], 0, stdout="", stderr="")
        pane = {
            "pane_id": "w1:p2",
            "tokens": {
                "kaji_origin": "w1:p1",
                "kaji_run": "different-run",
                "kaji_step": "design",
            },
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                return_value=completed,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=pane,
            ),
        ):
            with pytest.raises(CLIExecutionError, match="ownership metadata was not confirmed"):
                _mark_herdr_pane(
                    "/usr/bin/herdr",
                    "w1:p2",
                    origin_pane="w1:p1",
                    run_id="run-123",
                    step_id="design",
                )

    def test_marker_preserves_nonzero_failure_and_skips_confirmation(self) -> None:
        completed = subprocess.CompletedProcess(["herdr"], 7, stdout="", stderr="metadata rejected")
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                return_value=completed,
            ),
            patch("kaji_harness.interactive_terminal_herdr._get_herdr_pane") as get_pane,
        ):
            with pytest.raises(CLIExecutionError) as exc_info:
                _mark_herdr_pane(
                    "/usr/bin/herdr",
                    "w1:p2",
                    origin_pane="w1:p1",
                    run_id="run-123",
                    step_id="design",
                )

        assert exc_info.value.returncode == 7
        assert get_pane.call_args_list == []

    def test_marker_accepts_typed_ok_then_confirms_exact_tokens(self) -> None:
        response = json.dumps({"result": {"type": "ok"}})
        completed = subprocess.CompletedProcess(["herdr"], 0, stdout=response, stderr="")
        pane = {
            "pane_id": "w1:p2",
            "tokens": {
                "kaji_origin": "w1:p1",
                "kaji_run": "run-123",
                "kaji_step": "design",
            },
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                return_value=completed,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=pane,
            ),
        ):
            _mark_herdr_pane(
                "/usr/bin/herdr",
                "w1:p2",
                origin_pane="w1:p1",
                run_id="run-123",
                step_id="design",
            )

    def test_json_command_rejects_invalid_json(self) -> None:
        completed = subprocess.CompletedProcess(["herdr"], 0, stdout="not-json", stderr="")
        with patch(
            "kaji_harness.interactive_terminal_herdr.subprocess.run", return_value=completed
        ):
            with pytest.raises(CLIExecutionError, match="invalid JSON"):
                _run_herdr_json("/usr/bin/herdr", ["pane", "list"])

    def test_json_command_rejects_nonzero_exit(self) -> None:
        completed = subprocess.CompletedProcess(["herdr"], 7, stdout="", stderr="bad request")
        with patch(
            "kaji_harness.interactive_terminal_herdr.subprocess.run", return_value=completed
        ):
            with pytest.raises(CLIExecutionError) as exc_info:
                _run_herdr_json("/usr/bin/herdr", ["pane", "list"])
        assert exc_info.value.returncode == 7

    def test_command_timeout_is_wrapped_as_cli_execution_error(self) -> None:
        with patch(
            "kaji_harness.interactive_terminal_herdr.subprocess.run",
            side_effect=subprocess.TimeoutExpired(["herdr", "pane", "list"], 10),
        ):
            with pytest.raises(CLIExecutionError, match="timed out"):
                _run_herdr("/usr/bin/herdr", ["pane", "list"])

    def test_json_command_validates_typed_result_envelope(self) -> None:
        completed = subprocess.CompletedProcess(
            ["herdr"], 0, stdout=json.dumps({"result": {"panes": []}}), stderr=""
        )
        with patch(
            "kaji_harness.interactive_terminal_herdr.subprocess.run", return_value=completed
        ):
            with pytest.raises(CLIExecutionError, match="invalid JSON response"):
                _run_herdr_json("/usr/bin/herdr", ["pane", "list"])

    @pytest.mark.parametrize("stdout", ["", json.dumps({"result": {"type": "ok"}})])
    def test_pane_run_accepts_empty_or_typed_ok_success(
        self, tmp_path: Path, stdout: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "/experiment/fake-bin:/usr/bin")
        completed = subprocess.CompletedProcess(["herdr"], 0, stdout=stdout, stderr="")
        with patch(
            "kaji_harness.interactive_terminal_herdr.subprocess.run", return_value=completed
        ) as run:
            _run_herdr_pane_command(
                "/usr/bin/herdr",
                "w1:p2",
                "kaji run workflow.yaml 396",
                workdir=tmp_path,
            )

        assert run.call_args.args[0] == [
            "/usr/bin/herdr",
            "pane",
            "run",
            "w1:p2",
            "kaji run workflow.yaml 396",
        ]
        assert run.call_args.kwargs["cwd"] == tmp_path

    def test_pane_run_preserves_nonzero_failure(self, tmp_path: Path) -> None:
        completed = subprocess.CompletedProcess(["herdr"], 7, stdout="", stderr="run rejected")
        with patch(
            "kaji_harness.interactive_terminal_herdr.subprocess.run", return_value=completed
        ):
            with pytest.raises(CLIExecutionError) as exc_info:
                _run_herdr_pane_command(
                    "/usr/bin/herdr",
                    "w1:p2",
                    "kaji run workflow.yaml 396",
                    workdir=tmp_path,
                )

        assert exc_info.value.returncode == 7

    @pytest.mark.parametrize(
        "stdout",
        [
            "not-json",
            json.dumps([]),
            json.dumps({"result": {"type": "pane_info"}}),
        ],
    )
    def test_pane_run_rejects_malformed_or_non_ok_response(
        self, tmp_path: Path, stdout: str
    ) -> None:
        completed = subprocess.CompletedProcess(["herdr"], 0, stdout=stdout, stderr="")
        with patch(
            "kaji_harness.interactive_terminal_herdr.subprocess.run", return_value=completed
        ):
            with pytest.raises(CLIExecutionError):
                _run_herdr_pane_command(
                    "/usr/bin/herdr",
                    "w1:p2",
                    "kaji run workflow.yaml 396",
                    workdir=tmp_path,
                )

    @pytest.mark.parametrize("stdout", ["", json.dumps({"result": {"type": "ok"}})])
    def test_close_accepts_success_and_confirms_target_absent(self, stdout: str) -> None:
        owned_pane = {
            "pane_id": "w1:p2",
            "workspace_id": "w1",
            "tokens": {"kaji_origin": "w1:p1", "kaji_run": "run-123"},
        }
        close_completed = subprocess.CompletedProcess(["herdr"], 0, stdout=stdout, stderr="")
        list_completed = subprocess.CompletedProcess(
            ["herdr"],
            0,
            stdout=json.dumps(
                {
                    "result": {
                        "type": "pane_list",
                        "panes": [
                            {"pane_id": "w1:p1"},
                            {"pane_id": "w1:p9"},
                        ],
                    }
                }
            ),
            stderr="",
        )
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=owned_pane,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                side_effect=[close_completed, list_completed],
            ) as run,
        ):
            closed = _close_owned_herdr_pane(
                "/usr/bin/herdr",
                "w1:p2",
                origin_pane="w1:p1",
                run_id="run-123",
            )

        assert closed is True
        assert [call.args[0] for call in run.call_args_list] == [
            ["/usr/bin/herdr", "pane", "close", "w1:p2"],
            ["/usr/bin/herdr", "pane", "list", "--workspace", "w1"],
        ]

    def test_close_preserves_nonzero_failure(self) -> None:
        owned_pane = {
            "pane_id": "w1:p2",
            "workspace_id": "w1",
            "tokens": {"kaji_origin": "w1:p1", "kaji_run": "run-123"},
        }
        completed = subprocess.CompletedProcess(["herdr"], 7, stdout="", stderr="close rejected")
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=owned_pane,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                return_value=completed,
            ),
        ):
            with pytest.raises(CLIExecutionError) as exc_info:
                _close_owned_herdr_pane(
                    "/usr/bin/herdr",
                    "w1:p2",
                    origin_pane="w1:p1",
                    run_id="run-123",
                )

        assert exc_info.value.returncode == 7

    @pytest.mark.parametrize(
        "stdout",
        [
            "not-json",
            json.dumps([]),
            json.dumps({"result": {"type": "pane_info"}}),
        ],
    )
    def test_close_rejects_malformed_or_non_ok_response(self, stdout: str) -> None:
        owned_pane = {
            "pane_id": "w1:p2",
            "workspace_id": "w1",
            "tokens": {"kaji_origin": "w1:p1", "kaji_run": "run-123"},
        }
        completed = subprocess.CompletedProcess(["herdr"], 0, stdout=stdout, stderr="")
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=owned_pane,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                return_value=completed,
            ),
        ):
            with pytest.raises(CLIExecutionError):
                _close_owned_herdr_pane(
                    "/usr/bin/herdr",
                    "w1:p2",
                    origin_pane="w1:p1",
                    run_id="run-123",
                )

    def test_close_rejects_unconfirmed_removal_without_targeting_other_panes(self) -> None:
        owned_pane = {
            "pane_id": "w1:p2",
            "workspace_id": "w1",
            "tokens": {"kaji_origin": "w1:p1", "kaji_run": "run-123"},
        }
        close_completed = subprocess.CompletedProcess(["herdr"], 0, stdout="", stderr="")
        list_completed = subprocess.CompletedProcess(
            ["herdr"],
            0,
            stdout=json.dumps(
                {
                    "result": {
                        "type": "pane_list",
                        "panes": [
                            {"pane_id": "w1:p1"},
                            {"pane_id": "w1:p2"},
                            {"pane_id": "w1:p9"},
                        ],
                    }
                }
            ),
            stderr="",
        )
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=owned_pane,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.subprocess.run",
                side_effect=[close_completed, list_completed],
            ) as run,
        ):
            with pytest.raises(CLIExecutionError, match="close was not confirmed"):
                _close_owned_herdr_pane(
                    "/usr/bin/herdr",
                    "w1:p2",
                    origin_pane="w1:p1",
                    run_id="run-123",
                )

        assert [call.args[0] for call in run.call_args_list] == [
            ["/usr/bin/herdr", "pane", "close", "w1:p2"],
            ["/usr/bin/herdr", "pane", "list", "--workspace", "w1"],
        ]

    def test_first_pane_splits_origin_to_right(self) -> None:
        placement = _select_herdr_launch_placement([])
        assert placement == (None, "right")

    def test_existing_right_column_splits_bottom_pane_down(self) -> None:
        panes = [
            HerdrManagedPane("w1:p2", y=0, run_id="old"),
            HerdrManagedPane("w1:p3", y=20, run_id="new"),
        ]
        placement = _select_herdr_launch_placement(panes[-1:])
        assert placement == ("w1:p3", "down")

    def test_managed_panes_are_scoped_to_origin_workspace_and_right_column(self) -> None:
        pane_list = {
            "result": {
                "type": "pane_list",
                "panes": [
                    {
                        "pane_id": "w1:p2",
                        "tokens": {"kaji_origin": "w1:p1", "kaji_run": "right-run"},
                    },
                    {
                        "pane_id": "w1:p3",
                        "tokens": {"kaji_origin": "w1:p1", "kaji_run": "left-run"},
                    },
                ],
            }
        }
        layout = {
            "result": {
                "type": "pane_layout",
                "layout": {
                    "panes": [
                        {"pane_id": "w1:p1", "rect": {"x": 0, "y": 0}},
                        {"pane_id": "w1:p2", "rect": {"x": 60, "y": 20}},
                        {"pane_id": "w1:p3", "rect": {"x": 0, "y": 30}},
                    ]
                },
            }
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value={"pane_id": "w1:p1", "workspace_id": "w1"},
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                side_effect=[pane_list, layout],
            ) as run_json,
        ):
            panes, skipped = _list_managed_herdr_panes("/usr/bin/herdr", "w1:p1")

        assert panes == [HerdrManagedPane("w1:p2", y=20, run_id="right-run")]
        assert skipped == []
        assert run_json.call_args_list[0].args[1] == [
            "pane",
            "list",
            "--workspace",
            "w1",
        ]

    def test_launch_prunes_oldest_owned_pane_and_splits_newest_down(self, tmp_path: Path) -> None:
        panes = [
            HerdrManagedPane("w1:p2", y=0, run_id="old"),
            HerdrManagedPane("w1:p3", y=20, run_id="new"),
        ]
        response = {
            "id": "request-1",
            "result": {"type": "pane_info", "pane": {"pane_id": "w1:p4"}},
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._list_managed_herdr_panes",
                return_value=(panes, []),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=True,
            ) as close,
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                return_value=response,
            ) as run_json,
        ):
            launch = _launch_herdr_pane("/usr/bin/herdr", "w1:p1", workdir=tmp_path)

        close.assert_called_once_with("/usr/bin/herdr", "w1:p2", origin_pane="w1:p1", run_id="old")
        assert run_json.call_args.args[1][:6] == [
            "pane",
            "split",
            "w1:p3",
            "--direction",
            "down",
            "--ratio",
        ]
        assert launch.panes_before == ["w1:p2", "w1:p3"]
        assert launch.panes_pruned == ["w1:p2"]
        assert launch.panes_skipped == []

    def test_launch_skips_prune_candidate_when_ownership_changes(self, tmp_path: Path) -> None:
        panes = [
            HerdrManagedPane("w1:p2", y=0, run_id="old"),
            HerdrManagedPane("w1:p3", y=20, run_id="new"),
        ]
        response = {
            "result": {"type": "pane_info", "pane": {"pane_id": "w1:p4"}},
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._list_managed_herdr_panes",
                return_value=(panes, []),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=False,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                return_value=response,
            ),
        ):
            launch = _launch_herdr_pane("/usr/bin/herdr", "w1:p1", workdir=tmp_path)

        assert launch.panes_pruned == []
        assert launch.panes_skipped == ["w1:p2"]

    @pytest.mark.parametrize("pane_id", [None, "", "w1:p1"])
    def test_launch_rejects_missing_empty_or_origin_split_pane_id(
        self, tmp_path: Path, pane_id: object
    ) -> None:
        response = {
            "result": {"type": "pane_info", "pane": {"pane_id": pane_id}},
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._list_managed_herdr_panes",
                return_value=([], []),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                return_value=response,
            ),
            pytest.raises(CLIExecutionError, match="omitted a pane ID|invalid pane ID"),
        ):
            _launch_herdr_pane("/usr/bin/herdr", "w1:p1", workdir=tmp_path)

    @pytest.mark.parametrize("workspace_id", [None, ""])
    def test_managed_pane_listing_rejects_missing_or_empty_workspace(
        self, workspace_id: object
    ) -> None:
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value={"pane_id": "w1:p1", "workspace_id": workspace_id},
            ),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_json") as run_json,
            pytest.raises(CLIExecutionError, match="omitted its workspace ID"),
        ):
            _list_managed_herdr_panes("/usr/bin/herdr", "w1:p1")

        run_json.assert_not_called()

    @pytest.mark.parametrize("pane_id", [None, ""])
    def test_managed_pane_listing_ignores_missing_or_empty_pane_id(self, pane_id: object) -> None:
        pane_list = {
            "result": {
                "type": "pane_list",
                "panes": [
                    {
                        "pane_id": pane_id,
                        "tokens": {"kaji_origin": "w1:p1", "kaji_run": "run-1"},
                    }
                ],
            }
        }
        layout = {
            "result": {
                "type": "pane_layout",
                "layout": {
                    "panes": [
                        {"pane_id": "w1:p1", "rect": {"x": 0, "y": 0}},
                    ]
                },
            }
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value={"pane_id": "w1:p1", "workspace_id": "w1"},
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                side_effect=[pane_list, layout],
            ),
        ):
            panes, skipped = _list_managed_herdr_panes("/usr/bin/herdr", "w1:p1")

        assert panes == []
        assert skipped == []

    @pytest.mark.parametrize("run_token", [None, ""])
    def test_managed_pane_listing_skips_missing_or_empty_run_token(self, run_token: object) -> None:
        pane_list = {
            "result": {
                "type": "pane_list",
                "panes": [
                    {
                        "pane_id": "w1:p2",
                        "tokens": {"kaji_origin": "w1:p1", "kaji_run": run_token},
                    }
                ],
            }
        }
        layout = {
            "result": {
                "type": "pane_layout",
                "layout": {
                    "panes": [
                        {"pane_id": "w1:p1", "rect": {"x": 0, "y": 0}},
                        {"pane_id": "w1:p2", "rect": {"x": 60, "y": 20}},
                    ]
                },
            }
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value={"pane_id": "w1:p1", "workspace_id": "w1"},
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                side_effect=[pane_list, layout],
            ),
        ):
            panes, skipped = _list_managed_herdr_panes("/usr/bin/herdr", "w1:p1")

        assert panes == []
        assert skipped == ["w1:p2"]

    def test_managed_pane_listing_skips_owned_pane_missing_from_layout(self) -> None:
        pane_list = {
            "result": {
                "type": "pane_list",
                "panes": [
                    {
                        "pane_id": "w1:p2",
                        "tokens": {"kaji_origin": "w1:p1", "kaji_run": "run-1"},
                    }
                ],
            }
        }
        layout = {
            "result": {
                "type": "pane_layout",
                "layout": {
                    "panes": [
                        {"pane_id": "w1:p1", "rect": {"x": 0, "y": 0}},
                    ]
                },
            }
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value={"pane_id": "w1:p1", "workspace_id": "w1"},
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                side_effect=[pane_list, layout],
            ),
        ):
            panes, skipped = _list_managed_herdr_panes("/usr/bin/herdr", "w1:p1")

        assert panes == []
        assert skipped == ["w1:p2"]

    @pytest.mark.parametrize("panes", [None, {}])
    def test_managed_pane_listing_rejects_malformed_pane_list(self, panes: object) -> None:
        pane_list = {"result": {"type": "pane_list", "panes": panes}}
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value={"pane_id": "w1:p1", "workspace_id": "w1"},
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                return_value=pane_list,
            ),
            pytest.raises(CLIExecutionError, match="pane_list omitted panes"),
        ):
            _list_managed_herdr_panes("/usr/bin/herdr", "w1:p1")

    @pytest.mark.parametrize("layout", [None, {}, {"panes": None}])
    def test_managed_pane_listing_rejects_malformed_layout(self, layout: object) -> None:
        pane_list = {"result": {"type": "pane_list", "panes": []}}
        pane_layout = {"result": {"type": "pane_layout", "layout": layout}}
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value={"pane_id": "w1:p1", "workspace_id": "w1"},
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_json",
                side_effect=[pane_list, pane_layout],
            ),
            pytest.raises(CLIExecutionError, match="pane_layout omitted panes"),
        ):
            _list_managed_herdr_panes("/usr/bin/herdr", "w1:p1")

    @pytest.mark.parametrize(
        ("pane_id", "origin_pane", "run_id"),
        [("w1:p2", "w1:p1", ""), ("w1:p2", "", "run-1"), ("", "w1:p1", "run-1")],
    )
    def test_close_refuses_empty_ownership_authority(
        self, pane_id: str, origin_pane: str, run_id: str
    ) -> None:
        with patch("kaji_harness.interactive_terminal_herdr._get_herdr_pane") as get_pane:
            closed = _close_owned_herdr_pane(
                "/usr/bin/herdr",
                pane_id,
                origin_pane=origin_pane,
                run_id=run_id,
            )

        assert closed is False
        get_pane.assert_not_called()

    def test_close_refuses_changed_ownership(self) -> None:
        pane = {
            "pane_id": "w1:p2",
            "tokens": {"kaji_origin": "w1:p1", "kaji_run": "different-run"},
        }
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_pane",
                return_value=pane,
            ),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_json") as run_json,
        ):
            closed = _close_owned_herdr_pane(
                "/usr/bin/herdr",
                "w1:p2",
                origin_pane="w1:p1",
                run_id="expected-run",
            )

        assert closed is False
        run_json.assert_not_called()

    @pytest.mark.parametrize(
        ("process_info", "expected"),
        [
            (
                {
                    "shell_pid": 100,
                    "foreground_processes": [{"pid": 100, "name": "bash"}],
                },
                "confirmed_shell_only",
            ),
            (
                {
                    "shell_pid": 100,
                    "foreground_processes": [{"pid": 200, "name": "claude"}],
                },
                "active",
            ),
            ({}, "unknown"),
            ({"shell_pid": None, "foreground_processes": []}, "unknown"),
            ({"shell_pid": 100, "foreground_processes": None}, "unknown"),
            ({"shell_pid": 100, "foreground_processes": []}, "unknown"),
            ({"shell_pid": 100, "foreground_processes": [{}]}, "unknown"),
            ({"shell_pid": 100, "foreground_processes": [{"pid": "100"}]}, "unknown"),
        ],
    )
    def test_process_info_liveness_classification(
        self, process_info: dict[str, object], expected: str
    ) -> None:
        assert _classify_herdr_process_liveness(process_info) == expected

    @pytest.mark.parametrize("process_info", [None, "invalid", []])
    def test_process_info_rejects_missing_or_malformed_container(
        self, process_info: object
    ) -> None:
        response = {
            "result": {
                "type": "pane_process_info",
                "process_info": process_info,
            }
        }
        with patch(
            "kaji_harness.interactive_terminal_herdr._run_herdr_json",
            return_value=response,
        ):
            with pytest.raises(CLIExecutionError, match="omitted process_info"):
                _get_herdr_process_info("/usr/bin/herdr", "w1:p2")


@pytest.mark.medium
class TestExecuteHerdr:
    """The high-level lifecycle remains artifact-driven and ownership-safe."""

    @pytest.fixture(autouse=True)
    def launcher_started(self) -> Iterator[None]:
        """Keep lifecycle tests focused after bounded launcher confirmation."""
        with patch("kaji_harness.interactive_terminal_herdr._wait_for_herdr_launcher_start"):
            yield

    @pytest.mark.parametrize(
        ("agent", "expected"),
        [("codex", "'$design — run this skill.'"), ("claude", "''")],
    )
    def test_wrapper_command_carries_skill_invocation_for_codex_only(
        self, tmp_path: Path, agent: str, expected: str
    ) -> None:
        """Issue #408: wrapper 第 10 引数は codex のときだけ ``$<skill>`` 行になる。"""
        prompt_path = tmp_path / "prompt.txt"
        verdict_path = tmp_path / "verdict.yaml"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent=agent)

        def run_command(*args: object, **kwargs: object) -> None:
            verdict_path.write_text("status: PASS\nreason: ok\nevidence: ok\n", encoding="utf-8")

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_pane_command",
                side_effect=run_command,
            ),
            patch("kaji_harness.interactive_terminal_herdr._get_herdr_process_info"),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=True,
            ),
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=verdict_path,
                workdir=tmp_path,
                timeout=30,
            )

        launcher = (tmp_path / "herdr-launcher.sh").read_text(encoding="utf-8")
        assert launcher.count(expected) >= 1
        if agent == "claude":
            assert "run this skill." not in launcher

    def test_verdict_recording_metadata_and_owned_cleanup(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        verdict_path = tmp_path / "verdict.yaml"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="claude")

        def run_command(*args: object, **kwargs: object) -> None:
            verdict_path.write_text("status: PASS\nreason: ok\nevidence: ok\n", encoding="utf-8")

        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_bytes(b"\x1b[?1049hinteractive screen\r\n")
        (tmp_path / "terminal.log.state").write_bytes(b"complete".ljust(31) + b"\n")
        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ) as launch,
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane") as mark,
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_pane_command",
                side_effect=run_command,
            ) as run,
            patch("kaji_harness.interactive_terminal_herdr._run_herdr") as run_herdr,
            patch("kaji_harness.interactive_terminal_herdr._get_herdr_process_info"),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=True,
            ) as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.uuid.uuid4",
                return_value="11111111-1111-4111-8111-111111111111",
            ),
        ):
            result = execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=verdict_path,
                workdir=tmp_path,
                timeout=30,
            )

        launch.assert_called_once()
        mark.assert_called_once_with(
            "/usr/bin/herdr",
            "w1:p2",
            origin_pane="w1:p1",
            run_id="11111111-1111-4111-8111-111111111111",
            step_id="design",
            # Issue #532: Claude fresh の起動時 session ID を初回 marker に載せる。
            session_id="11111111-1111-4111-8111-111111111111",
        )
        run.assert_called_once()
        pane_command = run.call_args.args[2]
        launcher_path = tmp_path / "herdr-launcher.sh"
        assert pane_command == str(launcher_path)
        assert launcher_path.read_text(encoding="utf-8").startswith(
            "#!/bin/sh\nset -eu\n(umask 077; printf "
        )
        close.assert_called_once_with(
            "/usr/bin/herdr",
            "w1:p2",
            origin_pane="w1:p1",
            run_id="11111111-1111-4111-8111-111111111111",
        )
        assert result.session_id == "11111111-1111-4111-8111-111111111111"
        assert terminal_log.read_bytes() == b"\x1b[?1049hinteractive screen\r\n"
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert metadata["backend"] == "herdr"
        assert metadata["transcript_kind"] == "raw_pty_recording"
        assert metadata["transcript_available"] is True
        assert metadata["transcript_recorder_state"] == "complete"
        assert metadata["transcript_truncated"] is False
        assert metadata["transcript_revision"] is None
        assert metadata["transcript_bytes"] == len(terminal_log.read_bytes())
        assert "terminal_diagnostic" not in metadata
        assert all(call.args[1][:2] != ["pane", "read"] for call in run_herdr.call_args_list)

    def test_launcher_failure_never_dispatches_and_closes_owned_pane(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        launcher_error = CLIExecutionError(
            "interactive_terminal", 1, "Herdr launcher creation failed"
        )

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch(
                "kaji_harness.interactive_terminal_herdr._materialize_herdr_launcher",
                side_effect=launcher_error,
            ),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command") as run_wrapper,
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=True,
            ) as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.uuid.uuid4",
                return_value="run-123",
            ),
            pytest.raises(CLIExecutionError, match="launcher creation failed") as exc_info,
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=30,
            )

        assert exc_info.value is launcher_error
        run_wrapper.assert_not_called()
        close.assert_called_once_with(
            "/usr/bin/herdr",
            "w1:p2",
            origin_pane="w1:p1",
            run_id="run-123",
        )

    def test_launcher_start_timeout_cleans_up_owned_pane(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        start_error = CLIExecutionError(
            "interactive_terminal", 124, "Herdr launcher start confirmation timed out"
        )

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command") as dispatch,
            patch(
                "kaji_harness.interactive_terminal_herdr._wait_for_herdr_launcher_start",
                side_effect=start_error,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=True,
            ) as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.uuid.uuid4",
                return_value="run-123",
            ),
            pytest.raises(CLIExecutionError, match="start confirmation timed out") as exc_info,
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=30,
            )

        assert exc_info.value is start_error
        dispatch.assert_called_once()
        close.assert_called_once_with(
            "/usr/bin/herdr",
            "w1:p2",
            origin_pane="w1:p1",
            run_id="run-123",
        )

    def test_verdict_result_survives_cleanup_failure(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        verdict_path = tmp_path / "verdict.yaml"
        prompt_path.write_text("do work", encoding="utf-8")
        verdict_path.write_text("status: PASS\nreason: ok\nevidence: ok\n", encoding="utf-8")
        step = Step(id="design", skill="design", agent="claude")
        cleanup_error = CLIExecutionError(
            "interactive_terminal", 1, "Herdr pane close was not confirmed: w1:p2"
        )

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                side_effect=cleanup_error,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.uuid.uuid4",
                side_effect=["run-id", "launch-session-id"],
            ),
        ):
            result = execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=verdict_path,
                workdir=tmp_path,
                timeout=30,
            )

        assert result.session_id == "launch-session-id"
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert "close was not confirmed" in metadata["close_error"]

    def test_pane_run_failure_survives_cleanup_failure(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        run_error = CLIExecutionError("interactive_terminal", 7, "pane run rejected")
        cleanup_error = CLIExecutionError("interactive_terminal", 8, "pane close rejected")

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_pane_command",
                side_effect=run_error,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                side_effect=cleanup_error,
            ),
            pytest.raises(CLIExecutionError, match="pane run rejected") as exc_info,
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=30,
            )

        assert exc_info.value.returncode == 7
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert "pane close rejected" in metadata["close_error"]

    def test_marker_failure_does_not_close_unowned_pane(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        error = CLIExecutionError("interactive_terminal", 1, "metadata rejected")

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane", side_effect=error),
            patch("kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane") as close,
        ):
            with pytest.raises(CLIExecutionError, match="metadata rejected"):
                execute_interactive_terminal_herdr(
                    step=step,
                    prompt_path=prompt_path,
                    verdict_path=tmp_path / "verdict.yaml",
                    workdir=tmp_path,
                    timeout=30,
                )

        assert close.call_args_list == []

    def test_shell_return_before_verdict_fails_early_and_closes_owned_pane(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
        step = Step(id="design", skill="design", agent="codex")
        launch = HerdrPaneLaunch(
            pane_id="w1:p2",
            split_target_pane="w1:p1",
            direction="right",
            panes_before=[],
            panes_pruned=[],
        )
        shell_only = {
            "shell_pid": 100,
            "foreground_processes": [{"pid": 100, "name": "bash"}],
        }

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=launch,
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
                return_value=shell_only,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                side_effect=CLIExecutionError(
                    "interactive_terminal", 1, "Herdr pane close was not confirmed: w1:p2"
                ),
            ) as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0, 2.0, 3.0],
            ),
            patch("kaji_harness.interactive_terminal_herdr.time.sleep"),
        ):
            with pytest.raises(CLIExecutionError, match="returned to its shell") as exc_info:
                execute_interactive_terminal_herdr(
                    step=step,
                    prompt_path=prompt_path,
                    verdict_path=tmp_path / "verdict.yaml",
                    workdir=tmp_path,
                    timeout=30,
                )

        close.assert_called_once()
        assert exc_info.value.session_resolution == SessionResolution(None)
        assert exc_info.value.summary is None
        assert "rendered snapshot" not in exc_info.value.stderr
        assert "transcript may be incomplete (recorder state: unknown)" in exc_info.value.stderr
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert metadata["terminal_diagnostic"]["kind"] == "no_log"
        assert metadata["transcript_available"] is False
        assert metadata["transcript_recorder_state"] == "unknown"
        assert "transcript_truncated" not in metadata
        assert "close was not confirmed" in metadata["close_error"]

    @pytest.mark.parametrize(
        ("state", "flagged"), [("complete", False), ("incomplete ENOSPC", True)]
    )
    def test_shell_return_no_pattern_passes_cause_summary(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str, flagged: bool
    ) -> None:
        """Issue #527: no_pattern の早期終了だけ ``summary`` を渡し、原因行がメッセージに残る。"""
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_bytes(
            b"kaji interactive terminal runner\r\nagent: codex\r\n"
            b"prompt_path: /home/aki/dev/kamo2/.kaji/artifacts/2017/runs/261031204817/"
            b"steps/review-ready/attempt-001/prompt.txt\r\n\r\n"
            b"The agent must read prompt_path and write a pure YAML verdict to verdict_path."
            b"\r\n\r\n"
            b"Error: Missing optional dependency @openai/codex-linux-x64. "
            b"Reinstall Codex: npm install -g @openai/codex@latest\r\n"
            b"    at findCodexExecutable (file:///x/codex.js:108:9)\r\n\r\n"
            b"Node.js v26.10.0\r\n"
        )
        _write_state(terminal_log, state)
        monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
        step = Step(id="review-ready", skill="review-ready", agent="codex")
        launch = HerdrPaneLaunch(
            pane_id="w1:p2",
            split_target_pane="w1:p1",
            direction="right",
            panes_before=[],
            panes_pruned=[],
        )
        shell_only = {
            "shell_pid": 100,
            "foreground_processes": [{"pid": 100, "name": "bash"}],
        }

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=launch,
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
                return_value=shell_only,
            ),
            patch("kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane"),
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0, 2.0, 3.0],
            ),
            patch("kaji_harness.interactive_terminal_herdr.time.sleep"),
        ):
            with pytest.raises(CLIExecutionError, match="returned to its shell") as exc_info:
                execute_interactive_terminal_herdr(
                    step=step,
                    prompt_path=prompt_path,
                    verdict_path=tmp_path / "verdict.yaml",
                    workdir=tmp_path,
                    timeout=30,
                )

        exc = exc_info.value
        assert exc.summary == exc.stderr
        assert "last error line: Error: Missing optional dependency @openai/codex-linux-x64" in str(
            exc
        )
        assert "kaji interactive terminal runner" not in str(exc)
        marker = "; transcript may be incomplete (recorder state: incomplete)"
        assert str(exc).endswith(marker) is flagged
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert metadata["terminal_diagnostic"]["kind"] == "no_pattern"
        assert "cause_summary" not in metadata["terminal_diagnostic"]
        assert "Node.js v26.10.0" in metadata["terminal_diagnostic"]["clean_tail"]

    def test_timeout_captures_metadata_and_closes_owned_pane(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
        step = Step(id="design", skill="design", agent="codex")
        launch = HerdrPaneLaunch(
            pane_id="w1:p2",
            split_target_pane="w1:p1",
            direction="right",
            panes_before=[],
            panes_pruned=[],
        )
        (tmp_path / "terminal.log").write_bytes(b"timed out screen\r\n")
        (tmp_path / "terminal.log.state").write_bytes(b"incomplete ENOSPC".ljust(31) + b"\n")

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=launch,
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                side_effect=CLIExecutionError(
                    "interactive_terminal", 124, "Herdr command timed out: pane close"
                ),
            ) as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0],
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.uuid.uuid4",
                return_value="22222222-2222-4222-8222-222222222222",
            ),
        ):
            with pytest.raises(StepTimeoutError, match="design") as exc_info:
                execute_interactive_terminal_herdr(
                    step=step,
                    prompt_path=prompt_path,
                    verdict_path=tmp_path / "verdict.yaml",
                    workdir=tmp_path,
                    timeout=1,
                )

        close.assert_called_once_with(
            "/usr/bin/herdr",
            "w1:p2",
            origin_pane="w1:p1",
            run_id="22222222-2222-4222-8222-222222222222",
        )
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert metadata["close_on_verdict"] is True
        assert metadata["transcript_revision"] is None
        assert metadata["transcript_truncated"] is True
        assert metadata["transcript_recorder_state"] == "incomplete"
        assert metadata["transcript_error"] == "ENOSPC"
        assert metadata["transcript_bytes"] == len(b"timed out screen\r\n")
        assert metadata["terminal_diagnostic"]["kind"] == "no_pattern"
        assert "pane close" in metadata["close_error"]
        assert exc_info.value.session_resolution == SessionResolution(None)

    def test_fresh_claude_timeout_carries_launch_session_resolution(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="claude")
        launch = HerdrPaneLaunch(
            pane_id="w1:p2",
            split_target_pane="w1:p1",
            direction="right",
            panes_before=[],
            panes_pruned=[],
        )

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=launch,
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=True,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0],
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.uuid.uuid4",
                side_effect=["run-id", "launch-session-id"],
            ),
            pytest.raises(StepTimeoutError) as exc_info,
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=1,
            )

        assert exc_info.value.session_resolution == SessionResolution("launch-session-id")

    @pytest.mark.parametrize("metadata_error", [None, OSError("metadata failed")])
    def test_interrupt_preserves_pane_and_original_exception(
        self, tmp_path: Path, metadata_error: OSError | None
    ) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        launch = HerdrPaneLaunch(
            pane_id="w1:p2",
            split_target_pane="w1:p1",
            direction="right",
            panes_before=[],
            panes_pruned=[],
        )

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=launch,
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
                return_value={
                    "shell_pid": 100,
                    "foreground_processes": [{"pid": 200, "name": "codex"}],
                },
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._write_herdr_metadata",
                side_effect=metadata_error,
            ) as write_metadata,
            patch("kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane") as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0],
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr.time.sleep",
                side_effect=KeyboardInterrupt(),
            ),
            pytest.raises(KeyboardInterrupt),
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=30,
            )

        close.assert_not_called()
        write_metadata.assert_called_once()
        assert write_metadata.call_args.kwargs["terminal_log"] == tmp_path / "terminal.log"

    def test_unknown_process_info_resets_shell_only_confirmations(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        verdict_path = tmp_path / "verdict.yaml"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        launch = HerdrPaneLaunch(
            pane_id="w1:p2",
            split_target_pane="w1:p1",
            direction="right",
            panes_before=[],
            panes_pruned=[],
        )
        observations = 0

        shell_only = {
            "shell_pid": 100,
            "foreground_processes": [{"pid": 100, "name": "bash"}],
        }

        def observations_then_verdict(*args: object, **kwargs: object) -> dict[str, object]:
            nonlocal observations
            observations += 1
            if observations == 6:
                verdict_path.write_text(
                    "status: PASS\nreason: ok\nevidence: ok\n", encoding="utf-8"
                )
            if observations in {3, 6}:
                return {}
            return shell_only

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=launch,
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
                side_effect=observations_then_verdict,
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane",
                return_value=True,
            ) as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
            ),
            patch("kaji_harness.interactive_terminal_herdr.time.sleep"),
        ):
            result = execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=verdict_path,
                workdir=tmp_path,
                timeout=30,
            )

        assert observations == 6
        assert result.session_id is None
        close.assert_called_once()

    def test_process_info_query_failure_does_not_cleanup_pane(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        error = CLIExecutionError("interactive_terminal", 1, "process-info failed")

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=HerdrPaneLaunch(
                    pane_id="w1:p2",
                    split_target_pane="w1:p1",
                    direction="right",
                    panes_before=[],
                    panes_pruned=[],
                ),
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch("kaji_harness.interactive_terminal_herdr._run_herdr_pane_command"),
            patch(
                "kaji_harness.interactive_terminal_herdr._get_herdr_process_info",
                side_effect=error,
            ),
            patch("kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane") as close,
            patch(
                "kaji_harness.interactive_terminal_herdr.time.monotonic",
                side_effect=[0.0, 1.0],
            ),
        ):
            with pytest.raises(CLIExecutionError, match="process-info failed"):
                execute_interactive_terminal_herdr(
                    step=step,
                    prompt_path=prompt_path,
                    verdict_path=tmp_path / "verdict.yaml",
                    workdir=tmp_path,
                    timeout=30,
                )

        close.assert_not_called()

    def test_verdict_retains_owned_pane_when_close_is_disabled(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        verdict_path = tmp_path / "verdict.yaml"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="codex")
        launch = HerdrPaneLaunch(
            pane_id="w1:p2",
            split_target_pane="w1:p1",
            direction="right",
            panes_before=[],
            panes_pruned=[],
        )

        def write_verdict(*args: object, **kwargs: object) -> None:
            verdict_path.write_text("status: PASS\nreason: ok\nevidence: ok\n", encoding="utf-8")

        with (
            patch(
                "kaji_harness.interactive_terminal_herdr._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(
                "kaji_harness.interactive_terminal_herdr._launch_herdr_pane",
                return_value=launch,
            ),
            patch("kaji_harness.interactive_terminal_herdr._mark_herdr_pane"),
            patch(
                "kaji_harness.interactive_terminal_herdr._run_herdr_pane_command",
                side_effect=write_verdict,
            ),
            patch("kaji_harness.interactive_terminal_herdr._close_owned_herdr_pane") as close,
        ):
            result = execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=verdict_path,
                workdir=tmp_path,
                timeout=30,
                close_on_verdict=False,
            )

        close.assert_not_called()
        assert result.session_id is None
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert metadata["close_on_verdict"] is False
        assert metadata["transcript_kind"] == "raw_pty_recording"
        assert metadata["transcript_available"] is False


@pytest.mark.medium
def test_materialized_launcher_is_directly_executable(tmp_path: Path) -> None:
    """Keep the marker private without changing the wrapper's inherited umask."""
    launcher_path = tmp_path / "herdr-launcher.sh"
    wrapper_output = tmp_path / "wrapper-output"
    wrapper_umask = tmp_path / "wrapper-umask"
    wrapper_command = shlex.join(
        [
            "/bin/sh",
            "-c",
            (
                f"umask > {shlex.quote(str(wrapper_umask))}; "
                f"printf '%s\\n' completed > {shlex.quote(str(wrapper_output))}"
            ),
        ]
    )
    pane_command = _materialize_herdr_launcher(launcher_path, wrapper_command)

    completed = subprocess.run(
        [
            "/bin/sh",
            "-c",
            'umask 022; exec "$1"',
            "launcher-test",
            shlex.split(pane_command)[0],
        ],
        check=False,
        capture_output=True,
    )

    assert completed.returncode == 0
    assert wrapper_output.read_text(encoding="utf-8") == "completed\n"
    assert int(wrapper_umask.read_text(encoding="utf-8").strip(), 8) == 0o022
    assert stat.S_IMODE(wrapper_output.stat().st_mode) == 0o644
    started_path = _herdr_launcher_started_path(launcher_path)
    assert started_path.is_file()
    assert stat.S_IMODE(started_path.stat().st_mode) == 0o600


@pytest.mark.medium
def test_stateful_fake_herdr_executable_lifecycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the subprocess-backed fake through verdict, recorder command, and exact close."""
    repo_root = Path(__file__).resolve().parents[1]
    fake_herdr = repo_root / "experiments/herdr-interactive-terminal/scripts/herdr"
    state_path = tmp_path / "state.json"
    prompt_path = tmp_path / "prompt.txt"
    verdict_path = tmp_path / "verdict.yaml"
    prompt_path.write_text("write the verdict artifact", encoding="utf-8")
    monkeypatch.setenv("HERDR_BIN_PATH", str(fake_herdr))
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_PANE_ID", "w1:p1")
    monkeypatch.setenv("KAJI_FAKE_HERDR", "1")
    monkeypatch.setenv("KAJI_FAKE_HERDR_STATE", str(state_path))

    result = execute_interactive_terminal_herdr(
        step=Step(id="fake-herdr", skill="fake", agent="claude"),
        prompt_path=prompt_path,
        verdict_path=verdict_path,
        workdir=tmp_path,
        timeout=10,
    )

    state = json.loads(state_path.read_text(encoding="utf-8"))
    metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
    assert result.session_id is not None
    assert verdict_path.is_file()
    assert state["closed"] is True
    assert metadata["marker_confirmed"] is True
    assert metadata["transcript_kind"] == "raw_pty_recording"
    assert "pane" not in state.get("reads", [])
    command = state["command"]
    assert command[0].endswith("wrapper.sh")
    assert command[1] == "claude"


# ============================================================
# Issue #421: attempt deadline
# ============================================================

_HERDR = "kaji_harness.interactive_terminal_herdr"


class _FakeClock:
    """Deterministic monotonic clock whose ``sleep`` advances time."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


_LAUNCH = HerdrPaneLaunch(
    pane_id="w1:p2",
    split_target_pane="w1:p1",
    direction="right",
    panes_before=[],
    panes_pruned=[],
)


@pytest.mark.small
class TestLauncherStartWaitAttemptDeadline:
    """launcher 開始待ちは min(launcher 上限, attempt deadline) で打ち切られる。"""

    def test_attempt_deadline_first_raises_internal_signal(self, tmp_path: Path) -> None:
        clock = _FakeClock(100.0)
        with (
            patch(f"{_HERDR}.time.monotonic", clock.monotonic),
            patch(f"{_HERDR}.time.sleep", clock.sleep),
            patch(f"{_HERDR}._get_herdr_process_info") as process_info,
            pytest.raises(_AttemptDeadlineReachedError),
        ):
            _wait_for_herdr_launcher_start(
                "/usr/bin/herdr",
                "w1:p2",
                tmp_path / "herdr-launcher-started",
                attempt_deadline=103.0,
            )

        assert sum(clock.slept) == pytest.approx(3.0)
        assert clock.now == pytest.approx(103.0)
        process_info.assert_not_called()

    def test_launcher_limit_first_keeps_launcher_failure(self, tmp_path: Path) -> None:
        clock = _FakeClock(100.0)
        shell_only = {"shell_pid": 100, "foreground_processes": [{"pid": 100}]}
        with (
            patch(f"{_HERDR}.time.monotonic", clock.monotonic),
            patch(f"{_HERDR}.time.sleep", clock.sleep),
            patch(f"{_HERDR}._get_herdr_process_info", return_value=shell_only),
            pytest.raises(CLIExecutionError, match="start confirmation timed out") as exc_info,
        ):
            _wait_for_herdr_launcher_start(
                "/usr/bin/herdr",
                "w1:p2",
                tmp_path / "herdr-launcher-started",
                attempt_deadline=100.0 + 1000.0,
            )

        assert exc_info.value.returncode == 124
        assert sum(clock.slept) == pytest.approx(10.0)

    def test_none_keeps_independent_ten_second_wait(self, tmp_path: Path) -> None:
        clock = _FakeClock(0.0)
        with (
            patch(f"{_HERDR}.time.monotonic", clock.monotonic),
            patch(f"{_HERDR}.time.sleep", clock.sleep),
            patch(f"{_HERDR}._get_herdr_process_info", return_value={}),
            pytest.raises(CLIExecutionError, match="start confirmation timed out"),
        ):
            _wait_for_herdr_launcher_start(
                "/usr/bin/herdr", "w1:p2", tmp_path / "herdr-launcher-started"
            )

        assert sum(clock.slept) == pytest.approx(10.0)

    def test_marker_before_attempt_deadline_returns(self, tmp_path: Path) -> None:
        started_path = tmp_path / "herdr-launcher-started"
        clock = _FakeClock(0.0)

        def sleep_then_publish(seconds: float) -> None:
            clock.sleep(seconds)
            started_path.write_text("1\n", encoding="utf-8")

        with (
            patch(f"{_HERDR}.time.monotonic", clock.monotonic),
            patch(f"{_HERDR}.time.sleep", sleep_then_publish),
        ):
            _wait_for_herdr_launcher_start(
                "/usr/bin/herdr", "w1:p2", started_path, attempt_deadline=5.0
            )


@pytest.mark.medium
class TestExecuteHerdrAttemptDeadline:
    """runner から渡された deadline_monotonic を Herdr backend が使う。"""

    def _run(
        self,
        tmp_path: Path,
        *,
        deadline_monotonic: float | None,
        agent: str = "codex",
        launcher_wait_side_effect: BaseException | None = None,
        clock: _FakeClock | None = None,
        timeout: int = 30,
    ) -> dict[str, object]:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent=agent)
        clock = clock or _FakeClock(0.0)
        recorded: dict[str, object] = {}
        with (
            patch(
                f"{_HERDR}._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(f"{_HERDR}._launch_herdr_pane", return_value=_LAUNCH) as launch,
            patch(f"{_HERDR}._mark_herdr_pane"),
            patch(f"{_HERDR}._run_herdr_pane_command"),
            patch(
                f"{_HERDR}._wait_for_herdr_launcher_start",
                side_effect=launcher_wait_side_effect,
            ) as wait,
            patch(f"{_HERDR}._get_herdr_process_info", return_value={}),
            patch(f"{_HERDR}._classify_herdr_process_liveness", return_value="running"),
            patch(f"{_HERDR}._close_owned_herdr_pane", return_value=True) as close,
            patch(f"{_HERDR}.time.monotonic", clock.monotonic),
            patch(f"{_HERDR}.time.sleep", clock.sleep),
            patch(f"{_HERDR}.uuid.uuid4", return_value="run-id"),
        ):
            try:
                execute_interactive_terminal_herdr(
                    step=step,
                    prompt_path=prompt_path,
                    verdict_path=tmp_path / "verdict.yaml",
                    workdir=tmp_path,
                    timeout=timeout,
                    deadline_monotonic=deadline_monotonic,
                )
            except StepTimeoutError as exc:
                recorded["error"] = exc
            recorded.update(launch=launch, wait=wait, close=close, clock=clock)
        return recorded

    def test_expired_deadline_does_not_launch_pane(self, tmp_path: Path) -> None:
        clock = _FakeClock(500.0)

        recorded = self._run(tmp_path, deadline_monotonic=499.0, clock=clock)

        recorded["launch"].assert_not_called()  # type: ignore[attr-defined]
        error = recorded["error"]
        assert isinstance(error, StepTimeoutError)
        assert error.session_resolution is None
        assert error.timeout == 30

    def test_deadline_reached_after_launch_times_out_with_session_resolution(
        self, tmp_path: Path
    ) -> None:
        clock = _FakeClock(0.0)

        recorded = self._run(tmp_path, deadline_monotonic=2.0, clock=clock)

        error = recorded["error"]
        assert isinstance(error, StepTimeoutError)
        assert error.session_resolution == SessionResolution(None)
        # attempt deadline（2.0）が timeout(30) より優先される。
        assert clock.now < 30
        recorded["close"].assert_called_once()  # type: ignore[attr-defined]
        assert (tmp_path / "pane-metadata.json").is_file()

    def test_launcher_wait_receives_attempt_deadline(self, tmp_path: Path) -> None:
        recorded = self._run(tmp_path, deadline_monotonic=2.0)

        wait = recorded["wait"]
        assert wait.call_args.kwargs["attempt_deadline"] == 2.0  # type: ignore[attr-defined]

    def test_attempt_deadline_in_launcher_wait_takes_timeout_path(self, tmp_path: Path) -> None:
        recorded = self._run(
            tmp_path,
            deadline_monotonic=5.0,
            launcher_wait_side_effect=_AttemptDeadlineReachedError(),
        )

        error = recorded["error"]
        assert isinstance(error, StepTimeoutError)
        assert error.session_resolution == SessionResolution(None)
        recorded["close"].assert_called_once()  # type: ignore[attr-defined]
        metadata = json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8"))
        assert metadata["marker_confirmed"] is True

    def test_fresh_claude_launcher_budget_exhaustion_carries_launch_session(
        self, tmp_path: Path
    ) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        step = Step(id="design", skill="design", agent="claude")
        with (
            patch(
                f"{_HERDR}._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(f"{_HERDR}._launch_herdr_pane", return_value=_LAUNCH),
            patch(f"{_HERDR}._mark_herdr_pane"),
            patch(f"{_HERDR}._run_herdr_pane_command"),
            patch(
                f"{_HERDR}._wait_for_herdr_launcher_start",
                side_effect=_AttemptDeadlineReachedError(),
            ),
            patch(f"{_HERDR}._close_owned_herdr_pane", return_value=True),
            patch(f"{_HERDR}.uuid.uuid4", side_effect=["run-id", "launch-session-id"]),
            patch(f"{_HERDR}.time.monotonic", return_value=0.0),
            pytest.raises(StepTimeoutError) as exc_info,
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=30,
                deadline_monotonic=5.0,
            )

        assert exc_info.value.session_resolution == SessionResolution("launch-session-id")

    def test_none_keeps_timeout_based_deadline(self, tmp_path: Path) -> None:
        clock = _FakeClock(0.0)

        recorded = self._run(tmp_path, deadline_monotonic=None, clock=clock, timeout=3)

        assert isinstance(recorded["error"], StepTimeoutError)
        assert clock.now >= 3


@pytest.mark.small
class TestDispatchForwardsDeadlineToHerdr:
    def test_deadline_monotonic_is_forwarded(self, tmp_path: Path) -> None:
        from kaji_harness.interactive_terminal import execute_interactive_terminal

        step = Step(id="design", skill="design", agent="codex")
        with patch(
            "kaji_harness.interactive_terminal_herdr.execute_interactive_terminal_herdr"
        ) as herdr_entry:
            execute_interactive_terminal(
                step=step,
                prompt_path=tmp_path / "prompt.txt",
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=30,
                deadline_monotonic=1234.5,
            )

        assert herdr_entry.call_args.kwargs["deadline_monotonic"] == 1234.5


# ============================================================
# Issue #515: PTY recorder の組み込み
# ============================================================


@pytest.mark.small
class TestRecordedCommand:
    @pytest.mark.parametrize(
        ("agent", "manifest"),
        [("claude", "claude"), ("codex", "codex"), ("antigravity", "agy")],
    )
    def test_order_is_env_hint_recorder_then_wrapper(self, agent: str, manifest: str) -> None:
        wrapper_command = (
            "/pkg/wrapper.sh claude '/prompt with spaces' /verdict /work '' '' '' '' auto ''"
        )
        command = _build_recorded_command(
            wrapper_command,
            agent=agent,
            recorder=Path("/pkg/interactive_terminal_recorder.py"),
            terminal_log=Path("/attempt dir/terminal.log"),
            env={"TMPDIR": "/tmp/attempt", "KAJI_X": "a b"},
        )

        argv = shlex.split(command)
        assert argv[:4] == ["env", "TMPDIR=/tmp/attempt", "KAJI_X=a b", f"HERDR_AGENT={manifest}"]
        assert argv[4:9] == [
            sys.executable,
            "-I",
            "/pkg/interactive_terminal_recorder.py",
            "/attempt dir/terminal.log",
            "--",
        ]
        assert argv[9:] == shlex.split(wrapper_command)
        assert command.endswith(" " + wrapper_command)

    def test_without_attempt_env_still_sets_hint(self) -> None:
        argv = shlex.split(
            _build_recorded_command(
                "/pkg/wrapper.sh",
                agent="codex",
                recorder=Path("/pkg/rec.py"),
                terminal_log=Path("/a/terminal.log"),
                env=None,
            )
        )
        assert argv[:2] == ["env", "HERDR_AGENT=codex"]

    def test_unknown_agent_has_no_manifest(self) -> None:
        with pytest.raises(ValueError, match="manifest"):
            _build_recorded_command(
                "/pkg/wrapper.sh",
                agent="unknown",
                recorder=Path("/pkg/rec.py"),
                terminal_log=Path("/a/terminal.log"),
                env=None,
            )

    def test_recorder_path_is_the_packaged_module(self) -> None:
        assert _recorder_path().name == "interactive_terminal_recorder.py"
        assert _recorder_path().is_file()


def _write_state(terminal_log: Path, text: str) -> None:
    (terminal_log.parent / (terminal_log.name + ".state")).write_bytes(
        text.encode("ascii").ljust(31) + b"\n"
    )


@pytest.mark.medium
class TestTranscriptMetadata:
    def _metadata(self, tmp_path: Path, *, include_diagnostic: bool = False) -> dict[str, object]:
        destination = tmp_path / "pane-metadata.json"
        _write_herdr_metadata(
            destination,
            herdr_version="herdr 0.8.2",
            pane_id="w1:p2",
            origin_pane="w1:p1",
            run_id="run",
            close_on_verdict=True,
            marker_confirmed=True,
            terminal_log=tmp_path / "terminal.log",
            include_diagnostic=include_diagnostic,
        )
        return cast(dict[str, object], json.loads(destination.read_text(encoding="utf-8")))

    @pytest.mark.parametrize(
        ("state", "expected_state", "truncated", "error"),
        [
            ("recording", "recording", False, None),
            ("complete", "complete", False, None),
            ("incomplete ENOSPC", "incomplete", True, "ENOSPC"),
            (None, "unknown", None, None),
            ("garbage", "unknown", None, None),
        ],
    )
    def test_recorder_state_is_reflected(
        self,
        tmp_path: Path,
        state: str | None,
        expected_state: str,
        truncated: bool | None,
        error: str | None,
    ) -> None:
        (tmp_path / "terminal.log").write_bytes(b"\x1b[?1049hraw bytes\r\n")
        if state is not None:
            _write_state(tmp_path / "terminal.log", state)

        metadata = self._metadata(tmp_path)

        assert metadata["transcript_kind"] == "raw_pty_recording"
        assert metadata["transcript_available"] is True
        assert metadata["transcript_recorder_state"] == expected_state
        assert metadata["transcript_truncated"] is truncated
        assert metadata["transcript_revision"] is None
        assert metadata["transcript_bytes"] == len(b"\x1b[?1049hraw bytes\r\n")
        assert metadata.get("transcript_error") == error
        assert "terminal_diagnostic" not in metadata

    def test_unreadable_state_is_unknown(self, tmp_path: Path) -> None:
        (tmp_path / "terminal.log").write_bytes(b"x")
        (tmp_path / "terminal.log.state").mkdir()

        metadata = self._metadata(tmp_path)

        assert metadata["transcript_recorder_state"] == "unknown"
        assert metadata["transcript_truncated"] is None

    def test_missing_log_omits_size_fields(self, tmp_path: Path) -> None:
        metadata = self._metadata(tmp_path)

        assert metadata["transcript_available"] is False
        for key in ("transcript_truncated", "transcript_revision", "transcript_bytes"):
            assert key not in metadata

    def test_state_read_error_does_not_break_metadata(self, tmp_path: Path) -> None:
        (tmp_path / "terminal.log").write_bytes(b"x")
        with patch.object(Path, "read_bytes", side_effect=PermissionError("denied")):
            metadata = self._metadata(tmp_path)
        assert metadata["transcript_recorder_state"] == "unknown"

    def test_diagnostic_reads_recorder_log(self, tmp_path: Path) -> None:
        (tmp_path / "terminal.log").write_bytes(
            b"\x1b[?1049hAPI Error: 529 overloaded_error\r\n\x1b[?1049l"
        )
        _write_state(tmp_path / "terminal.log", "complete")

        metadata = self._metadata(tmp_path, include_diagnostic=True)

        diagnostic = cast(dict[str, object], metadata["terminal_diagnostic"])
        assert diagnostic["kind"] == "provider_error"

    @pytest.mark.parametrize(
        ("state", "flagged"),
        [("complete", False), ("recording", False), ("incomplete ENOSPC", True), (None, True)],
    )
    def test_exit_detail_flags_incomplete_or_unknown(
        self, tmp_path: Path, state: str | None, flagged: bool
    ) -> None:
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_bytes(b"API Error: 529 overloaded_error\r\n")
        if state is not None:
            _write_state(terminal_log, state)

        detail, kind = _recorded_exit_detail(terminal_log, prefix="Herdr pane exited")

        assert kind == "provider_error"
        assert detail.startswith("Herdr pane exited; transient provider error detected")
        expected_state = "incomplete" if state and state.startswith("incomplete") else "unknown"
        marker = f"; transcript may be incomplete (recorder state: {expected_state})"
        assert (marker in detail) is flagged
        assert "ENOSPC" not in detail


@pytest.mark.small
def test_missing_recorder_fails_before_pane_launch(tmp_path: Path) -> None:
    prompt_path = tmp_path / "prompt.txt"
    prompt_path.write_text("do work", encoding="utf-8")
    with (
        patch(
            "kaji_harness.interactive_terminal_herdr._preflight_herdr",
            return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
        ),
        patch(
            "kaji_harness.interactive_terminal_herdr._recorder_path",
            return_value=tmp_path / "missing_recorder.py",
        ),
        patch("kaji_harness.interactive_terminal_herdr._launch_herdr_pane") as launch,
        pytest.raises(FileNotFoundError, match="recorder not found"),
    ):
        execute_interactive_terminal_herdr(
            step=Step(id="design", skill="design", agent="claude"),
            prompt_path=prompt_path,
            verdict_path=tmp_path / "verdict.yaml",
            workdir=tmp_path,
            timeout=30,
        )
    launch.assert_not_called()


# ============================================================
# Issue #568: kaji verdict publish の原子的公開と完了検知
# ============================================================


@pytest.mark.medium
class TestHerdrCompletesOnlyAfterAtomicPublish:
    """一時ファイルだけでは完了せず、公開後の最初のポーリングで 1 回だけ完了する。"""

    def test_temp_file_is_ignored_and_publish_completes_once(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        verdict_path = tmp_path / "verdict.yaml"
        step = Step(id="design", skill="design", agent="claude")
        clock = _FakeClock(0.0)
        polls_after_publish: list[float] = []
        content = "status: PASS\nreason: r\nevidence: e\nsuggestion: ''\n"

        def sleep(seconds: float) -> None:
            clock.sleep(seconds)
            if len(clock.slept) == 1:
                # 書き込み途中に相当する一時ファイルだけが存在する状態
                (tmp_path / ".verdict.yaml.partial.tmp").write_text("status: PA")
            elif len(clock.slept) == 2:
                atomic_publish_new(verdict_path, content)
            else:
                polls_after_publish.append(seconds)

        with (
            patch(
                f"{_HERDR}._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.8.2"),
            ),
            patch(f"{_HERDR}._launch_herdr_pane", return_value=_LAUNCH),
            patch(f"{_HERDR}._mark_herdr_pane"),
            patch(f"{_HERDR}._run_herdr_pane_command"),
            patch(f"{_HERDR}._wait_for_herdr_launcher_start"),
            patch(f"{_HERDR}._get_herdr_process_info", return_value={}),
            patch(f"{_HERDR}._classify_herdr_process_liveness", return_value="running"),
            patch(f"{_HERDR}._finish_verdict_pane", return_value=(None, None, None)) as finish,
            patch(f"{_HERDR}.time.monotonic", clock.monotonic),
            patch(f"{_HERDR}.time.sleep", sleep),
            patch(f"{_HERDR}.uuid.uuid4", return_value="run-id"),
        ):
            execute_interactive_terminal_herdr(
                step=step,
                prompt_path=prompt_path,
                verdict_path=verdict_path,
                workdir=tmp_path,
                timeout=60,
            )

        # 一時ファイルだけの poll（1 回目の sleep 後）では完了せず、公開直後の poll で完了する
        assert len(clock.slept) == 2
        assert polls_after_publish == []
        finish.assert_called_once()
        assert verdict_path.read_text(encoding="utf-8") == content


# --- Issue #579: verdict 待ちでの agent pane 消失 ---------------------------------------------

_HERDR_MODULE = "kaji_harness.interactive_terminal_herdr"
# Herdr 0.9.5 の実応答（存在しない pane。exit 1、JSON は stderr）。
_PROCESS_INFO_NOT_FOUND = (
    '{"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:process_info"}'
)
_PANE_GET_NOT_FOUND = (
    '{"error":{"code":"pane_not_found","message":"pane w1:p2 not found"},"id":"cli:pane:get"}'
)
_ACTIVE_PROCESS_INFO = {
    "shell_pid": 100,
    "foreground_processes": [{"pid": 200, "name": "python3"}],
}


def _process_info_not_found() -> CLIExecutionError:
    return CLIExecutionError("interactive_terminal", 1, _PROCESS_INFO_NOT_FOUND)


def _pane_get_not_found() -> CLIExecutionError:
    return CLIExecutionError("interactive_terminal", 1, _PANE_GET_NOT_FOUND)


def _codex_interrupted_log() -> bytes:
    """Run ``261115171806`` tail shape (kamo2#2292 quote 3) with ANSI control codes."""
    return (
        b"\x1b[2K\x1b[1G\xe2\x80\xa2 Reading the skill instructions\x1b[0m\r\n\r\n"
        b"\x1b[2K\x1b[1G\x1b[31m\xe2\x96\xa0 Conversation interrupted - use /feedback if "
        b"something went wrong\x1b[39m\r\n"
        b"\x1b[2K\x1b[1G\xe2\x80\xba Shutting down...\r\n"
        b"\x1b[2KToken usage: total=25,773 input=24,917 (+ 18,048 cached) output=856 "
        b"(reasoning 512)\r\n"
        b"\x1b[2KTo continue this session, run: codex resume "
        b"01a1de49-001e-7fa1-97da-f3b71c1443d9\r\n"
    )


def _vanish_launch() -> HerdrPaneLaunch:
    return HerdrPaneLaunch(
        pane_id="w1:p2",
        split_target_pane="w1:p1",
        direction="right",
        panes_before=[],
        panes_pruned=[],
    )


def _write_attempt_rollout(tmp_path: Path, *records: dict[str, object]) -> None:
    """``_run`` の ``CODEX_HOME`` に、当該 attempt の path を含む rollout を置く（Issue #770）。"""
    samples.write_rollout(
        tmp_path / "codex-home",
        samples.rollout_text(*records, marker=str(tmp_path / "prompt.txt")),
        mtime=time.time() + 60,
    )


@pytest.mark.medium
class TestAgentPaneVanishedBeforeVerdict:
    """Issue #579: process-info の pane_not_found を pane get で確かめ、実 step の失敗にする。"""

    def _run(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        *,
        process_info: object,
        pane_get: object,
        sleep: object = None,
        terminal_log: bytes | None = None,
        state: str | None = "complete",
        agent: str = "codex",
    ) -> tuple[dict[str, object], object]:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        if terminal_log is not None:
            (tmp_path / "terminal.log").write_bytes(terminal_log)
            if state is not None:
                _write_state(tmp_path / "terminal.log", state)
        monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
        step = Step(id="staging-deploy-plan", skill="staging-deploy-plan", agent=agent)
        mocks: dict[str, object] = {}
        with (
            patch(
                f"{_HERDR_MODULE}._preflight_herdr",
                return_value=("/usr/bin/herdr", "w1:p1", "herdr 0.9.5"),
            ),
            patch(f"{_HERDR_MODULE}._launch_herdr_pane", return_value=_vanish_launch()),
            patch(f"{_HERDR_MODULE}._mark_herdr_pane"),
            patch(f"{_HERDR_MODULE}._run_herdr_pane_command"),
            patch(f"{_HERDR_MODULE}._wait_for_herdr_launcher_start"),
            patch(f"{_HERDR_MODULE}._get_herdr_process_info", side_effect=process_info),
            patch(f"{_HERDR_MODULE}._get_herdr_pane", side_effect=pane_get) as get_pane,
            patch(f"{_HERDR_MODULE}._close_owned_herdr_pane") as close,
            patch(f"{_HERDR_MODULE}._report_session_token_if_owned") as report_token,
            patch(f"{_HERDR_MODULE}._record_untracked_session") as record_untracked,
            patch(
                f"{_HERDR_MODULE}._resolve_abnormal_exit_session",
                return_value=SessionResolution("resolved-session"),
            ) as resolve,
            patch(f"{_HERDR_MODULE}.time.sleep", side_effect=sleep),
        ):
            mocks.update(
                get_pane=get_pane,
                close=close,
                report_token=report_token,
                record_untracked=record_untracked,
                resolve=resolve,
            )
            try:
                outcome: object = execute_interactive_terminal_herdr(
                    step=step,
                    prompt_path=prompt_path,
                    verdict_path=tmp_path / "verdict.yaml",
                    workdir=tmp_path,
                    timeout=30,
                )
            except CLIExecutionError as error:
                outcome = error
        return mocks, outcome

    def _metadata(self, tmp_path: Path) -> dict[str, object]:
        return cast(
            dict[str, object],
            json.loads((tmp_path / "pane-metadata.json").read_text(encoding="utf-8")),
        )

    def test_vanish_after_interrupt_raises_agent_pane_interrupted(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=_codex_interrupted_log(),
        )

        assert type(outcome) is AgentPaneInterruptedError
        assert outcome.step_id == "staging-deploy-plan"
        assert outcome.session_resolution == SessionResolution("resolved-session")
        assert outcome.summary is None
        assert "interactive_terminal" not in str(outcome)
        assert "agent was interrupted" in str(outcome)
        assert "Token usage" not in str(outcome)
        resolve = cast(MagicMock, mocks["resolve"])
        assert resolve.call_args.kwargs["pane_alive"] is False
        cast(MagicMock, mocks["close"]).assert_not_called()
        cast(MagicMock, mocks["record_untracked"]).assert_not_called()
        metadata = self._metadata(tmp_path)
        diagnostic = cast(dict[str, object], metadata["terminal_diagnostic"])
        assert diagnostic["kind"] == "no_pattern"
        assert "Conversation interrupted" in cast(str, diagnostic["clean_tail"])
        assert metadata["transcript_available"] is True
        assert metadata["transcript_recorder_state"] == "complete"
        assert "close_error" not in metadata
        assert metadata["untracked_session_recorded"] is False

    def test_vanish_without_interrupt_raises_plain_cli_execution_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=b"\xe2\x80\xa2 Working on the plan\r\n",
        )

        assert type(outcome) is CLIExecutionError
        assert outcome.step_id == "staging-deploy-plan"
        assert outcome.session_resolution == SessionResolution("resolved-session")
        assert "pane_not_found confirmed by pane get" in str(outcome)
        assert "interactive_terminal" not in str(outcome)
        metadata = self._metadata(tmp_path)
        assert "terminal_diagnostic" in metadata
        assert metadata["transcript_recorder_state"] == "complete"

    @pytest.mark.parametrize("agent", ["claude", "antigravity"])
    def test_codex_interrupt_output_in_other_agent_step_is_not_interrupt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agent: str
    ) -> None:
        # 指摘 3（Issue #579 review）: 中断の判定は Codex の step に限る。他 agent の step で
        # 子コマンド等が Codex 形式の終了表示を出しても dispatch_failure 側（起票対象）に残す。
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=_codex_interrupted_log(),
            agent=agent,
        )

        assert type(outcome) is CLIExecutionError
        assert outcome.step_id == "staging-deploy-plan"
        assert "pane_not_found confirmed by pane get" in str(outcome)
        assert "terminal_diagnostic" in self._metadata(tmp_path)

    def test_unreadable_transcript_keeps_metadata_and_step_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 指摘 2（Issue #579 review）: pane get が消失を返したときに terminal.log が読めなくても、
        # 読取失敗を metadata に残し、実 step ID と session 解決を持つ CLIExecutionError にする。
        terminal_log = tmp_path / "terminal.log"
        original_read_text = Path.read_text

        def deny_terminal_log(self: Path, *args: object, **kwargs: object) -> str:
            if self == terminal_log:
                raise PermissionError(13, "Permission denied", str(self))
            return original_read_text(self, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(Path, "read_text", deny_terminal_log)
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=_codex_interrupted_log(),
        )

        assert type(outcome) is CLIExecutionError
        assert outcome.step_id == "staging-deploy-plan"
        assert outcome.session_resolution == SessionResolution("resolved-session")
        assert "pane_not_found confirmed by pane get" in str(outcome)
        metadata = self._metadata(tmp_path)
        assert metadata["terminal_diagnostic_error"] == "EACCES"
        assert "terminal_diagnostic" not in metadata
        assert metadata["transcript_available"] is True
        assert metadata["transcript_recorder_state"] == "complete"

    def test_interrupt_tail_with_incomplete_recorder_is_not_interrupt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=_codex_interrupted_log(),
            state="incomplete ENOSPC",
        )

        assert type(outcome) is CLIExecutionError
        assert "transcript may be incomplete (recorder state: incomplete)" in str(outcome)

    @pytest.mark.parametrize(
        ("transcript", "kind", "marker"),
        [
            (
                b"\xe2\x9a\xa0 Selected model is at capacity. Please try a different model.\r\n",
                "provider_error",
                "at capacity",
            ),
            (b"error: invalid token\r\n", "no_pattern", "invalid token"),
        ],
    )
    def test_vanish_message_carries_no_transcript_text(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        transcript: bytes,
        kind: str,
        marker: str,
    ) -> None:
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=transcript,
        )

        assert type(outcome) is CLIExecutionError
        assert marker not in str(outcome)
        # 再開判定の入力（例外文言）は修正前の消失（Herdr の JSON）と同じ判定を保つ。
        assert not is_transient_error_text(str(outcome))
        assert not is_sensitive_failure_text(str(outcome))
        diagnostic = cast(dict[str, object], self._metadata(tmp_path)["terminal_diagnostic"])
        assert diagnostic["kind"] == kind
        if kind == "provider_error":
            assert diagnostic["matched_pattern"] == marker
        else:
            assert marker in cast(str, diagnostic["clean_tail"])

    def test_interrupted_message_passes_resume_gates(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=_codex_interrupted_log(),
        )

        assert isinstance(outcome, AgentPaneInterruptedError)
        assert not is_sensitive_failure_text(str(outcome))
        assert not is_transient_error_text(str(outcome))

    def test_transient_pane_not_found_with_live_pane_keeps_waiting(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        verdict = tmp_path / "verdict.yaml"

        def publish_verdict(_seconds: float) -> None:
            verdict.write_text("status: PASS\n", encoding="utf-8")

        mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=[_process_info_not_found()],
            pane_get=[{"pane_id": "w1:p2"}],
            sleep=publish_verdict,
            terminal_log=_codex_interrupted_log(),
        )

        assert isinstance(outcome, CLIResult)
        cast(MagicMock, mocks["get_pane"]).assert_called_once_with("/usr/bin/herdr", "w1:p2")
        cast(MagicMock, mocks["resolve"]).assert_not_called()
        assert "terminal_diagnostic" not in self._metadata(tmp_path)

    def test_unverifiable_pane_get_reraises_original_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        original = _process_info_not_found()
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=original,
            pane_get=CLIExecutionError("interactive_terminal", 1, "Herdr server unavailable"),
        )

        assert outcome is original
        assert not (tmp_path / "pane-metadata.json").exists()

    @pytest.mark.parametrize(
        "stderr",
        [
            "Herdr server unavailable",
            '{"error":{"code":"internal","message":"boom"},"id":"cli:pane:process_info"}',
            '{"error":"pane_not_found","id":"cli:pane:process_info"}',
        ],
    )
    def test_non_pane_not_found_process_info_error_is_reraised(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stderr: str
    ) -> None:
        # 指摘 6（Issue #579 review）: 非 JSON・別の error code・違う形のエラー応答は Pydantic の
        # envelope 検証で pane_not_found と認めず、元の例外をそのまま送出する。
        original = CLIExecutionError("interactive_terminal", 1, stderr)
        mocks, outcome = self._run(
            tmp_path, monkeypatch, process_info=original, pane_get=_pane_get_not_found()
        )

        assert outcome is original
        cast(MagicMock, mocks["get_pane"]).assert_not_called()

    def test_verdict_published_before_vanish_is_success(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        verdict = tmp_path / "verdict.yaml"

        def publish_then_vanish(_herdr: str, _pane_id: str) -> dict[str, object]:
            verdict.write_text("status: PASS\n", encoding="utf-8")
            raise _process_info_not_found()

        mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=publish_then_vanish,
            pane_get=_pane_get_not_found(),
            terminal_log=_codex_interrupted_log(),
        )

        assert isinstance(outcome, CLIResult)
        assert outcome.session_id == "01a1de49-001e-7fa1-97da-f3b71c1443d9"
        cast(MagicMock, mocks["close"]).assert_not_called()
        cast(MagicMock, mocks["report_token"]).assert_not_called()
        cast(MagicMock, mocks["record_untracked"]).assert_not_called()
        metadata = self._metadata(tmp_path)
        assert "close_error" not in metadata
        assert "session_marker" not in metadata
        assert "terminal_diagnostic" not in metadata

    @pytest.mark.parametrize("has_rollout", [True, False], ids=["rollout", "no-rollout"])
    @pytest.mark.parametrize("failure", samples.FAILURES)
    def test_failure_before_redrawn_notice_is_not_interrupt(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str, has_rollout: bool
    ) -> None:
        # Issue #770: 通知が描き直されると、最後の通知より後だけを見る画面の判定は障害を見落とす。
        if has_rollout:
            _write_attempt_rollout(tmp_path, samples.TURN_ABORTED)
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=samples.notice_redrawn_after(samples.FAILURES[failure]).encode(),
        )

        assert type(outcome) is CLIExecutionError

    @pytest.mark.parametrize(
        ("last_event", "expected"),
        [
            (samples.TURN_ABORTED, AgentPaneInterruptedError),
            (samples.TASK_COMPLETE, CLIExecutionError),
        ],
    )
    def test_rollout_takes_precedence_over_the_screen(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        last_event: dict[str, object],
        expected: type[CLIExecutionError],
    ) -> None:
        _write_attempt_rollout(tmp_path, samples.TASK_STARTED, last_event)
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=samples.codex_old_redraw().encode(),
        )

        assert type(outcome) is expected

    @pytest.mark.parametrize(
        ("agent", "state"),
        [
            ("claude", "complete"),
            ("antigravity", "complete"),
            ("codex", "recording"),
            ("codex", "incomplete ENOSPC"),
            ("codex", None),
        ],
    )
    def test_rollout_is_not_used_for_other_agents_or_unfinished_recording(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agent: str, state: str | None
    ) -> None:
        _write_attempt_rollout(tmp_path, samples.TURN_ABORTED)
        _mocks, outcome = self._run(
            tmp_path,
            monkeypatch,
            process_info=_process_info_not_found(),
            pane_get=_pane_get_not_found(),
            terminal_log=samples.codex_0180().encode(),
            agent=agent,
            state=state,
        )

        assert type(outcome) is CLIExecutionError


@pytest.mark.medium
class TestAgentWasInterrupted:
    """Issue #579: recorder state が complete のときだけ中断を判定する。"""

    def _interrupted(self, terminal_log: Path) -> bool:
        return _agent_was_interrupted(
            terminal_log,
            prompt_path=terminal_log.parent / "prompt.txt",
            verdict_path=terminal_log.parent / "verdict.yaml",
        )

    @pytest.mark.parametrize(
        ("state", "expected"),
        [("complete", True), ("recording", False), ("incomplete ENOSPC", False), (None, False)],
    )
    def test_requires_complete_recorder_state(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str | None, expected: bool
    ) -> None:
        monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
        terminal_log = tmp_path / "terminal.log"
        terminal_log.write_bytes(_codex_interrupted_log())
        if state is not None:
            _write_state(terminal_log, state)

        assert self._interrupted(terminal_log) is expected

    def test_missing_log_is_not_interrupt(self, tmp_path: Path) -> None:
        terminal_log = tmp_path / "terminal.log"
        _write_state(terminal_log, "complete")

        assert self._interrupted(terminal_log) is False


@pytest.mark.small
class TestIsHerdrPaneNotFound:
    """Issue #579: Herdr 0.9.5 の pane_not_found 応答だけを識別する。"""

    @pytest.mark.parametrize("stderr", [_PROCESS_INFO_NOT_FOUND, _PANE_GET_NOT_FOUND])
    def test_real_responses_are_pane_not_found(self, stderr: str) -> None:
        assert _is_herdr_pane_not_found(CLIExecutionError("interactive_terminal", 1, stderr))

    @pytest.mark.parametrize(
        "stderr",
        [
            '{"error":{"code":"internal","message":"boom"},"id":"cli:pane:get"}',
            "pane not found",
            "[]",
            '{"error":"pane_not_found"}',
            '{"error":{"code":""},"id":"cli:pane:get"}',
            '{"error":{"code":404},"id":"cli:pane:get"}',
            '{"error":{"message":"pane not found"},"id":"cli:pane:get"}',
            '{"result":{"type":"pane_info"}}',
            '{"error":{"code":"pane_not_found"',
            "",
        ],
    )
    def test_other_failures_are_not_pane_not_found(self, stderr: str) -> None:
        assert not _is_herdr_pane_not_found(CLIExecutionError("interactive_terminal", 1, stderr))


# ============================================================
# Issue #659: stale HERDR_PANE_ID diagnostics and origin ancestry warning
# ============================================================

_STALE_PANE_ID = "w1:pZZZ"
# Herdr 0.9.5 の実応答（設計書 実測 A、#575 の調査 [A]）。
_PANE_CURRENT_NOT_FOUND = (
    '{"error":{"code":"pane_not_found","message":"pane not found"},"id":"cli:pane:current"}'
)
_STALE_PANE_CAUSE = "Codex's shared app-server daemon"
_STALE_PANE_WORKAROUNDS = (
    "run kaji from a shell in a Herdr pane",
    "codex --no-daemon",
    "--agent-runner headless",
)
_MISSING = object()


def _proc_stat_line(pid: int, ppid: int, comm: str = "python3") -> str:
    """``/proc/<pid>/stat`` 形式の 1 行（第 4 欄が ppid）を作る。"""
    return f"{pid} ({comm}) S {ppid} " + " ".join(["0"] * 48) + "\n"


def _fake_herdr_cli(
    *,
    current_pane_id: str | None,
    shell_pid: object = _MISSING,
    process_info_fails: bool = False,
) -> tuple[object, list[list[str]]]:
    """argv ごとに Herdr 0.9.5 形の応答を返し、呼び出しを記録する ``subprocess.run`` の代役。"""
    calls: list[list[str]] = []

    def run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        arguments = list(argv[1:])
        if arguments == ["--version"]:
            return subprocess.CompletedProcess(argv, 0, stdout="herdr 0.9.5\n", stderr="")
        if arguments == ["status"]:
            return subprocess.CompletedProcess(argv, 0, stdout="server: running\n", stderr="")
        if arguments == ["pane", "current", "--current"]:
            if current_pane_id is None:
                return subprocess.CompletedProcess(
                    argv, 1, stdout="", stderr=_PANE_CURRENT_NOT_FOUND + "\n"
                )
            response = {
                "id": "cli:pane:current",
                "result": {"type": "pane_current", "pane": {"pane_id": current_pane_id}},
            }
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(response), stderr="")
        if arguments[:3] == ["pane", "process-info", "--pane"]:
            if process_info_fails:
                return subprocess.CompletedProcess(
                    argv, 1, stdout="", stderr=_PROCESS_INFO_NOT_FOUND
                )
            info: dict[str, object] = {"pane_id": arguments[3], "foreground_processes": []}
            if shell_pid is not _MISSING:
                info["shell_pid"] = shell_pid
            response = {
                "id": "cli:pane:process_info",
                "result": {"type": "pane_process_info", "process_info": info},
            }
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(response), stderr="")
        return subprocess.CompletedProcess(
            argv, 1, stdout="", stderr=f"unexpected fake herdr call: {arguments!r}"
        )

    return run, calls


def _ancestry_stat_reader(chain: dict[int, int]) -> object:
    """``chain``（pid → ppid）から stat 行を返す reader。自プロセスは ``chain[0]`` を ppid にする。"""

    def read_stat(pid: int) -> str:
        if pid == os.getpid():
            return _proc_stat_line(pid, chain[0])
        if pid not in chain:
            raise FileNotFoundError(pid)
        return _proc_stat_line(pid, chain[pid])

    return read_stat


@pytest.fixture
def herdr_caller_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Herdr pane 内の起動元として ``HERDR_ENV`` と古い ``HERDR_PANE_ID`` を設定する。"""
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_PANE_ID", _STALE_PANE_ID)
    monkeypatch.delenv("HERDR_BIN_PATH", raising=False)


@pytest.mark.small
class TestStaleOriginPaneDiagnostic:
    """Issue #659: 起動前確認の ``pane_not_found`` に ID・原因の候補・回避策を載せる。"""

    @pytest.mark.usefixtures("herdr_caller_env")
    def test_preflight_pane_not_found_explains_stale_pane_id(self) -> None:
        """再現テスト: #575 の OB（Herdr の JSON だけ）ではなく診断つきのエラーになる。"""
        run, calls = _fake_herdr_cli(current_pane_id=None)
        with (
            patch(f"{_HERDR}.shutil.which", return_value="/herdr"),
            patch(f"{_HERDR}.subprocess.run", side_effect=run),
            pytest.raises(CLIExecutionError) as exc_info,
        ):
            _preflight_herdr()

        error = exc_info.value
        message = str(error)
        assert type(error) is CLIExecutionError
        assert error.returncode == 1
        assert message.startswith("Step 'interactive_terminal' CLI exited with code 1: ")
        assert f"HERDR_PANE_ID='{_STALE_PANE_ID}'" in message
        assert _STALE_PANE_CAUSE in message
        for workaround in _STALE_PANE_WORKAROUNDS:
            assert workaround in message
        assert _PANE_CURRENT_NOT_FOUND in message
        assert "\n" not in message
        assert error.stderr.strip() == _PANE_CURRENT_NOT_FOUND
        assert isinstance(error.__cause__, CLIExecutionError)
        assert calls[-1] == ["/herdr", "pane", "current", "--current"]

    @pytest.mark.usefixtures("herdr_caller_env")
    def test_diagnostic_does_not_leak_other_environment_values(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sentinel = "sentinel-secret-value-659"
        monkeypatch.setenv("KAJI_TEST_SECRET_TOKEN", sentinel)
        monkeypatch.setenv("HERDR_WORKSPACE_ID", sentinel)
        run, _calls = _fake_herdr_cli(current_pane_id=None)
        with (
            patch(f"{_HERDR}.shutil.which", return_value="/herdr"),
            patch(f"{_HERDR}.subprocess.run", side_effect=run),
            pytest.raises(CLIExecutionError) as exc_info,
        ):
            _preflight_herdr()

        assert sentinel not in str(exc_info.value)
        assert sentinel not in exc_info.value.stderr

    def test_message_quotes_control_characters_and_truncates_long_ids(self) -> None:
        message = _stale_origin_pane_message(
            "w1:p\x1b[31m" + "x" * 500, herdr_response=_PANE_CURRENT_NOT_FOUND
        )
        assert "\x1b" not in message
        assert "\\x1b" in message
        assert "x" * 200 not in message
        assert "\n" not in message

    def test_message_is_fixed_except_pane_id(self) -> None:
        """incident fingerprint: pane ID 以外は固定文（同じ ID の再発は同じ文になる）。"""
        first = _stale_origin_pane_message("w1:pA", herdr_response=_PANE_CURRENT_NOT_FOUND)
        second = _stale_origin_pane_message("w1:pB", herdr_response=_PANE_CURRENT_NOT_FOUND)
        assert first.replace("w1:pA", "w1:pB") == second
        assert first == _stale_origin_pane_message(
            "w1:pA", herdr_response=_PANE_CURRENT_NOT_FOUND + "\n"
        )

    @pytest.mark.parametrize(
        "stderr",
        [
            '{"error":{"code":"internal","message":"boom"},"id":"cli:pane:current"}',
            "server not running",
        ],
    )
    @pytest.mark.usefixtures("herdr_caller_env")
    def test_other_pane_current_failures_pass_through_unchanged(self, stderr: str) -> None:
        def run(argv: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
            if argv[1:] == ["--version"]:
                return subprocess.CompletedProcess(argv, 0, stdout="herdr 0.9.5\n", stderr="")
            if argv[1:] == ["status"]:
                return subprocess.CompletedProcess(argv, 0, stdout="ok\n", stderr="")
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr=stderr)

        with (
            patch(f"{_HERDR}.shutil.which", return_value="/herdr"),
            patch(f"{_HERDR}.subprocess.run", side_effect=run),
            pytest.raises(CLIExecutionError) as exc_info,
        ):
            _preflight_herdr()

        assert (
            str(exc_info.value) == f"Step 'interactive_terminal' CLI exited with code 1: {stderr}"
        )
        assert exc_info.value.summary is None

    @pytest.mark.usefixtures("herdr_caller_env")
    def test_execute_does_not_create_agent_pane_on_stale_pane_id(self, tmp_path: Path) -> None:
        prompt_path = tmp_path / "prompt.txt"
        prompt_path.write_text("do work", encoding="utf-8")
        run, calls = _fake_herdr_cli(current_pane_id=None)
        with (
            patch(f"{_HERDR}.shutil.which", return_value="/herdr"),
            patch(f"{_HERDR}.subprocess.run", side_effect=run),
            patch(f"{_HERDR}._launch_herdr_pane") as launch,
            pytest.raises(CLIExecutionError, match="HERDR_PANE_ID='w1:pZZZ'"),
        ):
            execute_interactive_terminal_herdr(
                step=Step(id="design", skill="design", agent="claude"),
                prompt_path=prompt_path,
                verdict_path=tmp_path / "verdict.yaml",
                workdir=tmp_path,
                timeout=30,
            )

        launch.assert_not_called()
        assert not any("split" in call for call in calls)
        assert [call[1:] for call in calls] == [
            ["--version"],
            ["status"],
            ["pane", "current", "--current"],
        ]
        assert not (tmp_path / "pane-metadata.json").exists()


@pytest.mark.small
class TestOriginPaneCallerCases:
    """Issue #659: 正しい起動元 / 存在しない ID / 存在するが配下にいない ID / 未設定 の比較。"""

    _SHELL_PID = 4242

    def _preflight(
        self, *, current_pane_id: str | None, chain: dict[int, int]
    ) -> tuple[tuple[str, str, str], list[list[str]]]:
        run, calls = _fake_herdr_cli(current_pane_id=current_pane_id, shell_pid=self._SHELL_PID)
        with (
            patch(f"{_HERDR}.shutil.which", return_value="/herdr"),
            patch(f"{_HERDR}.subprocess.run", side_effect=run),
            patch(f"{_HERDR}._read_process_stat", side_effect=_ancestry_stat_reader(chain)),
            patch(f"{_HERDR}._proc_root_available", return_value=True),
        ):
            return _preflight_herdr(), calls

    @pytest.mark.usefixtures("herdr_caller_env")
    def test_correct_origin_passes_without_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.DEBUG, logger="kaji.interactive_terminal"):
            result, calls = self._preflight(
                current_pane_id=_STALE_PANE_ID, chain={0: 900, 900: self._SHELL_PID, 4242: 1}
            )

        assert result == ("/herdr", _STALE_PANE_ID, "herdr 0.9.5")
        assert calls[-1] == ["/herdr", "pane", "process-info", "--pane", _STALE_PANE_ID]
        assert not [r for r in caplog.records if r.levelno >= logging.WARNING]

    @pytest.mark.usefixtures("herdr_caller_env")
    def test_nonexistent_pane_id_raises_diagnostic(self) -> None:
        with pytest.raises(CLIExecutionError, match="pane_not_found from `herdr pane current`"):
            self._preflight(current_pane_id=None, chain={0: 1})

    @pytest.mark.usefixtures("herdr_caller_env")
    def test_existing_pane_not_ancestor_warns_and_continues(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """実測 C: 照合は通る。止めずに WARNING を 1 回出すことを期待値として固定する。"""
        with caplog.at_level(logging.DEBUG, logger="kaji.interactive_terminal"):
            result, _calls = self._preflight(current_pane_id=_STALE_PANE_ID, chain={0: 900, 900: 1})

        assert result == ("/herdr", _STALE_PANE_ID, "herdr 0.9.5")
        warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warnings) == 1
        text = warnings[0].getMessage()
        assert f"HERDR_PANE_ID='{_STALE_PANE_ID}'" in text
        assert "next to that pane" in text
        assert _STALE_PANE_CAUSE in text
        for workaround in _STALE_PANE_WORKAROUNDS:
            assert workaround in text

    def test_unset_pane_id_fails_before_herdr(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HERDR_ENV", "1")
        monkeypatch.delenv("HERDR_PANE_ID", raising=False)
        with (
            patch(f"{_HERDR}.subprocess.run") as run,
            pytest.raises(HerdrSessionRequiredError, match="HERDR_PANE_ID is not set"),
        ):
            _preflight_herdr()

        run.assert_not_called()


@pytest.mark.small
class TestOriginPaneRelationUnknown:
    """Issue #659: 判定できないときは警告も停止もしない。"""

    @pytest.mark.parametrize(
        ("process_info_fails", "shell_pid"),
        [(True, 4242), (False, _MISSING), (False, "4242"), (False, True)],
    )
    @pytest.mark.usefixtures("herdr_caller_env")
    def test_process_info_problems_are_unknown(
        self, caplog: pytest.LogCaptureFixture, process_info_fails: bool, shell_pid: object
    ) -> None:
        run, _calls = _fake_herdr_cli(
            current_pane_id=_STALE_PANE_ID,
            shell_pid=shell_pid,
            process_info_fails=process_info_fails,
        )
        with (
            caplog.at_level(logging.DEBUG, logger="kaji.interactive_terminal"),
            patch(f"{_HERDR}.shutil.which", return_value="/herdr"),
            patch(f"{_HERDR}.subprocess.run", side_effect=run),
            patch(f"{_HERDR}._read_process_stat", side_effect=_ancestry_stat_reader({0: 1})),
            patch(f"{_HERDR}._proc_root_available", return_value=True),
        ):
            assert _preflight_herdr()[1] == _STALE_PANE_ID

        assert not [r for r in caplog.records if r.levelno >= logging.WARNING]

    def test_process_info_os_error_is_unknown(self) -> None:
        with patch(f"{_HERDR}._get_herdr_process_info", side_effect=OSError("gone")):
            assert _origin_pane_relation("/herdr", "w1:p1") == "unknown"

    def test_missing_proc_is_unknown(self) -> None:
        with (
            patch(f"{_HERDR}._get_herdr_process_info", return_value={"shell_pid": 4242}),
            patch(f"{_HERDR}._proc_root_available", return_value=False),
            patch(f"{_HERDR}._read_process_stat") as read_stat,
        ):
            assert _origin_pane_relation("/herdr", "w1:p1") == "unknown"

        read_stat.assert_not_called()

    @pytest.mark.parametrize(
        "read_stat_effect",
        [PermissionError("denied"), FileNotFoundError("gone"), ["garbage without paren"]],
    )
    def test_unreadable_or_broken_stat_is_unknown(self, read_stat_effect: object) -> None:
        with (
            patch(f"{_HERDR}._get_herdr_process_info", return_value={"shell_pid": 4242}),
            patch(f"{_HERDR}._proc_root_available", return_value=True),
            patch(f"{_HERDR}._read_process_stat", side_effect=read_stat_effect),
        ):
            assert _origin_pane_relation("/herdr", "w1:p1") == "unknown"

    def test_ancestor_cycle_is_unknown(self) -> None:
        chain = {0: 900, 900: 901, 901: 900}
        with (
            patch(f"{_HERDR}._get_herdr_process_info", return_value={"shell_pid": 4242}),
            patch(f"{_HERDR}._proc_root_available", return_value=True),
            patch(f"{_HERDR}._read_process_stat", side_effect=_ancestry_stat_reader(chain)),
        ):
            assert _origin_pane_relation("/herdr", "w1:p1") == "unknown"

    def test_unbounded_ancestry_is_unknown(self) -> None:
        def read_stat(pid: int) -> str:
            return _proc_stat_line(pid, pid + 1)

        with (
            patch(f"{_HERDR}._get_herdr_process_info", return_value={"shell_pid": 4242}),
            patch(f"{_HERDR}._proc_root_available", return_value=True),
            patch(f"{_HERDR}._read_process_stat", side_effect=read_stat),
        ):
            assert _origin_pane_relation("/herdr", "w1:p1", pid=10) == "unknown"


@pytest.mark.small
class TestParseProcStatPpid:
    """Issue #659: ``/proc/<pid>/stat`` の第 4 欄（ppid）を取り出す。"""

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (_proc_stat_line(10, 7), 7),
            (_proc_stat_line(10, 7, comm="my proc (x) y"), 7),
            (_proc_stat_line(10, 0, comm=") )"), 0),
            ("10 (sh) S 7", 7),
        ],
    )
    def test_extracts_ppid(self, text: str, expected: int) -> None:
        assert _parse_proc_stat_ppid(text) == expected

    @pytest.mark.parametrize(
        "text", ["", "10 sh S 7", "10 (sh) S", "10 (sh) S abc", "10 (sh) S -3"]
    )
    def test_broken_stat_is_none(self, text: str) -> None:
        assert _parse_proc_stat_ppid(text) is None


@pytest.mark.medium
@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="requires Linux /proc")
def test_real_proc_ancestry_contains_parent_pid() -> None:
    """Issue #659: 実際の ``/proc`` から自プロセスの祖先に ``os.getppid()`` が含まれる。"""
    ancestors = _process_ancestor_pids(os.getpid())

    assert ancestors is not None
    assert ancestors[0] == os.getppid()
    assert ancestors[-1] <= 1


@pytest.mark.medium
def test_fake_herdr_executable_pane_not_found_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #659: 実際の ``_run_herdr`` の subprocess 経由でも診断つきのエラーになる。"""
    fake_herdr = tmp_path / "herdr"
    fake_herdr.write_text(
        "#!/bin/sh\n"
        'case "$*" in\n'
        '  "--version") echo "herdr 0.9.5" ;;\n'
        '  "status") echo "server: running" ;;\n'
        f"  \"pane current --current\") echo '{_PANE_CURRENT_NOT_FOUND}' >&2; exit 1 ;;\n"
        '  *) echo "unexpected: $*" >&2; exit 2 ;;\n'
        "esac\n",
        encoding="utf-8",
    )
    fake_herdr.chmod(0o755)
    monkeypatch.setenv("HERDR_BIN_PATH", str(fake_herdr))
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_PANE_ID", _STALE_PANE_ID)

    with pytest.raises(CLIExecutionError) as exc_info:
        _preflight_herdr()

    message = str(exc_info.value)
    assert f"HERDR_PANE_ID='{_STALE_PANE_ID}'" in message
    assert _STALE_PANE_CAUSE in message
    for workaround in _STALE_PANE_WORKAROUNDS:
        assert workaround in message
    assert _PANE_CURRENT_NOT_FOUND in message
