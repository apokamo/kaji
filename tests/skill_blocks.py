"""skill の markdown からコードブロックを取り出す、テスト用の共通関数。"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from kaji_harness.self_command import KAJI_CLI_BOOTSTRAP

# 言語を問わずに対応を取る。shell だけを探すと、ほかの言語の閉じフェンスを開きと取り違える
_BLOCK_RE = re.compile(
    r"^(?P<indent>[ \t]*)```(?P<language>[^\n`]*)\n(?P<body>.*?)\n(?P=indent)```[ \t]*$",
    re.DOTALL | re.MULTILINE,
)
_SHELL_LANGUAGES = frozenset({"", "bash", "sh", "shell", "console"})


def extract_shell_blocks(markdown: str) -> list[str]:
    """markdown から shell 系フェンス（言語指定なしを含む）の本文を出現順に返す。

    Args:
        markdown: 検査対象の markdown 文字列。字下げされたフェンスも対象にする。

    Returns:
        各コードブロックの本文（フェンス行を除く）。
    """
    return [
        match.group("body")
        for match in _BLOCK_RE.finditer(markdown)
        if match.group("language").strip() in _SHELL_LANGUAGES
    ]


def find_cross_block_references(blocks: list[str], variable: str) -> list[int]:
    """``variable`` を参照するのに同じブロック内で代入していないブロックの添字を返す。

    Args:
        blocks: ``extract_shell_blocks`` の戻り値。各要素は 1 回の Bash 呼び出しに相当する。
        variable: 検査するシェル変数名（``$`` なし）。

    Returns:
        別のブロック（= 別のシェル）で代入された値に依存しているブロックの添字。
    """
    reference = re.compile(rf"\$(?:\{{)?{re.escape(variable)}\b")
    assignment = re.compile(
        rf"^\s*(?:(?:export|local|readonly)\s+)?{re.escape(variable)}=", re.MULTILINE
    )
    return [
        index
        for index, block in enumerate(blocks)
        if reference.search(block) and not assignment.search(block)
    ]


def install_kaji(bin_dir: Path) -> Path:
    """この checkout の ``kaji`` を起動する実行ファイルを ``bin_dir`` に置き、その path を返す。"""
    bin_dir.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parent.parent
    path = bin_dir / "kaji"
    path.write_text(
        f"#!/bin/sh\nexec '{sys.executable}' -P -c '{KAJI_CLI_BOOTSTRAP}' '{root}' \"$@\"\n",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path
