"""Tests for tier profiles (Issue #612)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kaji_harness.config import KajiConfig
from kaji_harness.errors import (
    ConfigLoadError,
    ProfileRecordError,
    SessionAgentMismatchError,
    WorkflowValidationError,
)
from kaji_harness.profiles import (
    ProfileSelection,
    apply_profile,
    format_resolved_table,
    parse_profiles,
    read_profile_name,
    select_profile,
    validate_resolved_workflow,
    write_profile_record,
)
from kaji_harness.recovery.gates import build_child_argv
from kaji_harness.state import SessionState
from kaji_harness.workflow import load_workflow_from_str

_HEADER = """\
name: w
description: d
execution_policy: auto
requires_provider: any
steps:
"""

_PROFILES = {
    "default": {
        "tiers": {
            "create-strong": {"agent": "claude", "model": "opus", "effort": "high"},
            "check-strong": {"agent": "codex", "model": "gpt-x", "effort": "high"},
        }
    },
    "claude-only": {
        "tiers": {
            "create-strong": {"agent": "claude", "model": "opus", "effort": "high"},
            "check-strong": {"agent": "claude", "model": "opus", "effort": "medium"},
        }
    },
}


def _workflow(steps: str) -> str:
    return _HEADER + steps


_TIER_WORKFLOW = _workflow(
    """\
  - id: design
    skill: s
    tier: create-strong
    on: {PASS: review}
  - id: review
    skill: s
    tier: check-strong
    on: {PASS: fixed}
  - id: fixed
    skill: s
    agent: claude
    model: sonnet
    effort: low
    on: {PASS: poll}
  - id: poll
    skill: p
    on: {PASS: end}
"""
)


def _write_config(root: Path, body: str, local: str | None = None) -> KajiConfig:
    kaji = root / ".kaji"
    kaji.mkdir(parents=True, exist_ok=True)
    (kaji / "config.toml").write_text(
        '[paths]\nartifacts_dir = ".kaji-artifacts"\nskill_dir = "skills"\n'
        "[execution]\ndefault_timeout = 60\n" + body,
        encoding="utf-8",
    )
    if local is not None:
        (kaji / "config.local.toml").write_text(local, encoding="utf-8")
    return KajiConfig.discover(start_dir=root)


@pytest.mark.small
class TestStepForms:
    def test_tier_only_step_is_parsed(self) -> None:
        workflow = load_workflow_from_str(_TIER_WORKFLOW)
        design = workflow.find_step("design")
        assert design is not None
        assert design.tier == "create-strong"
        assert design.agent is None

    @pytest.mark.parametrize(
        "extra",
        ["agent: claude", "model: opus", "effort: high"],
    )
    def test_tier_mixed_with_direct_key_is_rejected(self, extra: str) -> None:
        text = _workflow(
            f"  - id: a\n    skill: s\n    tier: create-strong\n    {extra}\n    on: {{PASS: end}}\n"
        )
        with pytest.raises(WorkflowValidationError, match="must not set 'tier' together"):
            load_workflow_from_str(text)

    @pytest.mark.parametrize(
        "keys",
        [
            ["agent: claude"],
            ["agent: claude", "model: opus"],
            ["effort: high"],
            ["model: opus", "effort: high"],
        ],
    )
    def test_partial_direct_form_is_rejected(self, keys: list[str]) -> None:
        body = "".join(f"    {key}\n" for key in keys)
        text = _workflow(f"  - id: a\n    skill: s\n{body}    on: {{PASS: end}}\n")
        with pytest.raises(WorkflowValidationError, match="write either 'tier' only"):
            load_workflow_from_str(text)

    def test_exec_step_rejects_tier(self) -> None:
        text = _workflow("  - id: a\n    exec: echo\n    tier: routine\n    on: {PASS: end}\n")
        with pytest.raises(WorkflowValidationError, match="with 'exec' must not set 'tier'"):
            load_workflow_from_str(text)

    @pytest.mark.parametrize("tier", ["Upper", "1abc", "a_b", ""])
    def test_malformed_tier_is_rejected(self, tier: str) -> None:
        text = _workflow(f"  - id: a\n    skill: s\n    tier: '{tier}'\n    on: {{PASS: end}}\n")
        with pytest.raises(WorkflowValidationError, match="'tier' must match"):
            load_workflow_from_str(text)

    def test_unresolved_tier_is_rejected_by_l2(self) -> None:
        workflow = load_workflow_from_str(_TIER_WORKFLOW)
        with pytest.raises(WorkflowValidationError, match="has not been resolved"):
            validate_resolved_workflow(workflow, None)


@pytest.mark.small
class TestParseProfiles:
    def test_absent_profiles_are_empty(self) -> None:
        assert parse_profiles(None) == {}

    def test_valid_profiles_keep_definition_order(self) -> None:
        profiles = parse_profiles(_PROFILES)
        assert list(profiles) == ["default", "claude-only"]
        assert profiles["default"].tiers["check-strong"].agent == "codex"

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            ({"tiers": {"t": {"agent": "gpt", "model": "m", "effort": "high"}}}, "unknown agent"),
            (
                {"tiers": {"t": {"agent": "claude", "model": "m", "effort": "none"}}},
                "not valid for agent 'claude'",
            ),
            (
                {"tiers": {"t": {"agent": "claude", "model": "m", "effort": "high", "x": 1}}},
                "Extra inputs",
            ),
            ({"tiers": {}}, "at least 1"),
            ({"tiers": {"Bad": {"agent": "claude", "model": "m", "effort": "high"}}}, "tier name"),
            ({"tiers": {"t": {"agent": "claude", "model": " ", "effort": "high"}}}, "empty"),
        ],
    )
    def test_invalid_profile_names_the_profile(self, body: object, message: str) -> None:
        with pytest.raises(ValueError, match=message) as exc_info:
            parse_profiles({"broken": body})
        assert "[profile broken]" in str(exc_info.value)

    def test_invalid_profile_name(self) -> None:
        with pytest.raises(ValueError, match="profile name 'Bad'"):
            parse_profiles({"Bad": _PROFILES["default"]})


@pytest.mark.small
class TestConfigProfiles:
    _BODY = """\
