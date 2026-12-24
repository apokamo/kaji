"""Medium tests: collect / table / apply of the maintainer sweep (Issue #546).

GitHub is the in-memory ``World`` (``tests/maintainer_sweep_world.py``); files are real
(``tmp_path``). The apply resume cases (a)–(i) follow the design's test strategy.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from kaji_harness.scripts.maintainer_sweep.cli import main
from kaji_harness.scripts.maintainer_sweep.collect import new_sweep_id, sweep_root
from kaji_harness.scripts.maintainer_sweep.models import load_applied
from kaji_harness.scripts.watch_labels import apply_action
from kaji_harness.watch.constants import CONTRACT_LABELS
from tests.maintainer_sweep_helpers import REPO, K, followup_body
from tests.maintainer_sweep_world import Crash, World, write_config

pytestmark = pytest.mark.medium

TODAY = "2026-12-13"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return write_config(tmp_path)


def _collect(root: Path, world: World, capsys: pytest.CaptureFixture[str]) -> Path:
    capsys.readouterr()
    assert main(["collect", "--workdir", str(root), "--today", TODAY], runner=world.runner) == 0
    out = capsys.readouterr().out
    match = re.search(r"^dir: (.+)$", out, re.MULTILINE)
    assert match is not None
    return Path(match.group(1))


def _write(sweep: Path, judgements: dict[str, object], comments: dict[int, str]) -> None:
    (sweep / "judgements.json").write_text(json.dumps(judgements, ensure_ascii=False), "utf-8")
    for number, text in comments.items():
        (sweep / "comments" / f"{number}.md").write_text(text, "utf-8")


def _table(root: Path, sweep: Path, capsys: pytest.CaptureFixture[str], *, ops: bool) -> str:
    capsys.readouterr()
    argv = ["table", "--sweep", sweep.name, "--workdir", str(root)]
    assert main([*argv, "--ops-output"] if ops else argv) == 0
    out = capsys.readouterr().out
    match = re.search(r"^plan-sha256: ([0-9a-f]{64})$", out, re.MULTILINE)
    assert match is not None
    return match.group(1)


def _apply(root: Path, sweep: Path, world: World, sha: str) -> int:
    argv = ["apply", "--sweep", sweep.name, "--approved-plan-sha", sha, "--workdir", str(root)]
    return main(argv, runner=world.runner, provider=world.provider())  # type: ignore[arg-type]


def _followup_world() -> World:
    world = World()
    world.add_issue(10, followup_body(["- 即時"]))
    world.add_issue(11, followup_body(["- close: #12 の close の後"]))
    world.add_issue(12, "parent still open")
    world.add_issue(20, "incident", [K, f"{K}:mitigated", f"{K}:cause:upstream", "type:bug"])
    world.add_issue(21, "incident dup", [K, f"{K}:mitigated", f"{K}:cause:upstream"])
    return world


_JUDGEMENTS: dict[str, object] = {
    "10": {"check": "読んで確かめた", "action": "close", "items": [1, 2]},
    "11": {"check": "時期がまだ", "action": "none"},
    "20": {
        "check": "再発なし",
        "proposal": "close-with-basis",
        "action": "close",
        "labels": {"add": [f"{K}:resolved"], "remove": [f"{K}:mitigated"]},
    },
    "21": {"check": "#20 と同じ原因", "proposal": "merge", "action": "close", "merge_into": 20},
}
_COMMENTS = {10: "証跡: 確かめた", 20: "根拠: 再発なし", 21: "統合先: #20"}


def _approved(root: Path, world: World, capsys: pytest.CaptureFixture[str]) -> tuple[Path, str]:
    sweep = _collect(root, world, capsys)
    _write(sweep, _JUDGEMENTS, _COMMENTS)
    sha = _table(root, sweep, capsys, ops=False)
    assert _table(root, sweep, capsys, ops=True) == sha
    return sweep, sha


# --------------------------------------------------------------------------- collect


def test_collect_all_pages_excludes_prs_and_classifies(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    world.pull_requests = [30, 31]
    sweep = _collect(root, world, capsys)
    assert sweep.parent == sweep_root(root / "artifacts")
    # The persisted folder keeps its pre-#669 name (not a skill name; review Finding 6).
    assert sweep_root(root / "artifacts") == root / "artifacts" / "_watch" / "maintainer-sweep"
    collected = json.loads((sweep / "collected.json").read_text("utf-8"))
    kinds = {issue["number"]: issue["kind"] for issue in collected["issues"]}
    assert kinds == {10: "followup", 11: "followup", 20: "incident", 21: "incident"}
    timing = {i["number"]: i["timing"]["status"] for i in collected["issues"] if i["timing"]}
    assert timing == {10: "due", 11: "not_yet"}
    assert collected["watch_declared"] is True
    incident = next(i for i in collected["issues"] if i["number"] == 20)
    assert incident["age_days"] == 42 and incident["has_report"] is False
    assert not any(path.startswith("api") for path in world.gets)


def test_collect_page_failure_writes_nothing(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    world.fail_paths = {"repos/owner/name/issues?state=open"}
    assert main(["collect", "--workdir", str(root), "--today", TODAY], runner=world.runner) == 3
    assert not sweep_root(root / "artifacts").exists()


def test_collect_reference_failure_is_exit_3_and_404_is_unknown(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = World()
    world.add_issue(10, followup_body(["- close: #99 の close の後"]))
    sweep = _collect(root, world, capsys)
    collected = json.loads((sweep / "collected.json").read_text("utf-8"))
    assert collected["issues"][0]["timing"]["status"] == "unknown"
    world.add_issue(99, "exists")
    world.fail_paths = {"repos/owner/name/issues/99"}
    assert main(["collect", "--workdir", str(root), "--today", TODAY], runner=world.runner) == 3


def test_collect_requires_github_provider(tmp_path: Path) -> None:
    write_config(tmp_path, provider=False)
    assert main(["collect", "--workdir", str(tmp_path)], runner=World().runner) == 2


def test_new_sweep_id_avoids_collision(tmp_path: Path) -> None:
    moment = datetime(2026, 12, 13, 9, 30, 0)
    first = new_sweep_id(tmp_path, moment)
    assert first == "s-261213-093000"
    (sweep_root(tmp_path) / first).mkdir(parents=True)
    assert new_sweep_id(tmp_path, moment) == "s-261213-093000-2"


def test_release_timing(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = World()
    world.releases = {"v1.0.0": False, "v2.0.0": True}
    world.add_issue(10, followup_body(["- release: v1.0.0 の後"]))
    world.add_issue(11, followup_body(["- release: v2.0.0 の後"]))
    world.add_issue(12, followup_body(["- release: v3.0.0 の後"]))
    sweep = _collect(root, world, capsys)
    collected = json.loads((sweep / "collected.json").read_text("utf-8"))
    assert [i["timing"]["status"] for i in collected["issues"]] == ["due", "not_yet", "not_yet"]


# --------------------------------------------------------------------------- table


def test_table_violations_exit_2_without_ops(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep = _collect(root, world, capsys)
    _write(sweep, {"10": {"check": "x", "action": "close", "items": [1]}}, {})
    argv = ["table", "--sweep", sweep.name, "--ops-output", "--workdir", str(root)]
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "#11: missing" in err and "#10: action close requires" in err
    assert not (sweep / "ops.json").exists()


def test_table_unknown_sweep_is_exit_2(root: Path) -> None:
    assert main(["table", "--sweep", "s-nope", "--workdir", str(root)]) == 2


def test_table_does_not_write_github(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _followup_world()
    sweep, _ = _approved(root, world, capsys)
    assert world.writes == []
    assert (sweep / "ops.json").exists()


# --------------------------------------------------------------------------- apply


def test_apply_order_per_kind(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    assert _apply(root, sweep, world, sha) == 0
    kinds = [(kind, number) for kind, number, _ in world.writes]
    assert kinds == [
        ("comment", 10),
        ("body", 10),
        ("close", 10),
        ("labels", 10),
        ("comment", 20),
        ("labels", 20),
        ("close", 20),
        ("comment", 21),
        ("close", 21),
    ]
    assert world.writes[2][2] == "completed" and world.writes[-1][2] == "not planned"
    assert "- [x] first check" in str(world.issues[10]["body"])
    assert "<!-- kaji-maintainer-sweep: sweep=" in world.writes[0][2]
    assert "kaji-verdict" not in world.writes[0][2]
    assert set(world.issues[20]["labels"]) == {
        K,
        f"{K}:resolved",
        f"{K}:cause:upstream",
        "type:bug",
    }  # type: ignore[arg-type]
    # rerun: everything has a result, nothing is written again
    before = len(world.writes)
    assert _apply(root, sweep, world, sha) == 0
    assert len(world.writes) == before


def test_mark_done_reuses_watch_labels(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    assert _apply(root, sweep, world, sha) == 0
    mark_done = [w for w in world.writes if w[0] == "labels" and w[1] == 10][0]
    reference = World()
    reference.add_issue(10, "x")
    apply_action(reference.provider(), "mark-done", "10")  # type: ignore[arg-type]
    assert reference.writes[0][2] == mark_done[2]
    assert "+['state:done']" in mark_done[2]
    assert all(name in mark_done[2] for name in CONTRACT_LABELS)


def test_updated_at_mismatch_writes_nothing(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    world.touch(10, title="changed")
    assert _apply(root, sweep, world, sha) == 4
    assert world.writes == []


def test_body_sha_mismatch_does_not_check(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)

    def edit_body_silently(event: str, number: int) -> None:
        if event == "comment_posted" and number == 10:
            world.issues[10]["body"] = str(world.issues[10]["body"]) + "\nextra"

    world.hooks.append(edit_body_silently)
    assert _apply(root, sweep, world, sha) == 4
    assert [w[0] for w in world.writes] == ["comment"]


@pytest.mark.parametrize("change", ["comment", "judgement", "ops", "sha", "missing_comment"])
def test_changes_after_approval_exit_2(
    root: Path, capsys: pytest.CaptureFixture[str], change: str
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    if change == "comment":
        (sweep / "comments" / "20.md").write_text("根拠: 書き換えた", "utf-8")
    elif change == "judgement":
        judgements = dict(_JUDGEMENTS)
        judgements["20"] = {
            **_JUDGEMENTS["20"],  # type: ignore[dict-item]
            "labels": {
                "add": [f"{K}:resolved", f"{K}:cause:internal"],
                "remove": [f"{K}:mitigated", f"{K}:cause:upstream"],
            },
        }
        _write(sweep, judgements, {})
    elif change == "ops":
        data = json.loads((sweep / "ops.json").read_text("utf-8"))
        data["ops"][2]["close_reason"] = "not planned"
        (sweep / "ops.json").write_text(json.dumps(data), "utf-8")
    elif change == "sha":
        sha = "0" * 64
    else:
        (sweep / "comments" / "21.md").unlink()
    assert _apply(root, sweep, world, sha) == 2
    assert world.writes == []


def test_labels_changed_before_label_op_exit_4(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)

    def relabel_silently(event: str, number: int) -> None:
        if event == "comment_posted" and number == 20:
            world.issues[20]["labels"] = [K, f"{K}:resolved", f"{K}:cause:upstream"]

    world.hooks.append(relabel_silently)
    assert _apply(root, sweep, world, sha) == 4
    assert [(w[0], w[1]) for w in world.writes][-1] == ("comment", 20)


def test_write_failure_stops_and_resume_skips_done(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    failing = {"on": True}

    def fail_close(event: str, number: int) -> None:
        if event == "before_close" and number == 10 and failing["on"]:
            raise RuntimeError("gh issue close failed")

    world.hooks.append(fail_close)
    capsys.readouterr()
    assert _apply(root, sweep, world, sha) == 3
    err = capsys.readouterr().err
    assert "done seqs: [1, 2]" in err and "remaining seqs: [3," in err
    failing["on"] = False
    assert _apply(root, sweep, world, sha) == 0
    assert [w[0] for w in world.writes if w[1] == 10] == ["comment", "body", "close", "labels"]


def _retarget_repo(root: Path, repo: str) -> None:
    config = root / ".kaji" / "config.toml"
    text = config.read_text("utf-8")
    assert f'repo = "{REPO}"' in text
    config.write_text(text.replace(f'repo = "{REPO}"', f'repo = "{repo}"'), "utf-8")


def test_apply_to_another_repo_than_approved_is_exit_2_without_writes(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _retarget_repo(root, "other/repo")
    gets_before = len(world.gets)
    capsys.readouterr()
    assert _apply(root, sweep, world, sha) == 2
    assert "other/repo" in capsys.readouterr().err
    assert world.writes == []
    assert len(world.gets) == gets_before
    assert not (sweep / "applied.jsonl").exists()


def test_resume_against_another_repo_does_not_reuse_journal(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)

    def fail_body(event: str, number: int) -> None:
        if event == "before_edit" and number == 10:
            raise RuntimeError("gh issue edit failed")

    world.hooks.append(fail_body)
    assert _apply(root, sweep, world, sha) == 3
    assert [w[0] for w in world.writes] == ["comment"]
    journal = (sweep / "applied.jsonl").read_text("utf-8")
    world.hooks.clear()
    _retarget_repo(root, "other/repo")
    gets_before = len(world.gets)
    capsys.readouterr()
    assert _apply(root, sweep, world, sha) == 2
    assert "other/repo" in capsys.readouterr().err
    assert [w[0] for w in world.writes] == ["comment"]
    assert len(world.gets) == gets_before
    assert (sweep / "applied.jsonl").read_text("utf-8") == journal


# --------------------------------------------------------------------------- resume (a)–(i)


def _guards(sweep: Path, number: int) -> list[str]:
    return [
        str(r.guard) for r in load_applied(sweep / "applied.jsonl") if r.issue == number and r.guard
    ]


def _crash_once(world: World, event: str, number: int, *, nth: int = 1) -> None:
    calls = {"n": 0}

    def hook(name: str, issue: int) -> None:
        if name == event and issue == number:
            calls["n"] += 1
            if calls["n"] == nth:
                raise Crash()

    world.hooks.append(hook)


def _run_crashing(root: Path, sweep: Path, world: World, sha: str) -> None:
    with pytest.raises(Crash):
        _apply(root, sweep, world, sha)
    world.hooks.clear()


def test_a_intent_only_not_posted_rechecks_updated_at(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "before_comment", 10)
    _run_crashing(root, sweep, world, sha)
    assert world.writes == []
    world.touch(10, title="someone")
    assert _apply(root, sweep, world, sha) == 4
    assert world.writes == []
    # without the change, the same state posts normally
    world2 = _followup_world()
    sweep2, sha2 = _approved(root, world2, capsys)
    _crash_once(world2, "before_comment", 10)
    _run_crashing(root, sweep2, world2, sha2)
    assert _apply(root, sweep2, world2, sha2) == 0
    assert sum(1 for w in world2.writes if w[0] == "comment" and w[1] == 10) == 1


def test_b_posted_comment_is_reconciled_and_own_comment_does_not_stop(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "comment_posted", 10)
    _run_crashing(root, sweep, world, sha)
    assert _apply(root, sweep, world, sha) == 0
    assert sum(1 for w in world.writes if w[0] == "comment" and w[1] == 10) == 1
    records = load_applied(sweep / "applied.jsonl")
    first_result = [r for r in records if r.seq == 1 and r.phase == "result"]
    assert first_result and first_result[0].evidence is not None
    assert "created_at" in first_result[0].evidence


def test_b_posted_comment_then_someone_changed_exit_4(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "comment_posted", 10)
    _run_crashing(root, sweep, world, sha)
    world.touch(10, title="someone")
    assert _apply(root, sweep, world, sha) == 4
    assert [w[0] for w in world.writes] == ["comment"]


def test_c_reconcile_get_failure_is_exit_3(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "comment_posted", 10)
    _run_crashing(root, sweep, world, sha)
    world.fail_paths = {"repos/owner/name/issues/10/comments"}
    assert _apply(root, sweep, world, sha) == 3
    assert [w[0] for w in world.writes] == ["comment"]


def test_d_pre_pass_does_not_replace_post_and_conflict_is_permanent(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "comment_posted", 10)
    _run_crashing(root, sweep, world, sha)
    assert _guards(sweep, 10) == ["pre"]
    world.touch(10, title="title only")
    assert _apply(root, sweep, world, sha) == 4  # resume A
    assert _guards(sweep, 10) == ["pre", "conflict"]
    world.issues[10]["updated_at"] = "2026-12-01T00:00:00Z"  # even if it looks clean again
    assert _apply(root, sweep, world, sha) == 4  # resume B
    assert [w[0] for w in world.writes] == ["comment"]


def test_e_crash_after_post_without_change_continues(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "comment_posted", 10)
    _run_crashing(root, sweep, world, sha)
    assert _apply(root, sweep, world, sha) == 0
    assert [w[0] for w in world.writes if w[1] == 10] == ["comment", "body", "close", "labels"]
    assert _guards(sweep, 10) == ["pre", "post"]


@pytest.mark.parametrize("changed", [True, False])
def test_f_crash_after_result_before_post_rechecks(
    root: Path, capsys: pytest.CaptureFixture[str], changed: bool
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    # the post guard lists comments first: crash there (after the result was saved)
    _crash_once(world, "list_comments", 10)
    _run_crashing(root, sweep, world, sha)
    records = load_applied(sweep / "applied.jsonl")
    assert any(r.seq == 1 and r.phase == "result" for r in records)
    assert "post" not in _guards(sweep, 10)
    if changed:
        world.touch(10, title="someone")
        assert _apply(root, sweep, world, sha) == 4
        assert [w[0] for w in world.writes] == ["comment"]
    else:
        assert _apply(root, sweep, world, sha) == 0
        assert [w[0] for w in world.writes if w[1] == 10] == ["comment", "body", "close", "labels"]


def test_g_post_guard_get_failure_is_exit_3_then_retried(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)

    def break_get_after_post(event: str, number: int) -> None:
        if event == "comment_posted" and number == 10:
            world.fail_paths = {"repos/owner/name/issues/10"}

    world.hooks.append(break_get_after_post)
    assert _apply(root, sweep, world, sha) == 3
    assert "post" not in _guards(sweep, 10)
    world.hooks.clear()
    world.fail_paths = set()
    assert _apply(root, sweep, world, sha) == 0
    assert _guards(sweep, 10) == ["pre", "post"]


def test_h_pre_is_not_reused_after_crash_before_post(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "before_comment", 10)
    _run_crashing(root, sweep, world, sha)
    assert _guards(sweep, 10) == ["pre"]
    world.touch(10, title="someone")
    assert _apply(root, sweep, world, sha) == 4
    assert world.writes == []


def test_i_change_between_first_post_and_post_guard(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)

    def someone_edits(event: str, number: int) -> None:
        if event == "comment_posted" and number == 10:
            world.touch(10, title="someone")

    world.hooks.append(someone_edits)
    assert _apply(root, sweep, world, sha) == 4
    assert [w[0] for w in world.writes] == ["comment"]
    assert "conflict" in _guards(sweep, 10)


# ------------------------------------------------- post guard: facts, not updated_at (#708)


def _after_our_comment(world: World, number: int, change: Callable[[], None]) -> None:
    """Run ``change`` right after the sweep posted its comment on ``number``."""

    def hook(event: str, issue: int) -> None:
        if event == "comment_posted" and issue == number:
            change()

    world.hooks.append(hook)


@pytest.mark.parametrize("ticks", [1, 30])
def test_updated_at_after_own_comment_without_change_continues(
    root: Path, capsys: pytest.CaptureFixture[str], ticks: int
) -> None:
    """GitHub bumps ``updated_at`` after our comment's ``created_at``: not a conflict.

    The size of the gap does not matter (no grace period).
    """
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)

    def bump() -> None:
        for _ in range(ticks):
            world.touch(10)

    _after_our_comment(world, 10, bump)
    assert _apply(root, sweep, world, sha) == 0
    assert [w[0] for w in world.writes if w[1] == 10] == ["comment", "body", "close", "labels"]
    assert _guards(sweep, 10) == ["pre", "post"]


@pytest.mark.parametrize("event", ["cross-referenced", "referenced", "mentioned", "subscribed"])
def test_timeline_event_that_does_not_change_the_issue_continues(
    root: Path, capsys: pytest.CaptureFixture[str], event: str
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _after_our_comment(world, 10, lambda: world.add_event(10, event, world.tick()))
    assert _apply(root, sweep, world, sha) == 0
    assert _guards(sweep, 10) == ["pre", "post"]


@pytest.mark.parametrize(
    "change",
    [
        "comment",
        "comment_same_second",
        "comment_edited",
        "own_comment_edited",
        "body",
        "label",
        "label_reverted",
        "label_before_our_comment",
        "closed",
        "reopened",
        "unknown_event",
    ],
)
def test_change_by_someone_after_own_comment_exit_4(
    root: Path, capsys: pytest.CaptureFixture[str], change: str
) -> None:
    world = _followup_world()
    world.issues[10]["comments"] = [
        {"body": "old", "created_at": "2026-11-02T00:00:00Z", "html_url": "https://x/10#old"}
    ]
    sweep, sha = _approved(root, world, capsys)

    def someone() -> None:
        issue = world.issues[10]
        comments: list[dict[str, str]] = issue["comments"]  # type: ignore[assignment]
        if change == "comment_edited":
            comments[0]["updated_at"] = world.tick()
        elif change == "own_comment_edited":
            # the marker line survives, so the comment is still recognized as ours
            comments[-1]["body"] = f"書き換えた証跡\n{comments[-1]['body']}"
            comments[-1]["updated_at"] = world.tick()
        elif change.startswith("comment"):
            same = change == "comment_same_second"
            at = comments[-1]["created_at"] if same else world.tick()
            comments.append({"body": "待って", "created_at": at, "html_url": "https://x/10#other"})
        elif change == "body":
            world.touch(10, body=f"{issue['body']}\n- [ ] 新しい要件")
        elif change == "label":
            world.touch(10, labels=["state:hold"])
        elif change == "label_reverted":
            world.touch(10, labels=["state:hold"])
            world.touch(10, labels=[])
        elif change == "label_before_our_comment":
            # between the pre guard and our comment: only the current labels show it
            issue["labels"] = ["state:hold"]
        elif change == "closed":
            world.touch(10, state="closed")
        elif change == "reopened":
            world.touch(10, state="closed")
            world.touch(10, state="open")
        else:
            world.add_event(10, "some_new_event", world.tick())
        if change != "label_before_our_comment":
            world.touch(10)  # GitHub bumps updated_at for each of them

    _after_our_comment(world, 10, someone)
    assert _apply(root, sweep, world, sha) == 4
    assert [(w[0], w[1]) for w in world.writes] == [("comment", 10)]
    assert _guards(sweep, 10) == ["pre", "conflict"]
    world.hooks.clear()
    assert _apply(root, sweep, world, sha) == 4  # the conflict stays
    assert len(world.writes) == 1


def test_title_changed_after_the_timeline_get_exit_4(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The timeline was read before the rename; the Issue GET that follows shows it."""
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    timeline_read = False

    def rename(event: str, number: int) -> None:
        nonlocal timeline_read
        if event == "list_timeline" and number == 10:
            timeline_read = True
        elif event == "get_issue" and number == 10 and timeline_read:
            world.hooks.clear()
            world.touch(10, title="別の題")

    world.hooks.append(rename)
    assert _apply(root, sweep, world, sha) == 4
    assert [(w[0], w[1]) for w in world.writes] == [("comment", 10)]
    assert _guards(sweep, 10) == ["pre", "conflict"]
    assert _apply(root, sweep, world, sha) == 4  # the conflict stays
    assert len(world.writes) == 1


