"""``kaji init`` が使う git の読み取り操作（Issue #584）。

repo の root、remote、既定ブランチ、追跡と ignore の判定だけを扱う。書き込みはしない。
"""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitCommandError(RuntimeError):
    """git を起動できない、または読み取りに失敗した。"""


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(["git", *args], cwd=cwd, check=False, capture_output=True, text=True)
    except OSError as exc:
        raise GitCommandError(f"failed to run git: {exc}") from exc


def toplevel(cwd: Path) -> Path:
    """``cwd`` を含む git repo の root（``git rev-parse --show-toplevel``）。

    出力からは末尾の改行 1 つだけを外す。``strip()`` するとパスの先頭・末尾の空白まで消え、
    ``project `` から実行したときに隣の ``project`` を対象にしてしまう。

    Raises:
        GitCommandError: git repo の外、または git が無い。
    """
    proc = _git(cwd, "rev-parse", "--show-toplevel")
    path = proc.stdout.removesuffix("\n")
    if proc.returncode != 0 or not path.strip():
        raise GitCommandError(proc.stderr.strip() or "not inside a git repository")
    return Path(path)


def list_remotes(root: Path) -> list[tuple[str, str]]:
    """``(remote 名, URL)`` を名前の順に返す。URL を読めない remote は除く。"""
    proc = _git(root, "remote")
    if proc.returncode != 0:
        raise GitCommandError(proc.stderr.strip() or "git remote failed")
    remotes: list[tuple[str, str]] = []
    for name in sorted(filter(None, (line.strip() for line in proc.stdout.splitlines()))):
        url = _git(root, "remote", "get-url", name)
        if url.returncode == 0 and url.stdout.strip():
            remotes.append((name, url.stdout.strip()))
    return remotes


def default_branch(root: Path, remote: str) -> str:
    """``refs/remotes/<remote>/HEAD`` の先、無ければ現在のブランチ、それも無ければ ``main``。"""
    proc = _git(root, "symbolic-ref", "--quiet", "--short", f"refs/remotes/{remote}/HEAD")
    prefix = f"{remote}/"
    if proc.returncode == 0 and proc.stdout.strip().startswith(prefix):
        branch = proc.stdout.strip()[len(prefix) :]
        if branch:
            return branch
    current = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    if current.returncode == 0 and current.stdout.strip():
        return current.stdout.strip()
    return "main"


def is_tracked(root: Path, rel: str) -> bool:
    """``rel`` が index に載っている（``git ls-files``）か。"""
    proc = _git(root, "ls-files", "--", rel)
    if proc.returncode != 0:
        raise GitCommandError(proc.stderr.strip() or "git ls-files failed")
    return bool(proc.stdout.strip())


def is_ignored(root: Path, rel: str) -> bool:
    """``rel`` が ignore 規則で無視される（``git check-ignore``）か。

    Raises:
        GitCommandError: check-ignore が判定以外の理由で失敗した（終了コード 128 など）。
    """
    proc = _git(root, "check-ignore", "--quiet", "--", rel)
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    raise GitCommandError(proc.stderr.strip() or "git check-ignore failed")
