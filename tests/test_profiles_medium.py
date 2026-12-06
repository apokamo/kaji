"""Medium tests for tier profiles: validate CLI and the repository migration (Issue #612)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from kaji_harness.commands.main import main
from kaji_harness.workflow import load_workflow
from tests.repo_profiles import REPO_ROOT, load_repo_workflow, repo_profile_names

_MIGRATED = [
    ".kaji/wf/official/dev.yaml",
    ".kaji/wf/official/docs.yaml",
    ".kaji/wf/official/incident.yaml",
    ".kaji/wf/custom/dev/dev-small.yaml",
    ".kaji/wf/custom/operations/starter-sync.yaml",
]
_STANDARD_TIERS = {"create-strong", "create-standard", "check-strong", "check-standard", "routine"}
_REMOVED_VARIANTS = ("dev-thorough", "dev-thorough-codex", "docs-codex", "docs-thorough-codex")

_CONFIG = """\
[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = "skills"
[execution]
default_timeout = 60
{execution}
[profiles.default.tiers]
create-strong = {{ agent = "claude", model = "opus", effort = "high" }}
check-strong = {{ agent = "claude", model = "opus", effort = "medium" }}
[profiles.slim.tiers]
create-strong = {{ agent = "claude", model = "sonnet", effort = "low" }}
"""

_WORKFLOW = """\
name: w
description: d
execution_policy: auto
requires_provider: any
steps:
  - id: a
    skill: s1
    tier: create-strong
    on: {PASS: b}
  - id: b
    skill: s1
    tier: check-strong
    on: {PASS: end}
"""


def _repo(tmp_path: Path, execution: str = "", local: str | None = None) -> Path:
    (tmp_path / ".kaji").mkdir()
    (tmp_path / ".kaji" / "config.toml").write_text(
        _CONFIG.format(execution=execution), encoding="utf-8"
    )
    if local is not None:
        (tmp_path / ".kaji" / "config.local.toml").write_text(local, encoding="utf-8")
    skill = tmp_path / "skills" / "s1"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: s1\ndescription: d\n---\nbody\n", encoding="utf-8")
    (tmp_path / "w.yaml").write_text(_WORKFLOW, encoding="utf-8")
    return tmp_path / "w.yaml"


@pytest.mark.medium
class TestValidateProfiles:
    def test_without_profile_checks_every_profile(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = _repo(tmp_path)
        assert main(["validate", str(path)]) == 1
        err = capsys.readouterr().err
        assert "[profile slim] Step 'b' uses tier 'check-strong'" in err
        assert "[profile default]" not in err

    def test_with_profile_checks_only_that_profile(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = _repo(tmp_path)
        assert main(["validate", "--profile", "default", str(path)]) == 0
        assert "✓" in capsys.readouterr().out

    def test_show_resolved_prints_table(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = _repo(tmp_path)
        assert main(["validate", "--profile", "default", "--show-resolved", str(path)]) == 0
        out = capsys.readouterr().out
        assert "profile=default" in out
        rows = [line.split() for line in out.splitlines()]
        assert ["b", "check-strong", "claude", "opus", "medium"] in rows

    def test_undefined_local_selection_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = _repo(tmp_path, local='[execution]\nprofile = "typo"\n')
        assert main(["validate", str(path)]) == 1
        assert "[profile typo]" in capsys.readouterr().err

    def test_undefined_cli_profile_fails(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = _repo(tmp_path)
        assert main(["validate", "--profile", "nope", str(path)]) == 1
        assert "[profile nope]" in capsys.readouterr().err


@pytest.mark.medium
class TestRepositoryMigration:
    def test_standard_profiles_exist(self) -> None:
        names = repo_profile_names()
        assert {"default", "claude-only", "codex-only"} <= set(names)

    @pytest.mark.parametrize("rel", _MIGRATED)
    def test_every_agent_step_uses_a_standard_tier(self, rel: str) -> None:
        workflow = load_workflow(REPO_ROOT / rel)
        for step in workflow.steps:
            assert step.agent is None, f"{rel}: step '{step.id}' sets agent directly"
            if step.tier is not None:
                assert step.tier in _STANDARD_TIERS

    @pytest.mark.parametrize("rel", _MIGRATED)
    @pytest.mark.parametrize(
        ("profile", "agent"), [("claude-only", "claude"), ("codex-only", "codex")]
    )
    def test_single_agent_profiles_cover_every_agent_step(
        self, rel: str, profile: str, agent: str
    ) -> None:
        workflow = load_repo_workflow(REPO_ROOT / rel, profile)
        agents = {step.agent for step in workflow.steps if step.agent is not None}
        assert agents == {agent}

    def test_removed_variants_are_gone(self) -> None:
        for name in _REMOVED_VARIANTS:
            assert not list((REPO_ROOT / ".kaji" / "wf").rglob(f"{name}.yaml"))

    def test_tracked_series_reference_existing_workflows(self) -> None:
        tracked = subprocess.run(
            ["git", "ls-files", ".kaji/series"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        assert tracked
        assert main(["validate-series", "--workdir", str(REPO_ROOT), *tracked]) == 0
