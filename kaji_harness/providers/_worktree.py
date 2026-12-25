"""Resolve the main worktree (``default_branch`` checkout).

feature worktree 配下で動く処理（artifacts の main 側解決、provider overlay の
divergence 検査、baseline precheck）が main worktree を参照するために使う。
本 module は ``git worktree list --porcelain`` を解析し、``default_branch`` を
checkout している worktree（= main worktree）の絶対パスを返す。

選び方は 2 つある。

- ``resolve_main_worktree()``: 記録の置き場所を探す用途。複数あれば警告して先頭を使う
- ``select_main_checkout()``: merge・削除など、元に戻せない操作の基点を決める用途。少しでも
  曖昧なら失敗する（Issue #721）
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..errors import MainCheckoutSelectionError, MainWorktreeResolutionError


def parse_worktree_porcelain(output: str) -> list[dict[str, str]]:
    """``git worktree list --porcelain`` の出力をブロック列に変換する純粋関数。

    porcelain フォーマット (`git-worktree(1)`): 各属性は ``key value`` (または ``key`` 単独)
    の 1 行、空行で worktree レコードを区切る。
    """
    blocks: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw in output.splitlines():
        if raw == "":
            if current:
                blocks.append(current)
                current = {}
            continue
        key, sep, value = raw.partition(" ")
        current[key] = value if sep else ""
    if current:
        blocks.append(current)
    return blocks


def resolve_main_worktree(*, start_dir: Path, default_branch: str) -> Path:
    """``default_branch`` を checkout している worktree の絶対パスを返す。

    複数あれば警告して先頭を選ぶ。merge や削除の基点には ``select_main_checkout()`` を使う。

    Args:
        start_dir: ``git -C`` の作業ディレクトリ（``config.repo_root`` を渡す）。
        default_branch: provider 設定の ``default_branch`` の値。

    Returns:
        ``default_branch`` を checkout している worktree の絶対パス。

    Raises:
        MainWorktreeResolutionError: 以下のいずれか。
            - ``git`` CLI が PATH 上に無い (``FileNotFoundError``)。
            - ``git worktree list --porcelain`` が exit != 0 を返した（非 git repo 等）。
            - ``default_branch`` に一致する worktree が無い（= 作業者が main worktree を
              作っていない）。porcelain 出力が parse 不能だった場合も「一致 0 件」経路に
              合流して同 error を raise する。
    """
    try:
        proc = subprocess.run(
            ["git", "-C", str(start_dir), "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise MainWorktreeResolutionError(
            "git CLI not found on PATH; install git and ensure it is on PATH."
        ) from exc
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or "(empty)"
        raise MainWorktreeResolutionError(
            f"'git -C {start_dir} worktree list' failed (exit {proc.returncode}). "
            f"run from a git worktree (or 'git init' first). "
            f"stderr: {stderr}"
        )
    blocks = parse_worktree_porcelain(proc.stdout)
    target = f"refs/heads/{default_branch}"
    matches: list[Path] = [
        Path(b["worktree"]) for b in blocks if b.get("branch") == target and "worktree" in b
    ]
    if not matches:
        raise MainWorktreeResolutionError(
            f"no worktree found for branch {default_branch!r}. "
            f"Run 'git worktree add ../{default_branch} {default_branch}' "
            f"(or adjust the provider's default_branch)."
        )
    if len(matches) > 1:
        sys.stderr.write(
            f"warning: multiple worktrees checking out {default_branch!r}; using {matches[0]}\n"
        )
    return matches[0].resolve()


@dataclass(frozen=True)
class WorktreeRecord:
    """``git worktree list --porcelain -z`` の 1 件。

    Attributes:
        path: 登録されている path（解決していない）。
        branch: checkout 中の完全 ref（``refs/heads/...``）。detached / bare なら ``None``。
        prunable: git が、登録が古い（ディレクトリがないなど）と報告しているか。
    """

    path: str
    branch: str | None
    prunable: bool


def parse_worktree_records(output: bytes) -> list[WorktreeRecord]:
    """``git worktree list --porcelain -z`` の出力を解釈する。

    Args:
        output: NUL 区切りのバイト列。path に改行などの制御文字を含んでよい。

    Returns:
        登録順の worktree。
    """
    records: list[WorktreeRecord] = []
    path: str | None = None
    branch: str | None = None
    prunable = False
    # 空の attribute が 1 件の終わりを表す。最後の 1 件も必ず閉じるように、番兵を足す
    for raw in [*output.split(b"\0"), b""]:
        key, _, value = raw.partition(b" ")
        if not raw:
            if path is not None:
                records.append(WorktreeRecord(path=path, branch=branch, prunable=prunable))
            path, branch, prunable = None, None, False
        elif key == b"worktree":
            path = os.fsdecode(value)
        elif key == b"branch":
            branch = os.fsdecode(value)
        elif key == b"prunable":
            prunable = True
    return records


def list_worktree_records(start_dir: Path) -> list[WorktreeRecord]:
    """``start_dir`` の repository に登録された worktree を返す。

    Args:
        start_dir: repository 内のディレクトリ。

    Returns:
        登録順の worktree。

    Raises:
        MainCheckoutSelectionError: 一覧を取得できない。
    """
    return parse_worktree_records(_git_bytes(start_dir, "worktree", "list", "--porcelain", "-z"))


def select_main_checkout(start_dir: Path, default_branch: str) -> Path:
    """元に戻せない操作の基点にする、default branch の checkout をちょうど 1 つ選ぶ。

    ``resolve_main_worktree()`` と違い、次のどれかが成り立たなければ失敗する。

    - branch 名が ``git check-ref-format`` を通る
    - その branch を checkout した worktree がちょうど 1 つあり、登録が prunable でない
    - path が、解決の前後とも絶対パスで、改行と ``'`` を含まない
    - ``start_dir`` と同じ repository の worktree の最上位で、その branch を checkout している

    Args:
        start_dir: 対象の repository 内のディレクトリ。
        default_branch: 設定の default branch。検証していない値でよい。

    Returns:
        選んだ checkout の物理パス。

    Raises:
        MainCheckoutSelectionError: 1 つに決められない。
    """
    ref = f"refs/heads/{default_branch}"
    if "\0" in ref or _run_git(start_dir, "check-ref-format", ref).returncode != 0:
        raise MainCheckoutSelectionError(f"invalid default branch name: {default_branch!r}")
    candidate = _only_checkout(list_worktree_records(start_dir), ref, default_branch)
    main = _safe_physical_path(candidate)
    if git_common_dir(main) != git_common_dir(start_dir):
        raise MainCheckoutSelectionError(
            "main checkout belongs to a different repository than the working directory"
        )
    if not is_worktree_top(main):
        raise MainCheckoutSelectionError("main checkout is not the top of a worktree")
    if _git_line(main, "symbolic-ref", "-q", "HEAD") != ref:
        raise MainCheckoutSelectionError(
            "main checkout does not have the default branch checked out"
        )
    return main


def git_common_dir(directory: Path) -> str:
    """``directory`` の repository を表す物理パスを返す。

    Raises:
        MainCheckoutSelectionError: repository の中ではない、または git が失敗した。
    """
    line = _git_line(directory, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.realpath(line)


def is_worktree_top(directory: Path) -> bool:
    """``directory`` が worktree の最上位かを返す。

    Raises:
        MainCheckoutSelectionError: worktree の中ではない、または git が失敗した。
    """
    line = _git_line(directory, "rev-parse", "--path-format=absolute", "--show-toplevel")
    return os.path.realpath(line) == os.path.realpath(directory)


def _only_checkout(records: Sequence[WorktreeRecord], ref: str, default_branch: str) -> str:
    matches = [record for record in records if record.branch == ref]
    if len(matches) != 1:
        raise MainCheckoutSelectionError(
            f"expected exactly one checkout of {default_branch}, found {len(matches)}"
        )
    if matches[0].prunable:
        raise MainCheckoutSelectionError("the main checkout registration is prunable (stale)")
    return matches[0].path


def _safe_physical_path(candidate: str) -> Path:
    if not _is_safe_path(candidate):
        raise MainCheckoutSelectionError(
            "main checkout path is not absolute, or contains a newline or a single quote"
        )
    try:
        resolved = os.path.realpath(candidate, strict=True)
    except OSError as exc:
        raise MainCheckoutSelectionError(f"cannot resolve main checkout: {exc}") from exc
    if not _is_safe_path(resolved):
        raise MainCheckoutSelectionError(
            "resolved main checkout path contains a newline or a single quote"
        )
    return Path(resolved)


def _is_safe_path(path: str) -> bool:
    # 選んだ path は skill の bash にも渡る。1 行の値として、引用符で囲めるものだけを認める
    return os.path.isabs(path) and "\n" not in path and "'" not in path


def _run_git(directory: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            ["git", "-C", str(directory), *args], capture_output=True, check=False
        )
    except OSError as exc:
        raise MainCheckoutSelectionError(f"failed to invoke 'git': {exc}") from exc


def _git_bytes(directory: Path, *args: str) -> bytes:
    proc = _run_git(directory, *args)
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()
        raise MainCheckoutSelectionError(
            f"git {' '.join(args)} failed in {directory} (exit {proc.returncode}): {detail}"
        )
    return proc.stdout


def _git_line(directory: Path, *args: str) -> str:
    """git が付けた改行を 1 つだけ除く（path 自体の末尾の改行は残す）。"""
    return os.fsdecode(_git_bytes(directory, *args).removesuffix(b"\n"))
