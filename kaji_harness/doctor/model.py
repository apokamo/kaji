"""``kaji doctor`` の診断結果のモデル（Issue #671）。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    """診断項目の状態。行頭に表示する固定の語で、終了値の判定にも使う。"""

    OK = "OK"
    WARN = "WARN"
    NG = "NG"


@dataclass(frozen=True)
class CheckResult:
    """診断項目 1 件の結果。

    表示はこの構造化フィールドだけから組み立てる。各 check は例外のメッセージや子プロセスの
    出力を ``reason`` / ``next_steps`` に入れない（秘密値を出さないため）。

    Attributes:
        id: 項目の ID（``git`` / ``gh-auth`` など）。
        status: OK / WARN / NG。
        reason: 状態の理由（1 行）。
        next_steps: 次の操作（実行できるコマンドか直す場所）。
    """

    id: str
    status: Status
    reason: str
    next_steps: tuple[str, ...] = ()
