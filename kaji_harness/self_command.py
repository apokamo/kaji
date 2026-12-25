"""Build argv that launches the running kaji as a child process (Issue #590).

kaji が自分自身を子プロセスや新しい Herdr タブで起動するときは、PATH 上の ``kaji`` ではなく、
いま動いている Python（``sys.executable``）と、親が実際に読み込んだ ``kaji_harness`` の
import root を使う。解決（``kaji_command_prefix``。失敗しうる）と組み立て（``kaji_argv``。
純粋関数）を分け、呼び出し元は状態・記録を変える前に解決だけを済ませる。
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from .errors import HarnessError

#: 子で import root を ``sys.path`` の先頭に入れてから CLI を呼ぶ bootstrap。
#: 値を埋め込まない定数にし、import root は argv の別要素で渡す（``shlex.join`` で崩れない）。
KAJI_CLI_BOOTSTRAP: Final = (
    "import sys; sys.path.insert(0, sys.argv.pop(1)); "
    "from kaji_harness.cli_main import main; sys.exit(main())"
)


class SelfCommandError(HarnessError):
    """いま動いている kaji を子として起動する argv を作れない。"""


def kaji_import_root() -> Path:
    """親が読み込んだ ``kaji_harness`` package の親ディレクトリ（``sys.path`` の要素に相当）を返す。"""
    return Path(__file__).resolve().parent.parent


def kaji_command_prefix(import_root: Path | None = None) -> list[str]:
    """子として kaji の CLI を起動する argv の先頭部分を返す。

    ``-P`` で cwd の ``sys.path`` への自動追加を止め、bootstrap が親の import root だけを
    先頭に置く。子は cwd・site-packages の editable install 先・PATH に関係なく、親と同じ
    ``kaji_harness`` を読み込む。

    Args:
        import_root: 子が使う import root。省略時は親と同じもの。

    Returns:
        ``[sys.executable, "-P", "-c", KAJI_CLI_BOOTSTRAP, <import root>]``。

    Raises:
        SelfCommandError: ``sys.executable`` が空文字または None で、実行中の Python を
            特定できない場合（PATH 上の ``kaji`` へは黙ってフォールバックしない）。
    """
    executable = sys.executable
    if not executable:
        raise SelfCommandError(
            "cannot launch kaji as a child process: "
            "the running Python interpreter is unknown (sys.executable is empty)"
        )
    return [executable, "-P", "-c", KAJI_CLI_BOOTSTRAP, str(import_root or kaji_import_root())]


def kaji_argv(prefix: Sequence[str], *args: str) -> list[str]:
    """``prefix`` に kaji のサブコマンド以降を足した argv を返す（例外を出さない）。

    Args:
        prefix: ``kaji_command_prefix()`` で解決した先頭部分。
        args: kaji のサブコマンドとそれ以降の引数。
    """
    return [*prefix, *args]
