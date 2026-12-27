"""``kaji issue create-pr`` を、実際の git repository と偽の provider で検証する（Issue #800 / #815）。

``_SCENARIOS`` に、``result`` のすべての値と、それぞれの原因を並べる。``kaji-i-pr`` の結果の表と、push の後の
確認を省く一覧も、これと照合する。
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast, get_args

import pytest

from kaji_harness.commands.issue_create_pr import CreatePrResult, handle_issue_create_pr
from kaji_harness.completion_criteria import read_criteria
from kaji_harness.config import KajiConfig
from kaji_harness.providers import Comment, Issue, IssueProvider, PullRequest
from kaji_harness.providers.github import GitHubProviderError
from tests.skill_blocks import extract_shell_blocks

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
_PR_LINE = "> **PR**: gh:42\n"
_DONE = _AFTER.replace("`feat/12`\n", "`feat/12`\n" + _PR_LINE)
_URL = "https://github.com/o/r/pull/42"
_PR_BODY = "## 概要\n\n要約\n\nCloses #12\n\n## テスト\n\n- 確かめた\n"
_SKILL = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "kaji-i-pr" / "SKILL.md"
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
{github}"""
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
    """Issue の本文と PR を持つ偽の provider。

    ``on_edit`` は、N 回目の更新の動きを差し替える。``on_create`` は、PR を作るときに呼ばれる。
    """

    body: str = _BODY
    comments: list[str] = field(default_factory=list)
    edits: list[str] = field(default_factory=list)
    on_edit: dict[int, Callable[[str], None]] = field(default_factory=dict)
    on_create: Callable[[], None] | None = None
    created: list[dict[str, Any]] = field(default_factory=list)
    pr_head: str | None = None
    fail_comments: bool = False
    failing_views: set[int] = field(default_factory=set)
    views: int = 0

    def create_pull_request(self, **options: Any) -> str:
        if self.on_create is not None:
            self.on_create()
        self.created.append(options)
        return _URL

    def view_pull_request(self, number: int) -> PullRequest:
        if self.pr_head is None:
            raise _ERROR
        assert self.created, "the PR is read before it is created"
        return PullRequest(number, _URL, "OPEN", _BRANCH, self.pr_head, False)

    def view_issue(self, issue_id: str) -> Issue:
        self.views += 1
        if self.views in self.failing_views:
            raise _ERROR
        return Issue(id=issue_id, title="t", body=self.body, state="open")

    def edit_issue(self, issue_id: str, *, body: str) -> Issue:
        self.edits.append(body)
        edit = self.on_edit.get(len(self.edits))
        if edit is None:
            self.body = body
        else:
            edit(body)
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

    def run(self, *options: str, body: str = _PR_BODY) -> tuple[int, dict[str, Any], str]:
        body_file = self.worktree.parent / "pr-body.md"
        body_file.write_text(body, encoding="utf-8")
        rc = handle_issue_create_pr(
            self.config,
            cast(IssueProvider, self.provider),
            [
                *("12", "--worktree", str(self.worktree), "--title", "feat: t (#12)"),
                *("--body-file", str(body_file), *options),
            ],
        )
        out, err = self.capsys.readouterr()
        assert out.count("\n") == 1
        return rc, json.loads(out), err

    def run_traced(self, monkeypatch: pytest.MonkeyPatch, *options: str, body: str) -> bool:
        """実行し、``git push`` を試したかを返す。"""
        trace = self.worktree.parent / "trace"
        with monkeypatch.context() as patched:
            patched.setenv("GIT_TRACE", str(trace))
            self.run(*options, body=body)
        text = trace.read_text(encoding="utf-8") if trace.exists() else ""
        return re.search(r"built-in: git push\b", text) is not None

    def after_push(self, *commands: str) -> None:
        """push を受けた直後の remote で、``commands`` を実行する。"""
        hook = self.remote / "hooks" / "post-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("\n".join(["#!/bin/sh", *commands, ""]), encoding="utf-8")
        hook.chmod(0o755)

    def remote_head(self) -> str | None:
        return _git(self.remote, "for-each-ref", "--format=%(objectname)", _REF) or None

    def assert_blocked(self, message: str) -> None:
        body, remote = self.provider.body, self.remote_head()
        rc, result, err = self.run()
        assert (rc, result["result"]) == (3, "blocked"), err
        assert message in err
        assert "Next:" in err
        assert self.provider.edits == []
        assert self.provider.created == []
        assert (self.provider.body, self.remote_head()) == (body, remote)


