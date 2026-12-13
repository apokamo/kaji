"""setuptools build hooks that bundle kaji's official assets into the build output (Issue #670).

Project metadata lives in pyproject.toml. This file only extends ``build_py`` and ``sdist``:

- In the kaji repository (the sources of truth exist), the selected assets are generated from
  ``kaji_harness/distribution/allowlist.toml`` into the build output only (``build_lib`` and the sdist
  release tree), never into the source tree.
- In an unpacked sdist (no sources of truth), the generated data shipped in the sdist is reused as is
  after its hashes are checked.

Procedure: docs/dev/distribution.md
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py
from setuptools.command.sdist import sdist

ROOT = Path(__file__).resolve().parent
DATA_REL = Path("kaji_harness") / "distribution" / "data"
SOURCE_MARKERS = (Path(".kaji") / "wf" / "official", Path(".claude") / "skills")

# The hooks import the in-tree builder. kaji_harness/__init__.py is a docstring only, and the builder
# depends on the standard library, pydantic ([build-system] requires), and kaji_harness.errors.
sys.path.insert(0, str(ROOT))


def _has_sources() -> bool:
    return all((ROOT / marker).is_dir() for marker in SOURCE_MARKERS)


def _place_bundle(out_dir: Path) -> None:
    """Write the distribution data to ``out_dir``, from the sources or from the unpacked sdist."""
    from kaji_harness.distribution import load_bundle_from
    from kaji_harness.distribution._builder import plan_bundle, write_bundle
    from kaji_harness.errors import BundleUnavailableError

    if _has_sources():
        if out_dir.exists():
            shutil.rmtree(out_dir)
        write_bundle(plan_bundle(ROOT), out_dir)
    else:
        shipped = ROOT / DATA_REL
        if not (shipped / "index.json").is_file():
            raise BundleUnavailableError(str(shipped))
        if shipped.resolve() != out_dir.resolve():
            if out_dir.exists():
                shutil.rmtree(out_dir)
            shutil.copytree(shipped, out_dir)
    load_bundle_from(out_dir)


class BuildPyWithBundle(build_py):
    """``build_py`` that also places the distribution data into ``build_lib``."""

    def run(self) -> None:
        super().run()
        if self.dry_run or getattr(self, "editable_mode", False):
            return
        _place_bundle(Path(self.build_lib) / DATA_REL)


class SdistWithBundle(sdist):
    """``sdist`` that ships the generated distribution data instead of the sources of truth."""

    def make_release_tree(self, base_dir: str, files: list[str]) -> None:
        super().make_release_tree(base_dir, files)
        _place_bundle(Path(base_dir) / DATA_REL)


setup(cmdclass={"build_py": BuildPyWithBundle, "sdist": SdistWithBundle})
