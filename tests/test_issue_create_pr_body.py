"""PR の本文の、Issue を閉じる書き方の検査（Issue #815）。

決まりの正本は ``docs/dev/shared_skill_rules.md`` の「Auto-close keyword avoidance」。
"""

from __future__ import annotations

import pytest

from kaji_harness.commands.issue_create_pr import find_closing_errors

pytestmark = pytest.mark.small

_BODY = "## 概要\n\n要約\n\nCloses #12\n\n## 変更点\n\n- 変更\n"


@pytest.mark.parametrize(
    "extra",
    [
        "",
        "- `Fixes #<N>` と書く",
        "- prefix #13 と bugfix #13",
        "- fixtures/foo#13 を直した",
        "- #13 を参照",
        "- fixed in 3 files",
        "- see https://github.com/o/r/issues/13",
    ],
)
def test_accepts(extra: str) -> None:
    assert find_closing_errors(_BODY + extra + "\n", "12") == []
    assert find_closing_errors((_BODY + extra + "\n").replace("\n", "\r\n"), "12") == []


@pytest.mark.parametrize(
    "line",
    [
        "Closes #13",
        "- これで fixes #13",
        "RESOLVED #13",
        "closing: #13",
        "Fix:#13",
        "Implements #13",
        "Closes o/r#13",
        "resolves: other-org/some.repo#13",
        "Fixes https://github.com/o/r/issues/13",
        "- (Closes #12)",
    ],
)
def test_names_another_line_that_closes_an_issue(line: str) -> None:
    [error] = find_closing_errors(f"{_BODY}{line}\n", "12")
    assert line in error


@pytest.mark.parametrize(
    "body",
    [
        _BODY.replace("Closes #12\n", ""),
        _BODY.replace("Closes #12\n", "Closes #12\n\nCloses #12\n"),
        _BODY.replace("Closes #12", "Closes #<N>"),
        "",
    ],
)
def test_needs_exactly_one_line_for_the_issue(body: str) -> None:
    [error] = find_closing_errors(body, "12")
    assert "'Closes #12'" in error


def test_another_number_that_starts_with_the_issue_number() -> None:
    errors = find_closing_errors(_BODY.replace("#12", "#120"), "12")
    assert len(errors) == 2
    assert "Closes #120" in errors[1]