def _make_case(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    design_dir: str = "",
    github: str = "",
    remote_name: str = "origin",
) -> _Case:
    remote, worktree = tmp_path / "remote.git", tmp_path / "kaji-feat-12"
    _git(tmp_path, "init", "-q", "--bare", "--initial-branch=main", str(remote))
    _git(tmp_path, "init", "-q", f"--initial-branch={_BRANCH}", str(worktree))
    _git(worktree, "remote", "add", remote_name, str(remote))
    setting = f'design_dir = "{design_dir}"\n' if design_dir else ""
    _commit(worktree, ".kaji/config.toml", _CONFIG.format(design_dir=setting, github=github))
    head = _commit(worktree, f"{design_dir or 'draft/design'}/issue-12-feature.md")
    config = KajiConfig.discover(start_dir=worktree)
    return _Case(worktree, remote, config, _Provider(pr_head=head), head, capsys)


@pytest.fixture
def case(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> _Case:
    return _make_case(tmp_path, capsys)


# ============================================================
# 成功
# ============================================================


def test_creates_the_pr_at_the_passed_version(case: _Case) -> None:
    case.pass_review()

    def remote_is_confirmed() -> None:
        assert case.remote_head() == case.head
        assert case.provider.body == _AFTER

    case.provider.on_create = remote_is_confirmed
    assert case.run() == (
        0,
        {
            "issue": "12",
            "result": "created",
            "done": ["criteria", "push", "pr", "pr_line"],
            "head": case.head,
            "branch": _BRANCH,
            "pr": "gh:42",
            "url": _URL,
        },
        "",
    )
    assert case.provider.created == [
        {
            "worktree": case.worktree,
            "title": "feat: t (#12)",
            "body": _PR_BODY,
            "base": "main",
            "head": _BRANCH,
        }
    ]
    assert case.provider.body == _DONE
    assert (
        _git(case.worktree, "rev-parse", "--abbrev-ref", "HEAD@{upstream}") == f"origin/{_BRANCH}"
    )


def test_other_routes_do_not_need_a_record(case: _Case) -> None:
    """合格の記録、完了条件、作った PR の版を読まない。``gh`` に ``--head`` を渡さない。"""
    case.provider.fail_comments = True
    case.provider.pr_head = None
    late = _commit(case.worktree, "src/late.py")
    rc, result, err = case.run("--no-code-review")
    assert (rc, err) == (0, "")
    assert result == {
        "issue": "12",
        "result": "created",
        "done": ["push", "pr", "pr_line"],
        "head": late,
        "branch": _BRANCH,
        "pr": "gh:42",
        "url": _URL,
    }
    assert [options["head"] for options in case.provider.created] == [None]
    assert case.provider.body == _BODY.replace("`feat/12`\n", "`feat/12`\n" + _PR_LINE)
    assert case.remote_head() == late
    assert (
        _git(case.worktree, "rev-parse", "--abbrev-ref", "HEAD@{upstream}") == f"origin/{_BRANCH}"
    )


@pytest.mark.parametrize("route", [[], ["--no-code-review"]])
def test_the_configured_remote_and_the_given_base_are_used(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], route: list[str]
) -> None:
    case = _make_case(
        tmp_path,
        capsys,
        github='git_remote = "upstream"\ndefault_branch = "trunk"\n',
        remote_name="upstream",
    )
    case.pass_review()
    assert case.run(*route, "--base", "develop")[0] == 0
    assert case.remote_head() == case.head
    assert [options["base"] for options in case.provider.created] == ["develop"]


def test_criteria_come_from_the_review_when_the_verification_passed(case: _Case) -> None:
    case.provider.comments = [
        "<!-- kaji-verdict: step=review-code status=RETRY "
        f"criteria={read_criteria(_BODY).digest} -->",
        f"<!-- kaji-verdict: step=verify-code status=PASS head={case.head} -->",
    ]
    assert case.run()[1]["result"] == "created"


