"""``kaji doctor`` の表示と終了コード（Issue #671）。

設定を事前に読まない（設定が壊れていても、repo の外でも起動して全項目を表示する）。
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from ..doctor import CHECKS, CheckResult, DoctorContext, Status, has_ng, run_checks
from .exit_codes import EXIT_ABORT, EXIT_OK

_ID_WIDTH = max(len(check.id) for check in CHECKS)
_TAG_WIDTH = len("[WARN]")


def format_report(results: Sequence[CheckResult], target: Path) -> list[str]:
    """診断結果を表示行にする（行頭は固定の状態語）。"""
    lines = [f"kaji doctor: {target}"]
    indent = " " * (_TAG_WIDTH + 1)
    for result in results:
        tag = f"[{result.status.value}]".ljust(_TAG_WIDTH)
        lines.append(f"{tag} {result.id.ljust(_ID_WIDTH)}  {result.reason}")
        lines.extend(f"{indent}next: {step}" for step in result.next_steps)
    counts = {status: sum(1 for r in results if r.status is status) for status in Status}
    lines.append(
        f"Summary: {counts[Status.OK]} OK, {counts[Status.WARN]} WARN, {counts[Status.NG]} NG"
    )
    return lines


def run_doctor(ctx: DoctorContext) -> int:
    """全項目を実行して表示し、終了値を返す（NG があれば ``EXIT_ABORT``）。"""
    results = run_checks(CHECKS, ctx)
    for line in format_report(results, ctx.root or ctx.cwd):
        print(line)
    return EXIT_ABORT if has_ng(results) else EXIT_OK


def cmd_doctor(args: argparse.Namespace) -> int:
    """Execute the ``doctor`` subcommand."""
    del args
    return run_doctor(DoctorContext(cwd=Path.cwd()))