[profiles.default.tiers]
create-strong = { agent = "claude", model = "opus", effort = "high" }
[profiles.claude-only.tiers]
create-strong = { agent = "claude", model = "opus", effort = "medium" }
"""

    def test_profiles_and_selection_sources(self, tmp_path: Path) -> None:
        config = _write_config(tmp_path, 'profile = "default"\n' + self._BODY)
        assert list(config.profiles) == ["default", "claude-only"]
        assert config.execution.profile == "default"
        assert config.execution.profile_source == "config"

    def test_local_overlay_selects_profile(self, tmp_path: Path) -> None:
        config = _write_config(tmp_path, self._BODY, local='[execution]\nprofile = "claude-only"\n')
        assert config.execution.profile == "claude-only"
        assert config.execution.profile_source == "config.local"

    def test_local_overlay_cannot_define_profiles(self, tmp_path: Path) -> None:
        local = '[profiles.mine.tiers]\nx = { agent = "claude", model = "m", effort = "high" }\n'
        with pytest.raises(ConfigLoadError, match="cannot be defined in config.local.toml"):
            _write_config(tmp_path, self._BODY, local=local)

    def test_invalid_profile_is_config_error(self, tmp_path: Path) -> None:
        body = '[profiles.bad.tiers]\nx = { agent = "claude", model = "m", effort = "nope" }\n'
        with pytest.raises(ConfigLoadError, match=r"\[profile bad\]"):
            _write_config(tmp_path, body)

    def test_no_profiles_section(self, tmp_path: Path) -> None:
        config = _write_config(tmp_path, "")
        assert config.profiles == {}
        assert config.execution.profile is None


@pytest.mark.small
class TestSelectProfile:
    profiles = parse_profiles(_PROFILES)

    def test_cli_wins(self) -> None:
        selection = select_profile("claude-only", "default", "config.local", self.profiles)
        assert selection == ProfileSelection("claude-only", "cli")

    def test_configured_name(self) -> None:
        selection = select_profile(None, "claude-only", "config.local", self.profiles)
        assert selection == ProfileSelection("claude-only", "config.local")

    def test_default_name(self) -> None:
        assert select_profile(None, None, None, self.profiles) == ProfileSelection(
            "default", "default"
        )

    def test_none_without_default(self) -> None:
        profiles = {"claude-only": self.profiles["claude-only"]}
        assert select_profile(None, None, None, profiles) == ProfileSelection(None, "none")

    @pytest.mark.parametrize(
        ("cli", "configured", "source"),
        [("typo", None, None), (None, "typo", "config.local"), (None, "typo", "config")],
    )
    def test_undefined_explicit_name_is_error(
        self, cli: str | None, configured: str | None, source: str | None
    ) -> None:
        with pytest.raises(WorkflowValidationError, match=r"\[profile typo\].*not defined"):
            select_profile(cli, configured, source, self.profiles)  # type: ignore[arg-type]


@pytest.mark.small
class TestApplyProfile:
    profiles = parse_profiles(_PROFILES)

    def test_tier_steps_are_filled(self) -> None:
        workflow = load_workflow_from_str(_TIER_WORKFLOW)
        resolved = apply_profile(workflow, ProfileSelection("default", "default"), self.profiles)
        review = resolved.find_step("review")
        fixed = resolved.find_step("fixed")
        poll = resolved.find_step("poll")
        assert review is not None and fixed is not None and poll is not None
        assert (review.agent, review.model, review.effort) == ("codex", "gpt-x", "high")
        assert (fixed.agent, fixed.model, fixed.effort) == ("claude", "sonnet", "low")
        assert poll.agent is None
        # the original workflow is not mutated
        original = workflow.find_step("review")
        assert original is not None and original.agent is None

    def test_missing_tier_names_profile_step_and_tier(self) -> None:
        workflow = load_workflow_from_str(_TIER_WORKFLOW)
        profiles = parse_profiles(
            {"slim": {"tiers": {"create-strong": _PROFILES["default"]["tiers"]["create-strong"]}}}
        )
        with pytest.raises(WorkflowValidationError) as exc_info:
            apply_profile(workflow, ProfileSelection("slim", "cli"), profiles)
        assert exc_info.value.errors == [
            "[profile slim] Step 'review' uses tier 'check-strong', which is not defined "
            "in profile 'slim' (defined: create-strong)"
        ]

    def test_no_profiles_with_tiers_is_error_without_defaults(self) -> None:
        workflow = load_workflow_from_str(_TIER_WORKFLOW)
        with pytest.raises(WorkflowValidationError, match=r"\[profile default\].*no profile"):
            apply_profile(workflow, ProfileSelection(None, "none"), {})

    def test_direct_only_workflow_needs_no_profile(self) -> None:
        text = _workflow(
            "  - id: a\n    skill: s\n    agent: claude\n    model: m\n    effort: high\n"
            "    on: {PASS: end}\n"
        )
        workflow = load_workflow_from_str(text)
        assert apply_profile(workflow, ProfileSelection(None, "none"), {}) is workflow

    def test_resolved_l2_error_is_prefixed(self) -> None:
        text = _workflow(
            "  - id: a\n    skill: s\n    tier: create-strong\n    on: {PASS: b}\n"
            "  - id: b\n    skill: s\n    tier: check-strong\n    resume: a\n    on: {PASS: end}\n"
        )
        workflow = apply_profile(
            load_workflow_from_str(text), ProfileSelection("default", "default"), self.profiles
        )
        with pytest.raises(WorkflowValidationError, match=r"\[profile default\].*agents differ"):
            validate_resolved_workflow(workflow, "default")


@pytest.mark.small
class TestResolvedOutputs:
    profiles = parse_profiles(_PROFILES)

    def test_table(self) -> None:
        workflow = apply_profile(
            load_workflow_from_str(_TIER_WORKFLOW),
            ProfileSelection("claude-only", "cli"),
            self.profiles,
        )
        assert format_resolved_table(workflow).splitlines() == [
            "STEP    TIER           AGENT   MODEL   EFFORT",
            "design  create-strong  claude  opus    high",
            "review  check-strong   claude  opus    medium",
            "fixed   (direct)       claude  sonnet  low",
            "poll    -              -       -       -",
        ]

    def test_profile_record_round_trip(self, tmp_path: Path) -> None:
        selection = ProfileSelection("claude-only", "config.local")
        workflow = apply_profile(load_workflow_from_str(_TIER_WORKFLOW), selection, self.profiles)
        path = write_profile_record(tmp_path, selection, workflow)
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["schema_version"] == 1
        assert data["profile"] == "claude-only"
        assert data["source"] == "config.local"
        assert data["steps"][0] == {
            "id": "design",
            "tier": "create-strong",
            "agent": "claude",
            "model": "opus",
            "effort": "high",
        }
        assert data["steps"][3]["agent"] is None
        assert read_profile_name(tmp_path) == "claude-only"

    def test_record_without_profile(self, tmp_path: Path) -> None:
        text = _workflow(
            "  - id: a\n    skill: s\n    agent: claude\n    model: m\n    effort: high\n"
            "    on: {PASS: end}\n"
        )
        write_profile_record(tmp_path, ProfileSelection(None, "none"), load_workflow_from_str(text))
        assert read_profile_name(tmp_path) is None

    def test_missing_record(self, tmp_path: Path) -> None:
        assert read_profile_name(tmp_path) is None

    def test_explicit_null_profile(self, tmp_path: Path) -> None:
        (tmp_path / "profile.json").write_text(
            '{"schema_version": 1, "profile": null, "source": "none", "workflow": "w", '
            '"steps": []}',
            encoding="utf-8",
        )
        assert read_profile_name(tmp_path) is None

    @pytest.mark.parametrize(
        "content",
        [
            '{"schema_version": 1, "profile": "claude-only",',
            '{"schema_version": 2, "profile": "claude-only", "source": "cli", '
            '"workflow": "w", "steps": []}',
            '{"schema_version": 1, "profile": 3, "source": "cli", "workflow": "w", "steps": []}',
            "",
        ],
        ids=["truncated", "unknown-schema", "wrong-type", "empty"],
    )
    def test_existing_invalid_record_raises(self, tmp_path: Path, content: str) -> None:
        """Issue #612 review: a corrupt record is not treated as a missing one."""
        path = tmp_path / "profile.json"
        path.write_text(content, encoding="utf-8")
        with pytest.raises(ProfileRecordError) as exc:
            read_profile_name(tmp_path)
        assert exc.value.path == path
        assert str(path) in str(exc.value)

    def test_unreadable_record_raises(self, tmp_path: Path) -> None:
        (tmp_path / "profile.json").mkdir()
        with pytest.raises(ProfileRecordError, match="IsADirectoryError"):
            read_profile_name(tmp_path)


