"""``kaji_harness.gh`` と、時間切れを今ある失敗の扱いにつなぐ呼び出し側（Issue #783）。

``subprocess.run`` を代役に替え、時間制限・やり直しの回数・エラーの内容・終了コードを確かめる。
``review-poll`` は ``tests/test_codex_review_poll.py``、工程が始まる前の取得は
``tests/test_runner_pr_context.py``、実際のプロセスは ``tests/test_gh_timeout_large_local.py``。
"""

from __future__ import annotations

import ast
import json
import subprocess
import traceback
from collections.abc import Callable
from pathlib import Path

import pytest

from kaji_harness import issue_close
from kaji_harness.commands import pr
from kaji_harness.commands.exit_codes import EXIT_RUNTIME_ERROR
from kaji_harness.commands.issue_edit import parse_edit_options, run_issue_edit
from kaji_harness.commands.pr_review_thread import (
    GitHubGraphQLRequestError,
    resolve_review_thread_for_comment,
)
from kaji_harness.config import ExecutionConfig, KajiConfig, PathsConfig
from kaji_harness.doctor import proc
from kaji_harness.errors import HarnessError
from kaji_harness.gh import GhCall, GhTimeoutError, run_gh
from kaji_harness.providers.github import GitHubProvider, GitHubProviderError
from kaji_harness.scripts.maintainer_sweep.github import SweepGitHub, SweepGitHubError
from tests.gh_helpers import HangingGh

PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "kaji_harness"
SECRET = "本文は記録に出さない"
MAYBE_DONE = "change may already be done"

InstallGh = Callable[..., HangingGh]


@pytest.fixture
def install_gh(monkeypatch: pytest.MonkeyPatch) -> InstallGh:
    """``gh`` の代役を入れる。"""

    def install(hang: dict[str, int] | None = None, stdout: str = "") -> HangingGh:
        gh = HangingGh(lambda args: stdout, hang)
        monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr("subprocess.run", gh)
        return gh

    return install


