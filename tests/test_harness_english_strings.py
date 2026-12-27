"""harness が agent を通さずに書く文字列が英語であることを検査する（Issue #582）。

``kaji_harness/`` の AST から docstring を除いた文字列定数を集め、仮名・漢字を含むものが
allowlist だけであることを確かめる。docstring とコメントは対象外（日本語のまま）。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent / "kaji_harness"
_CJK_RE = re.compile(r"[぀-ヿ㐀-鿿＀-￯]")

# (repo root 相対パス, 文字列定数の値)。agent の出力・既存コメントを読む側だけを残す。
_ALLOWLIST: frozenset[tuple[str, str]] = frozenset(
    {
        # verdict の fallback parser（verdict の受け付ける形式を変えない）
        ("kaji_harness/verdict.py", r"理由:\s*(.+)"),
        ("kaji_harness/verdict.py", r"根拠:\s*(.+)"),
        ("kaji_harness/verdict.py", "ステータス:\\s*("),
        # 書き直さない既存の start PASS 報告の表ラベルの読み取り
        ("kaji_harness/issue_start.py", "ブランチ"),
        ("kaji_harness/issue_start.py", "ディレクトリ"),
        # kaji close finish が親 Issue の本文を読む照合と、follow-up に書く見出し・定型文
        # （output-language.md § 4・§ 5。Issue #767）
        ("kaji_harness/issue_markdown.py", "完了条件"),
        ("kaji_harness/issue_markdown.py", "ワークフロー完了後の確認項目"),
        ("kaji_harness/issue_markdown.py", "確認できる時期"),
        ("kaji_harness/close_follow_up.py", "確認できる時期"),
        ("kaji_harness/close_follow_up.py", "親 Issue"),
        ("kaji_harness/close_follow_up.py", "未完了の確認項目"),
        ("kaji_harness/close_follow_up.py", "参照 docs"),
        ("kaji_harness/close_follow_up.py", "未完了の確認項目から判断する"),
        ("kaji_harness/close_follow_up.py", "- その他: 親 Issue #"),
        ("kaji_harness/close_follow_up.py", " に確認できる時期の記載がない。"),
        ("kaji_harness/close_follow_up.py", "- その他: 親の記載「"),
        ("kaji_harness/close_follow_up.py", "」は標準の書き方ではない"),
        (
            "kaji_harness/close_follow_up.py",
            "## 証跡の記録先\n\n"
            "- 各確認の日時、対象環境、操作またはコマンド、観測結果をこの Issue のコメントに記録する\n"
            "- 親 Issue や PR のコメントを証跡に使う場合は、その参照先をコメントに明記する\n"
            "- 証跡がすべてそろった項目だけを `[x]` にする",
        ),
        (
            "kaji_harness/close_follow_up.py",
            "## 完了と close 方針\n\n"
            "- workflow はこの Issue を自動で close しない\n"
            "- 保守者がすべての項目の証跡を確認し、全項目が `[x]` になった後に Issue を close する\n"
            "  （保守者が計画を承認した後の `/kaji-maintainer-sweep` による close を含む）\n"
            "- 未確認、失敗、または判断できない項目が 1 つでもある間は、Issue を open のままにする",
        ),
        # maintainer sweep が既存の follow-up 本文を読む照合（見出しの ja 列と確認できる時期の書式。Issue #546）
        ("kaji_harness/scripts/maintainer_sweep/sections.py", "## 確認できる時期"),
        ("kaji_harness/scripts/maintainer_sweep/sections.py", "## 未完了の確認項目"),
        ("kaji_harness/scripts/maintainer_sweep/timing.py", "（[^（）]*）$"),
        ("kaji_harness/scripts/maintainer_sweep/timing.py", "^- 即時$"),
        ("kaji_harness/scripts/maintainer_sweep/timing.py", r"^- 日付: (\d{4}-\d{2}-\d{2}) 以降$"),
        ("kaji_harness/scripts/maintainer_sweep/timing.py", r"^- close: #(\d+) の close の後$"),
        ("kaji_harness/scripts/maintainer_sweep/timing.py", r"^- release: (v\d+\.\d+\.\d+) の後$"),
        ("kaji_harness/scripts/maintainer_sweep/timing.py", "^- その他: (.+)$"),
    }
)


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def _japanese_string_constants() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    repo_root = _ROOT.parent
    for path in sorted(_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = _docstring_nodes(tree)
        rel = path.relative_to(repo_root).as_posix()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
                and _CJK_RE.search(node.value)
            ):
                found.add((rel, node.value))
    return found


@pytest.mark.small
def test_harness_string_constants_are_english() -> None:
    unexpected = sorted(_japanese_string_constants() - _ALLOWLIST)
    assert unexpected == []


@pytest.mark.small
def test_allowlist_entries_still_exist() -> None:
    """allowlist は実在する定数だけを持つ（不要になった例外を残さない）。"""
    assert sorted(_ALLOWLIST - _japanese_string_constants()) == []
