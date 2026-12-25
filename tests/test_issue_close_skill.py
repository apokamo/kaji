"""``kaji-issue-close`` の SKILL.md が、決まった処理を ``kaji close`` に任せることを確かめる（Issue #721）。"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from kaji_harness.commands.parser import create_parser
from tests.skill_blocks import extract_shell_blocks, find_cross_block_references

pytestmark = pytest.mark.small

_SKILL_DIR = Path(__file__).resolve().parent.parent / ".claude/skills"
_SKILL = _SKILL_DIR / "kaji-issue-close/SKILL.md"
_RESULT_KEYS = (
    "pr_merge_result",
    "worktree_result",
    "local_branch_result",
    "remote_branch_result",
    "pull_result",
    "follow_up_result",
    "close_result",
    "watch_labels_result",
    "tmp_cleanup_result",
)
_VALUES = {
    "[issue_id]": "721",
    "[pr_number]": "730",
    "[next_kaji]": "kaji",
}


def _text() -> str:
    return _SKILL.read_text(encoding="utf-8")


def _blocks() -> list[str]:
    return extract_shell_blocks(_text())


def _close_commands(start: str) -> list[list[str]]:
    """``kaji close`` の呼び出しを、値を入れた引数の列で返す。"""
    found = []
    for line in "\n".join(_blocks()).splitlines():
        match = re.match(r'(?:kaji|"\$KAJI") (close .*)$', line)
        if match is None:
            continue
        command = match.group(1).replace("[close_start]", start)
        for name, value in _VALUES.items():
            command = command.replace(name, value)
        found.append(shlex.split(command))
    return found


@pytest.mark.parametrize("start", ["--manual", "--current-verdict-path '/a b/verdict.yaml'"])
def test_close_commands_are_accepted_by_the_parser_in_order(start: str) -> None:
    assert start.split(" ")[0] in _text()
    commands = _close_commands(start)
    parsed = [create_parser().parse_args(command) for command in commands]
    assert [args.close_command for args in parsed] == [
        "merge",
        "cleanup",
        "finish",
    ]


def test_blocks_do_not_repeat_what_the_command_does() -> None:
    for block in _blocks():
        assert not re.search(r"^\s*(git|cd|python|rm) ", block, re.MULTILINE), block
        assert "pr merge" not in block
        assert "issue close" not in block


def test_no_transfer_by_the_agent_is_left() -> None:
    """引き継ぎは ``finish`` が行い、follow-up の ID を書き写す箇所はない（Issue #767）。"""
    text = _text()
    for needle in ("[follow_up_issue_id]", "[follow_up]", "[skill_tmp_dir]", "follow-up-issue.md"):
        assert needle not in text, needle
    for block in _blocks():
        for command in ("issue create", "issue edit", "issue list", "issue view", "mark-follow-up"):
            assert command not in block, block


def test_later_blocks_use_only_the_launcher() -> None:
    # 更新後に動く kaji は、merge と cleanup のほかはすべて起動スクリプトから呼ぶ
    lines = [line for block in _blocks() for line in block.splitlines()]
    calls = [line for line in lines if re.search(r"^kaji |\$\(\s*kaji |\| *kaji ", line)]
    assert [line.split(" ")[:3] for line in calls] == [
        ["kaji", "close", "merge"],
        ["kaji", "close", "cleanup"],
    ]
    assert find_cross_block_references(_blocks(), "KAJI") == []


def test_report_and_abort_example_use_the_result_keys() -> None:
    text = _text()
    report = text[text.index("### Step 4: Completion report") : text.index("## Verdict output")]
    for key in _RESULT_KEYS:
        assert report.count(f"| [{key}] |") == 2, key  # Issue コメントと stdout の表
    abort = text[text.index("status: ABORT") : text.index("### Status criteria")]
    for needle in ("failed (rerun needed)", "[mark_done_exit_code]", "[resume]", "[reason]"):
        assert needle in abort
    assert "On ABORT, do not post an Issue comment" in text


def test_stop_during_the_transfer_reports_the_follow_up_and_repairs_nothing() -> None:
    step = _text().split("### Step 3: ", 1)[1].split("\n### ", 1)[0]
    assert "Do not create, edit, or label the follow-up Issue" in step
    assert "`follow_up_result` in the evidence" in step


def test_no_checkout_selection_is_left_in_skills() -> None:
    for path in _SKILL_DIR.rglob("*.md"):
        assert "worktree list --porcelain -z" not in path.read_text(encoding="utf-8"), path
