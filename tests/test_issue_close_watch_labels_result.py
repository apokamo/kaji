"""kaji-issue-close SKILL.md が ``watch_labels_result`` を報告・verdict に記録することを検証する（Issue #589）。

Step 5.5.1 は ``watch_labels_result`` を記録して「Step 6 で使用する」と定める。次を固定する。

- PASS 経路（``skipped`` / ``mark-done 済み``）: Step 6a の Issue コメント表と Step 6b の stdout 表に
  「watch ラベル」行がある
- ABORT 経路（``失敗（要再実行）``）: Issue コメントは投稿せず、ABORT の verdict block の ``evidence`` に
  ``watch_labels_result`` と ``mark-done`` の exit code、``suggestion`` に再実行コマンドを書く
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

_SKILL = Path(__file__).resolve().parent.parent / ".claude/skills/kaji-issue-close/SKILL.md"
_REPORT_ROW = "| watch labels | [watch_labels_result] |"
_RERUN = "python -m kaji_harness.scripts.watch_labels mark-done [issue_id]"
_FAILED = "watch_labels_result: failed (rerun needed)"
_CODE_BLOCK_RE = re.compile(r"^```[^\n]*\n(.*?)\n```", re.DOTALL | re.MULTILINE)


@pytest.fixture(scope="module")
def text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def _between(text: str, start: str, end: str) -> str:
    """``start`` 見出しから ``end`` 見出しの直前までを返す。"""
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


def _verdict_blocks(text: str, status: str) -> list[str]:
    section = _between(text, "## Verdict output", "### Status criteria")
    return [
        block
        for block in _CODE_BLOCK_RE.findall(section)
        if re.search(rf"^status: {status}$", block, re.MULTILINE)
    ]


def _field(block: str, name: str, next_marker: str) -> str:
    """verdict block から ``name: |`` の本文（``next_marker`` の直前まで）を返す。"""
    return _between(block, f"{name}: |", next_marker)


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("#### 6a. Post the Issue comment", "#### 6b. stdout report"),
        ("#### 6b. stdout report", "## Verdict output"),
    ],
)
def test_report_tables_include_watch_labels_result(text: str, start: str, end: str) -> None:
    assert _REPORT_ROW in _between(text, start, end)


def test_watch_labels_result_is_used_outside_step_5_5_1(text: str) -> None:
    after_step_6 = text[text.index("### Step 6: Completion report") :]
    assert "watch_labels_result" in _between(after_step_6, "### Step 6:", "## Verdict output")
    assert "watch_labels_result" in after_step_6[after_step_6.index("## Verdict output") :]


def test_abort_verdict_records_watch_labels_failure(text: str) -> None:
    blocks = _verdict_blocks(text, "ABORT")
    assert len(blocks) == 1, blocks
    block = blocks[0]
    evidence = _field(block, "evidence", "suggestion: |")
    assert _FAILED in evidence
    assert re.search(r"mark-done exit code: ", evidence), evidence
    suggestion = _field(block, "suggestion", "---END_VERDICT---")
    assert _RERUN in suggestion


def test_pass_verdict_evidence_includes_watch_labels_result(text: str) -> None:
    blocks = _verdict_blocks(text, "PASS")
    assert len(blocks) == 1, blocks
    evidence = _field(blocks[0], "evidence", "suggestion: |")
    assert "watch labels: [watch_labels_result]" in evidence


def test_step_5_5_1_states_abort_recording_without_issue_comment(text: str) -> None:
    step = _between(text, "### Step 5.5.1:", "### Step 5.6:")
    assert "do not post an Issue comment" in step
    assert _FAILED in step
    assert "`evidence`" in step
    assert "`suggestion`" in step
    assert _RERUN in step
