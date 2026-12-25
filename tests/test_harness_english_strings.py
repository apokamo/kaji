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
        # kaji close finish が親 Issue の本文を読む照合（output-language.md § 5 の ja 列。Issue #721）
        ("kaji_harness/issue_close.py", "完了条件"),
        ("kaji_harness/issue_close.py", "ワークフロー完了後の確認項目"),
        ("kaji_harness/issue_close.py", "確認できる時期"),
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
