"""``kaji issue prepare-pr`` を、実際の git repository と偽の provider で検証する（Issue #800）。"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pytest

from kaji_harness.commands.issue_prepare_pr import handle_issue_prepare_pr
from kaji_harness.completion_criteria import read_criteria
from kaji_harness.config import KajiConfig
from kaji_harness.providers import Comment, Issue, IssueProvider
from kaji_harness.providers.github import GitHubProviderError

pytestmark = pytest.mark.medium

_BRANCH = "feat/12"
_REF = f"refs/heads/{_BRANCH}"
_DESIGN = "draft/design/issue-12-feature.md"
_NOTE = "> [!NOTE]\n> **Worktree**: `../kaji-feat-12`\n> **Branch**: `feat/12`\n"
_REST = """
## 完了条件

- [ ] 条件

### ワークフロー完了後の確認項目

- [ ] 後で確かめる
"""
_BODY = _NOTE + _REST
_AFTER = _NOTE + f"> **Design**: `{_DESIGN}`\n" + _REST.replace("- [ ] 条件", "- [x] 条件")
_CONFIG = """[paths]
artifacts_dir = ".kaji-artifacts"
skill_dir = ".claude/skills"
{design_dir}
[execution]
default_timeout = 1800

[provider]
type = "github"

[provider.github]
repo = "o/r"
"""
_ERROR = GitHubProviderError("HTTP 502")


def _git(directory: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _commit(worktree: Path, path: str, text: str = "x\n") -> str:
    target = worktree / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    _git(worktree, "add", "-A")
    _git(worktree, "commit", "-q", "-m", path)
    return _git(worktree, "rev-parse", "HEAD")


@dataclass
class _Provider:
    """Issue の本文を持つ偽の provider。``edit`` で、更新のときの動きを差し替える。"""

    body: str = _BODY
    comments: list[str] = field(default_factory=list)
    edits: list[str] = field(default_factory=list)
    edit: Callable[[str], None] | None = None
    fail_comments: bool = False
    failing_views: set[int] = field(default_factory=set)
    views: int = 0

    def view_issue(self, issue_id: str) -> Issue:
        self.views += 1
        if self.views in self.failing_views:
            raise _ERROR
        return Issue(id=issue_id, title="t", body=self.body, state="open")

    def edit_issue(self, issue_id: str, *, body: str) -> Issue:
        self.edits.append(body)
        if self.edit is None:
            self.body = body
        else:
            self.edit(body)
        return Issue(id=issue_id, title="t", body=self.body, state="open")

    def list_issue_comments_strict(self, issue_id: str) -> list[Comment]:
        if self.fail_comments:
            raise _ERROR
        return [Comment(author="a", body=body, created_at="t") for body in self.comments]


@dataclass
class _Case:
    worktree: Path
    remote: Path
    config: KajiConfig
    provider: _Provider
    head: str
    capsys: pytest.CaptureFixture[str]

    def pass_review(self, head: str | None = None, body: str = _BODY) -> None:
        """``review-code`` が、今の版と条件を合格にした記録を残す。"""
        self.provider.comments.append(
            f"<!-- kaji-verdict: step=review-code status=PASS "
            f"criteria={read_criteria(body).digest} head={head or self.head} -->\n合格"
        )

    def run(self) -> tuple[int, dict[str, Any], str]:
        rc = handle_issue_prepare_pr(
            self.config,
            cast(IssueProvider, self.provider),
            ["12", "--commit", "--worktree", str(self.worktree)],
        )
        out, err = self.capsys.readouterr()
        assert out.count("\n") == 1
        return rc, json.loads(out), err

    def remote_head(self) -> str | None:
        return _git(self.remote, "for-each-ref", "--format=%(objectname)", _REF) or None

    def assert_blocked(self, message: str) -> None:
        body, remote = self.provider.body, self.remote_head()
        rc, result, err = self.run()
        assert (rc, result["result"]) == (3, "blocked"), err
        assert message in err
        assert "Next:" in err
        assert self.provider.edits == []
        assert (self.provider.body, self.remote_head()) == (body, remote)


def _make_case(tmp_path: Path, capsys: pytest.CaptureFixture[str], design_dir: str = "") -> _Case:
    remote, worktree = tmp_path / "remote.git", tmp_path / "kaji-feat-12"
    _git(tmp_path, "init", "-q", "--bare", "--initial-branch=main", str(remote))
    _git(tmp_path, "init", "-q", f"--initial-branch={_BRANCH}", str(worktree))
    _git(worktree, "remote", "add", "origin", str(remote))
    setting = f'design_dir = "{design_dir}"\n' if design_dir else ""
    _commit(worktree, ".kaji/config.toml", _CONFIG.format(design_dir=setting))
    head = _commit(worktree, f"{design_dir or 'draft/design'}/issue-12-feature.md")
    config = KajiConfig.discover(start_dir=worktree)
    return _Case(worktree, remote, config, _Provider(), head, capsys)


@pytest.fixture
def case(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> _Case:
    return _make_case(tmp_path, capsys)


# ============================================================
# 成功
# ============================================================


def test_updates_the_body_and_pushes_the_passed_version(case: _Case) -> None:
    case.pass_review()
    expected = {"issue": "12", "head": case.head, "branch": _BRANCH}
    assert case.run() == (0, {**expected, "result": "updated"}, "")
    assert case.provider.body == _AFTER
    assert case.remote_head() == case.head
    assert (
        _git(case.worktree, "rev-parse", "--abbrev-ref", "HEAD@{upstream}") == f"origin/{_BRANCH}"
    )

    assert case.run() == (0, {**expected, "result": "unchanged"}, "")
    assert case.provider.edits == [_AFTER]
    assert case.remote_head() == case.head


def test_criteria_come_from_the_review_when_the_verification_passed(case: _Case) -> None:
    case.provider.comments = [
        "<!-- kaji-verdict: step=review-code status=RETRY "
        f"criteria={read_criteria(_BODY).digest} -->",
        f"<!-- kaji-verdict: step=verify-code status=PASS head={case.head} -->",
    ]
    assert case.run()[1]["result"] == "updated"


def test_an_issue_without_boxes_is_not_stopped(case: _Case) -> None:
    case.provider.body = _NOTE + "\n## 概要\n\n自由記述\n"
    case.pass_review(body=case.provider.body)
    assert case.run()[:2] == (
        0,
        {"issue": "12", "result": "updated", "head": case.head, "branch": _BRANCH},
    )
    assert case.provider.body == (
        _NOTE + f"> **Design**: `{_DESIGN}`\n" + "\n## 概要\n\n自由記述\n"
    )


def test_the_configured_design_dir_is_used(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    case = _make_case(tmp_path, capsys, design_dir="docs/designs")
    case.pass_review()
    assert case.run()[0] == 0
    assert "> **Design**: `docs/designs/issue-12-feature.md`\n" in case.provider.body


def test_only_the_design_documents_of_the_issue_are_listed_in_order(case: _Case) -> None:
    for name in ("issue-12-a.md", "issue-123-b.md", "issue-12-c.txt", "old/issue-12-d.md"):
        case.head = _commit(case.worktree, f"draft/design/{name}")
    case.pass_review()
    assert case.run()[0] == 0
    line = f"> **Design**: `draft/design/issue-12-a.md`, `{_DESIGN}`\n"
    assert line in case.provider.body


# ============================================================
# 確かめられないときは、本文も remote も変えない
# ============================================================


def test_blocked_without_a_review(case: _Case) -> None:
    case.assert_blocked("--from review-code")


def test_blocked_when_the_latest_review_did_not_pass(case: _Case) -> None:
    case.pass_review()
    case.provider.comments.append("<!-- kaji-verdict: step=verify-code status=RETRY -->")
    case.assert_blocked("--from review-code")


@pytest.mark.parametrize(
    "comment",
    [
        "<!-- kaji-verdict: step=review-code status=PASS -->",
        "<!-- kaji-verdict: step=review-code status=PASS head=abc -->",
        "<!-- kaji-verdict: step=review-code status=PASS head=abc --> 例",
    ],
)
def test_blocked_when_the_record_is_incomplete(case: _Case, comment: str) -> None:
    case.pass_review()
    case.provider.comments.append(comment)
    case.assert_blocked("--from review-code")


def test_blocked_when_a_commit_was_added_after_the_review(case: _Case) -> None:
    case.pass_review()
    added = _commit(case.worktree, "src/late.py")
    case.assert_blocked(added)


@pytest.mark.parametrize("path", [_DESIGN, "untracked.txt"])
def test_blocked_with_uncommitted_changes(case: _Case, path: str) -> None:
    case.pass_review()
    (case.worktree / path).write_text("changed\n", encoding="utf-8")
    case.assert_blocked(path)


@pytest.mark.parametrize(
    "body",
    [
        _BODY.replace("- [ ] 条件\n", "- [ ] 条件\n- [ ] 後から足した条件\n"),
        _BODY.replace("- [ ] 条件\n", "- [ ] 条件 \n"),
    ],
)
def test_blocked_when_the_criteria_changed_after_the_review(case: _Case, body: str) -> None:
    case.pass_review()
    case.provider.body = body
    case.assert_blocked("--from review-code")


def test_blocked_when_the_criteria_cannot_be_read(case: _Case) -> None:
    case.pass_review()
    case.provider.body = _BODY.replace("## 完了条件", "## 受け入れ基準")
    case.assert_blocked("Rename the heading")


def test_blocked_without_a_committed_design_document(case: _Case) -> None:
    _git(case.worktree, "rm", "-q", _DESIGN)
    case.head = _commit(case.worktree, "src/a.py")
    case.pass_review()
    case.assert_blocked("draft/design/issue-12-*.md")


@pytest.mark.parametrize(
    ("note", "message"),
    [
        ("", "Worktree lines"),
        (_NOTE.replace("feat/12", "feat/13"), "feat/13"),
        (_NOTE + "> **Design**: `a.md`\n> **Design**: `b.md`\n", "2 Design lines"),
    ],
)
def test_blocked_when_the_note_is_not_usable(case: _Case, note: str, message: str) -> None:
    case.pass_review()
    case.provider.body = note + _REST
    case.assert_blocked(message)


def test_blocked_when_the_comments_cannot_be_read(case: _Case) -> None:
    case.pass_review()
    case.provider.fail_comments = True
    case.assert_blocked("HTTP 502")


def test_blocked_when_the_body_cannot_be_read(case: _Case) -> None:
    case.pass_review()
    case.provider.failing_views = {1}
    case.assert_blocked("HTTP 502")


def test_blocked_when_git_fails(case: _Case, tmp_path: Path) -> None:
    case.pass_review()
    case.worktree = tmp_path / "missing"
    case.assert_blocked("git")


# ============================================================
# 経路が混在する履歴
# ============================================================


@pytest.mark.parametrize("step", ["review-change", "final-check"])
@pytest.mark.parametrize("moved", [False, True])
def test_a_pass_of_another_route_is_not_a_review(case: _Case, step: str, moved: bool) -> None:
    case.provider.comments = [f"<!-- kaji-verdict: step={step} status=PASS -->\n{case.head}"]
    if moved:
        _commit(case.worktree, "src/late.py")
    case.assert_blocked("--from review-code")


def test_an_old_review_is_not_used_after_another_route(case: _Case) -> None:
    case.pass_review()
    _commit(case.worktree, "src/late.py")
    case.provider.comments.append("<!-- kaji-verdict: step=final-check status=PASS -->")
    case.assert_blocked("--from review-code")


# ============================================================
# 本文の更新の失敗
# ============================================================


def _fail_before(_body: str) -> None:
    raise _ERROR


def test_not_updated(case: _Case) -> None:
    case.pass_review()
    case.provider.edit = _fail_before
    rc, result, err = case.run()
    assert (rc, result["result"]) == (3, "not_updated")
    assert "HTTP 502" in err
    assert case.provider.body == _BODY
    assert case.remote_head() is None


def test_an_update_whose_response_failed_is_updated(case: _Case) -> None:
    def store_then_fail(body: str) -> None:
        case.provider.body = body
        raise _ERROR

    case.pass_review()
    case.provider.edit = store_then_fail
    assert case.run()[1]["result"] == "updated"
    assert case.remote_head() == case.head


def test_unconfirmed(case: _Case) -> None:
    case.pass_review()
    case.provider.edit = _fail_before
    case.provider.failing_views = {2}
    rc, result, _ = case.run()
    assert (rc, result["result"]) == (3, "unconfirmed")
    assert case.remote_head() is None


# ============================================================
# 版の移動
# ============================================================


def test_a_commit_made_during_the_update_is_not_pushed(case: _Case) -> None:
    def store_and_commit(body: str) -> None:
        case.provider.body = body
        _commit(case.worktree, "src/late.py")

    case.pass_review()
    case.provider.edit = store_and_commit
    rc, result, _ = case.run()
    assert (rc, result["result"], result["head"]) == (0, "updated", case.head)
    assert case.remote_head() == case.head
    assert _git(case.worktree, "rev-parse", "HEAD") != case.head


def test_not_pushed_when_the_remote_is_ahead(case: _Case) -> None:
    ahead = _commit(case.worktree, "src/ahead.py")
    _git(case.worktree, "push", "-q", "origin", f"{ahead}:{_REF}")
    _git(case.worktree, "reset", "-q", "--hard", case.head)
    case.pass_review()
    rc, result, err = case.run()
    assert (rc, result["result"]) == (3, "not_pushed")
    assert "Next:" in err
    assert case.provider.body == _AFTER
    assert case.remote_head() == ahead


def test_not_pushed_when_the_remote_moves_right_after_the_push(case: _Case) -> None:
    other = _commit(case.worktree, "src/other.py")
    _git(case.worktree, "push", "-q", "origin", f"{other}:refs/heads/other")
    _git(case.worktree, "reset", "-q", "--hard", case.head)
    hook = case.remote / "hooks" / "post-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ngit update-ref {_REF} {other}\n", encoding="utf-8")
    hook.chmod(0o755)
    case.pass_review()
    rc, result, err = case.run()
    assert (rc, result["result"]) == (3, "not_pushed")
    assert other in err


# ============================================================
# 引数
# ============================================================


@pytest.mark.parametrize("args", [["12"], ["--worktree", "w"], ["a/b", "--worktree", "w"]])
def test_invalid_arguments_print_no_json(case: _Case, args: list[str]) -> None:
    try:
        rc: object = handle_issue_prepare_pr(case.config, cast(IssueProvider, case.provider), args)
    except SystemExit as exc:  # argparse usage error
        rc = exc.code
    assert rc == 2
    assert case.capsys.readouterr().out == ""
    assert case.provider.views == 0
