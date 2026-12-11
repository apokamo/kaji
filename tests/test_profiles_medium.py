"""Medium tests for tier profiles: validate CLI and the repository migration (Issue #612)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from kaji_harness.commands.main import main
from kaji_harness.config import KajiConfig
from kaji_harness.errors import SeriesValidationError
from kaji_harness.providers import Issue
from kaji_harness.series import (
    SeriesConfig,
    SeriesRunner,
    SeriesState,
    member_profiles,
    parse_series,
    series_state_path,
    validate_series_members,
)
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


_SERIES = """\
id: s
strategy: sequential
members:
  - issue: 1
    workflow: w.yaml
  - issue: 2
    workflow: w.yaml
on_failure: stop
"""


@pytest.mark.medium
class TestSeriesMemberProfiles:
    """Series resume uses the parent's profile name per member (Issue #612)."""

    def _load(self, tmp_path: Path, local: str | None = None) -> tuple[SeriesConfig, KajiConfig]:
        _repo(tmp_path, local=local)
        (tmp_path / "s.yaml").write_text(_SERIES, encoding="utf-8")
        return parse_series(tmp_path / "s.yaml"), KajiConfig.discover(start_dir=tmp_path)

    def test_resumed_member_keeps_inherited_profile(self, tmp_path: Path) -> None:
        series, config = self._load(tmp_path, local='[execution]\nprofile = "slim"\n')
        resolved = member_profiles(series, config, {0: "default"})
        assert [(m.selection.name, m.origin) for m in resolved] == [
            ("default", "inherited"),
            ("slim", "current"),
        ]

    def test_without_resume_every_member_uses_current_selection(self, tmp_path: Path) -> None:
        series, config = self._load(tmp_path)
        resolved = member_profiles(series, config, {})
        assert [(m.selection.name, m.origin) for m in resolved] == [
            ("default", "current"),
            ("default", "current"),
        ]

    def test_deleted_inherited_profile_stops_before_any_member(self, tmp_path: Path) -> None:
        series, config = self._load(tmp_path)
        with pytest.raises(SeriesValidationError) as exc_info:
            member_profiles(series, config, {0: "gone"})
        assert "members.0 (issue #1) inherited profile" in str(exc_info.value)
        assert "[profile gone]" in str(exc_info.value)

    def test_current_selection_lacking_tier_stops_only_unstarted_member(
        self, tmp_path: Path
    ) -> None:
        series, config = self._load(tmp_path, local='[execution]\nprofile = "slim"\n')
        with pytest.raises(SeriesValidationError) as exc_info:
            validate_series_members(series, config, {0: "default"})
        message = str(exc_info.value)
        assert "members.1" in message
        assert "[profile slim]" in message
        assert "members.0" not in message


_FOUR_MEMBERS = """\
id: s
strategy: sequential
members:
  - issue: 1
    workflow: w.yaml
    profile: slim
  - issue: 2
    workflow: w.yaml
    profile: slim
  - issue: 3
    workflow: w.yaml
    profile: slim
  - issue: 4
    workflow: w.yaml
on_failure: stop
"""


@pytest.mark.medium
class TestMemberProfilePrecedence:
    """inherited > recorded > member > configured selection, with its origin (Issue #638)."""

    def _load(self, tmp_path: Path, execution: str = "") -> tuple[SeriesConfig, KajiConfig]:
        _repo(tmp_path, execution=execution)
        (tmp_path / "s.yaml").write_text(_FOUR_MEMBERS, encoding="utf-8")
        return parse_series(tmp_path / "s.yaml"), KajiConfig.discover(start_dir=tmp_path)

    def test_each_origin_in_precedence_order(self, tmp_path: Path) -> None:
        series, config = self._load(tmp_path)
        resolved = member_profiles(series, config, {0: "default"}, {0: "slim", 1: "default"})
        assert [(m.selection.name, m.label) for m in resolved] == [
            ("default", "inherited"),
            ("default", "recorded"),
            ("slim", "member"),
            ("default", "current: default"),
        ]
        assert (
            resolved[2].format_line(3, 3, "w.yaml") == "3. issue #3: w.yaml profile=slim (member)"
        )

    def test_current_label_names_the_config_source(self, tmp_path: Path) -> None:
        series, config = self._load(tmp_path, execution='profile = "slim"')
        assert member_profiles(series, config, {})[3].label == "current: config"

    def test_current_none_without_profiles(self, tmp_path: Path) -> None:
        series, config = self._load(tmp_path)
        plain = SeriesConfig.model_validate(
            {**series.model_dump(), "members": [{"issue": 4, "workflow": "w.yaml"}]}
        )
        resolved = member_profiles(plain, replace(config, profiles={}), {})
        assert resolved[0].label == "current: none"
        assert (
            resolved[0].format_line(1, 4, "w.yaml")
            == "1. issue #4: w.yaml profile=(none) (current: none)"
        )

    def test_undefined_recorded_name_names_its_origin(self, tmp_path: Path) -> None:
        series, config = self._load(tmp_path)
        with pytest.raises(SeriesValidationError) as exc_info:
            member_profiles(series, config, {}, {3: "gone"})
        assert "members.3 (issue #4) recorded profile" in str(exc_info.value)


