"""``kaji close`` の 3 段階を、実際の Git repository と ``gh`` の代役で検証する（Issue #721。Medium）。

止まる条件では、それより後の操作が 1 つも呼ばれないことを確かめる。見送る条件では、残りの処理が
続くことを確かめる。
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from kaji_harness.recovery.models import write_recovery_chain
from tests.issue_close_helpers import (
    BRANCH,
    CONFIG,
    ISSUE,
    PR,
    RUN_ID,
    WORKTREE,
    Result,
    World,
    git,
    make_world,
    note,
    transfer_resume_commands,
)

pytestmark = pytest.mark.medium

_MARKER = "<!-- kaji-follow-up-issue: 731 -->"


@pytest.fixture()
def world(outside_project_tmp_path: Path) -> World:
    return make_world(outside_project_tmp_path)


def _merge(world: World, *, manual: bool = False, **kwargs: object) -> Result:
    how = ["--manual"] if manual else ["--current-verdict-path", str(world.verdict_path())]
    return world.call("close", "merge", ISSUE, *how, **kwargs)  # type: ignore[arg-type]


def _cleanup(world: World, pr: int = PR, **kwargs: object) -> Result:
    return world.call("close", "cleanup", ISSUE, "--pr", str(pr), **kwargs)  # type: ignore[arg-type]


def _finish(world: World, launcher: Path, follow_up: str = "none", **env: str) -> Result:
    return world.call(
        "close", "finish", ISSUE, "--pr", str(PR), "--manual", "--follow-up", follow_up,
        launcher=launcher, env=env,
    )  # fmt: skip


def _merged_and_cleaned(world: World) -> Path:
    """``finish`` の直前まで進め、起動スクリプトを返す。"""
    assert _merge(world, manual=True).code == 0
    done = _cleanup(world)
    assert done.code == 0, done
    return Path(done.report["next_kaji"])


def _stopped(result: Result) -> tuple[str, str]:
    """止まったことを確かめ、理由と続け方を返す。"""
    assert result.code == 1, result
    report = result.report
    assert report["outcome"] == "stopped"
    return report["reason"], report["resume"]


# ============================================================
# merge: 承認の経路
# ============================================================


def test_merges_the_approved_head_by_number(world: World) -> None:
    sha = world.review_poll()["reviewed_head"]["sha"]
    result = _merge(world)
    assert result.code == 0, result
    assert result.report["pr"] == PR
    assert result.results == {"pr_merge_result": "merged"}
    assert world.gh_calls("pr", "merge") == [
        ["pr", "merge", str(PR), "--repo", "owner/name", "--merge", "--match-head-commit", sha]
    ]
    assert result.stderr == "kaji close merge: pr_merge_result: merged\n"


@pytest.mark.parametrize("route", ["manual", "no-attempt", "RETRY", "ABORT"])
def test_merges_without_the_check_on_other_routes(world: World, route: str) -> None:
    if route in ("RETRY", "ABORT"):
        world.review_poll(route)
    elif route == "no-attempt":
        world.verdict_path().parent.mkdir(parents=True)
    result = _merge(world, manual=route == "manual")
    assert result.code == 0, result
    assert world.gh_calls("pr", "merge") == [
        ["pr", "merge", str(PR), "--repo", "owner/name", "--merge"]
    ]
    assert "review" not in json.dumps(world.gh_calls("pr"))  # reviewDecision も reviews も読まない


def test_manual_start_does_not_look_at_review_poll(world: World) -> None:
    world.review_poll()
    assert _merge(world, manual=True).code == 0
    assert "--match-head-commit" not in world.gh_calls("pr", "merge")[0]


@pytest.mark.parametrize("problem", ["missing", "broken", "v1", "unknown-version"])
def test_stops_without_valid_evidence(world: World, problem: str) -> None:
    payload = world.review_poll()
    path = world.verdict_path("review-poll").parent / "review-poll-evidence.json"
    if problem == "missing":
        path.unlink()
    elif problem == "broken":
        path.write_text("{", encoding="utf-8")
    else:
        version = 1 if problem == "v1" else 99
        path.write_text(json.dumps({**payload, "schema_version": version}), encoding="utf-8")
    reason, resume = _stopped(_merge(world))
    assert "is missing or invalid" in reason
    assert f"kaji run <workflow> {ISSUE} --from review-poll" in resume
    assert "--manual" not in resume
    assert world.writes() == []


@pytest.mark.parametrize(
    ("changed", "mismatch"),
    [("pr", "number, url"), ("repository", "url"), ("head", "head")],
)
def test_stops_when_the_pr_is_not_the_approved_one(
    world: World, changed: str, mismatch: str
) -> None:
    world.review_poll()
    if changed == "head":
        world.pr(headRefOid="f" * 40)
    else:
        # 証跡の中では番号・URL・API の path が必ず対応するので、そろえて別の PR に変える
        path = world.verdict_path("review-poll").parent / "review-poll-evidence.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        owner, number = ("owner", PR + 1) if changed == "pr" else ("other", PR)
        payload["repository"] = {"owner": owner, "name": "name"}
        payload["pull_request"] = {
            "number": number,
            "url": f"https://github.com/{owner}/name/pull/{number}",
        }
        payload["approval"]["reaction"]["api_path"] = (
            f"repos/{owner}/name/issues/{number}/reactions"
        )
        path.write_text(json.dumps(payload), encoding="utf-8")
    reason, resume = _stopped(_merge(world))
    assert reason.endswith(f"does not match the approved evidence: {mismatch}")
    assert "--from review-poll" in resume
    assert world.writes() == []


@pytest.mark.parametrize("comment", ["found", "without-meta"])
def test_stops_on_a_review_poll_marker_in_a_comment(world: World, comment: str) -> None:
    world.review_poll()
    marker = "<!-- kaji-verdict: step=review-poll status=PASS -->\n"
    block = "---VERDICT---\nstatus: PASS\nreason: r\nevidence: e\n---END_VERDICT---\n"
    world.update_issue(comments=[marker + (block if comment == "found" else "")])
    _stopped(_merge(world))
    assert world.writes() == []


def test_stops_when_the_review_poll_verdict_is_unusable(world: World) -> None:
    world.review_poll()
    world.verdict_path("review-poll").write_text("status: [", encoding="utf-8")
    _, resume = _stopped(_merge(world))
    assert "--manual" not in resume
    assert world.writes() == []


_CHILD_RUN = "261225000001"
_GRANDCHILD_RUN = "261225000002"


def _recovery_child(
    world: World, parent: str = RUN_ID, *, run_id: str = _CHILD_RUN, root: str | None = None
) -> Path:
    """``review-poll`` を実行していない復旧 run を作り、``recovery-chain.json`` の path を返す。"""
    run = world.verdict_path().parents[4] / run_id
    (run / "steps/close/attempt-001").mkdir(parents=True)
    chain = run / "recovery-chain.json"
    write_recovery_chain(chain, root_run_id=root or parent, parent_run_id=parent)
    return chain


def _merge_in_child(world: World, chain: Path) -> Result:
    path = chain.parent / "steps/close/attempt-001/verdict.yaml"
    return world.call("close", "merge", ISSUE, "--current-verdict-path", str(path))


@pytest.mark.parametrize("generations", [1, 2])
@pytest.mark.parametrize("root_ran_review_poll", [True, False])
def test_recovery_run_uses_the_approval_of_its_source(
    world: World, root_ran_review_poll: bool, generations: int
) -> None:
    world.verdict_path().parent.mkdir(parents=True)
    if root_ran_review_poll:
        world.review_poll()
    chain = _recovery_child(world)
    if generations == 2:
        chain = _recovery_child(world, _CHILD_RUN, run_id=_GRANDCHILD_RUN, root=RUN_ID)
    assert _merge_in_child(world, chain).code == 0
    checked = "--match-head-commit" in world.gh_calls("pr", "merge")[0]
    assert checked is root_ran_review_poll


@pytest.mark.parametrize("problem", ["chain-missing", "other-root"])
def test_stops_when_the_recovery_chain_does_not_lead_to_its_root(
    world: World, problem: str
) -> None:
    world.review_poll()
    middle = _recovery_child(world)
    if problem == "chain-missing":
        middle.unlink()
    else:
        write_recovery_chain(middle, root_run_id="261224000000", parent_run_id=RUN_ID)
    last = _recovery_child(world, _CHILD_RUN, run_id=_GRANDCHILD_RUN, root=RUN_ID)
    _, resume = _stopped(_merge_in_child(world, last))
    assert f"kaji run <workflow> {ISSUE} --from review-poll" in resume
    assert world.writes() == []


@pytest.mark.parametrize("in_child", [False, True], ids=["same-run", "recovery-source"])
@pytest.mark.parametrize(
    "problem",
    ["step-file", "step-dangling", "step-empty", "attempt-file", "attempt-dangling", "older-left"],
)
def test_stops_when_the_attempts_of_review_poll_are_broken(
    world: World, problem: str, in_child: bool
) -> None:
    world.verdict_path().parent.mkdir(parents=True)
    world.review_poll("RETRY")
    attempt = world.verdict_path("review-poll").parent
    broken = attempt.parent if problem.startswith("step") else attempt
    if problem == "older-left":  # 古い RETRY だけが読める。最新の判定は PASS だったかもしれない
        broken = attempt.with_name("attempt-002")
    else:
        shutil.rmtree(broken)
    if problem.endswith("file"):
        broken.write_text("", encoding="utf-8")
    elif problem == "step-empty":
        broken.mkdir()
    else:
        broken.symlink_to("missing")
    _, resume = _stopped(
        _merge_in_child(world, _recovery_child(world)) if in_child else _merge(world)
    )
    assert f"kaji run <workflow> {ISSUE} --from review-poll" in resume
    assert world.writes() == []


def test_stops_when_the_recovery_source_has_no_steps(world: World) -> None:
    world.review_poll()
    shutil.rmtree(world.verdict_path().parents[2])
    _stopped(_merge_in_child(world, _recovery_child(world)))
    assert world.writes() == []


@pytest.mark.parametrize(
    "problem", ["broken", "directory", "dangling", "no-parent", "cyclic", "no-run"]
)
def test_stops_when_it_is_unknown_whether_review_poll_ran(world: World, problem: str) -> None:
    world.review_poll()
    parent = {"no-parent": "261224000000", "cyclic": _CHILD_RUN}.get(problem, RUN_ID)
    chain = _recovery_child(world, parent)
    if problem == "broken":
        chain.write_text("{", encoding="utf-8")
    elif problem in ("directory", "dangling"):
        chain.unlink()
        if problem == "directory":
            chain.mkdir()
        else:
            chain.symlink_to("missing")
    elif problem == "no-run":
        shutil.rmtree(chain.parent)
    _, resume = _stopped(_merge_in_child(world, chain))
    assert f"kaji run <workflow> {ISSUE} --from review-poll" in resume
    assert world.writes() == []


@pytest.mark.parametrize(
    "problem",
    [
        "verdict-missing",
        "issue view",
        "pr view",
        "pr list",
        "api --paginate",
        "ambiguous",
        "reject",
    ],
)
def test_stop_before_the_merge_never_points_to_a_run_without_the_check(
    world: World, problem: str
) -> None:
    world.review_poll()
    if problem == "verdict-missing":
        world.verdict_path("review-poll").unlink()
    elif problem == "ambiguous":
        world.update_issue(body=note(pr=None))
        world.pr(740)
    elif problem == "reject":
        world.update(merge="reject")
    else:
        world.update(fail=[problem])
    _, resume = _stopped(_merge(world))
    assert f"kaji run <workflow> {ISSUE} --from review-poll" in resume
    assert "--from close" not in resume
    assert "--manual" not in resume


def test_manual_inside_an_agent_step_exits_2(world: World) -> None:
    attempt = world.verdict_path().parent
    attempt.mkdir(parents=True)
    contract = attempt / "verdict-contract.json"
    contract.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "issue_id": ISSUE,
                "run_id": "261225000000",
                "step_id": "close",
                "attempt": 1,
                "verdict_path": str(world.verdict_path()),
                "valid_statuses": ["PASS", "ABORT"],
            }
        ),
        encoding="utf-8",
    )
    result = _merge(world, manual=True, env={"KAJI_VERDICT_CONTRACT": str(contract)})
    assert (result.code, result.stdout) == (2, "")
    assert "--manual is not allowed" in result.stderr
    assert world.gh_calls() == []


# ============================================================
# merge: 対象と実行場所
# ============================================================


def test_stops_outside_the_main_checkout(world: World) -> None:
    reason, resume = _stopped(_merge(world, manual=True, cwd=world.feature))
    assert "must start in the main checkout" in reason
    assert "merged nothing" in resume
    assert world.gh_calls() == []


@pytest.mark.parametrize("layout", ["two", "none"])
def test_stops_when_the_main_checkout_is_ambiguous(world: World, layout: str) -> None:
    if layout == "two":
        git(world.main, "worktree", "add", "-q", "-f", str(world.repo.root / "second"), "main")
    else:
        git(world.main, "checkout", "-q", "--detach")
    _stopped(_merge(world, manual=True))
    assert world.gh_calls() == []


def test_stops_without_a_readable_note(world: World) -> None:
    world.update_issue(body="本文だけ")
    reason, _ = _stopped(_merge(world, manual=True))
    assert "NOTE" in reason
    assert world.writes() == []


@pytest.mark.parametrize(
    "change", [{"headRefName": "refactor/722"}, {"isCrossRepository": True}], ids=["branch", "fork"]
)
def test_stops_when_the_noted_pr_is_from_elsewhere(world: World, change: dict[str, object]) -> None:
    world.pr(**change)
    reason, _ = _stopped(_merge(world, manual=True))
    assert "is not from branch" in reason
    assert world.writes() == []


def test_finds_the_pr_by_branch_and_ignores_forks(world: World) -> None:
    world.update_issue(body=note(pr=None))
    world.pr(740, isCrossRepository=True)
    result = _merge(world, manual=True)
    assert result.code == 0, result
    assert result.report["pr"] == PR


# ============================================================
# merge: 操作の失敗と続け方
# ============================================================


@pytest.mark.parametrize("manual", [True, False])
def test_stops_when_github_rejects_the_merge(world: World, manual: bool) -> None:
    world.review_poll()
    world.update(merge="reject")
    result = _merge(world, manual=manual)
    reason, resume = _stopped(result)
    assert "Head branch was modified" in reason
    assert result.results == {"pr_merge_result": "merge not confirmed (manual action needed)"}
    assert f"kaji pr view {PR}" in resume
    assert len(world.gh_calls("pr", "merge")) == 1


def test_stops_when_the_pr_only_entered_a_merge_queue(world: World) -> None:
    world.update(merge="queue")
    reason, resume = _stopped(_merge(world, manual=True))
    assert "not confirmed as merged: its state is OPEN" in reason
    assert "do not run kaji close merge again" in resume
    assert world.feature.exists()


def test_waits_for_github_to_show_the_merge(world: World) -> None:
    world.update(merge="lag")
    assert _merge(world, manual=True).code == 0


def test_lost_merge_response_continues_from_cleanup(world: World) -> None:
    world.review_poll()
    world.update(merge="lost")
    _, resume = _stopped(_merge(world))
    assert f"kaji close cleanup {ISSUE} --pr {PR}" in resume
    assert _cleanup(world).code == 0
    assert len(world.gh_calls("pr", "merge")) == 1


def test_already_merged_pr_is_not_merged_again(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    again = _merge(world, manual=True)
    assert again.results == {"pr_merge_result": "already merged"}
    assert len(world.gh_calls("pr", "merge")) == 1


def test_already_merged_pr_on_the_checked_route_points_to_cleanup(world: World) -> None:
    world.review_poll()
    assert _merge(world).code == 0
    _, resume = _stopped(_merge(world))
    assert f"kaji close cleanup {ISSUE} --pr {PR}" in resume
    assert len(world.gh_calls("pr", "merge")) == 1


# ============================================================
# cleanup
# ============================================================


@pytest.mark.parametrize("bare", [True, False], ids=["bare", "clone"])
def test_cleans_up_and_updates_main(outside_project_tmp_path: Path, bare: bool) -> None:
    world = make_world(
        outside_project_tmp_path, bare=bare, remote="up", default_branch="it's", main_name="m n"
    )
    assert _merge(world, manual=True).code == 0
    result = _cleanup(world)
    assert result.code == 0, result
    assert result.results == {
        "pr_merge_result": "merged",
        "worktree_result": "removed",
        "local_branch_result": "deleted",
        "remote_branch_result": "deleted",
        "pull_result": "updated",
    }
    assert not world.feature.exists()
    assert (world.main / "feature.txt").exists()
    assert world.local_branches() == world.remote_branches() == {"it's"}
    launcher = Path(result.report["next_kaji"])
    assert launcher.parent.parent == world.main / f".kaji-artifacts/{ISSUE}/close-kaji"
    assert launcher.parent.stat().st_mode & 0o777 == 0o700


def test_cleanup_can_be_repeated(world: World) -> None:
    first = _merged_and_cleaned(world)
    again = _cleanup(world)
    assert again.code == 0, again
    assert again.results["worktree_result"] == "already removed"
    assert again.results["local_branch_result"] == "confirmed absent"
    assert again.results["remote_branch_result"] == "confirmed absent"
    assert Path(again.report["next_kaji"]) != first


def _assert_untouched(world: World) -> None:
    assert world.feature.exists()
    assert BRANCH in world.local_branches()
    assert BRANCH in world.remote_branches()
    assert not (world.main / "feature.txt").exists()


def test_cleanup_stops_before_the_merge(world: World) -> None:
    reason, _ = _stopped(_cleanup(world))
    assert "is not merged (state: OPEN)" in reason
    _assert_untouched(world)


def test_cleanup_stops_outside_the_main_checkout(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    _stopped(_cleanup(world, cwd=world.feature))
    _assert_untouched(world)


def test_cleanup_stops_for_a_pr_of_another_branch(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    world.pr(740, headRefName="refactor/999", state="MERGED")
    reason, _ = _stopped(_cleanup(world, pr=740))
    assert "is not from branch" in reason
    _assert_untouched(world)


@pytest.mark.parametrize("noted", [True, False])
def test_reused_branch_is_neither_merged_nor_deleted(world: World, noted: bool) -> None:
    if not noted:
        world.update_issue(body=note(pr=None))
    assert _merge(world, manual=True).code == 0
    world.pr(740, state="OPEN")
    reason, _ = _stopped(_cleanup(world))
    assert "has another open PR: [740]" in reason
    for manual in (True, False):
        reason, _ = _stopped(_merge(world, manual=manual))
        assert "cannot decide which pull request" in reason
    _assert_untouched(world)
    assert len(world.gh_calls("pr", "merge")) == 1


@pytest.mark.parametrize("problem", ["symlink", "switched", "detached"])
def test_cleanup_keeps_a_worktree_of_other_work(world: World, problem: str) -> None:
    assert _merge(world, manual=True).code == 0
    kept = world.feature
    if problem == "symlink":
        git(world.main, "worktree", "move", str(world.feature), str(world.repo.root / "moved"))
        kept = world.repo.root / "other"
        git(world.main, "worktree", "add", "-q", "-b", "feat/999", str(kept))
        world.feature.symlink_to(kept)
    elif problem == "switched":
        git(world.feature, "checkout", "-q", "-b", "feat/999")
    else:
        git(world.feature, "checkout", "-q", "--detach")
    reason, resume = _stopped(_cleanup(world))
    assert f"does not have {BRANCH} checked out" in reason
    assert f"kaji close cleanup {ISSUE} --pr {PR}" in resume
    assert (kept / "README.md").exists()
    assert BRANCH in world.local_branches()
    assert BRANCH in world.remote_branches()
    assert not (world.main / "feature.txt").exists()


@pytest.mark.parametrize("problem", ["dirty", "other-repo", "plain-dir", "stale"])
def test_cleanup_stops_when_the_worktree_is_not_safe_to_remove(world: World, problem: str) -> None:
    assert _merge(world, manual=True).code == 0
    moved = world.repo.root / "moved"
    if problem == "dirty":
        (world.feature / "new.txt").write_text("x", encoding="utf-8")
    else:
        world.feature.rename(moved)
    if problem == "other-repo":
        git(world.repo.root, "clone", "-q", "remote.git", WORKTREE)
    elif problem == "plain-dir":
        world.feature.mkdir()
        (world.feature / "file").write_text("x", encoding="utf-8")
    _, resume = _stopped(_cleanup(world))
    assert f"kaji close cleanup {ISSUE} --pr {PR}" in resume
    assert (world.feature if problem != "stale" else moved).exists()
    assert BRANCH in world.local_branches()
    assert BRANCH in world.remote_branches()
    assert not (world.main / "feature.txt").exists()
    assert not (world.main / ".kaji-artifacts" / ISSUE / "close-kaji").exists()


def test_unmerged_local_branch_is_kept_and_the_rest_continues(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    git(world.feature, "commit", "-q", "--allow-empty", "-m", "not pushed")
    result = _cleanup(world)
    assert result.code == 0, result
    assert result.results["local_branch_result"] == "skipped (not merged)"
    assert result.results["remote_branch_result"] == "deleted"
    assert result.results["pull_result"] == "updated"
    assert BRANCH in world.local_branches()


def test_stale_tracking_ref_does_not_prove_the_merge(world: World) -> None:
    before = git(world.main, "rev-parse", "HEAD")
    assert _merge(world, manual=True).code == 0
    git(world.main, "fetch", "-q", "origin")
    # fetch は成功するが、origin/main は更新されない
    refspec = f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}"
    git(world.main, "config", "remote.origin.fetch", refspec)
    git(world.repo.root / "remote.git", "update-ref", "refs/heads/main", before)
    result = _cleanup(world)
    assert result.code == 0, result
    assert result.results["local_branch_result"] == "skipped (not merged)"
    assert result.results["remote_branch_result"] == "deleted"
    assert BRANCH in world.local_branches()


def test_merged_branch_is_deleted_without_a_tracking_ref(world: World) -> None:
    refspec = f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}"
    git(world.main, "config", "remote.origin.fetch", refspec)
    assert _merge(world, manual=True).code == 0
    result = _cleanup(world)
    assert result.code == 0, result
    assert result.results["local_branch_result"] == "deleted"


def test_refused_remote_deletion_does_not_stop_the_rest(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    git(world.repo.root / "remote.git", "config", "receive.denyDeletes", "true")
    result = _cleanup(world)
    assert result.code == 0, result
    assert result.results["remote_branch_result"] == "delete failed (manual action needed)"
    assert result.results["local_branch_result"] == "deleted"
    assert result.results["pull_result"] == "updated"


def test_branch_already_deleted_on_the_remote(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    git(world.repo.root / "remote.git", "branch", "-D", BRANCH)
    result = _cleanup(world)
    assert result.code == 0, result
    assert result.results["remote_branch_result"] == "confirmed absent"


def test_failed_update_stops_before_any_follow_up_write(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    (world.main / "feature.txt").write_text("in the way", encoding="utf-8")
    writes = world.writes()
    result = _cleanup(world)
    reason, resume = _stopped(result)
    assert "git pull failed" in reason
    assert result.results["pull_result"] == "update failed (manual action needed)"
    assert "next_kaji" not in result.report
    assert world.writes() == writes

    (world.main / "feature.txt").unlink()
    assert f"kaji close cleanup {ISSUE} --pr {PR}" in resume
    done = _cleanup(world)
    assert done.code == 0, done
    assert _finish(world, Path(done.report["next_kaji"])).code == 0
    assert len(world.gh_calls("pr", "merge")) == 1


@pytest.mark.parametrize("via", ["direct", "symlink"])
def test_stops_before_the_update_when_the_copy_would_be_deleted(world: World, via: str) -> None:
    assert _merge(world, manual=True).code == 0
    artifacts = f"tmp/kaji/{ISSUE}/artifacts"
    if via == "symlink":
        world.tmp.mkdir(parents=True)
        (world.main / "linked").symlink_to(world.tmp)
        artifacts = "linked"
    config = world.main / ".kaji/config.toml"
    text = config.read_text(encoding="utf-8")
    config.write_text(text.replace('".kaji-artifacts"', f'"{artifacts}"'), encoding="utf-8")
    reason, _ = _stopped(_cleanup(world))
    assert "cannot keep a copy of kaji" in reason
    assert not (world.main / "feature.txt").exists()


def test_stops_before_the_update_when_the_copy_does_not_start(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _merge(world, manual=True).code == 0
    monkeypatch.setattr(
        "kaji_harness.close_launcher.kaji_command_prefix", lambda import_root: ["false"]
    )
    reason, _ = _stopped(_cleanup(world))
    assert "does not start" in reason
    assert not (world.main / "feature.txt").exists()


def test_unreachable_remote_deletes_no_branch(world: World) -> None:
    assert _merge(world, manual=True).code == 0
    remote = world.repo.root / "remote.git"
    remote.rename(world.repo.root / "away.git")
    result = _cleanup(world)
    _stopped(result)
    assert result.results["local_branch_result"].startswith("skipped (cannot confirm")
    assert result.results["remote_branch_result"] == "delete failed (manual action needed)"
    assert BRANCH in world.local_branches()
    (world.repo.root / "away.git").rename(remote)
    assert _cleanup(world).code == 0
    assert BRANCH not in world.local_branches()


@pytest.mark.parametrize("point", ["worktree", "copy", "update", "close", "label"])
def test_resume_text_continues_from_every_failure_point(
    world: World, point: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """失敗の原因だけを直し、``resume`` に書かれたコマンドをそのまま実行すると、最後まで進む。"""
    assert _merge(world, manual=True).code == 0
    blocker = {
        "worktree": world.feature / "new.txt",
        "update": world.main / "feature.txt",
    }.get(point)
    if blocker is not None:
        blocker.write_text("in the way", encoding="utf-8")
    launcher = None
    if point == "copy":
        with monkeypatch.context() as patched:
            patched.setattr(
                "kaji_harness.close_launcher.kaji_command_prefix", lambda import_root: ["false"]
            )
            failed = _cleanup(world)
    elif point in ("close", "label"):
        launcher = Path(_cleanup(world).report["next_kaji"])
        world.update(fail=["issue close" if point == "close" else "issue edit"])
        failed = _finish(world, launcher)
    else:
        failed = _cleanup(world)
    _, resume = _stopped(failed)

    if blocker is not None:
        blocker.unlink()
    world.update(fail=[])
    match = re.search(
        r"(\S+) (close (?:cleanup|finish|mark-done) .*?)(?: \(do not|\. If|$)", resume
    )
    assert match is not None, resume
    assert match.group(1) == ("kaji" if launcher is None else str(launcher))
    done = world.call(*match.group(2).split(" "), launcher=launcher)
    assert done.code == 0, done
    if launcher is None:
        assert _finish(world, Path(done.report["next_kaji"])).code == 0
    assert (world.issue()["state"], world.issue()["labels"]) == ("CLOSED", ["state:done"])
    assert not world.feature.exists()
    assert (world.main / "feature.txt").read_text(encoding="utf-8") == "feature\n"
    assert len(world.gh_calls("pr", "merge")) == 1


@pytest.mark.parametrize("script_exists", [True, False])
def test_skill_resume_text_continues_a_failed_transfer(world: World, script_exists: bool) -> None:
    """引き継ぎで失敗したとき、SKILL.md の続け方のコマンドだけで最後まで進む。"""
    body = note(extra="\n## 完了条件\n\n### ワークフロー完了後の確認項目\n\n- [ ] 後で\n")
    world.update_issue(body=body)
    world.update_issue("731")
    launcher = _merged_and_cleaned(world)
    world.update(fail=["issue edit"])
    assert world.call("close", "mark-follow-up", "731", launcher=launcher).code == 3
    world.update(fail=[])

    finish, cleanup = transfer_resume_commands()
    if not script_exists:
        shutil.rmtree(launcher.parent)
        again = world.call(*cleanup)
        assert again.code == 0, again
        launcher = Path(again.report["next_kaji"])
    assert world.call("close", "mark-follow-up", "731", launcher=launcher).code == 0
    world.update_issue(body=f"{body}\n{_MARKER}\n")
    done = world.call(*finish, launcher=launcher)
    assert done.code == 0, done
    assert world.issue()["state"] == "CLOSED"
    assert len(world.gh_calls("pr", "merge")) == 1


# ============================================================
# finish
# ============================================================


def test_finish_closes_labels_and_deletes(world: World) -> None:
    launcher = _merged_and_cleaned(world)
    (world.tmp / "0001").mkdir(parents=True)
    result = _finish(world, launcher)
    assert result.code == 0, result
    assert result.results == {
        "pr_merge_result": "merged",
        "close_result": "closed",
        "watch_labels_result": "mark-done done",
        "tmp_cleanup_result": "deleted",
    }
    assert (world.issue()["state"], world.issue()["labels"]) == ("CLOSED", ["state:done"])
    assert not world.tmp.exists()
    again = _finish(world, launcher)
    assert again.code == 0, again
    assert again.results["tmp_cleanup_result"] == "nothing to delete"
    assert len(world.gh_calls("issue", "close")) == 1


def test_finish_keeps_the_running_attempt_dir(world: World) -> None:
    launcher = _merged_and_cleaned(world)
    attempt = world.tmp / "0002"
    attempt.mkdir(parents=True)
    result = _finish(world, launcher, KAJI_TMP_DIR=str(attempt))
    assert result.results["tmp_cleanup_result"].startswith("deleted (kept the running attempt dir")
    assert attempt.is_dir()


@pytest.mark.parametrize("command", ["finish", "mark-done", "mark-follow-up"])
def test_later_commands_need_the_launcher(world: World, command: str) -> None:
    extra = ["--pr", str(PR), "--manual", "--follow-up", "none"] if command == "finish" else []
    result = world.call("close", command, ISSUE, *extra)
    assert (result.code, result.stdout) == (2, "")
    assert "next_kaji" in result.stderr
    assert world.gh_calls() == []


def test_finish_stops_when_items_were_not_transferred(world: World) -> None:
    body = note(extra="\n## 完了条件\n\n### ワークフロー完了後の確認項目\n\n- [ ] 後で\n")
    world.update_issue(body=body)
    launcher = _merged_and_cleaned(world)
    for follow_up in ("none", "731"):
        _, resume = _stopped(_finish(world, launcher, follow_up))
        assert f"{launcher} close finish {ISSUE} --pr {PR} --manual" in resume
    assert world.issue()["state"] == "OPEN"
    world.update_issue(body=f"{body}\n{_MARKER}\n")
    assert _finish(world, launcher, "731").code == 0
    assert world.issue()["state"] == "CLOSED"


def test_finish_stops_when_the_pr_is_not_merged(world: World) -> None:
    launcher = _merged_and_cleaned(world)
    world.pr(state="OPEN")
    _stopped(_finish(world, launcher))
    assert world.issue()["state"] == "OPEN"


def test_failed_close_stops_and_can_be_resumed(world: World) -> None:
    launcher = _merged_and_cleaned(world)
    world.tmp.mkdir(parents=True)
    world.update(fail=["issue close"])
    result = _finish(world, launcher)
    _stopped(result)
    assert result.results["close_result"] == "close failed (manual action needed)"
    assert world.issue()["labels"] == ["state:running"]
    assert world.tmp.exists()
    world.update(fail=[])
    assert _finish(world, launcher).code == 0


@pytest.mark.parametrize("code", [2, 3])
def test_failed_label_keeps_the_temp_dir_and_names_the_rerun(world: World, code: int) -> None:
    launcher = _merged_and_cleaned(world)
    world.tmp.mkdir(parents=True)
    labels = world.state["labels"]
    if code == 2:
        world.update(labels=[])
    else:
        world.update(fail=["issue edit"])
    result = _finish(world, launcher)
    _, resume = _stopped(result)
    assert result.report["mark_done_exit_code"] == code
    assert result.results["close_result"] == "closed"
    assert result.results["watch_labels_result"] == "failed (rerun needed)"
    assert "tmp_cleanup_result" not in result.results
    assert world.tmp.exists()
    command = f"{launcher} close mark-done {ISSUE}"
    assert resume.endswith(command)

    world.update(labels=labels, fail=[])
    before = world.writes()
    again = world.call(*command.split(" ")[1:], launcher=launcher)
    assert (again.code, again.stdout) == (0, f"watch labels: mark-done #{ISSUE}\n")
    assert set(world.writes()[len(before) :]) == {"issue edit"}
    assert world.issue()["labels"] == ["state:done"]


def test_second_checkout_after_cleanup_only_skips_the_temp_dir(world: World) -> None:
    launcher = _merged_and_cleaned(world)
    world.tmp.mkdir(parents=True)
    git(world.main, "worktree", "add", "-q", "-f", str(world.repo.root / "second"), "main")
    result = _finish(world, launcher)
    assert result.code == 0, result
    assert result.results["tmp_cleanup_result"].startswith("skipped (")
    assert world.issue()["state"] == "CLOSED"
    assert world.tmp.exists()


@pytest.mark.parametrize("after", [True, False], ids=["added", "removed"])
def test_labels_follow_the_updated_config(outside_project_tmp_path: Path, after: bool) -> None:
    config = CONFIG.format(default_branch="main", remote="origin") + (
        "\n[watch]\n" if after else ""
    )
    world = make_world(
        outside_project_tmp_path,
        watch=not after,
        feature_files={".kaji/config.toml": config},
    )
    launcher = _merged_and_cleaned(world)
    world.update_issue("731")
    follow_up = world.call("close", "mark-follow-up", "731", launcher=launcher)
    result = _finish(world, launcher)
    assert (follow_up.code, result.code) == (0, 0)
    if after:
        assert follow_up.stdout == "watch labels: mark-follow-up #731\n"
        assert world.issue("731")["labels"] == ["state:needs-maintainer"]
        assert result.results["watch_labels_result"] == "mark-done done"
    else:
        assert follow_up.stdout == "watch labels: skipped (no [watch])\n"
        assert world.issue("731")["labels"] == []
        assert result.results["watch_labels_result"] == "skipped"
        assert world.issue()["labels"] == ["state:running"]


@pytest.mark.parametrize(
    "change", [{"number": str(PR)}, {"state": "DRAFT"}, {"headRefOid": "abc"}, {"url": None}]
)
def test_unexpected_pr_response_stops(world: World, change: dict[str, object]) -> None:
    world.update(prs=[{**world.pr(), **change}])
    _stopped(_merge(world, manual=True))
    assert world.writes() == []


# ============================================================
# 引数と設定の誤り
# ============================================================


@pytest.mark.parametrize(
    "call",
    [
        lambda w: w.call("close", "merge", "../x", "--manual"),
        lambda w: w.call("close", "merge", ISSUE, "--current-verdict-path", "/x/verdict.yaml"),
        lambda w: w.call("close", "merge", ISSUE, "--manual", cwd=w.repo.root),
    ],
    ids=["issue-id", "verdict-path", "no-config"],
)
def test_invalid_input_exits_2_without_json(world: World, call: Callable[[World], Result]) -> None:
    result = call(world)
    assert (result.code, result.stdout) == (2, "")
    assert result.stderr
    assert world.gh_calls() == []
