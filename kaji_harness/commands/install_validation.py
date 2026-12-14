"""Validation after installing or updating the official workflows (Issue #584 / #673).

Shared by ``kaji init`` and ``kaji update``: every official workflow is checked with every profile,
like ``kaji validate``. Workflows are read only as regular files inside the repository: a workflow
that is a symbolic link (or any other non-regular entry), or a workflow directory reached through a
link, is reported as an error and never read, so the validation cannot read files outside the
repository.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from ..config import KajiConfig
from ..errors import ConfigLoadError, ConfigNotFoundError, WorkflowValidationError
from ..preflight import preflight_workflow
from ..profiles import ProfileSelection, apply_profile, prefix_profile_errors
from ..workflow import load_workflow_from_str

#: How a workflow that is not a regular file is fixed (shown by ``kaji update`` and in the errors).
NOT_READ = "kaji does not read workflows through links or from non-regular files"


def _kind(mode: int) -> str:
    if stat.S_ISLNK(mode):
        return "a symbolic link"
    if stat.S_ISDIR(mode):
        return "a directory"
    return "a special file"


def _workflow_dir_problem(root: Path, workflow_dir: str) -> tuple[str, str] | None:
    """The first part of ``workflow_dir`` that is not a regular directory (links are not followed).

    Raises:
        OSError: a part cannot be inspected.
    """
    current = root
    for part in workflow_dir.split("/"):
        current = current / part
        try:
            mode = os.lstat(current).st_mode
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(mode):
            return current.relative_to(root).as_posix(), f"is {_kind(mode)}, not a directory"
    return None


def _non_regular(path: Path) -> str | None:
    """Why ``path`` is not read (``None`` for a regular file). Links are not followed.

    Raises:
        OSError: the path cannot be inspected.
    """
    mode = os.lstat(path).st_mode
    if stat.S_ISREG(mode):
        return None
    return f"is {_kind(mode)}, not a regular file"


def find_unreadable_workflows(root: Path, workflow_dir: str) -> list[tuple[str, str]]:
    """Validation targets that would be read through a link (``kaji update`` checks them up front).

    Returns:
        ``(repository-relative path, what it is)`` for the workflow directory when it (or a parent)
        is not a regular directory, otherwise for every ``*.yaml`` in it that is not a regular file.

    Raises:
        OSError: a path cannot be inspected.
    """
    problem = _workflow_dir_problem(root, workflow_dir)
    if problem is not None:
        return [problem]
    directory = root / workflow_dir
    if not directory.is_dir():
        return []
    found: list[tuple[str, str]] = []
    for path in sorted(directory.glob("*.yaml")):
        what = _non_regular(path)
        if what is not None:
            found.append((path.relative_to(root).as_posix(), what))
    return found


def _read_workflow_text(path: Path) -> str:
    """Read a workflow without following a link at the last component.

    Raises:
        OSError: it cannot be read (including a link that appeared after the check).
        UnicodeDecodeError: it is not UTF-8 text.
    """
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as handle:
        data = handle.read()
    return data.decode("utf-8")


def validate_installed(root: Path, workflow_dir: str) -> list[str]:
    """Check every workflow in ``workflow_dir`` with every profile and print the result.

    Args:
        root: Repository root.
        workflow_dir: Repository-relative directory of the official workflows.

    Returns:
        The errors (empty when everything validates).
    """
    try:
        config = KajiConfig.discover(root)
    except (ConfigLoadError, ConfigNotFoundError) as exc:
        return [str(exc)]
    except (OSError, UnicodeDecodeError) as exc:
        # tomllib は不正な UTF-8 を UnicodeDecodeError で、読み込み失敗は OSError で返す。
        # 例外を漏らすと呼び出し側の「検証失敗」（manifest を書かず復旧を案内する）を通らない。
        return [f"cannot read the configuration: {exc}"]
    print("validation:")
    try:
        problem = _workflow_dir_problem(root, workflow_dir)
    except OSError as exc:
        print(f"  ✗ {workflow_dir}")
        return [f"cannot inspect {workflow_dir}: {exc}"]
    if problem is not None:
        # ディレクトリがリンクなら glob がリンク先（repo 外の可能性）を読むので、何も読まずに止める
        bad_dir, kind = problem
        print(f"  ✗ {bad_dir}")
        return [f"{bad_dir} {kind}; {NOT_READ}"]
    errors: list[str] = []
    workflows = sorted((root / workflow_dir).glob("*.yaml"))
    if not workflows:
        print(f"  ✗ no official workflows in {workflow_dir}")
        return [f"no official workflows found in {workflow_dir}"]
    for path in workflows:
        rel = path.relative_to(root).as_posix()
        file_errors: list[str] = []
        try:
            what = _non_regular(path)
            if what is not None:
                raise WorkflowValidationError(f"{what}; {NOT_READ}")
            workflow = load_workflow_from_str(_read_workflow_text(path))
            for name in config.profiles:
                selection = ProfileSelection(name=name, source="config")
                try:
                    resolved = apply_profile(workflow, selection, config.profiles)
                except WorkflowValidationError as exc:
                    file_errors.extend(exc.errors)
                    continue
                result = preflight_workflow(
                    resolved, project_root=root, skill_dir=config.paths.skill_dir
                )
                file_errors.extend(prefix_profile_errors(result.errors, name))
        except WorkflowValidationError as exc:
            file_errors.extend(exc.errors)
        except UnicodeDecodeError as exc:
            # 例外を漏らすと manifest を書かない「検証失敗」の復旧案内を通らない（設定の読み込みと同じ扱い）
            file_errors.append(f"not UTF-8 text: {exc}")
        except OSError as exc:
            file_errors.append(str(exc))
        if file_errors:
            print(f"  ✗ {rel}")
            errors.extend(f"{rel}: {error}" for error in file_errors)
        else:
            print(f"  ✓ {rel} (profiles: {', '.join(config.profiles)})")
    return errors
