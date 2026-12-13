"""Large test: wheel and sdist ship the same bundled assets (Issue #670).

Builds an sdist, a wheel from the source tree, and a wheel from the sdist without network access
(``uv build --no-build-isolation``), installs each into its own ``uv venv`` with ``--offline``
(dependencies come from the uv cache), and calls ``load_bundle()`` with ``python -I`` from a directory
outside the repository. The shared script ``scripts/verify_bundle.py`` (also used by
``make verify-packaging`` and the PyPI publish workflow) compares the three results with each other and
with ``plan_bundle(<repo root>)``. No external service is called.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.large, pytest.mark.large_local]

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_wheel_and_sdist_ship_identical_assets(
    tmp_path: Path, outside_project_tmp_path: Path
) -> None:
    assert shutil.which("uv"), "uv is required to build and install the distributions"
    # Build from a copy of the tracked tree so that build/ and *.egg-info stay out of the worktree.
    tree = tmp_path / "tree"
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    ).stdout.split(b"\0")
    for rel in filter(None, (p.decode() for p in tracked)):
        source = REPO_ROOT / rel
        if source.is_file() and not source.is_symlink():
            target = tree / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "verify_bundle.py"),
            "--repo-root",
            str(tree),
            "--build",
            "--no-build-isolation",
            "--offline",
            "--work-dir",
            str(tmp_path / "work"),
            "--outside-dir",
            str(outside_project_tmp_path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, result.stderr[-4000:]
    assert "verify-bundle: OK (3 installs" in result.stdout