def test_own_comment_missing_from_timeline_is_exit_3_then_retried(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A timeline that does not show our comment yet proves nothing: stop, record no guard."""
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    held: list[dict[str, str]] = []

    def hide(event: str, number: int) -> None:
        if event == "list_timeline" and number == 10:
            held.append(world.issues[10]["comments"].pop())  # type: ignore[attr-defined]

    world.hooks.append(hide)
    assert _apply(root, sweep, world, sha) == 3
    assert _guards(sweep, 10) == ["pre"]
    world.hooks.clear()
    world.issues[10]["comments"] = held
    assert _apply(root, sweep, world, sha) == 0
    assert _guards(sweep, 10) == ["pre", "post"]
    assert sum(1 for w in world.writes if w[0] == "comment" and w[1] == 10) == 1


def test_intent_only_later_op_is_reconciled_without_rewrite(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    calls = {"n": 0}

    def crash_after_edit(event: str, number: int) -> None:
        if event == "before_close" and number == 10:
            calls["n"] += 1
            if calls["n"] == 1:
                world.issues[10]["state"] = "closed"
                raise Crash()

    world.hooks.append(crash_after_edit)
    _run_crashing(root, sweep, world, sha)
    assert _apply(root, sweep, world, sha) == 0
    assert [w[0] for w in world.writes if w[1] == 10] == ["comment", "body", "labels"]


def test_plan_shows_op_list_and_full_comment_bodies(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    world = _followup_world()
    sweep = _collect(root, world, capsys)
    _write(sweep, _JUDGEMENTS, _COMMENTS)
    capsys.readouterr()
    assert main(["table", "--sweep", sweep.name, "--workdir", str(root)]) == 0
    out = capsys.readouterr().out
    assert "## Writes after approval" in out
    assert "Repo: `owner/name`" in out
    assert "- seq 2: #10 check-items [1] first check; [2] second check" in out
    assert "- seq 3: #10 close reason=completed" in out
    assert f"now ['{K}:cause:upstream', '{K}:mitigated'] → after approval" in out
    assert "- seq 9: #21 close reason=not planned" in out
    for seq, number in ((1, 10), (5, 20), (8, 21)):
        marker = f"<!-- kaji-maintainer-sweep: sweep={sweep.name} seq={seq} -->"
        assert (
            f"----- #{number} seq {seq} -----\n{_COMMENTS[number]}\n\n{marker}\n----- end -----"
            in out
        )
    assert re.search(r"\nplan-sha256: [0-9a-f]{64}\n", out)
    assert not (sweep / "ops.json").exists()


# --------------------------------------------------------------------------- resume after post


def _stop_before_close(world: World, number: int) -> None:
    """Stop the run right before ``close`` of ``number`` (post guard and earlier ops are done)."""
    _crash_once(world, "before_close", number)


@pytest.mark.parametrize(
    "change", ["body", "comment", "own_comment_edited", "title", "reopen_labels"]
)
def test_resume_after_post_revalidates_before_remaining_ops(
    root: Path, capsys: pytest.CaptureFixture[str], change: str
) -> None:
    """A recorded post guard is not a permanent permission: a stop after it re-reads the Issue."""
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    number = 10 if change != "reopen_labels" else 20
    _stop_before_close(world, number)
    _run_crashing(root, sweep, world, sha)
    assert "post" in _guards(sweep, number)
    writes_before = list(world.writes)
    if change == "body":
        # the maintainer adds a new unchecked requirement while the run is stopped
        world.touch(10, body=str(world.issues[10]["body"]) + "\n- [ ] 新しい要件")
    elif change == "comment":
        comments = world.issues[10]["comments"]
        comments.append(  # type: ignore[attr-defined]
            {"body": "まだ閉じないで", "created_at": world.tick(), "html_url": "https://x/10#cX"}
        )
    elif change == "own_comment_edited":
        own = world.issues[10]["comments"][-1]  # type: ignore[index]
        own["body"] = f"書き換えた証跡\n{own['body']}"
        world.touch(10)
    elif change == "title":
        world.touch(10, title="別の題")
    else:
        world.touch(20, labels=[K, f"{K}:mitigated", f"{K}:cause:internal"])
    assert _apply(root, sweep, world, sha) == 4
    assert world.writes == writes_before
    assert world.issues[number]["state"] == "open"
    assert _guards(sweep, number)[-1] == "conflict"
    assert _apply(root, sweep, world, sha) == 4  # the conflict stays


def test_resume_after_post_without_change_counts_own_writes(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Our own comment, checked body, and label change do not stop the resume."""
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _stop_before_close(world, 20)
    _run_crashing(root, sweep, world, sha)
    assert _apply(root, sweep, world, sha) == 0
    assert [w[0] for w in world.writes if w[1] == 10] == ["comment", "body", "close", "labels"]
    assert [w[0] for w in world.writes if w[1] == 20] == ["comment", "labels", "close"]
    assert world.issues[20]["state"] == "closed"


def test_reopened_issue_is_not_closed_again_by_mark_done_resume(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """After our close, someone reopens the Issue while stopped: mark-done does not run."""
    world = _followup_world()
    sweep, sha = _approved(root, world, capsys)
    _crash_once(world, "before_edit", 10, nth=2)  # 1st edit = body, 2nd = mark-done labels
    _run_crashing(root, sweep, world, sha)
    assert world.issues[10]["state"] == "closed"
    world.touch(10, state="open")
    assert _apply(root, sweep, world, sha) == 4
    assert [w[0] for w in world.writes if w[1] == 10] == ["comment", "body", "close"]