_SERIES_CONFIG = """\
[paths]
artifacts_dir = "{artifacts}"
skill_dir = "skills"
[execution]
default_timeout = 60
[provider]
type = "github"
[provider.github]
repo = "owner/name"
[profiles.default.tiers]
create-strong = {{ agent = "claude", model = "opus", effort = "high" }}
check-strong = {{ agent = "claude", model = "opus", effort = "medium" }}
[profiles.alt.tiers]
create-strong = {{ agent = "claude", model = "sonnet", effort = "medium" }}
check-strong = {{ agent = "claude", model = "sonnet", effort = "low" }}
[profiles.slim.tiers]
create-strong = {{ agent = "claude", model = "sonnet", effort = "low" }}
"""


class _FakeProvider:
    """Issue states seen by ``kaji run-series`` (no GitHub access)."""

    def __init__(self) -> None:
        self.issues: dict[int, Issue] = {}

    def view_issue(self, issue_id: str) -> Issue:
        return self.issues.get(
            int(issue_id), Issue(id=issue_id, title="t", body="", state="open", state_reason="")
        )

    def close(self, issue: int) -> None:
        self.issues[issue] = Issue(
            id=str(issue), title="t", body="", state="closed", state_reason="completed"
        )


@dataclass
class _FakeProcess:
    pid: int
    returncode: int = 0

    def wait(self) -> int:
        return self.returncode