@pytest.fixture
def in_step(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("KAJI_TMP_DIR", str(tmp_path))


# ---------------------------------------------------------------------------
# run_gh
# ---------------------------------------------------------------------------


@pytest.mark.small
class TestRunGh:
    @pytest.mark.parametrize("call", [GhCall.READ, GhCall.READ_ONCE, GhCall.WRITE])
    def test_default_limit_is_60_seconds(self, install_gh: InstallGh, call: GhCall) -> None:
        gh = install_gh(stdout="out")
        assert run_gh(["issue", "view"], call=call).stdout == "out"
        assert gh.timeouts == [60.0]

    def test_timeout_replaces_the_limit(self, install_gh: InstallGh) -> None:
        gh = install_gh()
        run_gh(["issue", "view"], call=GhCall.READ_ONCE, timeout=30)
        assert gh.timeouts == [30]

    def test_read_is_tried_again_once(self, install_gh: InstallGh) -> None:
        gh = install_gh({"issue view": 1}, stdout="out")
        assert run_gh(["issue", "view"], call=GhCall.READ).stdout == "out"
        assert gh.timeouts == [60.0, 60.0]

    @pytest.mark.parametrize(
        ("call", "launches"),
        [(GhCall.READ, 2), (GhCall.READ_ONCE, 1), (GhCall.WRITE, 1), (GhCall.FORWARD, 1)],
    )
    @pytest.mark.usefixtures("in_step")
    def test_gives_up(self, install_gh: InstallGh, call: GhCall, launches: int) -> None:
        gh = install_gh({"issue view": 9})
        with pytest.raises(GhTimeoutError):
            run_gh(["issue", "view"], call=call)
        assert len(gh.calls) == launches

    def test_timeout_is_a_harness_error(self, install_gh: InstallGh) -> None:
        install_gh({"issue view": 1})
        with pytest.raises(HarnessError):
            run_gh(["issue", "view"], call=GhCall.READ_ONCE)

    def test_other_failures_are_not_tried_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for error in (FileNotFoundError("gh"), subprocess.CalledProcessError(1, ["gh"])):
            launches: list[object] = []

            def fail(argv: object, error: Exception = error, **_: object) -> object:
                launches.append(argv)  # noqa: B023 — この周の中でだけ呼ばれる
                raise error

            monkeypatch.setattr("subprocess.run", fail)
            with pytest.raises(type(error)):
                run_gh(["issue", "view"], call=GhCall.READ, check=True)
            assert len(launches) == 1

    def test_nonzero_exit_is_returned_without_another_try(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        launches: list[object] = []

        def fail(argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
            launches.append(argv)
            return subprocess.CompletedProcess(argv, 4, "", "HTTP 502")

        monkeypatch.setattr("subprocess.run", fail)
        assert run_gh(["issue", "view"], call=GhCall.READ).returncode == 4
        assert len(launches) == 1

    @pytest.mark.parametrize(("tmp_dir", "limit"), [("/tmp/x", 60.0), ("", None), (None, None)])
    def test_forward_is_limited_only_in_a_step(
        self,
        install_gh: InstallGh,
        monkeypatch: pytest.MonkeyPatch,
        tmp_dir: str | None,
        limit: float | None,
    ) -> None:
        if tmp_dir is None:
            monkeypatch.delenv("KAJI_TMP_DIR", raising=False)
        else:
            monkeypatch.setenv("KAJI_TMP_DIR", tmp_dir)
        gh = install_gh()
        run_gh(["pr", "checks", "--watch"], call=GhCall.FORWARD)
        assert gh.timeouts == [limit]


@pytest.mark.small
@pytest.mark.usefixtures("in_step")
class TestTimeoutMessage:
    @pytest.mark.parametrize(
        ("call", "part"),
        [
            (GhCall.READ, "(attempts: 2)"),
            (GhCall.READ_ONCE, "(attempts: 1)"),
            (GhCall.WRITE, "The change may already be done on GitHub. Check GitHub before"),
            (GhCall.FORWARD, "If this command changes GitHub, the change may already be done."),
        ],
    )
    def test_tells_the_operation_the_limit_and_what_is_unknown(
        self, install_gh: InstallGh, call: GhCall, part: str
    ) -> None:
        install_gh({"issue comment": 9})
        with pytest.raises(GhTimeoutError) as caught:
            run_gh(["issue", "comment", "783", "--body", SECRET], call=call)
        message = str(caught.value)
        assert message.startswith("'gh issue comment' did not finish within 60 seconds")
        assert part in message
        assert (MAYBE_DONE in message) is (call in (GhCall.WRITE, GhCall.FORWARD))

    @pytest.mark.parametrize(
        ("args", "operation"),
        [
            (["--version"], "'gh'"),
            (["api", "--paginate", "repos/o/r/issues"], "'gh api'"),
            (["api", "graphql", "-f", f"body={SECRET}"], "'gh api graphql'"),
        ],
    )
    def test_operation_stops_at_the_first_option(
        self, monkeypatch: pytest.MonkeyPatch, args: list[str], operation: str
    ) -> None:
        def hang(argv: list[str], *, timeout: float) -> object:
            raise subprocess.TimeoutExpired(argv, timeout)

        monkeypatch.setattr("subprocess.run", hang)
        with pytest.raises(GhTimeoutError) as caught:
            run_gh(args, call=GhCall.READ_ONCE)
        assert str(caught.value).startswith(f"{operation} did not finish")

    @pytest.mark.parametrize(
        ("call", "timeout", "limit", "attempts"),
        [
            (GhCall.READ, None, 60.0, 2),
            (GhCall.READ_ONCE, 30.0, 30.0, 1),
            (GhCall.WRITE, None, 60.0, 1),
            (GhCall.FORWARD, None, 60.0, 1),
        ],
    )
    def test_context_is_kept_as_attributes_without_the_body(
        self,
        install_gh: InstallGh,
        call: GhCall,
        timeout: float | None,
        limit: float,
        attempts: int,
    ) -> None:
        install_gh({"issue comment": 9})
        with pytest.raises(GhTimeoutError) as caught:
            run_gh(["issue", "comment", "783", "--body", SECRET], call=call, timeout=timeout)
        assert vars(caught.value) == {
            "operation": "gh issue comment",
            "call": call,
            "timeout": limit,
            "attempts": attempts,
        }
        assert caught.value.__cause__ is None
        assert caught.value.__context__ is None

    def test_body_never_reaches_the_traceback(self, install_gh: InstallGh) -> None:
        install_gh({"issue comment": 9})
        provider = GitHubProvider(repo="o/r", repo_root=Path("/repo"))
        with pytest.raises(GitHubProviderError) as caught:
            provider.comment_issue("783", SECRET)
        assert SECRET not in "".join(traceback.format_exception(caught.value))


# ---------------------------------------------------------------------------
# provider
# ---------------------------------------------------------------------------

READS: list[tuple[str, Callable[[GitHubProvider], object]]] = [
    ("issue view", lambda p: p.view_issue("1")),
    ("issue list", lambda p: p.list_issues()),
    ("label list", lambda p: p.list_labels()),
    ("/labels", lambda p: p.list_labels_all()),
    ("/issues?", lambda p: p.search_issues_all(labels=[])),
    ("/comments", lambda p: p.list_issue_comments_all("1")),
    ("/comments", lambda p: p.list_issue_comments_strict("1")),
    ("pr list", lambda p: p.has_open_pull_request("fix/1")),
    ("pr list", lambda p: p.list_branch_pull_requests("fix/1")),
    ("pr view", lambda p: p.view_pull_request(1)),
]
WRITES: list[tuple[str, Callable[[GitHubProvider], object]]] = [
    ("issue create", lambda p: p.create_issue(title="t", body="b")),
    ("issue edit", lambda p: p.edit_issue("1", body="b")),
    ("issue comment", lambda p: p.comment_issue("1", "b")),
    ("issue close", lambda p: p.close_issue("1")),
    ("label create", lambda p: p.create_label("n", "fff", "d")),
    ("pr merge", lambda p: p.merge_pull_request(1, match_head_commit=None)),
    (
        "pr create",
        lambda p: p.create_pull_request(
            worktree=Path("/repo"), title="t", body=SECRET, base="main", head=None
        ),
    ),
]


@pytest.mark.small
class TestProvider:
    @pytest.mark.parametrize("retry", [True, False])
    @pytest.mark.parametrize(("command", "operation"), READS)
    def test_read(
        self,
        install_gh: InstallGh,
        command: str,
        operation: Callable[[GitHubProvider], object],
        retry: bool,
    ) -> None:
        gh = install_gh({command: 9})
        provider = GitHubProvider(repo="o/r", repo_root=Path("/repo"))
        with pytest.raises(GitHubProviderError, match="did not finish within 60 seconds") as caught:
            operation(provider if retry else provider.without_read_retry())
        assert len(gh.calls) == (2 if retry else 1)
        assert MAYBE_DONE not in str(caught.value)
        assert provider.retry_reads

    @pytest.mark.parametrize(("command", "operation"), WRITES)
    def test_write_is_never_sent_again(
        self, install_gh: InstallGh, command: str, operation: Callable[[GitHubProvider], object]
    ) -> None:
        gh = install_gh({command: 9})
        with pytest.raises(GitHubProviderError, match=MAYBE_DONE):
            operation(GitHubProvider(repo="o/r", repo_root=Path("/repo")))
        assert len(gh.calls) == 1

    @pytest.mark.gh_version_probe
    def test_version_that_cannot_be_read_does_not_stop_the_call(
        self, install_gh: InstallGh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh = install_gh(stdout="[]")
        probes: list[object] = []

        def run(argv: list[str], *, timeout: float, **_: object) -> object:
            if argv[1:] == ["--version"]:
                probes.append(timeout)
                raise subprocess.TimeoutExpired(argv, timeout)
            return gh(argv, timeout=timeout)

        monkeypatch.setattr("subprocess.run", run)
        provider = GitHubProvider(repo="o/r", repo_root=Path("/repo"))
        assert provider.list_issues() == []
        assert probes == [60.0, 60.0]
        # 複製は、調べ終えた version を引き継ぐ
        assert provider.without_read_retry().list_issues() == []
        assert len(probes) == 2


# ---------------------------------------------------------------------------
# provider を通らない呼び出し側
# ---------------------------------------------------------------------------


@pytest.mark.small
@pytest.mark.usefixtures("in_step")
class TestPrCommands:
    """時間切れは、stderr のエラーと今の失敗の終了コードになる。"""

    @pytest.mark.parametrize(
        ("command", "launches", "call"),
        [
            ("pr checks", 1, lambda: pr._run_gh("pr", ["checks", "1"])),
            ("issue comment", 1, lambda: pr._run_gh("issue", ["comment", "1"], stdin_data=b"b")),
            (
                "/replies",
                1,
                lambda: pr._forward_pr_reply_to_comment(
                    "1", comment_id="2", body=SECRET, repo_override="o/r"
                ),
            ),
            (
                "/comments",
                1,
                lambda: pr._gh_post_issue_comment_silent(repo="o/r", pr_id="1", body=SECRET),
            ),
            (
                "/reviews",
                2,
                lambda: pr._forward_pr_reviews(
                    "1", json_fields=None, jq_expr=None, repo_override="o/r"
                ),
            ),
            (
                "/comments",
                2,
                lambda: pr._forward_pr_review_comments(
                    "1", json_fields=None, jq_expr=None, repo_override="o/r"
                ),
            ),
            (
                "repo view",
                2,
                lambda: pr._forward_pr_reviews("1", json_fields=None, jq_expr=None),
            ),
            (
                "pr view",
                2,
                lambda: pr._github_pr_review(["1", "--approve"], repo_override="o/r"),
            ),
            (
                "api user",
                2,
                lambda: pr._github_pr_review(["1", "--approve"], repo_override="o/r"),
            ),
        ],
    )
    def test_timeout_is_reported(
        self,
        install_gh: InstallGh,
        capsys: pytest.CaptureFixture[str],
        command: str,
        launches: int,
        call: Callable[[], int],
    ) -> None:
        gh = install_gh({command: 9}, stdout="me")
        assert call() == EXIT_RUNTIME_ERROR
        assert gh.count(command) == launches
        out, err = capsys.readouterr()
        assert out == ""
        assert err.startswith("Error: 'gh ") and "did not finish within 60 seconds" in err
        assert (MAYBE_DONE in err) is (launches == 1)
        assert SECRET not in err

    def test_issue_edit_with_a_body_file_is_forwarded_once(
        self, install_gh: InstallGh, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        body = tmp_path / "body.md"
        body.write_text(SECRET, encoding="utf-8")
        gh = install_gh({"issue edit": 9})
        args = ["edit", "1", "--body-file", str(body)]
        assert run_issue_edit(args, parse_edit_options(args)) == EXIT_RUNTIME_ERROR
        assert len(gh.calls) == 1
        assert MAYBE_DONE in capsys.readouterr().err

    def test_forwarded_command_waits_outside_a_step(
        self, install_gh: InstallGh, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("KAJI_TMP_DIR")
        gh = install_gh()
        assert pr._run_gh("pr", ["checks", "1", "--watch"]) == 0
        assert pr._forward_pr_reply_to_comment("1", comment_id="2", body="b") == EXIT_RUNTIME_ERROR
        reply = pr._forward_pr_reply_to_comment("1", comment_id="2", body="b", repo_override="o/r")
        assert reply == 0
        # repo の検出は出力をそのまま流す転送ではないので、制限が付く
        assert gh.timeouts == [None, 60.0, None]


def _thread_page(comment_id: str) -> str:
    comments = {
        "pageInfo": {"hasNextPage": False, "endCursor": None},
        "nodes": [{"fullDatabaseId": comment_id}],
    }
    thread = {"id": "T1", "isResolved": False, "viewerCanResolve": True, "comments": comments}
    threads = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [thread]}
    return json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": threads}}}})


@pytest.mark.small
class TestOtherCallers:
    @pytest.mark.parametrize(
        ("hang", "launches"), [("reviewThreads(", 2), ("resolveReviewThread(", 1)]
    )
    def test_resolve_thread(self, install_gh: InstallGh, hang: str, launches: int) -> None:
        gh = install_gh({hang: 9}, stdout=_thread_page("5"))
        with pytest.raises(GitHubGraphQLRequestError) as caught:
            resolve_review_thread_for_comment("o/r", "1", "5")
        assert gh.count(hang) == launches
        assert caught.value.gh_stderr.startswith("Error: 'gh api graphql' did not finish")
        assert (MAYBE_DONE in caught.value.gh_stderr) is (launches == 1)

    def test_maintainer_sweep(self, install_gh: InstallGh) -> None:
        gh = install_gh({"/issues/1": 9})
        with pytest.raises(SweepGitHubError, match="did not finish within 60 seconds"):
            SweepGitHub("o/r").get_issue(1)
        assert len(gh.calls) == 2

    def test_doctor_keeps_its_own_limit(self, install_gh: InstallGh) -> None:
        gh = install_gh({"api user": 9})
        result = proc.run_gh(["api", "user"], cwd=Path("/"))
        assert result == proc.ProcResult(returncode=None, timed_out=True)
        assert gh.timeouts == [30.0]


@pytest.mark.small
class TestCloseMerge:
    @staticmethod
    def _merge(sleeps: list[float]) -> issue_close.CloseSession:
        session = issue_close.CloseSession(
            config=KajiConfig(
                repo_root=Path("/repo"),
                paths=PathsConfig(skill_dir="s", artifacts_dir="a"),
                execution=ExecutionConfig(default_timeout=1),
            ),
            provider=GitHubProvider(repo="o/r", repo_root=Path("/repo")),
            issue_id="1",
            phase="merge",
            resume="",
        )
        session.run(
            lambda: issue_close._merge(session, 7, None, again="again", sleep=sleeps.append)
        )
        return session

    def test_confirmation_is_read_once_per_round(self, install_gh: InstallGh) -> None:
        payload = {
            "number": 7,
            "url": "https://github.com/o/r/pull/7",
            "state": "MERGED",
            "headRefName": "fix/1",
            "headRefOid": "a" * 40,
            "isCrossRepository": False,
        }
        gh = install_gh({"pr view": 2}, stdout=json.dumps(payload))
        sleeps: list[float] = []
        assert self._merge(sleeps).results["pr_merge_result"] == "merged"
        assert gh.count("pr view") == 3
        assert len(sleeps) == 2

    def test_merge_is_not_sent_again(self, install_gh: InstallGh) -> None:
        gh = install_gh({"pr merge": 9})
        session = self._merge([])
        assert session.results["pr_merge_result"].startswith("merge not confirmed")
        assert "Check the state of PR #7 on GitHub" in session.resume
        assert [call[:2] for call in gh.calls] == [["pr", "merge"]]


# ---------------------------------------------------------------------------
# 起動の一元化
# ---------------------------------------------------------------------------


def _gh_commands(source: str) -> list[int]:
    """先頭が ``"gh"`` のコマンドの列がある行。"""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.List)
        and node.elts
        and isinstance(node.elts[0], ast.Constant)
        and node.elts[0].value == "gh"
    ]


@pytest.mark.medium
class TestSingleLaunchPoint:
    def test_gh_is_launched_only_in_gh_py(self) -> None:
        found = {
            str(path.relative_to(PACKAGE_ROOT)): lines
            for path in sorted(PACKAGE_ROOT.rglob("*.py"))
            if (lines := _gh_commands(path.read_text(encoding="utf-8")))
        }
        assert list(found) == ["gh.py"], f"launch gh with kaji_harness.gh.run_gh: {found}"
        assert len(found["gh.py"]) == 1

    def test_checker_finds_a_launch(self) -> None:
        assert _gh_commands('cmd = ["gh", "api", path]\nrun(["gh", *args])\n') == [1, 2]
        assert _gh_commands('which("gh")\nrun(["git", "gh"])\n') == []
