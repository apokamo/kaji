"""``gh`` が返らない状態を作る、``subprocess.run`` の代役（Issue #783）。"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping
from typing import Any

import pytest

#: ``gh`` の引数（先頭の ``gh`` を除く）から標準出力を作る。
Respond = Callable[[list[str]], str]

GH_VERSION = "gh version 2.80.0 (2025-09-01)\n"


class HangingGh:
    """指定した呼び出しだけ、指定した回数だけ返らない ``gh``。

    時間制限なしで起動された ``gh`` が返らないときは、実際には無期限に待つことになるので、
    その場でテストを失敗させる。

    Attributes:
        calls: 起動された ``gh`` の引数（``gh --version`` を除く）。
        timeouts: ``calls`` のそれぞれに付いていた時間制限。
    """

    def __init__(self, respond: Respond, hang: Mapping[str, int] | None = None) -> None:
        """
        Args:
            respond: 返る呼び出しの標準出力。
            hang: 引数を空白でつないだ文字列の一部 → 返らない回数。
        """
        self._respond = respond
        self._hang = dict(hang or {})
        self.calls: list[list[str]] = []
        self.timeouts: list[float | None] = []

    def __call__(self, argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert argv[0] == "gh", argv
        args = list(argv[1:])
        if args == ["--version"]:
            return subprocess.CompletedProcess(argv, 0, GH_VERSION, "")
        self.calls.append(args)
        self.timeouts.append(kwargs.get("timeout"))
        command = " ".join(args)
        for part, left in self._hang.items():
            if part in command and left > 0:
                self._hang[part] = left - 1
                timeout = kwargs.get("timeout")
                if timeout is None:
                    pytest.fail(f"kaji would wait forever for: gh {command[:80]}")
                raise subprocess.TimeoutExpired(argv, timeout)
        return subprocess.CompletedProcess(argv, 0, self._respond(args), "")

    def count(self, part: str) -> int:
        """引数に ``part`` を含む起動の回数。"""
        return sum(part in " ".join(args) for args in self.calls)
