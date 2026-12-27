"""skill の ``kaji issue read-verdicts`` の呼び出しと、CLI の契約の対応（Issue #720）。

全 SKILL.md の bash ブロックから呼び出しを取り出し、実際の引数解析に通す。説明文は照合しない。
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from kaji_harness.commands.issue import _read_verdicts_parser
from kaji_harness.verdict_history import READ_RULES
from tests.skill_blocks import extract_shell_blocks

pytestmark = pytest.mark.medium

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
_CALL_RE = re.compile(r"\bkaji issue read-verdicts\b(?P<args>.*)")

# 設計書の「入力」の表。``--for`` の値と、それを使う skill。
_CONTRACT = {
    "review-ready": {"kaji-issue-review-ready"},
    "design": {"kaji-issue-design"},
    "doc-update": {"kaji-i-doc-update"},
    "final-check": {"kaji-i-doc-final-check"},
    "fix-ready": {"kaji-issue-fix-ready"},
    "fix-design": {"kaji-issue-fix-design"},
    "fix-code": {"kaji-issue-fix-code"},
    "change": {"kaji-issue-small-change-execute"},
    "fix-change": {"kaji-issue-small-change-execute"},
    "review-change": {"kaji-issue-small-change-review"},
    "verify-change": {"kaji-issue-small-change-review"},
    "review": {"kaji-review"},
}


def _calls() -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []
    for path in sorted(_SKILLS.glob("*/SKILL.md")):
        for block in extract_shell_blocks(path.read_text(encoding="utf-8")):
            for match in _CALL_RE.finditer(block):
                args = shlex.split(match["args"].replace("[issue_id]", "1"), comments=True)
                namespace = _read_verdicts_parser().parse_args(args)
                calls.append((path.parent.name, namespace.for_step))
    return calls


def test_skill_calls_match_the_contract() -> None:
    expected = sorted((skill, step) for step, skills in _CONTRACT.items() for skill in skills)
    assert sorted(_calls()) == expected


def test_every_rule_has_a_consumer() -> None:
    """``implement`` の規則は、CLI だけを先に更新した利用者の skill のために残す（Issue #800）。"""
    assert set(READ_RULES) == set(_CONTRACT) | {"implement"}


def test_skills_have_no_marker_grammar() -> None:
    """文法の写し（status の選択肢の正規表現）が skill に戻っていないこと。"""
    copies = [
        str(path.relative_to(_SKILLS))
        for path in sorted(_SKILLS.rglob("*.md"))
        if "BACK_[A-Z0-9_]+" in path.read_text(encoding="utf-8")
    ]
    assert copies == []
