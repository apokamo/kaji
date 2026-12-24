"""Medium tests: ``run_watched plan`` continues a stopped series (Issue #639).

fake provider と tmp の repo / artifacts を使う。止まった series の ``state.json`` は
``SeriesState.create`` で作り、YAML と fingerprint が一致する状態から始める。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from kaji_harness.profiles import parse_profiles
from kaji_harness.scripts import run_watched
from kaji_harness.scripts.run_watched import PlanDeps, load_draft, run_plan
from kaji_harness.series.models import SeriesConfig, SeriesMember
from kaji_harness.series.state import SeriesState
from tests.test_run_watched_execute import NOW, FakeIssue, FakeProvider

pytestmark = pytest.mark.medium

DEV = ".kaji/wf/official/dev.yaml"
DOCS = ".kaji/wf/official/docs.yaml"
PROFILES = parse_profiles(
    {
        name: {"tiers": {"create-strong": {"agent": "claude", "model": "opus", "effort": "high"}}}
        for name in ("default", "claude-only", "thorough")
    }
)


@dataclass
class World:
    repo: Path
    artifacts: Path
    provider: FakeProvider

    def deps(self) -> PlanDeps:
        return PlanDeps(
            provider=self.provider,
            artifacts_dir=self.artifacts,
            repo_root=self.repo,
            profiles=PROFILES,
            configured_profile="claude-only",
            configured_source="config.local",
        )

    def plan(
        self,
        issues: list[int],
        *,
        workflow: str | None = "dev",
        members: dict[int, str] | None = None,
    ) -> tuple[int, dict[str, object]]:
        return run_plan(
            self.deps(),
            issues,
            workflow=workflow,
            member_workflows=members or {},
            chosen_by_skill=False,
            order_ambiguous=False,
            now=NOW,
        )

    def series(
        self,
        series_id: str,
        members: dict[int, tuple[str, str | None]],
        *,
        status: str = "stopped",
        workflow: str = DEV,
    ) -> None:
        """series の YAML と state を置く（``members``: Issue → (member の status, profile)）。"""
        config = SeriesConfig(
            id=series_id,
            strategy="sequential",
            members=[
                SeriesMember(issue=issue, workflow=workflow, profile=profile)
                for issue, (_, profile) in members.items()
            ],
            on_failure="stop",
        )
        path = self.yaml_path(series_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            yaml.safe_dump(config.model_dump(mode="json", exclude_none=True), sort_keys=False),
            encoding="utf-8",
        )
        state = SeriesState.create(config)
        state.status = status  # type: ignore[assignment]
        for member, (member_status, _) in zip(state.members, members.values(), strict=True):
            member.status = member_status  # type: ignore[assignment]
        self.state_path(series_id).parent.mkdir(parents=True, exist_ok=True)
        state.save(self.state_path(series_id))

    def yaml_path(self, series_id: str) -> Path:
        return self.repo / ".kaji" / "series" / f"{series_id}.yaml"

    def state_path(self, series_id: str) -> Path:
        return self.artifacts / "_series" / series_id / "state.json"

    def snapshot(self, series_id: str) -> tuple[bytes, bytes]:
        return self.yaml_path(series_id).read_bytes(), self.state_path(series_id).read_bytes()


@pytest.fixture
def world(tmp_path: Path) -> World:
    repo = tmp_path / "repo"
    wf = repo / ".kaji" / "wf" / "official"
    wf.mkdir(parents=True)
    (wf / "dev.yaml").write_text("name: dev\n", encoding="utf-8")
    (wf / "docs.yaml").write_text("name: docs\n", encoding="utf-8")
    provider = FakeProvider(
        {
            101: FakeIssue(),
            638: FakeIssue(labels={"state:aborted"}),
            639: FakeIssue(labels={"state:planned"}),
        }
    )
    w = World(repo, tmp_path / "artifacts", provider)
    w.series("s638-639", {638: ("failed", None), 639: ("pending", "thorough")})
    return w


def _row(world: World, document: dict[str, object], issue: int) -> dict[str, object]:
    members = document["members"]
    assert isinstance(members, list)
    return next(m for m in members if m["issue"] == issue)


def test_continuation_joins_with_the_inherited_profile(world: World) -> None:
    before = world.snapshot("s638-639")
    code, document = world.plan([639])
    assert code == 0, document
    assert document["members"] == [
        {
            "issue": 639,
            "workflow": DEV,
            "profile": "thorough",
            "continues": "s638-639",
            "effective_profile": "thorough",
            "profile_origin": "previous_series",
        }
    ]
    assert document["approval_required"] is True
    assert document["continuations"] == {"639": "s638-639"}
    assert document["continuation_error"] is None
    draft = load_draft(world.artifacts, str(document["draft_id"]))
    assert [(m.profile, m.continues) for m in draft.members] == [("thorough", "s638-639")]
    content = yaml.safe_load(run_watched._yaml_content(draft))
    assert content["members"] == [{"issue": 639, "workflow": DEV, "profile": "thorough"}]
    assert world.snapshot("s638-639") == before
    assert world.provider.add_calls == []


def test_plan_without_continuation_reports_empty_continuations(world: World) -> None:
    code, document = world.plan([101])
    assert code == 0, document
    assert document["continuations"] == {}
    assert document["continuation_error"] is None
    assert document["approval_required"] is False
    assert _row(world, document, 101)["continues"] is None


def test_other_planned_issues_are_still_excluded(world: World) -> None:
    world.provider.issues[103] = FakeIssue(labels={"state:planned"})
    world.provider.issues[104] = FakeIssue(labels={"state:planned"})
    world.provider.issues[105] = FakeIssue(labels={"state:planned"})
    world.series("s-run", {103: ("pending", None)}, status="running")
    world.series("s-done", {105: ("failed", None)})
    code, document = world.plan([101, 103, 104, 105])
    assert code == 0, document
    assert [m["issue"] for m in document["members"]] == [101]  # type: ignore[union-attr]
    assert document["excluded"] == [
        {"issue": 103, "reason": "state_label"},
        {"issue": 104, "reason": "state_label"},
        {"issue": 105, "reason": "state_label"},
    ]
    assert document["continuations"] == {}


def test_unreadable_series_state_gives_up_every_continuation(world: World) -> None:
    broken = world.state_path("s-broken")
    broken.parent.mkdir(parents=True)
    broken.write_text("{", encoding="utf-8")
    code, document = world.plan([101, 639])
    assert code == 0, document
    assert document["excluded"] == [{"issue": 639, "reason": "state_label"}]
    assert document["continuations"] == {}
    assert "s-broken" in str(document["continuation_error"])


def test_member_option_overrides_the_inherited_profile(world: World) -> None:
    world.yaml_path("s638-639").unlink()
    code, document = world.plan([639], members={639: "dev:claude-only"})
    assert code == 0, document
    row = _row(world, document, 639)
    assert (row["profile"], row["profile_origin"], row["continues"]) == (
        "claude-only",
        "specified",
        "s638-639",
    )


def test_workflow_option_profile_also_overrides(world: World) -> None:
    code, document = world.plan([639], workflow="dev:default")
    assert code == 0, document
    row = _row(world, document, 639)
    assert (row["profile"], row["profile_origin"]) == ("default", "specified")


def test_profile_is_inherited_when_the_wf_label_chooses_the_workflow(world: World) -> None:
    world.provider.issues[639].labels.add("wf:dev")
    code, document = world.plan([639], workflow=None)
    assert code == 0, document
    row = _row(world, document, 639)
    assert (row["workflow"], row["profile"], row["profile_origin"]) == (
        DEV,
        "thorough",
        "previous_series",
    )


def test_series_without_profiles_falls_back_to_the_config(world: World) -> None:
    world.series("s638-639", {638: ("failed", None), 639: ("pending", None)})
    code, document = world.plan([639])
    assert code == 0, document
    row = _row(world, document, 639)
    assert (row["profile"], row["effective_profile"], row["profile_origin"]) == (
        None,
        "claude-only",
        "config",
    )
    assert row["continues"] == "s638-639"
    draft = load_draft(world.artifacts, str(document["draft_id"]))
    content = yaml.safe_load(run_watched._yaml_content(draft))
    assert content["members"] == [{"issue": 639, "workflow": DEV}]


def test_undefined_inherited_profile_is_an_error_without_a_draft(world: World) -> None:
    world.series("s638-639", {638: ("failed", None), 639: ("pending", "gone")})
    code, document = world.plan([101, 639])
    assert code == 2
    error = str(document["error"])
    assert "#639" in error
    assert "gone" in error
    assert "s638-639" in error
    assert document["draft_id"] is None
    assert not (world.artifacts / "_watch" / "run-watched").exists()


@pytest.mark.parametrize("broken", ["missing", "changed", "not_utf8"])
def test_unverifiable_previous_yaml_is_an_error_without_a_draft(world: World, broken: str) -> None:
    path = world.yaml_path("s638-639")
    if broken == "missing":
        path.unlink()
    elif broken == "not_utf8":
        path.write_bytes(b"id: \xff\xfe\n")
    else:
        path.write_text(path.read_text(encoding="utf-8").replace("thorough", "default"), "utf-8")
    code, document = world.plan([639])
    assert code == 2
    error = str(document["error"])
    assert "#639" in error
    assert "s638-639" in error
    assert "--member 639=" in error
    assert ("not UTF-8 text" in error) == (broken == "not_utf8")
    assert document["draft_id"] is None
    assert not (world.artifacts / "_watch" / "run-watched").exists()


def test_workflow_is_not_inherited(world: World) -> None:
    code, document = world.plan([639], workflow="docs")
    assert code == 0, document
    row = _row(world, document, 639)
    assert (row["workflow"], row["profile"]) == (DOCS, "thorough")


def test_workflow_mismatch_and_needs_selection_apply_to_continuations(world: World) -> None:
    world.provider.issues[639].labels.add("wf:docs")
    code, document = world.plan([639], workflow="dev")
    assert code == 2
    assert document["excluded"] == [{"issue": 639, "reason": "workflow_mismatch"}]
    assert document["continuations"] == {"639": "s638-639"}
    world.provider.issues[639].labels.discard("wf:docs")
    code, document = world.plan([639], workflow=None)
    assert code == 0
    assert document["needs_selection"] == [639]
    assert document["continuations"] == {"639": "s638-639"}
