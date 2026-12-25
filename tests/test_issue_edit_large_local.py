"""Large-local: ``kaji issue edit`` as a real process with a stub ``gh`` (Issue #719).

The stub keeps the Issue body in a file, so the tests see whether an existing body survives. For
attachments it follows gh v2.108.0: it opens ``--body-file`` as it is, takes the base directory
from the text of the path, and looks for a reference there first and then in the working
directory. No network access.

large_forge is not added: every run would rewrite the body of a real Issue. That ``gh`` reads the
body from the standard input is documented, and ``GitHubProvider.edit_issue`` relies on it too.
"""

from __future__ import annotations

import os
import select
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.conftest import checkout_env

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_MAX_ARG_BYTES = 131_072
_ORIGINAL = "## 概要\r\n\n元の本文 👩‍💻\n".encode()
_LONG = ("日本語の行 👩‍💻\u2028区切り\r\n" * 4000 + "\n\n").encode()

_STUB_GH = r"""#!/usr/bin/env python3
import os, re, sys

args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("gh version 2.80.0 (2025-09-01)")
    sys.exit(0)
assert args[:2] == ["issue", "edit"], args
body, attached = None, []
rest = iter(args[2:])
for arg in rest:
    if arg == "--body":
        body = os.fsencode(next(rest))
    elif arg == "--body-file":
        path = next(rest)
        base = "" if path == "-" else os.path.normpath(os.path.dirname(path) or ".")
        if path == "-":
            body = sys.stdin.buffer.read()
        else:
            with open(path, "rb") as f:
                body = f.read()
    elif arg == "--attach":
        attached.append(os.path.abspath(next(rest)))
if body is None:
    print("https://github.com/o/r/issues/1")
    sys.stderr.write("stub warning\n")
    sys.exit(7)

def upload(match):
    reference = match.group(1).decode()
    for directory in ([base] if base else []) + ["."]:
        if os.path.abspath(os.path.join(directory, reference)) in attached:
            return b"(uploaded:" + reference.encode() + b")"
    return match.group(0)

if attached:
    body = re.sub(rb"\((\./[^)]+)\)", upload, body)
with open(os.environ["STUB_GH_BODY"], "wb") as f:
    f.write(body)
"""


@dataclass
class _World:
    """A project directory, and the file in which the stub keeps the Issue body."""

    repo: Path
    body_path: Path
    env: dict[str, str]

    @property
    def body(self) -> bytes:
        return self.body_path.read_bytes()

    def kaji(self, *args: str, stdin: bytes = b"") -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-m", "kaji_harness.cli_main", "issue", *args],
            cwd=self.repo,
            env=self.env,
            input=stdin,
            capture_output=True,
            check=False,
            timeout=60,
        )


@pytest.fixture
def world(tmp_path: Path) -> _World:
    stub = tmp_path / "bin" / "gh"
    stub.parent.mkdir()
    stub.write_text(_STUB_GH, encoding="utf-8")
    stub.chmod(0o755)
    repo = tmp_path / "repo"
    (repo / ".kaji").mkdir(parents=True)
    (repo / ".kaji" / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "o/r"\n'
    )
    body_path = tmp_path / "issue-body"
    body_path.write_bytes(_ORIGINAL)
    (tmp_path / "os-tmp").mkdir()
    env = {
        **checkout_env(),
        "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
        "PWD": str(repo),
        "STUB_GH_BODY": str(body_path),
        "TMPDIR": str(tmp_path / "os-tmp"),
    }
    return _World(repo, body_path, env)


@pytest.mark.parametrize(
    "args",
    [
        ["edit", "1", "--commit", "--body-file", "empty.md"],
        ["edit", "1", "--commit", "--body-file", "-"],
        ["edit", "1", "--commit", "--body-file", "/dev/stdin"],
        ["edit", "1", "--commit", "--body", ""],
        ["edit", "1", "--commit", "--add-label", "l", "-b", " \n"],
        ["--", "edit", "1", "--commit", "--body", ""],
    ],
)
def test_empty_body_keeps_the_existing_body(world: _World, args: list[str]) -> None:
    (world.repo / "empty.md").touch()
    proc = world.kaji(*args)
    assert proc.returncode == 2
    assert b"refused an empty body" in proc.stderr
    assert world.body == _ORIGINAL


@pytest.mark.parametrize("source", ["body.md", "-", "/dev/stdin"])
def test_long_body_arrives_unchanged(world: _World, source: str) -> None:
    assert len(_LONG) > _MAX_ARG_BYTES
    (world.repo / "body.md").write_bytes(_LONG)
    proc = world.kaji("edit", "1", "--commit", "--body-file", source, stdin=_LONG)
    assert proc.returncode == 0, proc.stderr
    assert world.body == _LONG


def test_non_blocking_stdin_is_read_to_the_end(world: _World) -> None:
    read_end, write_end = os.pipe()
    os.set_blocking(read_end, False)
    os.write(write_end, b"first chunk\n")
    command = [
        sys.executable,
        "-m",
        "kaji_harness.cli_main",
        "issue",
        "edit",
        "1",
        "--body-file",
        "-",
    ]
    with subprocess.Popen(command, cwd=world.repo, env=world.env, stdin=read_end) as proc:
        try:
            deadline = time.monotonic() + 60
            while select.select([read_end], [], [], 0)[0]:
                assert time.monotonic() < deadline, "kaji did not read the first chunk"
                time.sleep(0.05)
            time.sleep(0.2)
            os.write(write_end, b"second chunk\n")
        finally:
            os.close(write_end)
            os.close(read_end)
        assert proc.wait(timeout=60) == 0
    assert world.body == b"first chunk\nsecond chunk\n"


def test_edit_without_a_body_returns_what_gh_returns(world: _World) -> None:
    proc = world.kaji("edit", "1", "--commit", "--add-label", "l")
    assert proc.returncode == 7
    assert proc.stdout == b"https://github.com/o/r/issues/1\n"
    assert proc.stderr == b"stub warning\n"
    assert world.body == _ORIGINAL


@pytest.fixture(params=["directory", "dev-shm", "pipe", "pipe-in-read-only-directory"])
def attachment(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Path]:
    """Give a body path outside the working directory, next to ``shot.png``."""
    body = b"![shot](./shot.png)\n"
    parent = tmp_path
    if request.param == "dev-shm":
        parent = Path("/dev/shm")
        if not os.access(parent, os.W_OK):
            pytest.skip("/dev/shm is not writable here")
    with tempfile.TemporaryDirectory(dir=parent) as directory:
        notes = Path(directory)
        (notes / "shot.png").touch()
        path = notes / "body.md"
        if request.param.startswith("pipe"):
            os.mkfifo(path)
            threading.Thread(target=path.write_bytes, args=(body,), daemon=True).start()
        else:
            path.write_bytes(body)
        if request.param == "pipe-in-read-only-directory":
            notes.chmod(0o500)
        yield path
        notes.chmod(0o700)


def test_attachment_reference_next_to_the_body(world: _World, attachment: Path) -> None:
    shot = str(attachment.parent / "shot.png")
    proc = world.kaji("edit", "1", "--body-file", str(attachment), "--attach", shot)
    assert proc.returncode == 0, proc.stderr
    assert world.body == b"![shot](uploaded:./shot.png)\n"
    assert list(Path(world.env["TMPDIR"]).iterdir()) == []
