"""Small tests: continuation of a stopped series for ``/kaji-run-watched`` (Issue #639)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from kaji_harness.errors import ContinuationProfileError
from kaji_harness.scripts.run_watched import (
    DraftMember,
    IssueFacts,
    approval_required,
    classify,
)
from kaji_harness.scripts.run_watched_continuation import (
    SeriesFacts,
    find_continuations,
    previous_series_profiles,
    stopped_series_of,
)
from kaji_harness.series.models import SeriesConfig, SeriesMember
from kaji_harness.series.state import SeriesState

pytestmark = pytest.mark.small

T1 = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
T2 = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)


def _series(
    series_id: str, status: str, members: dict[int, str], updated_at: datetime = T1
) -> SeriesFacts:
    return SeriesFacts(
        id=series_id,
        status=status,
        updated_at=updated_at,
        members=tuple(members.items()),
    )


# ---------------------------------------------------------------------------
# stopped_series_of
# ---------------------------------------------------------------------------


def test_pending_member_of_a_stopped_series_continues_it() -> None:
    series = [_series("s1", "stopped", {101: "failed", 102: "pending"})]
    assert stopped_series_of(series, 102) == "s1"


@pytest.mark.parametrize("member_status", ["failed", "interrupted", "completed", "running"])
def test_member_that_is_not_pending_does_not_continue(member_status: str) -> None:
    series = [_series("s1", "stopped", {102: member_status})]
    assert stopped_series_of(series, 102) is None


@pytest.mark.parametrize("series_status", ["running", "completed"])
def test_series_that_is_not_stopped_has_no_continuation(series_status: str) -> None:
    series = [_series("s1", series_status, {102: "pending"})]
    assert stopped_series_of(series, 102) is None


def test_issue_in_no_series_does_not_continue() -> None:
    assert stopped_series_of([_series("s1", "stopped", {101: "pending"})], 102) is None
    assert stopped_series_of([], 102) is None


def test_issue_in_a_running_series_does_not_continue() -> None:
    series = [
        _series("s1", "stopped", {102: "pending"}, T2),
        _series("s2", "running", {102: "pending"}, T1),
    ]
    assert stopped_series_of(series, 102) is None


def test_latest_series_decides() -> None:
    older_stopped = _series("s1", "stopped", {102: "pending"}, T1)
    newer_completed = _series("s1-r2", "completed", {102: "completed"}, T2)
    assert stopped_series_of([older_stopped, newer_completed], 102) is None
    older_completed = _series("s0", "completed", {102: "completed"}, T1)
    newer_stopped = _series("s1-r2", "stopped", {102: "pending"}, T2)
    assert stopped_series_of([newer_stopped, older_completed], 102) == "s1-r2"


def test_same_updated_at_is_broken_by_series_id() -> None:
    series = [
        _series("s-b", "stopped", {102: "pending"}, T1),
        _series("s-a", "completed", {102: "completed"}, T1),
    ]
    assert stopped_series_of(series, 102) == "s-b"


# ---------------------------------------------------------------------------
# find_continuations
# ---------------------------------------------------------------------------


def _write_state(artifacts: Path, series_id: str, payload: dict[str, object] | str) -> Path:
    path = artifacts / "_series" / series_id / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = payload if isinstance(payload, str) else json.dumps(payload)
    path.write_text(text, encoding="utf-8")
    return path


def _state(status: str, members: dict[int, str], updated_at: str) -> dict[str, object]:
    return {
        "series_id": "x",
        "fingerprint": "sha256:x",
        "status": status,
        "stop_reason": None,
        "updated_at": updated_at,
        "members": [
            {"issue": issue, "workflow": ".kaji/wf/official/dev.yaml", "status": member_status}
            for issue, member_status in members.items()
        ],
    }


def test_find_continuations_without_issues_reads_nothing(tmp_path: Path) -> None:
    _write_state(tmp_path, "s1", "{broken")
    found = find_continuations(tmp_path, [])
    assert dict(found.by_issue) == {}
    assert found.error is None


def test_find_continuations_reads_the_series_state(tmp_path: Path) -> None:
    _write_state(tmp_path, "s1", _state("stopped", {101: "failed", 102: "pending"}, T1.isoformat()))
    _write_state(tmp_path, "s2", _state("running", {103: "pending"}, T1.isoformat()))
    found = find_continuations(tmp_path, [102, 103, 104])
    assert dict(found.by_issue) == {102: "s1"}
    assert found.error is None


@pytest.mark.parametrize(
    "broken",
    [
        "{broken",
        _state("paused", {101: "pending"}, T1.isoformat()),
        _state("stopped", {101: "pending"}, "not a time"),
        _state("stopped", {101: "pending"}, "2026-12-01T00:00:00"),
        {**_state("stopped", {101: "pending"}, T1.isoformat()), "updated_at": None},
    ],
)
def test_find_continuations_fails_closed_when_any_state_is_unreadable(
    tmp_path: Path, broken: dict[str, object] | str
) -> None:
    _write_state(tmp_path, "s1", _state("stopped", {102: "pending"}, T1.isoformat()))
    _write_state(tmp_path, "s2", broken)
    found = find_continuations(tmp_path, [102])
    assert dict(found.by_issue) == {}
    assert found.error is not None
    assert "s2" in found.error


# ---------------------------------------------------------------------------
# classify / approval_required / DraftMember
# ---------------------------------------------------------------------------


def _facts(labels: tuple[str, ...]) -> IssueFacts:
    return IssueFacts(
        issue=102,
        state="open",
        labels=labels,
        any_run_alive=False,
        launching=False,
        has_worktree_or_pr=False,
    )


def test_classify_accepts_planned_only_for_a_continuation() -> None:
    planned = _facts(("state:planned",))
    assert classify(planned, workflow_arg=None, wf_label_path=None, continues="s1") is None
    assert classify(planned, workflow_arg=None, wf_label_path=None) == "state_label"


@pytest.mark.parametrize(
    ("labels", "reason"),
    [
        (("state:hold",), "state_label"),
        (("state:aborted",), "state_label"),
        (("state:planned", "state:hold"), "state_conflict"),
    ],
)
def test_classify_still_excludes_other_state_labels_of_a_continuation(
    labels: tuple[str, ...], reason: str
) -> None:
    assert classify(_facts(labels), workflow_arg=None, wf_label_path=None, continues="s1") == reason


def test_classify_continuation_keeps_later_checks() -> None:
    a, b = Path("/wf/dev.yaml"), Path("/wf/docs.yaml")
    planned = _facts(("state:planned",))
    assert classify(planned, workflow_arg=a, wf_label_path=b, continues="s1") == "workflow_mismatch"


def test_approval_required_for_a_continuation() -> None:
    assert approval_required(chosen_by_skill=False, order_ambiguous=False, excluded=0) is False
    assert (
        approval_required(chosen_by_skill=False, order_ambiguous=False, excluded=0, continuations=1)
        is True
    )


def test_draft_member_without_continues_still_loads() -> None:
    member = DraftMember.model_validate({"issue": 1, "workflow": "w.yaml"})
    assert member.continues is None


# ---------------------------------------------------------------------------
# previous_series_profiles
# ---------------------------------------------------------------------------

_DEV = ".kaji/wf/official/dev.yaml"


def _stopped_series(
    repo: Path, artifacts: Path, profiles: dict[int, str | None], series_id: str = "s1"
) -> SeriesConfig:
    config = SeriesConfig(
        id=series_id,
        strategy="sequential",
        members=[
            SeriesMember(issue=issue, workflow=_DEV, profile=profile)
            for issue, profile in profiles.items()
        ],
        on_failure="stop",
    )
    yaml_path = repo / ".kaji" / "series" / f"{series_id}.yaml"
    yaml_path.parent.mkdir(parents=True, exist_ok=True)
    yaml_path.write_text(
        yaml.safe_dump(config.model_dump(mode="json", exclude_none=True), sort_keys=False),
        encoding="utf-8",
    )
    state = SeriesState.create(config)
    state_path = artifacts / "_series" / series_id / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state.save(state_path)
    return config


def test_previous_series_profiles_reads_the_yaml(tmp_path: Path) -> None:
    repo, artifacts = tmp_path / "repo", tmp_path / "artifacts"
    _stopped_series(repo, artifacts, {101: None, 102: "thorough"})
    assert previous_series_profiles(repo, artifacts, "s1") == {101: None, 102: "thorough"}


def test_previous_series_profiles_of_a_series_without_profiles(tmp_path: Path) -> None:
    repo, artifacts = tmp_path / "repo", tmp_path / "artifacts"
    _stopped_series(repo, artifacts, {101: None, 102: None})
    assert previous_series_profiles(repo, artifacts, "s1") == {101: None, 102: None}


@pytest.mark.parametrize("broken", ["missing", "not_utf8", "schema", "id", "fingerprint", "state"])
def test_previous_series_profiles_errors(tmp_path: Path, broken: str) -> None:
    repo, artifacts = tmp_path / "repo", tmp_path / "artifacts"
    _stopped_series(repo, artifacts, {102: "thorough"})
    yaml_path = repo / ".kaji" / "series" / "s1.yaml"
    if broken == "missing":
        yaml_path.unlink()
    elif broken == "not_utf8":
        yaml_path.write_bytes(b"id: \xff\xfe\n")
    elif broken == "schema":
        yaml_path.write_text("id: s1\nmembers: nope\n", encoding="utf-8")
    elif broken == "id":
        text = yaml_path.read_text(encoding="utf-8").replace("id: s1", "id: s9")
        yaml_path.write_text(text, encoding="utf-8")
    elif broken == "fingerprint":
        text = yaml_path.read_text(encoding="utf-8").replace("thorough", "claude-only")
        yaml_path.write_text(text, encoding="utf-8")
    else:
        (artifacts / "_series" / "s1" / "state.json").write_text("{", encoding="utf-8")
    with pytest.raises(ContinuationProfileError) as exc:
        previous_series_profiles(repo, artifacts, "s1")
    assert exc.value.series_id == "s1"
    assert "s1" in str(exc.value)
