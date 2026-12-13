"""``kaji doctor``: 導入状態と直し方を副作用なく診断する（Issue #671）。

読み取りだけ: ファイル・GitHub・gh の資格情報を変えず、agent CLI を起動しない。同梱資材
（``kaji_harness.distribution``）と ``kaji_harness.repo_init.shared`` は import しない
（``tests/test_layer_imports.py`` で固定）。表示と終了コードは ``kaji_harness.commands.doctor`` が持つ。
"""

from __future__ import annotations

from .checks import CHECKS
from .model import CheckResult, Status
from .runner import Check, DoctorContext, has_ng, run_checks

__all__ = [
    "CHECKS",
    "Check",
    "CheckResult",
    "DoctorContext",
    "Status",
    "has_ng",
    "run_checks",
]
