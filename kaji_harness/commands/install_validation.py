"""Validation after installing or updating the official workflows (Issue #584 / #673).

Shared by ``kaji init`` and ``kaji update``: every official workflow is checked with every profile,
like ``kaji validate``.
"""

from __future__ import annotations

from pathlib import Path

from ..config import KajiConfig
from ..errors import ConfigLoadError, ConfigNotFoundError, WorkflowValidationError
from ..preflight import preflight_workflow
from ..profiles import ProfileSelection, apply_profile, prefix_profile_errors
from ..workflow import load_workflow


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
    errors: list[str] = []
    workflows = sorted((root / workflow_dir).glob("*.yaml"))
    print("validation:")
    if not workflows:
        print(f"  ✗ no official workflows in {workflow_dir}")
        return [f"no official workflows found in {workflow_dir}"]
    for path in workflows:
        rel = path.relative_to(root).as_posix()
        file_errors: list[str] = []
        try:
            workflow = load_workflow(path)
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
        except (WorkflowValidationError, OSError) as exc:
            messages = exc.errors if isinstance(exc, WorkflowValidationError) else [str(exc)]
            file_errors.extend(messages)
        if file_errors:
            print(f"  ✗ {rel}")
            errors.extend(f"{rel}: {error}" for error in file_errors)
        else:
            print(f"  ✓ {rel} (profiles: {', '.join(config.profiles)})")
    return errors