@pytest.mark.medium
class TestSeriesCliProfiles:
    """``kaji run-series`` / ``validate-series`` pick a profile per member (Issue #612)."""

    @pytest.fixture(autouse=True)
    def _provider(self) -> Any:
        self.provider = _FakeProvider()
        with patch("kaji_harness.commands.series.get_provider", return_value=self.provider):
            yield

    def _write(
        self,
        tmp_path: Path,
        *,
        local_profile: str | None,
        parent_profile: str | None,
        member_status: str = "failed",
        record_text: str | None = None,
    ) -> tuple[Path, Path]:
        """Create a repo with a 2-member series whose first member failed under ``parent_profile``.

        ``member_status`` is the saved status of the first member; ``record_text``
        replaces the parent's ``profile.json`` content as is.
        """
        (tmp_path / ".kaji").mkdir()
        # 絶対パスにする: tmp_path が別の git worktree の中にあると、相対パスは
        # その main worktree 基準で解決されてしまう（resolve_artifacts_dir）。
        artifacts = tmp_path / "artifacts"
        (tmp_path / ".kaji" / "config.toml").write_text(
            _SERIES_CONFIG.format(artifacts=artifacts.as_posix()), encoding="utf-8"
        )
        if local_profile is not None:
            (tmp_path / ".kaji" / "config.local.toml").write_text(
                f'[execution]\nprofile = "{local_profile}"\n', encoding="utf-8"
            )
        skill = tmp_path / "skills" / "s1"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: s1\ndescription: d\n---\nbody\n", encoding="utf-8"
        )
        (tmp_path / "w.yaml").write_text(_WORKFLOW, encoding="utf-8")
        series_path = tmp_path / "s.yaml"
        series_path.write_text(_SERIES, encoding="utf-8")
        if parent_profile is not None:
            state = SeriesState.create(parse_series(series_path))
            state.members[0].status = member_status  # type: ignore[assignment]
            state.save(series_state_path(artifacts, "s"))
            run_dir = artifacts / "1" / "runs" / "260101000000"
            run_dir.mkdir(parents=True)
            (run_dir / "profile.json").write_text(
                record_text
                if record_text is not None
                else '{"schema_version": 1, "profile": "' + parent_profile + '", '
                '"source": "config", "workflow": "w", "steps": []}',
                encoding="utf-8",
            )
        return tmp_path, series_path

    def test_resumed_member_dry_run_shows_inherited_profile(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._write(tmp_path, local_profile="alt", parent_profile="default")
        args = ["run-series", str(series), "--dry-run", "--resume", "--workdir", str(repo)]
        assert main(args) == 0
        out = capsys.readouterr().out
        assert "1. issue #1: w.yaml profile=default (inherited)" in out
        assert "2. issue #2: w.yaml profile=alt (current: config.local)" in out

    def test_member_left_running_inherits_like_interrupted(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Review Finding 1: a stopped series leaves ``running``; reconcile resumes it.

        ``SeriesRunner._reconcile_resume`` turns such a member into ``interrupted`` and
        ``_resume_member`` passes the parent's name, so preflight and dry-run use it too.
        """
        repo, series = self._write(
            tmp_path, local_profile="alt", parent_profile="default", member_status="running"
        )
        args = ["run-series", str(series), "--dry-run", "--resume", "--workdir", str(repo)]
        assert main(args) == 0
        out = capsys.readouterr().out
        assert "1. issue #1: w.yaml profile=default (inherited)" in out
        assert "2. issue #2: w.yaml profile=alt (current: config.local)" in out

    def test_member_left_running_is_preflighted_with_inherited_profile(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Review Finding 1: the current ``slim`` lacks a tier only the unstarted member hits."""
        repo, series = self._write(
            tmp_path, local_profile="slim", parent_profile="default", member_status="running"
        )
        args = ["run-series", str(series), "--dry-run", "--resume", "--workdir", str(repo)]
        assert main(args) == 2
        err = capsys.readouterr().err
        assert "members.1" in err
        assert "[profile slim]" in err
        assert "members.0" not in err

    @pytest.mark.parametrize("status", ["failed", "running"])
    def test_corrupt_parent_record_stops_before_runner(
        self, tmp_path: Path, status: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Review Finding 2: an existing but broken record is not "no record"."""
        repo, series = self._write(
            tmp_path,
            local_profile="alt",
            parent_profile="default",
            member_status=status,
            record_text='{"schema_version": 1, "profile": "claude-only",',
        )
        with patch("kaji_harness.commands.series.SeriesRunner") as runner:
            assert main(["run-series", str(series), "--resume", "--workdir", str(repo)]) == 2
        runner.assert_not_called()
        err = capsys.readouterr().err
        assert "members.0 (issue #1) inherited profile" in err
        assert str(tmp_path / "artifacts" / "1" / "runs" / "260101000000" / "profile.json") in err

    def test_resumed_member_passes_preflight_before_runner(self, tmp_path: Path) -> None:
        repo, series = self._write(tmp_path, local_profile="alt", parent_profile="default")
        with patch("kaji_harness.commands.series.SeriesRunner") as runner:
            runner.return_value.run.return_value = 0
            assert main(["run-series", str(series), "--resume", "--workdir", str(repo)]) == 0
        runner.return_value.run.assert_called_once_with(resume=True)

    def test_current_selection_lacking_tier_stops_unstarted_member_only(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._write(tmp_path, local_profile="slim", parent_profile="default")
        args = ["run-series", str(series), "--dry-run", "--resume", "--workdir", str(repo)]
        assert main(args) == 2
        err = capsys.readouterr().err
        assert "members.1" in err
        assert "[profile slim]" in err
        assert "members.0" not in err

    @pytest.mark.parametrize("status", ["failed", "running"])
    def test_deleted_inherited_profile_stops_before_runner(
        self, tmp_path: Path, status: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The member is resumed (its Issue is open), so the deleted name stops the series."""
        repo, series = self._write(
            tmp_path, local_profile="alt", parent_profile="gone", member_status=status
        )
        with patch("kaji_harness.commands.series.SeriesRunner") as runner:
            assert main(["run-series", str(series), "--resume", "--workdir", str(repo)]) == 2
        runner.assert_not_called()
        assert "[profile gone]" in capsys.readouterr().err

    @pytest.mark.parametrize("status", ["failed", "running"])
    def test_closed_member_does_not_inherit_its_unused_parent_profile(
        self, tmp_path: Path, status: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Final-check Finding 1: a member whose Issue is closed is not resumed.

        ``SeriesRunner`` skips it as completed, so its parent's name (deleted ``gone``)
        is neither displayed nor required to be defined.
        """
        repo, series = self._write(
            tmp_path, local_profile="alt", parent_profile="gone", member_status=status
        )
        self.provider.close(1)
        args = ["run-series", str(series), "--dry-run", "--resume", "--workdir", str(repo)]
        assert main(args) == 0
        out = capsys.readouterr().out
        assert "1. issue #1: w.yaml profile=alt (current: config.local)" in out
        assert "2. issue #2: w.yaml profile=alt (current: config.local)" in out

    def test_completed_running_member_lets_the_series_continue(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Final-check Finding 1: running + closed/completed + parent ``gone`` → next member runs."""
        repo, series = self._write(
            tmp_path, local_profile="alt", parent_profile="gone", member_status="running"
        )
        self.provider.close(1)
        launched: list[list[str]] = []

        def launch(argv: list[str], _cwd: Path) -> _FakeProcess:
            launched.append(argv)
            self.provider.close(int(argv[argv.index("run") + 2]))
            return _FakeProcess(pid=4_000_000 + len(launched))

        def runner(**kwargs: Any) -> SeriesRunner:
            return SeriesRunner(**kwargs, member_launcher=launch, kaji_prefix=["kaji"])

        with patch("kaji_harness.commands.series.SeriesRunner", side_effect=runner):
            assert main(["run-series", str(series), "--resume", "--workdir", str(repo)]) == 0
        assert [argv[argv.index("run") + 2] for argv in launched] == ["2"]
        # Issue #638: the unstarted member gets the name decided at resume, never ``gone``
        assert [argv[argv.index("--profile") + 1] for argv in launched] == ["alt"]
        state = SeriesState.load(series_state_path(tmp_path / "artifacts", "s"))
        assert [member.status for member in state.members] == ["completed", "completed"]

    def test_without_resume_every_member_uses_current_selection(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._write(tmp_path, local_profile="alt", parent_profile="default")
        assert main(["run-series", str(series), "--dry-run", "--workdir", str(repo)]) == 0
        out = capsys.readouterr().out
        assert "1. issue #1: w.yaml profile=alt (current: config.local)" in out
        assert "2. issue #2: w.yaml profile=alt (current: config.local)" in out
        assert main(["validate-series", str(series), "--workdir", str(repo)]) == 0


_PLAIN_CONFIG = """\
[paths]
artifacts_dir = "{artifacts}"
skill_dir = "skills"
[execution]
default_timeout = 60
[provider]
type = "github"
[provider.github]
repo = "owner/name"
"""

_PLAIN_WORKFLOW = """\
name: w
description: d
execution_policy: auto
requires_provider: any
steps:
  - id: a
    skill: s1
    agent: claude
    model: opus
    effort: high
    on: {PASS: end}
"""


def _series_yaml(*profiles: str | None) -> str:
    lines = ["id: s", "strategy: sequential", "members:"]
    for issue, profile in enumerate(profiles, start=1):
        lines += [f"  - issue: {issue}", "    workflow: w.yaml"]
        if profile is not None:
            lines.append(f"    profile: {profile}")
    lines.append("on_failure: stop")
    return "\n".join(lines) + "\n"


@pytest.mark.medium
class TestSeriesMemberProfileSelection:
    """A member chooses its profile and keeps the name chosen at start (Issue #638)."""

    @pytest.fixture(autouse=True)
    def _provider(self) -> Any:
        self.provider = _FakeProvider()
        self.launched: list[list[str]] = []
        with patch("kaji_harness.commands.series.get_provider", return_value=self.provider):
            yield

    def _repo(
        self,
        tmp_path: Path,
        *profiles: str | None,
        local_profile: str | None = None,
        plain: bool = False,
    ) -> tuple[Path, Path]:
        (tmp_path / ".kaji").mkdir()
        self.artifacts = tmp_path / "artifacts"
        template = _PLAIN_CONFIG if plain else _SERIES_CONFIG
        (tmp_path / ".kaji" / "config.toml").write_text(
            template.format(artifacts=self.artifacts.as_posix()), encoding="utf-8"
        )
        self.local = tmp_path / ".kaji" / "config.local.toml"
        if local_profile is not None:
            self.local.write_text(f'[execution]\nprofile = "{local_profile}"\n', encoding="utf-8")
        skill = tmp_path / "skills" / "s1"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: s1\ndescription: d\n---\nbody\n", encoding="utf-8"
        )
        (tmp_path / "w.yaml").write_text(_PLAIN_WORKFLOW if plain else _WORKFLOW, encoding="utf-8")
        series_path = tmp_path / "s.yaml"
        series_path.write_text(_series_yaml(*profiles), encoding="utf-8")
        return tmp_path, series_path

    def _save_state(self, series_path: Path, statuses: list[str], names: list[str | None]) -> None:
        state = SeriesState.create(parse_series(series_path), names)
        for member, status in zip(state.members, statuses, strict=True):
            member.status = status  # type: ignore[assignment]
        state.save(series_state_path(self.artifacts, "s"))

    def _state(self) -> SeriesState:
        return SeriesState.load(series_state_path(self.artifacts, "s"))

    def _run(
        self,
        repo: Path,
        series: Path,
        *extra: str,
        on_launch: Any = None,
    ) -> int:
        def launch(argv: list[str], _cwd: Path) -> _FakeProcess:
            self.launched.append(argv)
            if on_launch is not None:
                on_launch(argv)
            self.provider.close(int(argv[argv.index("run") + 2]))
            return _FakeProcess(pid=4_000_000 + len(self.launched))

        def runner(**kwargs: Any) -> SeriesRunner:
            return SeriesRunner(**kwargs, member_launcher=launch, kaji_prefix=["kaji"])

        with patch("kaji_harness.commands.series.SeriesRunner", side_effect=runner):
            return main(["run-series", str(series), *extra, "--workdir", str(repo)])

    def _profiles(self) -> list[str | None]:
        result: list[str | None] = []
        for argv in self.launched:
            assert argv.count("--profile") <= 1, argv
            result.append(argv[argv.index("--profile") + 1] if "--profile" in argv else None)
        return result

    def test_member_profile_reaches_the_child_argv(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """OB 4: a fresh member's child ``kaji run`` had no ``--profile``."""
        repo, series = self._repo(tmp_path, None, "default", local_profile="alt")
        assert self._run(repo, series) == 0
        assert self._profiles() == ["alt", "default"]
        assert [member.profile for member in self._state().members] == ["alt", "default"]
        out = capsys.readouterr().out
        assert "1. issue #1: w.yaml profile=alt (current: config.local)" in out
        assert "2. issue #2: w.yaml profile=default (member)" in out

    def test_no_profile_is_passed_without_profiles(self, tmp_path: Path) -> None:
        repo, series = self._repo(tmp_path, None, None, plain=True)
        assert self._run(repo, series) == 0
        assert self._profiles() == [None, None]
        assert [member.profile for member in self._state().members] == [None, None]

    def test_config_change_after_start_does_not_change_later_members(self, tmp_path: Path) -> None:
        repo, series = self._repo(tmp_path, None, None, local_profile="alt")

        def switch(_argv: list[str]) -> None:
            self.local.write_text('[execution]\nprofile = "default"\n', encoding="utf-8")

        assert self._run(repo, series, on_launch=switch) == 0
        assert self._profiles() == ["alt", "alt"]
        assert [member.profile for member in self._state().members] == ["alt", "alt"]

    def test_resume_uses_the_recorded_name(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._repo(tmp_path, None, None, local_profile="alt")
        self._save_state(series, ["completed", "pending"], ["default", "default"])
        self.provider.close(1)
        assert self._run(repo, series, "--resume", "--dry-run") == 0
        assert "2. issue #2: w.yaml profile=default (recorded)" in capsys.readouterr().out
        assert self._run(repo, series, "--resume") == 0
        assert self._profiles() == ["default"]

    @pytest.mark.parametrize("status", ["failed", "interrupted", "running", "pending"])
    def test_closed_member_does_not_use_its_unused_recorded_name(
        self, tmp_path: Path, status: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Review-design Finding 1: a closed member is never started, so ``gone`` is unused."""
        repo, series = self._repo(tmp_path, None, None, local_profile="alt")
        self._save_state(series, [status, "pending"], ["gone", None])
        self.provider.close(1)
        assert self._run(repo, series, "--resume", "--dry-run") == 0
        out = capsys.readouterr().out
        assert "1. issue #1: w.yaml profile=alt (current: config.local)" in out
        assert "2. issue #2: w.yaml profile=alt (current: config.local)" in out
        if status == "pending":
            return  # runner stops before a pending member whose Issue is already closed
        assert self._run(repo, series, "--resume") == 0
        assert self._profiles() == ["alt"]
        assert [member.status for member in self._state().members] == ["completed", "completed"]

    @pytest.mark.parametrize("status", ["failed", "pending"])
    def test_open_member_with_a_deleted_recorded_name_stops(
        self, tmp_path: Path, status: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._repo(tmp_path, None, None, local_profile="alt")
        self._save_state(series, [status, "pending"], ["gone", None])
        assert self._run(repo, series, "--resume", "--dry-run") == 2
        err = capsys.readouterr().err
        assert "members.0 (issue #1) recorded profile" in err
        assert "[profile gone]" in err
        assert self._run(repo, series, "--resume") == 2
        assert self.launched == []

    def test_parent_record_beats_the_member_profile_on_resume(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._repo(tmp_path, "default", None, local_profile="alt")
        self._save_state(series, ["failed", "pending"], ["default", "alt"])
        run_dir = self.artifacts / "1" / "runs" / "260101000000"
        run_dir.mkdir(parents=True)
        (run_dir / "profile.json").write_text(
            '{"schema_version": 1, "profile": "alt", "source": "config", '
            '"workflow": "w", "steps": []}',
            encoding="utf-8",
        )
        assert self._run(repo, series, "--resume", "--dry-run") == 0
        out = capsys.readouterr().out
        assert "1. issue #1: w.yaml profile=alt (inherited)" in out
        assert "2. issue #2: w.yaml profile=alt (recorded)" in out

    def test_resume_from_a_0_28_state_records_the_current_selection(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._repo(tmp_path, None, None, local_profile="alt")
        self._save_state(series, ["completed", "pending"], [None, None])
        path = series_state_path(self.artifacts, "s")
        payload = json.loads(path.read_text(encoding="utf-8"))
        for member in payload["members"]:
            del member["profile"]
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.provider.close(1)
        assert self._run(repo, series, "--resume") == 0
        assert self._profiles() == ["alt"]
        assert self._state().members[1].profile == "alt"

    def test_validate_series_shows_member_profiles(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._repo(tmp_path, None, "default", local_profile="alt")
        assert main(["validate-series", str(series), "--workdir", str(repo)]) == 0
        out = capsys.readouterr().out
        assert "  1. issue #1: w.yaml profile=alt (current: config.local)" in out
        assert "  2. issue #2: w.yaml profile=default (member)" in out

    def test_undefined_member_profile_is_rejected(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo, series = self._repo(tmp_path, None, "nope")
        assert main(["validate-series", str(series), "--workdir", str(repo)]) == 1
        assert "members.1 (issue #2) member profile" in capsys.readouterr().err
        assert self._run(repo, series, "--dry-run") == 2
        err = capsys.readouterr().err
        assert "members.1 (issue #2) member profile" in err
        assert "[profile nope]" in err
        assert self.launched == []

    def test_member_profile_is_preflighted_with_its_tiers(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``slim`` lacks ``check-strong``: only the member that names it fails."""
        repo, series = self._repo(tmp_path, None, "slim")
        assert self._run(repo, series, "--dry-run") == 2
        err = capsys.readouterr().err
        assert "members.1" in err
        assert "[profile slim]" in err
        assert "members.0" not in err
