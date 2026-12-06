"""Load this repository's workflows resolved with its own profiles (Issue #612)."""

from __future__ import annotations

from pathlib import Path

from kaji_harness.config import KajiConfig
from kaji_harness.models import Workflow
from kaji_harness.profiles import ProfileSelection, apply_profile
from kaji_harness.workflow import load_workflow

REPO_ROOT = Path(__file__).resolve().parents[1]


def repo_profile_names() -> list[str]:
    """Return the profile names defined in this repository's ``.kaji/config.toml``."""
    return list(KajiConfig.discover(start_dir=REPO_ROOT).profiles)


def load_repo_workflow(path: Path, profile: str = "default") -> Workflow:
    """Load a workflow and resolve its tiers with one of this repository's profiles."""
    config = KajiConfig.discover(start_dir=REPO_ROOT)
    return apply_profile(load_workflow(path), ProfileSelection(profile, "cli"), config.profiles)
