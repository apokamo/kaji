"""Tests for ``kaji issue set-pr-note`` (Issue #713).

Small: how the result is decided from the update and the re-read body (fake provider).
Medium: the dispatch from ``kaji issue`` down to the ``gh`` calls (stateful fake ``gh``).
The text edit itself is covered by ``tests/test_providers_context.py``.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest

from kaji_harness.commands.issue import _handle_issue, _handle_issue_set_pr_note
from kaji_harness.providers import IssueProvider
from kaji_harness.providers.github import GitHubProviderError
from kaji_harness.providers.models import Issue

_NOTE = "> [!NOTE]\n> **Worktree**: `../kaji-fix-713`\n> **Branch**: `fix/713`\n"
_BEFORE = _NOTE + "\n## 概要\n"
_AFTER = _NOTE + "> **PR**: gh:715\n\n## 概要\n"
_ERROR = GitHubProviderError("boom")

_ARGS = ["set-pr-note", "713", "--commit", "--pr", "gh:715"]
_VIEW = ["issue", "view"]
_EDIT = ["issue", "edit"]


class _FakeProvider:
    """Return (or raise) the scripted bodies in order."""

    def __init__(self, views: list[str | Exception], edit: str | Exception | None = None) -> None:
        self._views = iter(views)
        self._edit = edit
        self.edits: list[str] = []

    @staticmethod
    def _issue(value: str | Exception) -> Issue:
        if isinstance(value, Exception):
            raise value
        return Issue(id="713", title="t", body=value, state="open")

    def view_issue(self, issue_id: str) -> Issue:
        return self._issue(next(self._views))

    def edit_issue(self, issue_id: str, *, body: str) -> Issue:
        self.edits.append(body)
        assert self._edit is not None, "unexpected edit"
        return self._issue(self._edit)


def _run(provider: _FakeProvider, *extra: str) -> int:
    return _handle_issue_set_pr_note(
        cast(IssueProvider, provider), ["713", "--pr", "gh:715", *extra]
    )


@pytest.mark.small
class TestResult:
    @pytest.mark.parametrize(
        ("views", "edit", "result", "rc"),
        [
            pytest.param([_BEFORE], _AFTER, "added", 0, id="edit-confirmed"),
            pytest.param([_BEFORE, _AFTER], _ERROR, "added", 0, id="only-the-read-back-failed"),
            pytest.param([_BEFORE, _AFTER], _BEFORE, "added", 0, id="stale-read-back"),
            pytest.param([_BEFORE, _BEFORE], _ERROR, "not_updated", 3, id="edit-failed"),
            pytest.param([_BEFORE, _BEFORE], _BEFORE, "not_updated", 3, id="edit-ignored"),
            pytest.param([_BEFORE, ""], _ERROR, "unconfirmed", 3, id="body-emptied"),
            pytest.param([_BEFORE, "other"], "other", "unconfirmed", 3, id="other-body"),
            pytest.param([_BEFORE, _ERROR], _ERROR, "unconfirmed", 3, id="re-read-failed"),
            pytest.param([_BEFORE, _ERROR], "other", "unconfirmed", 3, id="mismatch-then-error"),
            pytest.param([_ERROR], None, "not_updated", 3, id="first-read-failed"),
        ],
    )
    def test_result_follows_the_body_on_github(
        self,
        views: list[str | Exception],
        edit: str | Exception | None,
        result: str,
        rc: int,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        provider = _FakeProvider(views, edit)
        assert _run(provider) == rc
        out, err = capsys.readouterr()
        assert json.loads(out) == {"issue": "713", "pr": "gh:715", "result": result}
        assert out.count("\n") == 1
        assert err.startswith("Error: ") if rc else err == ""
        assert provider.edits == ([] if edit is None else [_AFTER])

    def test_updated(self, capsys: pytest.CaptureFixture[str]) -> None:
        provider = _FakeProvider([_AFTER.replace("715", "1")], _AFTER)
        assert _run(provider, "--commit") == 0
        assert json.loads(capsys.readouterr().out)["result"] == "updated"

    def test_unchanged_does_not_edit(self, capsys: pytest.CaptureFixture[str]) -> None:
        provider = _FakeProvider([_AFTER])
        assert _run(provider) == 0
        assert json.loads(capsys.readouterr().out)["result"] == "unchanged"
        assert provider.edits == []

    def test_several_pr_lines_are_not_updated(self, capsys: pytest.CaptureFixture[str]) -> None:
        provider = _FakeProvider([_NOTE + "> **PR**: gh:715\n> **PR**: gh:716\n"])
        assert _run(provider) == 3
        out, err = capsys.readouterr()
        assert json.loads(out)["result"] == "not_updated"
        assert "2 PR lines" in err
        assert provider.edits == []


class _FakeGh:
    """Stateful ``gh``: keeps the body and records every call."""

    def __init__(self, body: str) -> None:
        self.body = body
        self.calls: list[list[str]] = []
        self.fail_edit = False
        self.crash_after_edit = False
        #: ``issue edit`` never returns; the value tells whether GitHub had stored the body.
        self.hang_edit: bool | None = None
        #: Every ``issue view`` after the edit never returns.
        self.hang_view_after_edit = False
        #: Per ``issue view`` call: drop ``body`` from the response when True.
        self.drop_body: Iterator[bool] = iter(())

    def run(self, cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == "gh", cmd
        if cmd[1] == "--version":
            return subprocess.CompletedProcess(cmd, 0, "gh version 2.80.0 (2025-09-01)\n", "")
        if self.crash_after_edit and self.calls[-1:] == [_EDIT]:
            raise RuntimeError("unexpected")
        edited = _EDIT in self.calls
        self.calls.append(cmd[1:3])
        if edited and self.hang_view_after_edit and cmd[1:3] == _VIEW:
            raise subprocess.TimeoutExpired(cmd, cast(float, kwargs["timeout"]))
        if cmd[1:3] == ["issue", "edit"]:
            if self.hang_edit is not None:
                if self.hang_edit:
                    self.body = str(kwargs["input"])
                raise subprocess.TimeoutExpired(cmd, cast(float, kwargs["timeout"]))
            if self.fail_edit:
                return subprocess.CompletedProcess(cmd, 1, "", "HTTP 502")
            assert cmd[-2:] == ["--body-file", "-"]
            self.body = str(kwargs["input"])
            return subprocess.CompletedProcess(cmd, 0, "", "")
        assert cmd[1:3] == ["issue", "view"], cmd
        payload: dict[str, object] = {"number": 713, "title": "t", "state": "OPEN"}
        if not next(self.drop_body, False):
            payload["body"] = self.body
        return subprocess.CompletedProcess(cmd, 0, json.dumps(payload), "")


@pytest.fixture
def fake_gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_FakeGh]:
    repo = tmp_path / "repo"
    (repo / ".kaji").mkdir(parents=True)
    (repo / ".kaji" / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = ".claude/skills"\n\n'
        "[execution]\ndefault_timeout = 1800\n\n"
        '[provider]\ntype = "github"\n\n[provider.github]\nrepo = "o/r"\n'
    )
    monkeypatch.chdir(repo)
    gh = _FakeGh(_BEFORE)
    with (
        patch("kaji_harness.providers.github.shutil.which", return_value="/usr/bin/gh"),
        patch("kaji_harness.providers.github.subprocess.run", side_effect=gh.run),
    ):
        yield gh


@pytest.mark.medium
class TestDispatch:
    def test_goes_through_the_provider(
        self, fake_gh: _FakeGh, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert _handle_issue(_ARGS) == 0
        assert json.loads(capsys.readouterr().out)["result"] == "added"
        assert fake_gh.body == _AFTER
        assert fake_gh.calls == [_VIEW, _EDIT, _VIEW]

        fake_gh.calls.clear()
        assert _handle_issue(_ARGS) == 0
        assert json.loads(capsys.readouterr().out)["result"] == "unchanged"
        assert fake_gh.calls == [_VIEW]

    @pytest.mark.parametrize(
        "args",
        [
            ["713"],
            ["--pr", "gh:715"],
            ["abc", "--pr", "gh:715"],
            ["713", "--pr", ""],
            ["713", "--pr", "0"],
            ["713", "--pr", "７１５"],
            ["713", "--pr", "https://github.com/o/r/issues/715"],
            ["713", "--pr", "gh:715", "--unknown"],
        ],
    )
    def test_invalid_arguments_exit_2_without_gh(
        self, fake_gh: _FakeGh, capsys: pytest.CaptureFixture[str], args: list[str]
    ) -> None:
        try:
            rc: object = _handle_issue(["set-pr-note", *args])
        except SystemExit as exc:  # argparse usage error
            rc = exc.code
        assert rc == 2
        assert capsys.readouterr().out == ""
        assert fake_gh.calls == []

    def test_failed_edit_keeps_the_body(
        self, fake_gh: _FakeGh, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fake_gh.fail_edit = True
        assert _handle_issue(_ARGS) == 3
        out, err = capsys.readouterr()
        assert json.loads(out)["result"] == "not_updated"
        assert "HTTP 502" in err
        assert fake_gh.body == _BEFORE

    @pytest.mark.parametrize(
        ("stored", "hang_view", "result", "rc"),
        [
            pytest.param(True, False, "added", 0, id="stored"),
            pytest.param(False, False, "not_updated", 3, id="not-stored"),
            pytest.param(True, True, "unconfirmed", 3, id="cannot-be-read-again"),
        ],
    )
    def test_edit_that_never_returns_is_decided_by_the_body(
        self,
        fake_gh: _FakeGh,
        capsys: pytest.CaptureFixture[str],
        stored: bool,
        hang_view: bool,
        result: str,
        rc: int,
    ) -> None:
        """Issue #783: a timed-out update is not sent again."""
        fake_gh.hang_edit = stored
        fake_gh.hang_view_after_edit = hang_view
        assert _handle_issue(_ARGS) == rc
        out, err = capsys.readouterr()
        assert json.loads(out)["result"] == result
        assert fake_gh.calls == [_VIEW, _EDIT, *([_VIEW] * (2 if hang_view else 1))]
        assert ("change may already be done" in err) is bool(rc)

    def test_missing_body_in_the_first_response_stops_before_the_edit(
        self, fake_gh: _FakeGh, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fake_gh.drop_body = iter([True])
        assert _handle_issue(_ARGS) == 3
        assert json.loads(capsys.readouterr().out)["result"] == "not_updated"
        assert fake_gh.calls == [_VIEW]
        assert fake_gh.body == _BEFORE

    def test_missing_body_after_the_edit_is_not_an_empty_body(
        self, fake_gh: _FakeGh, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The original body is empty; an unreadable body must not count as "still empty"."""
        fake_gh.body = ""
        fake_gh.drop_body = iter([False, True, True])
        assert _handle_issue(_ARGS) == 3
        assert json.loads(capsys.readouterr().out)["result"] == "unconfirmed"
        assert fake_gh.calls == [_VIEW, _EDIT, _VIEW, _VIEW]

    def test_unexpected_error_after_the_edit_prints_no_result(
        self, fake_gh: _FakeGh, capsys: pytest.CaptureFixture[str]
    ) -> None:
        fake_gh.crash_after_edit = True
        with pytest.raises(RuntimeError, match="unexpected"):
            _handle_issue(_ARGS)
        assert capsys.readouterr().out == ""
        assert fake_gh.body == _AFTER
