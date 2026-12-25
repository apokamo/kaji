"""Large-local: a comment body from the standard input as a real process (Issue #738).

``kaji issue comment --verdict-*`` and ``kaji pr review`` run with a stub ``gh`` that records the
posted body. No network access. The decoding details are covered by ``tests/test_read_body_arg.py``.
"""

from __future__ import annotations

import os
import select
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.conftest import checkout_env

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_COMMENT = ["issue", "comment", "1", "--verdict-step", "x", "--verdict-status", "PASS"]
_APPROVE = ["pr", "review", "1", "--approve"]
_REQUEST_CHANGES = ["pr", "review", "1", "--request-changes"]

_STUB_GH = r"""#!/usr/bin/env python3
import os, sys

args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("gh version 2.80.0 (2025-09-01)")
elif args[:2] == ["pr", "view"]:
    print(os.environ["STUB_GH_PR_AUTHOR"])
elif args[:2] == ["api", "user"]:
    print("me")
else:
    if args[0] == "api":
        body = next(a for a in args if a.startswith("body=")).removeprefix("body=")
    else:
        body = args[args.index("--body") + 1]
    with open(os.environ["STUB_GH_BODY"], "ab") as f:
        f.write(os.fsencode(body))
"""


@dataclass
class _World:
    """A project directory, and the file in which the stub records the posted body."""

    repo: Path
    posted_path: Path
    env: dict[str, str]

    def start(self, args: list[str], stdin: int) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            [sys.executable, "-m", "kaji_harness.cli_main", *args],
            cwd=self.repo,
            env=self.env,
            stdin=stdin,
            stderr=subprocess.PIPE,
        )

    def assert_posted(self, proc: subprocess.Popen[bytes], body: bytes) -> None:
        _, stderr = proc.communicate(timeout=60)
        assert proc.returncode == 0, stderr
        posted = self.posted_path.read_bytes()
        if posted.startswith(b"<!-- kaji-"):
            posted = posted.split(b"\n", 1)[1]
        assert posted == body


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
    posted_path = tmp_path / "posted-body"
    env = {
        **checkout_env(),
        "PATH": f"{stub.parent}{os.pathsep}{os.environ['PATH']}",
        "STUB_GH_BODY": str(posted_path),
        "STUB_GH_PR_AUTHOR": "me",
    }
    return _World(repo, posted_path, env)


def _wait_until_read(read_end: int, proc: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 60
    while select.select([read_end], [], [], 0)[0]:
        assert proc.poll() is None, "kaji ended before it read the first chunk"
        assert time.monotonic() < deadline, "kaji did not read the first chunk"
        time.sleep(0.05)
    time.sleep(0.2)


@pytest.mark.parametrize("command", [_COMMENT, _APPROVE, _REQUEST_CHANGES])
def test_non_blocking_stdin_with_a_pause_in_the_middle(world: _World, command: list[str]) -> None:
    read_end, write_end = os.pipe()
    os.set_blocking(read_end, False)
    os.write(write_end, b"first chunk\n")
    with world.start([*command, "--body-file", "-"], read_end) as proc:
        try:
            _wait_until_read(read_end, proc)
            os.write(write_end, b"second chunk\n")
        finally:
            os.close(write_end)
            os.close(read_end)
        world.assert_posted(proc, b"first chunk\nsecond chunk\n")


@pytest.mark.parametrize("command", [_COMMENT, _APPROVE, _REQUEST_CHANGES])
def test_non_blocking_stdin_with_a_pause_before_the_first_data(
    world: _World, command: list[str]
) -> None:
    read_end, write_end = os.pipe()
    os.set_blocking(read_end, False)
    with world.start([*command, "--body-file", "-"], read_end) as proc:
        os.close(read_end)
        try:
            # Long enough for kaji to start and find the input empty. An early exit is the bug.
            with pytest.raises(subprocess.TimeoutExpired):
                proc.wait(timeout=3)
            os.write(write_end, b"first chunk\nsecond chunk\n")
        finally:
            os.close(write_end)
        world.assert_posted(proc, b"first chunk\nsecond chunk\n")


@pytest.mark.parametrize("pr_author", ["me", "someone-else"])
@pytest.mark.parametrize("command", [_COMMENT, _APPROVE, _REQUEST_CHANGES])
@pytest.mark.parametrize(
    ("source", "posted"),
    [
        ("-", "本文 👩‍💻\r\n\n末尾\n"),
        # Reading a file by its path translates the line endings.
        ("body.md", "本文 👩‍💻\n\n末尾\n"),
    ],
    ids=["stdin", "file"],
)
def test_blocking_stdin_and_regular_file(
    world: _World, command: list[str], source: str, posted: str, pr_author: str
) -> None:
    world.env["STUB_GH_PR_AUTHOR"] = pr_author
    body = "本文 👩‍💻\r\n\n末尾\n".encode()
    (world.repo / "body.md").write_bytes(body)
    read_end, write_end = os.pipe()
    os.write(write_end, body)
    os.close(write_end)
    with world.start([*command, "--body-file", source], read_end) as proc:
        os.close(read_end)
        world.assert_posted(proc, posted.encode())
