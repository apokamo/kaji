"""Tests for the empty-body check of ``kaji issue edit`` (Issue #719).

Medium: from ``kaji issue`` down to the ``gh`` call, with real files, pipes and stdin.
The option parsing is covered by ``tests/test_issue_edit_args.py``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pytest

from kaji_harness.commands.issue import _handle_issue
from kaji_harness.commands.main import main

pytestmark = pytest.mark.medium

_REPO_FLAG = ["--repo", "o/r"]


@dataclass
class _Call:
    """One ``gh`` call and the body that ``gh`` would have read."""

    args: list[str]
    stdin: bytes | None
    body: bytes | None = None
    base_dir: str | None = None


class _FakeGh:
    """Record every ``gh`` call except the version check of the provider."""

    def __init__(self) -> None:
        self.calls: list[_Call] = []
        self.returncode = 0
        self.error: BaseException | None = None

    def run(self, cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == "gh", cmd
        if cmd[1] == "--version":
            return subprocess.CompletedProcess(cmd, 0, "gh version 2.80.0 (2025-09-01)\n", "")
        stdin = kwargs.get("input")
        assert stdin is None or isinstance(stdin, bytes)
        call = _Call(cmd[1:], stdin)
        if "--body-file" in cmd:
            # Like gh: open the path as it is, and take the directory from its text only.
            path = cmd[cmd.index("--body-file") + 1]
            call.body = stdin
            if path not in ("", "-"):
                call.body = Path(path).read_bytes()
                call.base_dir = os.path.normpath(os.path.dirname(path))
        self.calls.append(call)
        if self.error is not None:
            raise self.error
        return subprocess.CompletedProcess(cmd, self.returncode, "", "")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "repo"
    (path / ".kaji").mkdir(parents=True)
    (path / ".kaji" / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "o/r"\n'
    )
    monkeypatch.chdir(path)
    monkeypatch.setenv("PWD", str(path))
    return path


@pytest.fixture
def gh(repo: Path) -> Iterator[_FakeGh]:
    fake = _FakeGh()
    with (
        patch("shutil.which", return_value="/usr/bin/gh"),
        patch("subprocess.run", side_effect=fake.run),
    ):
        yield fake


@pytest.fixture
def stdin_fd() -> Iterator[int]:
    """Give the write end of a pipe connected to the process's standard input."""
    saved = os.dup(0)
    read_end, write_end = os.pipe()
    os.dup2(read_end, 0)
    os.close(read_end)
    try:
        with open(0, encoding="utf-8", closefd=False) as stream, patch("sys.stdin", stream):
            yield write_end
    finally:
        os.dup2(saved, 0)
        os.close(saved)


