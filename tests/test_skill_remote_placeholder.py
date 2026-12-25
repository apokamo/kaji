"""gl:6: skill `kaji-i-pr` / `kaji-issue-close` の `origin` hardcode 置換 regression test。

設計書 § テスト戦略 § bug 固有: 再現テスト に対応。
SKILL 全文（コマンド行 / コメント / 説明文 / echo文）で `\\borigin\\b`
単語マッチが 0 件であることを assert する。`kaji-issue-close` の git 操作は `kaji close` が設定の
remote 名で行うため、remote 名を変えた実行は `tests/test_issue_close_medium.py` で確かめる（Issue #721）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[1]
_I_PR_SKILL = _REPO_ROOT / ".claude" / "skills" / "kaji-i-pr" / "SKILL.md"
_ISSUE_CLOSE_SKILL = _REPO_ROOT / ".claude" / "skills" / "kaji-issue-close" / "SKILL.md"

_ORIGIN_WORD_RE = re.compile(r"\borigin\b")


@pytest.mark.small
def test_i_pr_skill_has_no_origin_word() -> None:
    """`kaji-i-pr/SKILL.md` 全文に `\\borigin\\b` 単語が残っていない。"""
    text = _I_PR_SKILL.read_text(encoding="utf-8")
    matches = _ORIGIN_WORD_RE.findall(text)
    assert matches == [], (
        f"unexpected `origin` word(s) in {_I_PR_SKILL}: {len(matches)} occurrence(s). "
        f"Use [git_remote] placeholder instead."
    )


@pytest.mark.small
def test_issue_close_skill_has_no_origin_word() -> None:
    """`kaji-issue-close/SKILL.md` 全文に `\\borigin\\b` 単語が残っていない。"""
    text = _ISSUE_CLOSE_SKILL.read_text(encoding="utf-8")
    matches = _ORIGIN_WORD_RE.findall(text)
    assert matches == [], (
        f"unexpected `origin` word(s) in {_ISSUE_CLOSE_SKILL}: {len(matches)} occurrence(s). "
        f"Use [git_remote] placeholder instead."
    )


@pytest.mark.small
def test_i_pr_skill_uses_git_remote_placeholder() -> None:
    """`kaji-i-pr/SKILL.md` が `[git_remote]` placeholder を 1 回以上使う。"""
    text = _I_PR_SKILL.read_text(encoding="utf-8")
    count = text.count("[git_remote]")
    assert count >= 1, f"expected `[git_remote]` placeholder in {_I_PR_SKILL}, got {count}"
