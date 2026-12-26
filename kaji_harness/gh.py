"""``gh`` を起動する唯一の場所（Issue #783）。

``subprocess.run`` は、``timeout`` を渡さないと子プロセスの終了を無期限に待つ。制限の付け忘れを
防ぐため、``kaji_harness`` の中の ``gh`` はすべて ``run_gh`` で起動する
（``tests/test_gh.py`` が検査する）。

ここが持つのは、起動、時間制限、呼び出し側が指定したやり直しだけ。結果の判定と、時間切れの後の
確認は、呼び出し側が行う。
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from enum import Enum, auto
from itertools import takewhile
from typing import Any

from .errors import HarnessError

#: ``gh`` 1 回の時間制限（秒）。認証の更新中に止めると再ログインが必要になりうるので、短くしない。
GH_TIMEOUT_SECONDS = 60.0

#: runner がすべての種類の工程に渡す環境変数。あれば、workflow の工程の中とみなす。
_STEP_ENV = "KAJI_TMP_DIR"


class GhCall(Enum):
    """``gh`` を呼ぶ用途。時間制限とやり直しが決まる。"""

    #: 読み取り。時間切れなら 1 回だけやり直す。
    READ = auto()
    #: 読み取り。呼び出し側が繰り返すので、ここではやり直さない。
    READ_ONCE = auto()
    #: 書き込み。GitHub では済んでいるかもしれないので、やり直さない。
    WRITE = auto()
    #: ``gh`` の出力をそのまま流す。workflow の工程の中だけ制限を付け、やり直さない。
    FORWARD = auto()


class GhTimeoutError(HarnessError):
    """``gh`` が時間内に終わらなかった。

    ``gh`` の引数は投稿の本文を含みうるので、操作名だけを持つ。

    Attributes:
        operation: ``gh issue comment`` のような操作名。
        call: 呼び出しの用途。
        timeout: 1 回あたりの時間制限（秒）。
        attempts: 起動した回数。
    """

    def __init__(self, operation: str, call: GhCall, timeout: float, attempts: int) -> None:
        self.operation = operation
        self.call = call
        self.timeout = timeout
        self.attempts = attempts
        super().__init__(_timeout_message(operation, call, timeout, attempts))


# Any にする理由: options は subprocess.run の引数で、型が 1 つずつ違う。出力も、本文を bytes で渡す
# 転送と text=True の読み取りが同じ関数を使うので、options によって str にも bytes にもなる。
def run_gh(
    args: Sequence[str], *, call: GhCall, timeout: float | None = None, **options: Any
) -> subprocess.CompletedProcess[Any]:
    """``gh <args>`` を時間制限つきで起動する。

    Args:
        args: ``gh`` に渡す引数。
        call: 呼び出しの用途。
        timeout: 時間制限（秒）。``None`` なら ``GH_TIMEOUT_SECONDS``。
        options: ``subprocess.run`` にそのまま渡す。

    Returns:
        ``subprocess.run`` の結果。

    Raises:
        GhTimeoutError: 時間内に終わらなかった（``READ`` はやり直しても終わらなかった）。
        OSError: ``gh`` を起動できない。
        subprocess.CalledProcessError: ``check=True`` で、終了コードが 0 でない。
    """
    limit: float | None = GH_TIMEOUT_SECONDS if timeout is None else timeout
    if call is GhCall.FORWARD and not os.environ.get(_STEP_ENV):
        limit = None
    attempts = 2 if call is GhCall.READ else 1
    for _ in range(attempts):
        try:
            return subprocess.run(["gh", *args], timeout=limit, **options)
        except subprocess.TimeoutExpired:
            continue
    # except 節の外で送出する。TimeoutExpired の文字列は、投稿の本文を含む引数の全体を出す。
    assert limit is not None  # 制限がなければ、時間切れは起きない
    raise GhTimeoutError(_operation(args), call, limit, attempts)


def _timeout_message(operation: str, call: GhCall, timeout: float, attempts: int) -> str:
    message = f"{operation!r} did not finish within {timeout:g} seconds and was stopped"
    if call is GhCall.WRITE:
        return (
            f"{message}. The change may already be done on GitHub. "
            "Check GitHub before you run it again."
        )
    if call is GhCall.FORWARD:
        return (
            f"{message}. If this command changes GitHub, the change may already be done. "
            "Check GitHub before you run it again."
        )
    return f"{message} (attempts: {attempts})."


def _operation(args: Sequence[str]) -> str:
    """``gh issue comment`` のような操作名を返す（本文を含みうる残りの引数は出さない）。"""
    words = takewhile(lambda arg: not arg.startswith("-"), args[:2])
    return " ".join(("gh", *words))