@pytest.fixture
def os_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use an empty directory as the temporary area of the OS."""
    path = tmp_path / "os-tmp"
    path.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(path))
    return path


def _write_to_pipe(path: Path, data: bytes) -> threading.Thread:
    """Create a named pipe that gives ``data`` to one reader."""
    os.mkfifo(path)
    writer = threading.Thread(target=path.write_bytes, args=(data,), daemon=True)
    writer.start()
    return writer


def _feed(write_end: int, data: bytes) -> None:
    os.write(write_end, data)
    os.close(write_end)


def _feed_with_pauses(write_end: int, chunks: list[bytes]) -> None:
    """Make the standard input non-blocking, and pause before each chunk and before EOF."""
    os.set_blocking(0, False)

    def write() -> None:
        for chunk in chunks:
            time.sleep(0.1)
            os.write(write_end, chunk)
        time.sleep(0.1)
        os.close(write_end)

    threading.Thread(target=write, daemon=True).start()


_EMPTY = [b"", b"\n", b" \t\r\n\n", "\u3000\n".encode()]


class TestEmptyBodyIsRefused:
    @staticmethod
    def _assert_refused(rc: int, gh: _FakeGh, capsys: pytest.CaptureFixture[str]) -> None:
        out, err = capsys.readouterr()
        assert (rc, gh.calls, out) == (2, [], "")
        assert "not updated" in err
        assert "Fetch the current Issue body again" in err
        assert "gh issue edit" in err

    @pytest.mark.parametrize("body", _EMPTY)
    @pytest.mark.parametrize("option", ["--body", "-b"])
    def test_body(
        self, gh: _FakeGh, capsys: pytest.CaptureFixture[str], option: str, body: bytes
    ) -> None:
        rc = _handle_issue(["edit", "1", "--commit", option, body.decode()])
        self._assert_refused(rc, gh, capsys)

    @pytest.mark.parametrize("body", _EMPTY)
    @pytest.mark.parametrize("option", ["--body-file", "-F"])
    def test_body_file(
        self,
        gh: _FakeGh,
        repo: Path,
        capsys: pytest.CaptureFixture[str],
        option: str,
        body: bytes,
    ) -> None:
        (repo / "body.md").write_bytes(body)
        rc = _handle_issue(["edit", "1", "--commit", option, "body.md"])
        self._assert_refused(rc, gh, capsys)

    @pytest.mark.parametrize("body", _EMPTY)
    @pytest.mark.parametrize("option", ["--body-file", "-F"])
    def test_standard_input(
        self,
        gh: _FakeGh,
        stdin_fd: int,
        capsys: pytest.CaptureFixture[str],
        option: str,
        body: bytes,
    ) -> None:
        _feed(stdin_fd, body)
        rc = _handle_issue(["edit", "1", "--commit", option, "-"])
        self._assert_refused(rc, gh, capsys)

    @pytest.mark.parametrize("chunks", [[], [b"\n", b" \n"]])
    def test_non_blocking_standard_input(
        self,
        gh: _FakeGh,
        stdin_fd: int,
        capsys: pytest.CaptureFixture[str],
        chunks: list[bytes],
    ) -> None:
        _feed_with_pauses(stdin_fd, chunks)
        rc = _handle_issue(["edit", "1", "--commit", "--body-file", "-"])
        self._assert_refused(rc, gh, capsys)

    @pytest.mark.parametrize("attach", [[], ["--attach", "shot.png"]])
    def test_named_pipe(
        self,
        gh: _FakeGh,
        repo: Path,
        os_tmp: Path,
        capsys: pytest.CaptureFixture[str],
        attach: list[str],
    ) -> None:
        _write_to_pipe(repo / "in.pipe", b"\n")
        with patch("tempfile.TemporaryDirectory") as temporary_directory:
            rc = _handle_issue(["edit", "1", "--body-file", "in.pipe", *attach])
        self._assert_refused(rc, gh, capsys)
        temporary_directory.assert_not_called()

    def test_the_whole_command_is_refused(
        self, gh: _FakeGh, repo: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (repo / "body.md").touch()
        rc = _handle_issue(
            ["edit", "1", "--title", "t", "-F", "body.md", "--add-label", "l", "--attach", "a.png"]
        )
        self._assert_refused(rc, gh, capsys)

    @pytest.mark.parametrize(
        "args",
        [
            ["--", "edit", "1", "--body", ""],
            ["--commit", "--", "edit", "1", "--body", ""],
            ["-R", "o/r", "edit", "1", "--body", ""],
        ],
    )
    def test_arguments_before_the_subcommand(
        self, gh: _FakeGh, capsys: pytest.CaptureFixture[str], args: list[str]
    ) -> None:
        # Not main(): argparse itself rejects an option right after "kaji issue".
        self._assert_refused(_handle_issue(args), gh, capsys)


class TestUnchangedForwarding:
    @pytest.mark.parametrize(
        ("args", "forwarded"),
        [
            # gh stops reading options at a "--" that kaji does not remove.
            (
                ["edit", "1", "--title", "x", "--", "--body", ""],
                ["edit", "1", "--title", "x", "--", "--body", ""],
            ),
            (["--", "--", "edit", "1", "--body", ""], ["--", "edit", "1", "--body", ""]),
            (["edit", "1", "--add-label", "l", "--commit"], ["edit", "1", "--add-label", "l"]),
            (["edit", "1", "--title", "--body"], ["edit", "1", "--title", "--body"]),
            (["edit", "1", "--body-file", ""], None),
            (["edit", "1", "--body", " x\r\n"], None),
            (["edit", "1", "--body", "-x"], None),
            # gh reports both options as an error, so kaji reads neither.
            (["edit", "1", "--body", "", "--body-file", "-"], None),
            (["comment", "1", "--body", ""], None),
            (["create", "--title", "t", "--body", ""], None),
        ],
    )
    def test_arguments_and_stdin_are_left_alone(
        self, gh: _FakeGh, stdin_fd: int, args: list[str], forwarded: list[str] | None
    ) -> None:
        _feed(stdin_fd, b"typed")
        assert _handle_issue(args) == 0
        [call] = gh.calls
        assert call.args == ["issue", *(forwarded or args), *_REPO_FLAG]
        assert call.stdin is None
        assert os.read(0, 100) == b"typed"

    def test_pr_edit(self, gh: _FakeGh) -> None:
        assert main(["pr", "edit", "1", "--body", ""]) == 0
        assert gh.calls == [_Call(["pr", "edit", "1", "--body", "", *_REPO_FLAG], None)]

    def test_exit_code_of_gh(self, gh: _FakeGh) -> None:
        gh.returncode = 4
        assert _handle_issue(["edit", "1", "--title", "x"]) == 4
        assert _handle_issue(["edit", "1", "--body", "x"]) == 4


_BODY = " \n本文 👩‍💻\r\n![画面](./shot.png)\n\n".encode()


class TestBodyFile:
    @pytest.mark.parametrize("attach", [[], ["--attach", "shot.png"]])
    @pytest.mark.parametrize("name", ["body.md", "link.md"])
    def test_regular_file_keeps_the_arguments(
        self, gh: _FakeGh, repo: Path, name: str, attach: list[str]
    ) -> None:
        (repo / "body.md").write_bytes(_BODY)
        (repo / "link.md").symlink_to("body.md")
        args = ["edit", "1", "--body-file", name, *attach]
        assert _handle_issue(args) == 0
        assert gh.calls == [_Call(["issue", *args, *_REPO_FLAG], None, _BODY, ".")]

    def test_regular_file_under_dev(self, gh: _FakeGh) -> None:
        if not os.access("/dev/shm", os.W_OK):
            pytest.skip("/dev/shm is not writable here")
        with tempfile.TemporaryDirectory(dir="/dev/shm") as directory:
            path = f"{directory}/body.md"
            Path(path).write_bytes(_BODY)
            assert _handle_issue(["edit", "1", "--body-file", path]) == 0
        assert gh.calls[0].args[3:5] == ["--body-file", path]

    def test_bytes_that_are_not_utf8(self, gh: _FakeGh, repo: Path) -> None:
        (repo / "body.md").write_bytes(b"\xff\n")
        assert _handle_issue(["edit", "1", "--body-file", "body.md"]) == 0
        assert gh.calls[0].body == b"\xff\n"

    @pytest.mark.parametrize("name", ["-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"])
    @pytest.mark.parametrize("attach", [[], ["--attach", "shot.png"]])
    def test_open_input_goes_to_stdin(
        self, gh: _FakeGh, stdin_fd: int, name: str, attach: list[str]
    ) -> None:
        if not os.path.exists(os.path.dirname(name) or "."):
            pytest.skip(f"{name} does not exist here")
        _feed(stdin_fd, _BODY)
        assert _handle_issue(["edit", "1", "--body-file", name, *attach]) == 0
        args = ["issue", "edit", "1", "--body-file", "-", *attach, *_REPO_FLAG]
        assert gh.calls == [_Call(args, _BODY, _BODY)]

    def test_non_blocking_stdin_is_read_to_the_end(self, gh: _FakeGh, stdin_fd: int) -> None:
        # The first chunk is blank, and the second one ends inside a character.
        _feed_with_pauses(stdin_fd, [_BODY[:2], _BODY[2:4], _BODY[4:]])
        assert _handle_issue(["edit", "1", "--body-file", "-"]) == 0
        assert [call.body for call in gh.calls] == [_BODY]
        # The flag is shared with the other processes that hold the same input.
        assert not os.get_blocking(0)

    @pytest.mark.parametrize("name", ["missing.md", "."])
    def test_unreadable_file(
        self, gh: _FakeGh, capsys: pytest.CaptureFixture[str], name: str
    ) -> None:
        assert _handle_issue(["edit", "1", "--body-file", name]) == 2
        assert gh.calls == []
        assert f"cannot read --body-file '{name}'" in capsys.readouterr().err


class TestNamedPipe:
    def test_without_attach_goes_to_stdin(self, gh: _FakeGh, repo: Path, os_tmp: Path) -> None:
        _write_to_pipe(repo / "in.pipe", _BODY)
        assert _handle_issue(["edit", "1", "--body-file", "in.pipe"]) == 0
        assert gh.calls == [
            _Call(["issue", "edit", "1", "--body-file", "-", *_REPO_FLAG], _BODY, _BODY)
        ]

    @pytest.mark.parametrize("body", [_BODY, b"no reference"])
    @pytest.mark.parametrize("writable", [True, False])
    @pytest.mark.parametrize("spelling", ["absolute", "relative", "parent", "symlink"])
    def test_with_attach_keeps_the_base_directory(
        self,
        gh: _FakeGh,
        repo: Path,
        os_tmp: Path,
        monkeypatch: pytest.MonkeyPatch,
        spelling: str,
        writable: bool,
        body: bytes,
    ) -> None:
        notes = repo / "notes"
        notes.mkdir()
        _write_to_pipe(notes / "in.pipe", body)
        path, base = {
            "absolute": (f"{notes}/in.pipe", notes),
            "relative": ("notes/in.pipe", notes),
            "parent": ("../repo/./notes//in.pipe", notes),
            "symlink": ("notes/in.pipe", repo.parent / "alias" / "notes"),
        }[spelling]
        if spelling == "symlink":
            (repo.parent / "alias").symlink_to(repo)
            monkeypatch.chdir(repo.parent / "alias")
            monkeypatch.setenv("PWD", str(repo.parent / "alias"))
        if not writable:
            notes.chmod(0o500)
        try:
            rc = _handle_issue(["edit", "1", "--body-file", path, "--attach", "notes/shot.png"])
            entries = [entry.name for entry in notes.iterdir()]
        finally:
            notes.chmod(0o700)
        [call] = gh.calls
        assert (rc, call.stdin, call.body, call.base_dir) == (0, None, body, str(base))
        assert call.args[:3] == ["issue", "edit", "1"]
        assert call.args[5:] == ["--attach", "notes/shot.png", *_REPO_FLAG]
        assert entries == ["in.pipe"]
        assert list(os_tmp.iterdir()) == []

    def test_wrong_pwd_is_ignored(
        self, gh: _FakeGh, repo: Path, os_tmp: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _write_to_pipe(repo / "in.pipe", _BODY)
        monkeypatch.setenv("PWD", str(repo.parent))
        assert _handle_issue(["edit", "1", "--body-file", "in.pipe", "--attach", "a.png"]) == 0
        assert gh.calls[0].base_dir == os.path.realpath(repo)

    @pytest.mark.parametrize(
        ("returncode", "error", "rc"), [(1, None, 1), (0, OSError("cannot exec"), 3)]
    )
    def test_stored_body_is_removed_after_a_failure(
        self,
        gh: _FakeGh,
        repo: Path,
        os_tmp: Path,
        returncode: int,
        error: OSError | None,
        rc: int,
    ) -> None:
        gh.returncode, gh.error = returncode, error
        _write_to_pipe(repo / "in.pipe", _BODY)
        assert _handle_issue(["edit", "1", "--body-file", "in.pipe", "--attach", "a.png"]) == rc
        assert gh.calls[0].body == _BODY
        assert list(os_tmp.iterdir()) == []

    def test_stored_body_is_removed_after_an_interrupt(
        self, gh: _FakeGh, repo: Path, os_tmp: Path
    ) -> None:
        gh.error = KeyboardInterrupt()
        _write_to_pipe(repo / "in.pipe", _BODY)
        with pytest.raises(KeyboardInterrupt):
            _handle_issue(["edit", "1", "--body-file", "in.pipe", "--attach", "a.png"])
        assert list(os_tmp.iterdir()) == []

    @pytest.mark.parametrize("failure", ["no-directory", "half-way"])
    def test_temporary_area_is_not_writable(
        self,
        gh: _FakeGh,
        repo: Path,
        os_tmp: Path,
        capsys: pytest.CaptureFixture[str],
        failure: str,
    ) -> None:
        _write_to_pipe(repo / "in.pipe", _BODY)
        args = ["edit", "1", "--body-file", "in.pipe", "--attach", "a.png"]
        if failure == "no-directory":
            shutil.rmtree(os_tmp)
            rc = _handle_issue(args)
        else:
            with patch("os.symlink", side_effect=OSError("No space left on device")):
                rc = _handle_issue(args)
            assert list(os_tmp.iterdir()) == []
        assert (rc, gh.calls) == (3, [])
        assert "not updated" in capsys.readouterr().err