def test_an_issue_without_boxes_is_not_stopped(case: _Case) -> None:
    case.provider.body = _NOTE + "\n## 概要\n\n自由記述\n"
    case.pass_review(body=case.provider.body)
    assert case.run()[1]["result"] == "created"
    assert case.provider.body == (
        _NOTE + _PR_LINE + f"> **Design**: `{_DESIGN}`\n" + "\n## 概要\n\n自由記述\n"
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
        case.head = case.provider.pr_head = _commit(case.worktree, f"draft/design/{name}")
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
# すべての結果
# ============================================================


def _fail(_body: str = "") -> None:
    raise _ERROR


def _prepare(**changes: Any) -> Callable[[_Case], None]:
    """偽の provider の属性を変える準備を返す。"""

    def apply(case: _Case) -> None:
        for name, value in changes.items():
            setattr(case.provider, name, value)

    return apply


def _put_another_commit_on_the_remote(case: _Case, ref: str = _REF) -> None:
    other = _commit(case.worktree, "src/other.py")
    _git(case.worktree, "push", "-q", "origin", f"{other}:{ref}")
    _git(case.worktree, "reset", "-q", "--hard", case.head)


def _move_the_remote_after_the_push(case: _Case) -> None:
    _put_another_commit_on_the_remote(case, "refs/heads/other")
    case.after_push(f"git update-ref {_REF} refs/heads/other")


@dataclass(frozen=True)
class _Scenario:
    """1 つの原因と、期待する結果。

    Attributes:
        next_action: ``Next:`` に含まれる語。
        body: 終わった後の Issue 本文。
        review: レビュー経路か。
    """

    name: str
    result: str
    done: str
    next_action: tuple[str, ...]
    body: str
    prepare: Callable[[_Case], None] = lambda case: None
    review: bool = True
    pr_body: str = _PR_BODY


_DOCS_DONE = _BODY.replace("`feat/12`\n", "`feat/12`\n" + _PR_LINE)
_FIND_PR = (f"kaji pr list --head {_BRANCH} --state open", "gh auth status")
_REVIEW_AGAIN = ("--from review-code",)
_PR_STEP = ("--from pr",)
_CLOSE_PR = (f"close {_URL}", "--from review-code")
_SET_NOTE = ("kaji issue set-pr-note 12 --pr gh:42",)
_CHECK_BODY = ("kaji issue view 12", "edit history", "--from review-poll")
_ALL = "criteria push pr pr_line"
_SCENARIOS = [
    _Scenario("created", "created", _ALL, (), _DONE),
    _Scenario(
        "another-issue-would-be-closed",
        "invalid_pr_body",
        "",
        ("Fixes #<N>",),
        _BODY,
        pr_body=_PR_BODY + "Fixes #13\n",
    ),
    _Scenario(
        "no-review",
        "blocked",
        "",
        _REVIEW_AGAIN,
        _BODY,
        lambda case: case.provider.comments.clear(),
    ),
    _Scenario(
        "edit-failed",
        "issue_not_updated",
        "",
        ("run the same command again",),
        _BODY,
        _prepare(on_edit={1: _fail}),
    ),
    _Scenario(
        "edit-unknown",
        "issue_unconfirmed",
        "",
        ("check the Issue body",),
        _BODY,
        _prepare(on_edit={1: _fail}, failing_views={2}),
    ),
    _Scenario(
        "push-rejected",
        "not_pushed",
        "criteria",
        ("--from review-code", "--from pr"),
        _AFTER,
        _put_another_commit_on_the_remote,
    ),
    _Scenario(
        "upstream-not-set",
        "not_pushed",
        "criteria push",
        _PR_STEP,
        _AFTER,
        lambda case: (case.worktree / ".git" / "config.lock").touch(),
    ),
    _Scenario(
        "remote-at-another-version",
        "not_pushed",
        "criteria push",
        _REVIEW_AGAIN,
        _AFTER,
        _move_the_remote_after_the_push,
    ),
    _Scenario(
        "remote-branch-missing",
        "not_pushed",
        "criteria push",
        _REVIEW_AGAIN,
        _AFTER,
        lambda case: case.after_push(f"git update-ref -d {_REF}"),
    ),
    _Scenario(
        "only-the-end-of-the-ref-matches",
        "not_pushed",
        "criteria push",
        _REVIEW_AGAIN,
        _AFTER,
        lambda case: case.after_push(
            f"git update-ref refs/heads/example/{_REF} {_REF}", f"git update-ref -d {_REF}"
        ),
    ),
    _Scenario(
        "remote-unreadable",
        "not_pushed",
        "criteria push",
        _PR_STEP,
        _AFTER,
        lambda case: case.after_push("mv HEAD HEAD.bak"),
    ),
    _Scenario(
        "create-failed",
        "create_failed",
        "criteria push",
        _FIND_PR,
        _AFTER,
        _prepare(on_create=_fail),
    ),
    _Scenario(
        "pr-at-another-version",
        "created_version_unconfirmed",
        "criteria push pr",
        _CLOSE_PR,
        _AFTER,
        _prepare(pr_head="b" * 40),
    ),
    _Scenario(
        "pr-version-unreadable",
        "created_version_unconfirmed",
        "criteria push pr",
        _CLOSE_PR,
        _AFTER,
        _prepare(pr_head=None),
    ),
    _Scenario(
        "pr-line-not-written",
        "created_issue_not_updated",
        "criteria push pr",
        _SET_NOTE,
        _AFTER,
        _prepare(on_edit={2: _fail}),
    ),
    _Scenario(
        "body-unreadable-after-the-pr",
        "created_issue_not_updated",
        "criteria push pr",
        _SET_NOTE,
        _AFTER,
        _prepare(failing_views={2}),
    ),
    _Scenario(
        "pr-line-unknown",
        "created_issue_unconfirmed",
        "criteria push pr",
        _CHECK_BODY,
        _AFTER,
        _prepare(on_edit={2: _fail}, failing_views={3}),
    ),
    _Scenario("docs-created", "created", "push pr pr_line", (), _DOCS_DONE, review=False),
    _Scenario(
        "docs-another-issue-would-be-closed",
        "invalid_pr_body",
        "",
        ("Fixes #<N>",),
        _BODY,
        review=False,
        pr_body=_PR_BODY + "Fixes #13\n",
    ),
    _Scenario(
        "docs-detached-head",
        "blocked",
        "",
        ("check out the branch",),
        _BODY,
        lambda case: _git(case.worktree, "checkout", "-q", "--detach") and None,
        review=False,
    ),
    _Scenario(
        "docs-push-rejected",
        "not_pushed",
        "",
        _PR_STEP,
        _BODY,
        _put_another_commit_on_the_remote,
        review=False,
    ),
    _Scenario(
        "docs-create-failed",
        "create_failed",
        "push",
        _FIND_PR,
        _BODY,
        _prepare(on_create=_fail),
        review=False,
    ),
    _Scenario(
        "docs-pr-line-not-written",
        "created_issue_not_updated",
        "push pr",
        _SET_NOTE,
        _BODY,
        _prepare(on_edit={1: _fail}),
        review=False,
    ),
    _Scenario(
        "docs-pr-line-unknown",
        "created_issue_unconfirmed",
        "push pr",
        _CHECK_BODY,
        _BODY,
        _prepare(on_edit={1: _fail}, failing_views={2}),
        review=False,
    ),
]


@pytest.mark.parametrize("scenario", _SCENARIOS, ids=lambda scenario: scenario.name)
def test_every_result(case: _Case, scenario: _Scenario) -> None:
    case.pass_review()
    scenario.prepare(case)
    remote = case.remote_head()
    rc, result, err = case.run(
        *([] if scenario.review else ["--no-code-review"]), body=scenario.pr_body
    )
    done = scenario.done.split()
    assert (result["result"], result["done"]) == (scenario.result, done), err
    assert rc == (0 if scenario.result == "created" else 3)
    assert case.provider.body == scenario.body
    assert len(case.provider.created) == ("pr" in done)
    assert (result["pr"], result["url"]) == (("gh:42", _URL) if "pr" in done else (None, None))
    if "push" not in done:
        assert case.remote_head() == remote
    if scenario.result == "created":
        assert err == ""
        return
    reason, _, next_action = err.partition("\nNext: ")
    assert reason.startswith("Error: ")
    for text in scenario.next_action:
        assert text in next_action
    if scenario.result == "created_version_unconfirmed":
        assert _URL in reason and case.head in reason
        assert (case.provider.pr_head or "HTTP 502") in reason


def test_the_scenarios_cover_every_result() -> None:
    assert {scenario.result for scenario in _SCENARIOS} == set(get_args(CreatePrResult))


def test_a_stop_is_finished_by_the_same_command(case: _Case) -> None:
    case.pass_review()
    case.provider.on_edit = {1: _fail}
    case.provider.on_create = _fail
    assert case.run()[1]["result"] == "issue_not_updated"
    assert case.run()[1]["result"] == "create_failed"
    case.provider.on_create = None
    assert case.run()[1]["result"] == "created"
    assert case.provider.body == _DONE


def test_an_update_whose_response_failed_is_updated(case: _Case) -> None:
    def store_then_fail(body: str) -> None:
        case.provider.body = body
        raise _ERROR

    case.pass_review()
    case.provider.on_edit = {1: store_then_fail, 2: store_then_fail}
    assert case.run()[1]["result"] == "created"
    assert case.provider.body == _DONE


def test_a_commit_made_during_the_update_is_not_pushed(case: _Case) -> None:
    def store_and_commit(body: str) -> None:
        case.provider.body = body
        _commit(case.worktree, "src/late.py")

    case.pass_review()
    case.provider.on_edit = {1: store_and_commit}
    _, result, _ = case.run()
    assert (result["result"], result["head"]) == ("created", case.head)
    assert case.remote_head() == case.head
    assert _git(case.worktree, "rev-parse", "HEAD") != case.head


# ============================================================
# 引数
# ============================================================


@pytest.mark.parametrize(
    "args",
    [
        ["12"],
        ["12", "--title", "t", "--body-file", "body"],
        ["12", "--worktree", "w", "--body-file", "body"],
        ["12", "--worktree", "w", "--title", "t"],
        ["12", "--worktree", "w", "--title", "t", "--body-file", "missing"],
        ["12", "--worktree", "w", "--title", " ", "--body-file", "body"],
        ["12", "--worktree", "w", "--title", "t", "--body-file", "body", "--base", ""],
        ["a/b", "--worktree", "w", "--title", "t", "--body-file", "body"],
    ],
)
def test_invalid_arguments_print_no_json(
    case: _Case, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    monkeypatch.chdir(case.worktree.parent)
    Path("body").write_text(_PR_BODY, encoding="utf-8")
    try:
        rc: object = handle_issue_create_pr(case.config, cast(IssueProvider, case.provider), args)
    except SystemExit as exc:  # argparse usage error
        rc = exc.code
    assert rc == 2
    assert case.capsys.readouterr().out == ""
    assert case.provider.views == 0


# ============================================================
# kaji-i-pr との取り決め
# ============================================================


def _skill_statuses() -> dict[str, str]:
    """``kaji-i-pr`` の結果の表から、``result`` ごとの step status を返す。"""
    rows = re.findall(
        r"^\| `(\w+)` \|[^|]*\| `(PASS|RETRY|ABORT)`", _SKILL.read_text(encoding="utf-8"), re.M
    )
    assert len(rows) == len(dict(rows))
    return dict(rows)


def test_the_skill_decides_a_status_for_every_result() -> None:
    statuses = _skill_statuses()
    text = _SKILL.read_text(encoding="utf-8")
    assert re.search(r"^\| `invalid_pr_body` \|.*run the command again", text, re.M)
    assert {*statuses, "invalid_pr_body"} == set(get_args(CreatePrResult))
    by_status = {
        status: {result for result, value in statuses.items() if value == status}
        for status in ("PASS", "RETRY")
    }
    assert by_status == {
        "PASS": {"created", "created_issue_not_updated"},
        "RETRY": {"issue_not_updated"},
    }


def test_the_skill_skips_the_check_after_the_push_only_when_nothing_was_pushed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    pushed: dict[str, bool] = {}
    for scenario in _SCENARIOS:
        directory = tmp_path / scenario.name
        directory.mkdir()
        case = _make_case(directory, capsys)
        case.pass_review()
        scenario.prepare(case)
        options = [] if scenario.review else ["--no-code-review"]
        tried = case.run_traced(monkeypatch, *options, body=scenario.pr_body)
        assert pushed.setdefault(scenario.result, tried) == tried
    text = _SKILL.read_text(encoding="utf-8")
    [sentence] = re.findall(r"Skip this check only when[^.]*\.", text)
    assert set(re.findall(r"`([a-z_]+)`", sentence)) == {
        result for result, tried in pushed.items() if not tried
    }
    assert "exit code 2" in " ".join(sentence.split())


def test_the_skill_aborts_when_the_result_cannot_be_read() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    [row] = re.findall(r"^\| Anything else: .*$", text, re.M)
    assert "`ABORT`" in row and "no JSON" in row
    section = text[text.index("#### When it is not known") :]
    [passed] = re.findall(r"^\| One PR, at the passed version.*$", section, re.M)
    for guidance in ("kaji issue view", "edit history", "--from review-poll"):
        assert guidance in passed


def test_the_template_has_one_closing_line_and_no_checked_item() -> None:
    [template] = [
        block
        for block in extract_shell_blocks(_SKILL.read_text(encoding="utf-8"))
        if "kaji issue create-pr" in block
    ]
    assert template.count("\nCloses [issue_ref]\n") == 1
    assert "[x]" not in template
