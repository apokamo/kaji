"""Issue の一時作業ディレクトリ ``<main checkout>/tmp/kaji/<issue_id>/`` の解決と削除（Issue #721）。

runner は attempt ごとの ``KAJI_TMP_DIR`` をこの下に作る。手動の起動では ``manual-XXXXXX`` を
作る。どちらも、Issue を close した後に ``kaji close finish`` がまとめて削除する。
"""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

from .errors import IssueTmpDirError, MainCheckoutSelectionError
from .providers import select_main_checkout

TMP_DIR_ENV = "KAJI_TMP_DIR"


def resolve_issue_tmp_dir(
    issue_id: str, *, start_dir: Path, default_branch: str, environ: Mapping[str, str]
) -> Path:
    """skill が一時ファイルを置くディレクトリを返す。

    ``KAJI_TMP_DIR`` があれば、その物理パスを返す（main checkout は選ばない）。なければ main
    checkout の下に、呼び出しごとに新しいディレクトリを作る。

    Args:
        issue_id: 正規化済みの Issue ID。
        start_dir: 対象の repository 内のディレクトリ。
        default_branch: 設定の default branch。
        environ: 環境変数。

    Returns:
        既に存在するディレクトリの絶対パス。

    Raises:
        IssueTmpDirError: ``KAJI_TMP_DIR`` を解決できない。別の場所で代用しない。
        MainCheckoutSelectionError: main checkout を 1 つに決められない。
        OSError: ディレクトリを作れない。
    """
    injected = environ.get(TMP_DIR_ENV)
    if injected:
        resolved = _physical_dir(injected)
        if resolved is None:
            raise IssueTmpDirError(f"cannot resolve {TMP_DIR_ENV}: {injected}")
        return resolved
    root = _tmp_root(select_main_checkout(start_dir, default_branch))
    issue_dir = root / issue_id
    issue_dir.mkdir(parents=True, exist_ok=True)
    ignore = root / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    return Path(tempfile.mkdtemp(prefix="manual-", dir=issue_dir))


def issue_tmp_dir_of(main_checkout: Path, issue_id: str) -> Path:
    """Issue の一時作業ディレクトリの場所を返す（存在するとは限らない）。"""
    return _tmp_root(main_checkout) / issue_id


def delete_issue_tmp_dir(
    issue_id: str,
    *,
    start_dir: Path,
    default_branch: str,
    via_harness: bool,
    environ: Mapping[str, str],
) -> str:
    """Issue の一時作業ディレクトリを削除し、完了報告に載せる結果を返す。

    安全条件が 1 つでも成り立たなければ、何も削除しない。実行中の attempt の ``KAJI_TMP_DIR`` と、
    そこまでの親ディレクトリは残す。失敗しても例外にしない（close 全体は止めない）。

    Args:
        issue_id: 正規化済みの Issue ID。
        start_dir: 対象の repository 内のディレクトリ。
        default_branch: 設定の default branch。
        via_harness: harness から起動されたか。``KAJI_TMP_DIR`` がなければ見送る。
        environ: 環境変数。

    Returns:
        ``deleted``、``deleted (kept the running attempt dir: …)``、``nothing to delete``、
        ``skipped (…)``、``partially failed (…)`` のどれか。
    """
    try:
        main = select_main_checkout(start_dir, default_branch)
    except MainCheckoutSelectionError as exc:
        return f"skipped ({exc})"
    target = issue_tmp_dir_of(main, issue_id)
    if not os.path.lexists(target):
        return "nothing to delete"
    for path in (main / "tmp", main / "tmp" / "kaji", target):
        if path.is_symlink() or not path.is_dir():
            return f"skipped (symlink or not a dir: {path})"
    if os.path.realpath(target) != str(target):
        return f"skipped (physical path does not match: {target})"

    keep: Path | None = None
    if TMP_DIR_ENV in environ:
        keep = _physical_dir(environ[TMP_DIR_ENV])
        if keep is None:
            return f"skipped (cannot resolve {TMP_DIR_ENV}: {environ[TMP_DIR_ENV]})"
        if target.is_relative_to(keep):
            return f"skipped ({TMP_DIR_ENV} is the Issue dir itself or an ancestor: {keep})"
        if not keep.is_relative_to(target):
            keep = None
    elif via_harness:
        return f"skipped ({TMP_DIR_ENV} is not set although run through the harness)"
    return _delete_except(target, keep)


def _delete_except(target: Path, keep: Path | None) -> str:
    """``target`` から ``keep`` までを 1 段ずつ下り、残す枝以外の子を削除する。"""
    levels: list[tuple[Path, Path | None]] = [(target, None)]
    if keep is not None:
        kept_dirs = [path for path in (*keep.parents, keep) if path.is_relative_to(target)]
        kept_dirs.sort(key=lambda path: len(path.parts))
        levels = list(zip(kept_dirs, kept_dirs[1:], strict=False))
    failed: list[Path] = []
    removed = False
    for directory, kept_child in levels:
        try:
            children = sorted(directory.iterdir())
        except OSError:
            if not removed:
                return f"skipped (cannot list: {directory})"
            failed.append(directory)
            break
        for child in children:
            if child == kept_child:
                continue
            removed = True
            if not _delete(child):
                failed.append(child)
    if keep is None and not failed:
        try:
            target.rmdir()
        except OSError:
            failed.append(target)
    if failed:
        paths = ", ".join(str(path) for path in failed)
        return f"partially failed (manual action needed: {paths})"
    return "deleted" if keep is None else f"deleted (kept the running attempt dir: {keep})"


def _delete(path: Path) -> bool:
    """symlink の先をたどらずに削除し、消えたかを返す。"""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)  # 消せるものは消し、残ったかは下で確かめる
    else:
        try:
            path.unlink()
        except OSError:
            return False
    return not os.path.lexists(path)


def _tmp_root(main_checkout: Path) -> Path:
    return main_checkout / "tmp" / "kaji"


def _physical_dir(raw: str) -> Path | None:
    if not raw:
        return None
    try:
        resolved = Path(raw).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return resolved if resolved.is_dir() else None
