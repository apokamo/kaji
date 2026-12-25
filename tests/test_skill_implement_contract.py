"""``kaji-issue-implement`` が、ほかのファイルと共有する契約を検証する（Issue #752）。

どれも片方だけを直すと壊れ、リンク検査では見つからない。skill の文面を整理しても変わらないことを確かめる
ため、文ではなく、Step の番号・baseline の結果の種類・予備時間の式だけを見る（ファイル I/O のため medium）。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest

from kaji_harness.baseline import BaselineStatus

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
_IMPLEMENT = _SKILLS / "kaji-issue-implement" / "SKILL.md"
_DESIGN = _SKILLS / "kaji-issue-design" / "SKILL.md"

#: docs、``_shared/``、ほかの skill が番号で参照する。
_STEP_NUMBERS = "1 1.5 2 2.5 2.6 2.7 2.8 3 4 5 6 7 7.5 8 8.5 9 10".split()
_RESERVE_RE = re.compile(r"min\(max\([^()]*\)[^()]*\)")

pytestmark = pytest.mark.medium


def _step_section(number: str) -> str:
    """``### Step <number>:`` の見出しから、次の見出しの手前までを返す。"""
    text = _IMPLEMENT.read_text(encoding="utf-8")
    begin = text.index(f"### Step {number}: ")
    return text[begin : text.index("\n### ", begin)]


def test_step_numbers_are_stable() -> None:
    text = _IMPLEMENT.read_text(encoding="utf-8")
    assert re.findall(r"^### Step ([0-9.]+): ", text, re.MULTILINE) == _STEP_NUMBERS


@pytest.mark.parametrize("status", get_args(BaselineStatus))
def test_baseline_check_handles_every_status(status: str) -> None:
    assert f"`{status}`" in _step_section("2.5")


def test_reserve_time_matches_the_design_skill() -> None:
    """設計が示す「timeout に収まる根拠」は、implement と同じ予備時間を前提にしている。"""
    implement = _RESERVE_RE.findall(_step_section("1.5"))
    design = _RESERVE_RE.findall(_DESIGN.read_text(encoding="utf-8"))
    assert len(implement) == 1
    assert implement == design
