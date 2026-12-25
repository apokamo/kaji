"""Tests for ``_read_body_arg`` with the process's real standard input (Issue #738)."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

from kaji_harness.commands.output import _read_body_arg
from tests.conftest import feed_stdin_with_pauses

pytestmark = pytest.mark.medium

_TEXT = "日本語 👩‍💻\r\n\r\n末尾の行\n"
_BODY = _TEXT.encode()


@pytest.mark.parametrize(
    "chunks",
    [
        [_BODY],
        [_BODY[:1], _BODY[1:]],
        [_BODY[: _BODY.index(b"\n")], _BODY[_BODY.index(b"\n") :]],
    ],
    ids=["pause-before-first-data", "split-in-a-character", "split-in-crlf"],
)
def test_non_blocking_stdin_is_read_to_the_end(stdin_fd: int, chunks: list[bytes]) -> None:
    feed_stdin_with_pauses(stdin_fd, chunks)
    assert _read_body_arg(None, "-") == _TEXT
    # The flag is shared with the other processes that hold the same input.
    assert not os.get_blocking(0)


def test_non_blocking_stdin_without_data(stdin_fd: int) -> None:
    feed_stdin_with_pauses(stdin_fd, [])
    assert _read_body_arg(None, "-") == ""


def test_blocking_stdin(stdin_fd: int) -> None:
    os.write(stdin_fd, _BODY)
    os.close(stdin_fd)
    assert _read_body_arg(None, "-") == _TEXT


@pytest.mark.parametrize(
    ("encoding", "errors", "data", "expected"),
    [
        ("cp932", "strict", "本文\n".encode("cp932"), "本文\n"),
        ("utf-8", "replace", b"\xff", "\ufffd"),
    ],
)
def test_stdin_is_decoded_with_the_settings_of_sys_stdin(
    stdin_fd: int, encoding: str, errors: str, data: bytes, expected: str
) -> None:
    os.write(stdin_fd, data)
    os.close(stdin_fd)
    with (
        open(0, encoding=encoding, errors=errors, closefd=False) as stream,
        patch("sys.stdin", stream),
    ):
        assert _read_body_arg(None, "-") == expected
