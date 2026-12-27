"""pr-verify SKILL.md のレビュースレッド解決手順を検証する（Issue #528 / #589 / #811）。

skill は agent 向けの手順書で kaji のコードではないため、節の中の要点の語とコマンドで照合する
（ファイル I/O のため medium）。どのスレッドを解決するかの規則は ``test_skill_rebuttal.py`` が、
``kaji pr resolve-thread`` の動作は ``test_pr_resolve_thread_large_local.py`` が検査する。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_SKILL = (
    Path(__file__).resolve().parent.parent / ".claude" / "skills" / "kaji-pr-verify" / "SKILL.md"
)


@pytest.fixture(scope="module")
def text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def _step(text: str, number: str) -> str:
    """``### Step <number>`` の節を返す。"""
    begin = text.index(f"### Step {number}: ")
    end = re.compile(r"^#{2,3} (?:Step |Verdict output)", re.MULTILINE).search(text, begin + 1)
    assert end is not None, number
    return text[begin : end.start()]


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_review_comments_fetch_includes_id_and_in_reply_to_id(text: str) -> None:
    fetch_lines = [ln for ln in text.splitlines() if "kaji pr review-comments [pr_id]" in ln]
    assert fetch_lines, "review-comments fetch command missing"
    assert any("id: .id" in ln and "in_reply_to_id: .in_reply_to_id" in ln for ln in fetch_lines)


def test_root_comment_id_comes_from_in_reply_to_id_or_id(text: str) -> None:
    [rule] = re.findall(r"\*\*root comment ID\*\* of [^(]*\(([^)]*)\)", _flat(_step(text, "3.5")))
    assert "`in_reply_to_id`" in rule and "`id`" in rule and "null" in rule


def test_resolve_thread_runs_directly(text: str) -> None:
    """コマンドを包む shell の誤りで、一度も起動しない不具合があった（Issue #589）。"""
    step = _step(text, "3.5")
    [command] = extract_shell_blocks(step)
    assert command.strip() == "kaji pr resolve-thread [pr_id] --comment [root_comment_id]"
    assert "[skill_tmp_dir]" not in text and "mktemp" not in text


def test_each_thread_is_resolved_once_and_its_outcome_is_read(text: str) -> None:
    step = _flat(_step(text, "3.5"))
    assert re.search(r"For each thread[^.]*\*\*once\*\*[^.]*output and exit code", step)
    assert "`resolved` or `already_resolved`" in step
    assert re.search(r"On failure[^.]*exit code is not 0[^.]*stderr", step)


def test_failure_is_reported_twice_without_retry_or_status_change(text: str) -> None:
    step = _flat(_step(text, "3.5"))
    failure = step[step.index("After a failure") :]
    assert "do not retry" in failure
    assert "do not change the status" in failure
    assert re.search(
        r"root comment ID and the reason both in that table[^.]*completion report \(Step 5\)",
        failure,
    )
    assert "the table of Step 4" in step


def test_result_comment_has_thread_resolution_table(text: str) -> None:
    [table] = re.findall(
        r"^### Resolving review threads\n(.*?)^### ", text, re.DOTALL | re.MULTILINE
    )
    assert "| Root comment ID |" in table
    for result in ("`resolved`", "`already_resolved`", "Failed (exit N): ", "Left unresolved: "):
        assert result in table, result


def test_completion_report_lists_unresolved_threads(text: str) -> None:
    report = _flat(_step(text, "5"))
    assert re.search(r"could not be resolved[^.]*root comment ID and the reason", report)
