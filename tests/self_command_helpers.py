"""Test helpers for argv that launches the running kaji (Issue #590)."""

from __future__ import annotations

from collections.abc import Sequence

from kaji_harness.self_command import kaji_command_prefix

#: ``kaji_command_prefix()`` の要素数（python・-P・-c・bootstrap・import root）。
PREFIX_LENGTH = 5


def kaji_tail(argv: Sequence[str]) -> list[str]:
    """argv の先頭が実際の ``kaji_command_prefix()`` であることを検査し、サブコマンド以降を返す。"""
    prefix = kaji_command_prefix()
    assert len(prefix) == PREFIX_LENGTH
    assert list(argv[:PREFIX_LENGTH]) == prefix, argv
    return list(argv[PREFIX_LENGTH:])
