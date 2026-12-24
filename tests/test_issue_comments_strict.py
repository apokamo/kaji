"""``list_issue_comments_strict()`` の応答の検証（Issue #720）。

壊れた応答を短い履歴や空の履歴として扱うと、差し戻しの見落としになる。既存の
``list_issue_comments_all()`` の緩い扱いは、ほかの呼び出し元のために変えない。
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from kaji_harness.providers.github import GitHubProvider, GitHubProviderError

pytestmark = pytest.mark.small

_OK = {"body": "本文", "created_at": "2026-12-25T00:00:00Z", "user": {"login": "kamo"}}


class _Gh:
    """``gh`` の代わりに、決めた出力と終了コードを返す。"""

    def __init__(self) -> None:
        self.stdout = ""
        self.returncode = 0
        self.error: Exception | None = None
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if cmd[1:] == ["--version"]:
            return subprocess.CompletedProcess(cmd, 0, "gh version 2.83.0 (2025-01-01)", "")
        self.calls.append(cmd)
        if self.error is not None:
            raise self.error
        return subprocess.CompletedProcess(cmd, self.returncode, self.stdout, "HTTP 502")


@pytest.fixture
def gh() -> Iterator[_Gh]:
    fake = _Gh()
    with (
        patch("kaji_harness.providers.github.shutil.which", return_value="/usr/bin/gh"),
        patch("kaji_harness.providers.github.subprocess.run", side_effect=fake),
    ):
        yield fake


@pytest.fixture
def provider(tmp_path: Path) -> GitHubProvider:
    return GitHubProvider(repo="owner/name", repo_root=tmp_path)


def test_returns_all_pages_in_order(gh: _Gh, provider: GitHubProvider) -> None:
    second = {"body": "", "created_at": "2026-12-25T00:00:01Z", "user": None}
    gh.stdout = json.dumps([[_OK], [second]])
    comments = provider.list_issue_comments_strict("12")
    assert [(c.author, c.body, c.created_at) for c in comments] == [
        ("kamo", "本文", "2026-12-25T00:00:00Z"),
        ("", "", "2026-12-25T00:00:01Z"),
    ]
    assert gh.calls == [
        ["gh", "api", "--paginate", "--slurp", "repos/owner/name/issues/12/comments?per_page=100"]
    ]


def test_no_comments_is_a_normal_result(gh: _Gh, provider: GitHubProvider) -> None:
    gh.stdout = "[[]]"
    assert provider.list_issue_comments_strict("12") == []


_VALID = json.dumps([[_OK]])


def _with_unused_field(value: str) -> str:
    """検証の対象でない項目に、JSON として ``value`` をそのまま入れた応答。"""
    return f'[[{{"body": "x", "created_at": "2026-12-25T00:00:00Z", "id": {value}}}]]'


@pytest.mark.parametrize(
    "stdout",
    [
        "",
        f"{_VALID}\n{_VALID}",
        f"{_VALID}\nBROKEN",
        "{}",
        "null",
        "[]",
        '[{"message": "Not Found"}]',
        json.dumps([[_OK], {"message": "x"}]),
        "[[null]]",
        "[[{}]]",
        json.dumps([[{**_OK, "body": None}]]),
        json.dumps([[{**_OK, "body": 1}]]),
        json.dumps([[{"body": "x"}]]),
        json.dumps([[{**_OK, "created_at": None}]]),
        json.dumps([[{**_OK, "created_at": ""}]]),
        json.dumps([[_OK, None]]),
        json.dumps([[_OK, {}]]),
        json.dumps([[_OK], [None]]),
        json.dumps([[_OK], [{"body": "x"}]]),
        _with_unused_field("NaN"),
        _with_unused_field("Infinity"),
        _with_unused_field("-Infinity"),
        pytest.param(_with_unused_field("9" * 4500), id="undecodable-integer"),
        pytest.param(_with_unused_field("[" * 200_000 + "]" * 200_000), id="undecodable-nesting"),
    ],
)
def test_broken_response_is_an_error(stdout: str, gh: _Gh, provider: GitHubProvider) -> None:
    gh.stdout = stdout
    with pytest.raises(GitHubProviderError):
        provider.list_issue_comments_strict("12")


def test_quoted_constant_name_is_a_normal_string(gh: _Gh, provider: GitHubProvider) -> None:
    gh.stdout = _with_unused_field('"NaN"')
    assert [c.body for c in provider.list_issue_comments_strict("12")] == ["x"]


def test_nonzero_exit_after_valid_json_is_an_error(gh: _Gh, provider: GitHubProvider) -> None:
    gh.stdout, gh.returncode = _VALID, 1
    with pytest.raises(GitHubProviderError, match="502"):
        provider.list_issue_comments_strict("12")


def test_undecodable_output_is_an_error(gh: _Gh, provider: GitHubProvider) -> None:
    gh.error = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
    with pytest.raises(GitHubProviderError):
        provider.list_issue_comments_strict("12")


@pytest.mark.parametrize(
    ("stdout", "bodies"),
    [
        ("[]", []),
        ("[[null]]", []),
        ("[[{}]]", [""]),
        (json.dumps([[_OK, None]]), ["本文"]),
        (json.dumps([[_OK], {"body": None}]), ["本文", ""]),
        (_with_unused_field("NaN"), ["x"]),
    ],
)
def test_existing_fetch_stays_lenient(
    stdout: str, bodies: list[str], gh: _Gh, provider: GitHubProvider
) -> None:
    gh.stdout = stdout
    assert [c.body for c in provider.list_issue_comments_all("12")] == bodies
