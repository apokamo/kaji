"""``kaji close`` CLI handlers（Issue #721）。

引数を検証して ``issue_close`` の各段階を呼び、結果を JSON 1 行と終了コードに写す。
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from pathlib import Path

from ..close_launcher import LauncherContext, current_launcher
from ..config import KajiConfig
from ..errors import CloseInputError, ConfigLoadError, ConfigNotFoundError
from ..issue_close import (
    CloseReport,
    FinishRequest,
    resolve_start,
    run_cleanup,
    run_finish,
    run_merge,
)
from ..providers import GitHubProvider, get_provider, normalize_id
from ..scripts.watch_labels import LabelAction, mark_for_checkout
from .config import _load_config_for_dispatch
from .exit_codes import EXIT_ABORT, EXIT_INVALID_INPUT, EXIT_OK
from .output import _emit_json


def cmd_close(args: argparse.Namespace) -> int:
    """``kaji close <段階>`` を実行する。

    Args:
        args: ``close_command`` と、段階ごとの引数を持つ namespace。

    Returns:
        ``merge`` / ``cleanup`` / ``finish``: 0 = 終わった、1 = 止まった、2 = 引数か設定の誤り。
        ``mark-done`` / ``mark-follow-up``: 0・2・3（``watch_labels`` と同じ）。
    """
    try:
        run_command = _prepare(args)
    except (ValueError, ConfigNotFoundError, ConfigLoadError, CloseInputError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    # 終了コード 2 は「何も変更していない」を表す。実行中の例外は、上の except に入れない
    return run_command()


def _prepare(args: argparse.Namespace) -> Callable[[], int]:
    """引数・環境・設定を検証し、副作用のある処理を返す。

    Raises:
        ValueError: 引数か provider の設定が不正。
        ConfigNotFoundError: 設定がない。
        ConfigLoadError: 設定が不正。
        CloseInputError: 引数と環境が食い違う、または起動スクリプトから呼ばれていない。
    """
    command: str = args.close_command
    issue_id = normalize_id(args.issue_id)
    config, provider = _load()
    if command == "cleanup":
        return lambda: _emit(
            run_cleanup(config, provider, issue_id, pr_number=args.pr, cwd=Path.cwd())
        )
    if command == "merge":
        run = resolve_start(
            issue_id, current_verdict_path=args.current_verdict_path, environ=os.environ
        )
        return lambda: _emit(run_merge(config, provider, issue_id, run=run, cwd=Path.cwd()))
    launcher = _require_launcher(command)
    if command == "finish":
        run = resolve_start(
            issue_id, current_verdict_path=args.current_verdict_path, environ=os.environ
        )
        request = FinishRequest(
            pr_number=args.pr,
            via_harness=run is not None,
            follow_up=None if args.follow_up == "none" else normalize_id(args.follow_up),
            environ=os.environ,
        )
        return lambda: _emit(
            run_finish(config, provider, issue_id, launcher=launcher, request=request)
        )
    action: LabelAction = "mark-done" if command == "mark-done" else "mark-follow-up"
    return lambda: mark_for_checkout(launcher.main_checkout, provider, action, issue_id).emit()


def _load() -> tuple[KajiConfig, GitHubProvider]:
    config = _load_config_for_dispatch()
    provider = get_provider(config)
    if not isinstance(provider, GitHubProvider):
        raise CloseInputError("kaji close requires provider.type = 'github'")
    return config, provider


def _require_launcher(command: str) -> LauncherContext:
    launcher = current_launcher(os.environ)
    if launcher is None:
        raise CloseInputError(
            f"kaji close {command} must be run with the script that `kaji close cleanup` printed "
            "as next_kaji"
        )
    return launcher


def _emit(report: CloseReport) -> int:
    _emit_json(report.as_json(), jq_expr=None)
    return EXIT_ABORT if report.stopped else EXIT_OK