@pytest.mark.small
class TestResumeInheritance:
    def _argv(self, profile: str | None) -> list[str]:
        return build_child_argv(
            workflow_path=Path("/w.yaml"),
            issue_id="1",
            resume_from="design",
            root_run_id="r0",
            parent_run_id="r1",
            workdir=Path("/repo"),
            profile=profile,
        )

    def test_profile_is_passed(self) -> None:
        argv = self._argv("claude-only")
        assert argv[argv.index("--profile") + 1] == "claude-only"

    def test_no_record_passes_no_profile(self) -> None:
        assert "--profile" not in self._argv(None)


@pytest.mark.small
class TestSessionAgents:
    def test_session_agent_is_persisted(self, tmp_path: Path) -> None:
        state = SessionState(issue_number="1", artifacts_dir=tmp_path)
        state.save_session_id("design", "sess", "claude")
        loaded = SessionState.load_or_create("1", tmp_path)
        assert loaded.get_session_agent("design") == "claude"

    def test_legacy_state_without_session_agents(self, tmp_path: Path) -> None:
        state_dir = tmp_path / "1"
        state_dir.mkdir()
        (state_dir / "session-state.json").write_text(
            json.dumps({"issue_number": "1", "sessions": {"design": "old"}}), encoding="utf-8"
        )
        loaded = SessionState.load_or_create("1", tmp_path)
        assert loaded.get_session_id("design") == "old"
        assert loaded.get_session_agent("design") is None

    def test_mismatch_error_message(self) -> None:
        error = SessionAgentMismatchError("fix-design", "design", None, "codex", "codex-only")
        message = str(error)
        assert "[profile codex-only]" in message
        assert "'unknown'" in message
        assert "--from design" in message
