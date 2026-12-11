"""Small tests: a series member chooses its profile (Issue #638)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from kaji_harness.scripts.run_watched import parse_workflow_spec
from kaji_harness.scripts.series_generate import main as generate_main
from kaji_harness.series import SeriesConfig, SeriesState, series_fingerprint

pytestmark = pytest.mark.small

_MEMBERS: list[dict[str, object]] = [
    {"issue": 1, "workflow": "w.yaml"},
    {"issue": 2, "workflow": "w.yaml"},
]

#: ``series_fingerprint`` of the configs below, computed by kaji 0.28.0 (before Issue #638).
_FINGERPRINT_0_28 = "sha256:04ba932bebd6820774ebde3d6e37fac4d1199f6010a2291e97c8920cd40e7a7e"
_FINGERPRINT_0_28_PARENT = "sha256:91f08d25f70f11601016ae1ee9255762867accf625c2b2fddf4322deed4d6d26"


def _config(members: list[dict[str, object]], **extra: object) -> SeriesConfig:
    data: dict[str, object] = {
        "id": "s",
        "strategy": "sequential",
        "members": members,
        "on_failure": "stop",
        **extra,
    }
    return SeriesConfig.model_validate(data)


class TestMemberProfileSchema:
    def test_member_accepts_profile(self) -> None:
        """OB 1: ``profile`` was rejected as an extra input."""
        config = _config([{"issue": 1, "workflow": "w.yaml", "profile": "thorough"}])
        assert config.members[0].profile == "thorough"

    def test_profile_is_optional(self) -> None:
        assert _config(_MEMBERS).members[0].profile is None

    @pytest.mark.parametrize("value", ["Thorough", "", "1abc", "a_b", True, 3])
    def test_profile_must_be_a_profile_name(self, value: object) -> None:
        with pytest.raises(ValidationError) as exc_info:
            _config([{"issue": 1, "workflow": "w.yaml", "profile": value}])
        assert "members.0.profile" in str(exc_info.value)


class TestFingerprintCompatibility:
    def test_profile_less_series_keeps_its_0_28_fingerprint(self) -> None:
        assert series_fingerprint(_config(_MEMBERS)) == _FINGERPRINT_0_28
        assert series_fingerprint(_config(_MEMBERS, parent_issue=9)) == _FINGERPRINT_0_28_PARENT

    def test_explicit_null_profile_keeps_the_fingerprint(self) -> None:
        members = [{**member, "profile": None} for member in _MEMBERS]
        assert series_fingerprint(_config(members)) == _FINGERPRINT_0_28

    def test_member_profile_changes_the_fingerprint(self) -> None:
        members = [_MEMBERS[0], {**_MEMBERS[1], "profile": "thorough"}]
        other = [_MEMBERS[0], {**_MEMBERS[1], "profile": "default"}]
        assert series_fingerprint(_config(members)) != _FINGERPRINT_0_28
        assert series_fingerprint(_config(members)) != series_fingerprint(_config(other))


class TestStateProfile:
    def test_create_records_the_given_names(self) -> None:
        state = SeriesState.create(_config(_MEMBERS), ["claude-only", None])
        assert [member.profile for member in state.members] == ["claude-only", None]

    def test_create_defaults_to_member_profiles(self) -> None:
        members = [_MEMBERS[0], {**_MEMBERS[1], "profile": "thorough"}]
        state = SeriesState.create(_config(members))
        assert [member.profile for member in state.members] == [None, "thorough"]

    def test_create_rejects_a_length_mismatch(self) -> None:
        with pytest.raises(ValueError, match="2 members"):
            SeriesState.create(_config(_MEMBERS), ["default"])

    def test_0_28_state_without_profile_loads_as_null(self, tmp_path: Path) -> None:
        payload = SeriesState.create(_config(_MEMBERS)).model_dump(mode="json")
        for member in payload["members"]:
            del member["profile"]
        path = tmp_path / "state.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        assert [member.profile for member in SeriesState.load(path).members] == [None, None]


class TestWorkflowSpec:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("dev", ("dev", None)),
            ("dev:thorough", ("dev", "thorough")),
            (
                ".kaji/wf/official/dev.yaml:claude-only",
                (".kaji/wf/official/dev.yaml", "claude-only"),
            ),
        ],
    )
    def test_splits_workflow_and_profile(
        self, value: str, expected: tuple[str, str | None]
    ) -> None:
        """OB 3: ``dev:thorough`` was resolved as a workflow name."""
        assert parse_workflow_spec(value) == expected

    @pytest.mark.parametrize("value", ["dev:", "dev:Bad", ":thorough", "", "dev:a b"])
    def test_rejects_malformed_specs(self, value: str) -> None:
        with pytest.raises(ValueError):
            parse_workflow_spec(value)


class TestSeriesGenerate:
    def test_member_profile_is_written_only_when_given(self, tmp_path: Path) -> None:
        output = tmp_path / "s.yaml"
        argv = ["--id", "s", "--member", "1=w.yaml", "--member", "2=w.yaml:thorough"]
        assert generate_main([*argv, "--output", str(output)]) == 0
        data = yaml.safe_load(output.read_text(encoding="utf-8"))
        assert data["members"] == [
            {"issue": 1, "workflow": "w.yaml"},
            {"issue": 2, "workflow": "w.yaml", "profile": "thorough"},
        ]

    @pytest.mark.parametrize("member", ["2=w.yaml:", "2=w.yaml:Bad"])
    def test_malformed_profile_is_rejected(self, tmp_path: Path, member: str) -> None:
        output = tmp_path / "s.yaml"
        with pytest.raises(SystemExit):
            generate_main(["--id", "s", "--member", member, "--output", str(output)])
        assert not output.exists()
