"""harness・``review-poll``・``kaji issue resolve-pr``・``kaji close merge`` が同じ PR に決めること（Issue #816）。

同じ GitHub の状態（``gh`` の代役）に対して 4 つの経路を動かし、結果を比べる。git remote はローカルの
bare repository で、設定の repo（``owner/name``）とは違う。
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from kaji_harness.config import KajiConfig
from kaji_harness.models import Workflow
from kaji_harness.providers import get_provider
from kaji_harness.providers.github import GitHubProviderError
from kaji_harness.runner import WorkflowRunner
from kaji_harness.scripts import codex_review_poll
from tests.issue_close_helpers import BRANCH, ISSUE, REPO, World, make_world, note

pytestmark = pytest.mark.medium

A, B, OTHER = 730, 740, 901


@pytest.fixture()
def world(outside_project_tmp_path: Path) -> World:
    world = make_world(outside_project_tmp_path)
    world.update(prs=[])
    world.update_issue(body=note(pr=None), labels=["type:refactor"])
    return world


@dataclass(frozen=True)
class Outcome:
    """1 つの経路の結果。止まったら ``number`` は ``None`` で、``text`` に理由がある。"""

    number: int | None
    text: str = ""


def _harness(world: World) -> Outcome:
    with patch.dict(os.environ, world.env, clear=True):
        config = KajiConfig.discover(start_dir=world.main)
        workflow = Workflow("t", "t", "auto", steps=[], cycles=[])
        runner = WorkflowRunner(workflow, ISSUE, world.main, world.main / "artifacts", config)
        provider = get_provider(config)
        context = provider.resolve_issue_context(ISSUE)
        assert context.branch_name == BRANCH
        found = runner._resolve_pr_context_safe(provider, context)
    return Outcome(None if found is None else int(found.pr_id))


def _review_poll(world: World) -> Outcome:
    polled: list[list[str]] = []

    def poll(argv: list[str]) -> int:
        polled.append(argv)
        return 0

    env = {
        "KAJI_PROVIDER_TYPE": "github",
        "KAJI_ISSUE_ID": ISSUE,
        "KAJI_WORKTREE_DIR": str(world.feature),
    }
    with patch.object(codex_review_poll, "main", poll):
        try:
            result = world.call("pr", "review-poll", env=env)
        except GitHubProviderError as exc:
            return Outcome(None, str(exc))
    assert result.code == 0, result
    if not polled:
        assert "status: ABORT" in result.stdout
        return Outcome(None, result.stdout)
    ((_, number, _, owner, _, name, *_),) = polled
    assert f"{owner}/{name}" == REPO
    return Outcome(int(number))


def _resolve_pr(world: World) -> Outcome:
    result = world.call("issue", "resolve-pr", ISSUE)
    if result.code != 0:
        assert (result.code, result.stdout) == (3, "")
        return Outcome(None, result.stderr)
    return Outcome(int(result.report["pr_id"]))


def _close_merge(world: World) -> Outcome:
    result = world.call("close", "merge", ISSUE, "--manual")
    if result.code != 0:
        assert world.gh_calls("pr", "merge") == []
        return Outcome(None, result.report["reason"])
    return Outcome(result.report["pr"])


#: ``kaji close merge`` は GitHub の状態を変えるので、最後に動かす
ROUTES: dict[str, Callable[[World], Outcome]] = {
    "harness": _harness,
    "review-poll": _review_poll,
    "resolve-pr": _resolve_pr,
    "close merge": _close_merge,
}


def _numbers(world: World) -> dict[str, int | None]:
    numbers = {name: route(world).number for name, route in ROUTES.items()}
    lookups = world.gh_calls("pr", "list") + world.gh_calls("pr", "view")
    assert {call[call.index("--repo") + 1] for call in lookups} == {REPO}
    assert not any("--search" in call for call in lookups)
    return numbers


def _all(number: int | None) -> dict[str, int | None]:
    return dict.fromkeys(ROUTES, number)


OPEN: dict[str, Any] = {"state": "OPEN"}
MERGED: dict[str, Any] = {"state": "MERGED"}
FORK: dict[str, Any] = {"isCrossRepository": True}
ELSEWHERE: dict[str, Any] = {"headRefName": "refactor/900"}


@pytest.mark.parametrize(
    ("noted", "prs", "expected"),
    [
        pytest.param(None, {OTHER: ELSEWHERE, A: OPEN}, A, id="another-branch-and-the-branch"),
        pytest.param(None, {OTHER: ELSEWHERE}, None, id="only-another-branch"),
        pytest.param(A, {A: OPEN, B: OPEN}, A, id="noted-and-another-open"),
        pytest.param(None, {A: OPEN, B: OPEN}, None, id="two-open"),
        pytest.param(None, {A: OPEN}, A, id="one-open"),
        pytest.param(None, {A: OPEN, B: MERGED}, None, id="open-and-merged"),
        pytest.param(A, {A: OPEN, B: MERGED}, A, id="noted-open-and-merged"),
        pytest.param(A, {A: MERGED, B: OPEN}, None, id="noted-merged-and-open"),
        pytest.param(None, {A: FORK}, None, id="only-a-fork"),
        pytest.param(None, {}, None, id="no-pr"),
    ],
)
def test_every_route_decides_the_same_pr(
    world: World, noted: int | None, prs: dict[int, dict[str, Any]], expected: int | None
) -> None:
    for number, changes in prs.items():
        world.pr(number, **changes)
    world.update_issue(body=note(pr=noted, extra=f"#{OTHER}"))
    assert _numbers(world) == _all(expected)


def test_only_the_merge_accepts_a_merged_pr(world: World) -> None:
    world.pr(A, **MERGED)
    assert _numbers(world) == {**_all(None), "close merge": A}


def _name_pr(world: World, number: int) -> None:
    assert world.call("issue", "set-pr-note", ISSUE, "--pr", str(number)).code == 0


@pytest.mark.parametrize("other", [OPEN, MERGED], ids=["two-open", "open-and-merged"])
def test_naming_the_pr_after_a_stop_continues_with_it(world: World, other: dict[str, Any]) -> None:
    world.pr(A)
    world.pr(B, **other)
    assert _numbers(world) == _all(None)
    _name_pr(world, A)
    assert _numbers(world) == _all(A)


@pytest.mark.parametrize("wrong", [ELSEWHERE, FORK, None], ids=["branch", "fork", "missing"])
def test_wrong_note_shows_the_right_pr_and_continues_after_naming_it(
    world: World, wrong: dict[str, Any] | None
) -> None:
    world.pr(A)
    if wrong is not None:
        world.pr(OTHER, **wrong)
    _name_pr(world, OTHER)
    outcomes = {name: route(world) for name, route in ROUTES.items()}
    assert {name: outcome.number for name, outcome in outcomes.items()} == _all(None)
    del outcomes["harness"]
    for name, outcome in outcomes.items():
        assert f"#{A} OPEN" in outcome.text, name
        assert "kaji issue set-pr-note" in outcome.text, name
    _name_pr(world, A)
    assert _numbers(world) == _all(A)


def test_steps_decide_the_right_pr_after_the_harness_failed_to_look_it_up(world: World) -> None:
    world.pr(OTHER, **ELSEWHERE)
    world.pr(A)
    world.update(fail=["pr list"])
    assert _harness(world).number is None
    world.update(fail=[])
    assert _review_poll(world).number == _resolve_pr(world).number == A


# ============================================================
# kaji issue resolve-pr
# ============================================================


@pytest.mark.parametrize("issue", [ISSUE, f"gh:{ISSUE}"])
def test_command_prints_one_json_line_and_writes_nothing(world: World, issue: str) -> None:
    world.pr(A)
    result = world.call("issue", "resolve-pr", issue)
    assert (result.code, result.stderr) == (0, "")
    assert json.loads(result.stdout) == {
        "issue": ISSUE,
        "pr_id": str(A),
        "pr_ref": f"gh:{A}",
        "url": f"https://github.com/{REPO}/pull/{A}",
    }
    assert result.stdout.count("\n") == 1
    assert world.writes() == []


def test_command_tells_an_undecided_pr_from_a_failed_lookup(world: World) -> None:
    undecided = world.call("issue", "resolve-pr", ISSUE)
    world.update(fail=["pr list"])
    failed = world.call("issue", "resolve-pr", ISSUE)
    for result in (undecided, failed):
        assert (result.code, result.stdout) == (3, "")
        assert result.stderr.startswith("Error: ")
    assert "cannot decide which pull request" in undecided.stderr
    assert "on the branch: none" in undecided.stderr
    assert "simulated failure: pr list" in failed.stderr
    assert "cannot decide" not in failed.stderr


def test_command_stops_without_a_readable_note(world: World) -> None:
    world.pr(A)
    world.update_issue(body="本文だけ")
    result = world.call("issue", "resolve-pr", ISSUE)
    assert (result.code, result.stdout) == (3, "")
    assert "NOTE" in result.stderr
    assert world.gh_calls("pr") == []


@pytest.mark.parametrize("args", [(), ("x",), (ISSUE, "--pr", "1")])
def test_command_rejects_bad_arguments(world: World, args: tuple[str, ...]) -> None:
    result = world.call("issue", "resolve-pr", *args)
    assert (result.code, result.stdout) == (2, "")
    assert world.gh_calls() == []
