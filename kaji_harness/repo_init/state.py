"""``kaji init`` の対象 repo の状態判別（Issue #584）。

共有集合 S の各パスを ``lstat`` で調べ（リンクはたどらない）、5 つに分類する。その結果から
未導入（初回）・導入済み（個人設定だけ）・停止（部分導入・名前衝突）を決める。読み取りだけで、
書き込みはしない。
"""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

CONFIG_PATH = ".kaji/config.toml"


class PathStatus(StrEnum):
    """1 パスの分類。"""

    ABSENT = "absent"
    SAME = "same as bundled"
    DIFFERENT = "different content"
    WRONG_KIND = "wrong kind"
    BAD_PARENT = "invalid parent"


class RepoStateKind(StrEnum):
    """repo の状態。"""

    FRESH = "fresh"
    INSTALLED = "installed"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class ExpectedFile:
    """通常ファイルであるべきパス。``sha256`` が ``None`` なら内容は問わない（既存なら「内容が違う」）。"""

    path: str
    sha256: str | None


@dataclass(frozen=True)
class ExpectedLink:
    """``target`` を指すシンボリックリンクであるべきパス。"""

    path: str
    target: str


@dataclass(frozen=True)
class PathReport:
    """1 パスの分類結果。"""

    path: str
    status: PathStatus
    detail: str = ""


@dataclass(frozen=True)
class RepoState:
    """判別結果。``reports`` は S の全パス（管理対象・付随ファイルの順）。"""

    kind: RepoStateKind
    reports: tuple[PathReport, ...]


def _bad_parent(root: Path, rel: str) -> str | None:
    """repo 内の祖先のうち、存在するのに通常ディレクトリでない最初のもの。"""
    current = root
    for part in rel.split("/")[:-1]:
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(st.st_mode):
            return current.relative_to(root).as_posix()
    return None


def _kind_name(mode: int) -> str:
    if stat.S_ISDIR(mode):
        return "a directory"
    if stat.S_ISLNK(mode):
        return "a symbolic link"
    if stat.S_ISREG(mode):
        return "a regular file"
    return "a special file"


def classify_file(root: Path, expected: ExpectedFile) -> PathReport:
    """通常ファイルであるべきパスを分類する。"""
    bad = _bad_parent(root, expected.path)
    if bad is not None:
        return PathReport(expected.path, PathStatus.BAD_PARENT, f"{bad} is not a directory")
    target = root / expected.path
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        return PathReport(expected.path, PathStatus.ABSENT)
    if not stat.S_ISREG(st.st_mode):
        return PathReport(expected.path, PathStatus.WRONG_KIND, f"is {_kind_name(st.st_mode)}")
    if expected.sha256 is None:
        return PathReport(expected.path, PathStatus.DIFFERENT, "already exists")
    if hashlib.sha256(target.read_bytes()).hexdigest() == expected.sha256:
        return PathReport(expected.path, PathStatus.SAME)
    return PathReport(expected.path, PathStatus.DIFFERENT)


def classify_link(root: Path, expected: ExpectedLink) -> PathReport:
    """シンボリックリンクであるべきパスを分類する（リンク先をたどらない）。"""
    bad = _bad_parent(root, expected.path)
    if bad is not None:
        return PathReport(expected.path, PathStatus.BAD_PARENT, f"{bad} is not a directory")
    target = root / expected.path
    try:
        st = os.lstat(target)
    except FileNotFoundError:
        return PathReport(expected.path, PathStatus.ABSENT)
    if not stat.S_ISLNK(st.st_mode):
        return PathReport(
            expected.path,
            PathStatus.WRONG_KIND,
            f"is {_kind_name(st.st_mode)}, expected a link to {expected.target}",
        )
    actual = os.readlink(target)
    if actual != expected.target:
        return PathReport(
            expected.path,
            PathStatus.WRONG_KIND,
            f"links to {actual}, expected {expected.target}",
        )
    return PathReport(expected.path, PathStatus.SAME)


def classify_repo(
    root: Path,
    *,
    managed_files: Sequence[ExpectedFile],
    managed_links: Sequence[ExpectedLink],
    extra_files: Sequence[ExpectedFile],
) -> RepoState:
    """S（管理対象のファイル・リンクと付随ファイル）を分類し、repo の状態を決める。

    Args:
        root: repo の root。
        managed_files: 管理対象のファイル（manifest の ``files``、無ければ同梱資材）。
        managed_links: 管理対象のリンク（manifest の ``links``、無ければ同梱 skill のリンク）。
        extra_files: ``config.toml``・``manifest.json``・2 つの ``.gitignore``。

    Returns:
        S の全パスが「無い」なら未導入。``config.toml`` が通常ファイルで、管理対象のファイルが
        すべて同じ内容か内容が違うだけ、リンクがすべて期待どおり、どの祖先も不正でなければ導入済み。
        それ以外は停止。
    """
    file_reports = [classify_file(root, f) for f in managed_files]
    link_reports = [classify_link(root, link) for link in managed_links]
    extra_reports = [classify_file(root, f) for f in extra_files]
    reports = (*file_reports, *link_reports, *extra_reports)
    if all(r.status is PathStatus.ABSENT for r in reports):
        return RepoState(RepoStateKind.FRESH, reports)
    present = (PathStatus.SAME, PathStatus.DIFFERENT)
    config = next((r for r in extra_reports if r.path == CONFIG_PATH), None)
    installed = (
        config is not None
        and config.status in present
        and all(r.status in present for r in file_reports)
        and all(r.status is PathStatus.SAME for r in link_reports)
        and not any(r.status is PathStatus.BAD_PARENT for r in reports)
    )
    return RepoState(RepoStateKind.INSTALLED if installed else RepoStateKind.BLOCKED, reports)
