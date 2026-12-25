"""Deterministic ``state:*`` label operations for ``kaji close`` (Issue #543 D1・A8・M1).

``python -m kaji_harness.scripts.watch_labels mark-done|mark-follow-up <issue>``

- ``[watch]`` 未宣言（tracked の config）: 何もせず ``watch labels: skipped (no [watch])`` で exit 0
- 宣言済みで契約の 6 ラベルが不足: 不足名を stderr に出して exit 2
- ``mark-done``: ``state:done`` を付け、ほかの ``state:*`` をすべて外す（exit 0）
- ``mark-follow-up``: ``state:needs-maintainer`` を付ける（exit 0）
- GitHub の書き込み失敗: exit 3

``kaji close``（``finish`` / ``mark-done`` / ``mark-follow-up``）は ``mark_for_checkout()`` を使う。
main の更新後も更新前のコードで動くため、``[watch]`` の有無だけを更新後のファイルから読む（Issue #721）。
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from kaji_harness.config import KajiConfig
from kaji_harness.errors import ConfigLoadError, ConfigNotFoundError, WatchPreconditionError
from kaji_harness.providers import IssueProvider, normalize_id
from kaji_harness.watch.constants import CONTRACT_LABELS, STATE_DONE, STATE_NEEDS_MAINTAINER
from kaji_harness.watch.preflight import check_contract_labels, check_watch_preconditions

# ``commands.exit_codes`` と同じ値（scripts は application 層で command 層を import しない）
EXIT_OK = 0
EXIT_INVALID_INPUT = 2
EXIT_RUNTIME_ERROR = 3

LabelAction = Literal["mark-done", "mark-follow-up"]


@dataclass(frozen=True)
class LabelOutcome:
    """ラベル操作の結果。

    Attributes:
        exit_code: 0 = 完了または skip、2 = 前提違反、3 = GitHub の読み書きの失敗。
        message: 1 行の結果、または失敗の理由。
        skipped: ``[watch]`` の宣言がなく、何もしなかったか。
    """

    exit_code: int
    message: str
    skipped: bool = False

    def emit(self) -> int:
        """結果を出力し（成功は stdout、失敗は stderr）、exit code を返す。"""
        if self.exit_code == EXIT_OK:
            print(self.message)
        else:
            print(f"Error: {self.message}", file=sys.stderr)
        return self.exit_code


_SKIPPED = LabelOutcome(EXIT_OK, "watch labels: skipped (no [watch])", skipped=True)


def create_parser() -> argparse.ArgumentParser:
    """CLI parser を作る。"""
    parser = argparse.ArgumentParser(description="state:* label operations for kaji-issue-close")
    parser.add_argument("action", choices=("mark-done", "mark-follow-up"))
    parser.add_argument("issue")
    parser.add_argument("--workdir", default=".")
    return parser


def apply_action(provider: IssueProvider, action: str, issue_id: str) -> None:
    """ラベル操作を 1 回の ``edit_issue`` で行う。

    Args:
        provider: GitHub provider。
        action: ``mark-done`` / ``mark-follow-up``。
        issue_id: canonical Issue ID。
    """
    if action == "mark-done":
        provider.edit_issue(
            issue_id,
            add_labels=[STATE_DONE],
            remove_labels=[name for name in CONTRACT_LABELS if name != STATE_DONE],
        )
    else:
        provider.edit_issue(issue_id, add_labels=[STATE_NEEDS_MAINTAINER])


def watch_declared(config_path: Path) -> bool:
    """``config_path`` が ``[watch]`` を宣言しているかを、ほかの設定を検証せずに返す。

    Args:
        config_path: tracked の ``.kaji/config.toml``。

    Returns:
        ``[watch]`` の表があれば ``True``。

    Raises:
        ConfigLoadError: 読めない、TOML でない、または ``watch`` が表でない。
    """
    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigLoadError(config_path, str(exc)) from exc
    if "watch" not in data:
        return False
    if not isinstance(data["watch"], dict):
        raise ConfigLoadError(config_path, "[watch] must be a table")
    return True


def mark_for_checkout(
    checkout: Path, provider: IssueProvider, action: LabelAction, issue_id: str
) -> LabelOutcome:
    """``checkout`` の今の設定が ``[watch]`` を宣言していれば、ラベルを付ける。

    Args:
        checkout: main checkout。更新後の ``.kaji/config.toml`` を読む。
        provider: GitHub provider。
        action: ``mark-done`` / ``mark-follow-up``。
        issue_id: canonical Issue ID。

    Returns:
        操作の結果。
    """
    try:
        if not watch_declared(checkout / ".kaji" / "config.toml"):
            return _SKIPPED
    except ConfigLoadError as exc:
        return LabelOutcome(EXIT_INVALID_INPUT, str(exc))

    def checked_provider() -> IssueProvider:
        check_contract_labels(provider)
        return provider

    return _mark(checked_provider, action, issue_id)


def _mark(
    checked_provider: Callable[[], IssueProvider], action: LabelAction, issue_id: str
) -> LabelOutcome:
    """前提を確かめた provider で書き込み、失敗を exit code に写す。"""
    try:
        provider = checked_provider()
    except WatchPreconditionError as exc:
        return LabelOutcome(EXIT_INVALID_INPUT, str(exc))
    except Exception as exc:  # noqa: BLE001 — ラベル一覧の取得失敗（gh）は exit 3 に写す
        return LabelOutcome(
            EXIT_RUNTIME_ERROR, f"failed to list labels: {type(exc).__name__}: {exc}"
        )
    try:
        apply_action(provider, action, issue_id)
    except Exception as exc:  # noqa: BLE001 — GitHub の書き込み失敗は exit 3 の契約
        return LabelOutcome(EXIT_RUNTIME_ERROR, f"label update failed: {type(exc).__name__}: {exc}")
    return LabelOutcome(EXIT_OK, f"watch labels: {action} #{issue_id}")


def main(argv: list[str] | None = None, *, provider: IssueProvider | None = None) -> int:
    """ラベル操作を実行し、process の exit code を返す。

    Args:
        argv: 引数（省略時は ``sys.argv``）。
        provider: 注入する provider（テスト用）。

    Returns:
        0 = 完了または skip、2 = 前提違反、3 = GitHub の書き込み失敗。
    """
    args = create_parser().parse_args(argv)
    try:
        issue_id = normalize_id(args.issue)
        config = KajiConfig.discover(start_dir=Path(args.workdir).resolve())
    except (ValueError, ConfigNotFoundError, ConfigLoadError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    if config.watch is None:
        return _SKIPPED.emit()

    def checked_provider() -> IssueProvider:
        return check_watch_preconditions(config, require_herdr=False, provider=provider).provider

    return _mark(checked_provider, args.action, issue_id).emit()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
