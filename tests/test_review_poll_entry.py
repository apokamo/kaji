"""Tests for review_poll_entry shim (Issue #204 MF-3).

PR は ``pull_request_target`` で決め、PR もレビューも設定の repo から読む（Issue #816）。git remote は、
どのテストでも別の repository（``someone/fork``）を指す。
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from kaji_harness.errors import ConfigNotFoundError
from kaji_harness.providers.github import GitHubProviderError
from kaji_harness.scripts import review_poll_entry
from kaji_harness.verdict import parse_verdict_block
from tests.gh_helpers import HangingGh
from tests.runstate_helpers import write_config

HEAD = "4c212ed7f6b886c110d116be714e134e99f79cf0"
COMMITTED_AT = "2026-05-28T01:58:57Z"
STATUSES = {"PASS", "RETRY", "BACK_FALLBACK", "ABORT"}


def _pr(number: int, branch: str = "feat/204", **changes: Any) -> dict[str, Any]:
    return {
        "number": number,
        "url": f"https://github.com/owner/name/pull/{number}",
        "state": "OPEN",
        "headRefName": branch,
        "headRefOid": HEAD,
        "isCrossRepository": False,
        **changes,
    }


def _note(pr: int | None = None) -> str:
    pr_line = "" if pr is None else f"> **PR**: gh:{pr}\n"
    return (
        f"> [!NOTE]\n> **Worktree**: `../kaji-feat-204`\n> **Branch**: `feat/204`\n{pr_line}\n本文"
    )


@dataclass
class GitHub:
    """設定の repo（``owner/name``）の状態と、記録した呼び出し。"""

    prs: list[dict[str, Any]] = field(default_factory=lambda: [_pr(42)])
    body: str = field(default_factory=_note)
    committed_at: str = COMMITTED_AT
    hang: dict[str, int] = field(default_factory=dict)
    gh: HangingGh = field(init=False)
    #: polling に渡った引数
    polled: list[list[str]] = field(default_factory=list)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """``gh`` / ``git`` と polling の代役を入れる。"""
        self.gh = HangingGh(self._respond, self.hang)

        def run(
            args: list[str], *, timeout: float | None = None, **_: object
        ) -> subprocess.CompletedProcess[str]:
            if args[0] == "git":
                url = "git@github.com:someone/fork.git\n"
                return subprocess.CompletedProcess(args, 0, stdout=url, stderr="")
            return self.gh(args, timeout=timeout)

        def poll(argv: list[str]) -> int:
            self.polled.append(argv)
            return 0

        monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
        monkeypatch.setattr("subprocess.run", run)
        monkeypatch.setattr(review_poll_entry.codex_review_poll, "main", poll)

    def _respond(self, args: list[str]) -> str:
        if args[:2] == ["issue", "view"]:
            issue = {"number": 204, "title": "t", "body": self.body, "state": "OPEN"}
            return json.dumps({**issue, "labels": [], "comments": []})
        if args[:2] == ["pr", "list"] and "--search" in args:
            return json.dumps(self.prs[0]) if self.prs else ""
        if args[:2] == ["pr", "list"]:
            branch = args[args.index("--head") + 1]
            return json.dumps([pr for pr in self.prs if pr["headRefName"] == branch])
        assert args[:2] == ["pr", "view"], args
        (found,) = [pr for pr in self.prs if str(pr["number"]) == args[2]]
        if "--jq" not in args:
            return json.dumps(found)
        jq = args[args.index("--jq") + 1]
        return {
            ".headRefOid": f"{found['headRefOid']}\n",
            ".commits[-1].committedDate": f"{self.committed_at}\n",
        }[jq]


@pytest.fixture
def base_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("KAJI_PROVIDER_TYPE", "github")
    monkeypatch.setenv("KAJI_ISSUE_ID", "204")
    # Issue #218: review_poll_entry が worktree dir 存在検査を追加したため、
    # base_env では実在する tmp_path を使う。
    monkeypatch.setenv("KAJI_WORKTREE_DIR", str(tmp_path))
    write_config(tmp_path)
    for name in ("KAJI_GIT_REMOTE", "KAJI_PR_ID", "KAJI_VERDICT_PATH"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def github(base_env: None, monkeypatch: pytest.MonkeyPatch) -> GitHub:
    state = GitHub()
    state.install(monkeypatch)
    return state


def _expected(number: int) -> list[str]:
    """polling に渡る引数（``KAJI_VERDICT_PATH`` がないとき）。"""
    return [
        *("--pr", str(number)),
        *("--owner", "owner"),
        *("--repo", "name"),
        *("--head-sha", HEAD),
        *("--head-committed-at", COMMITTED_AT),
    ]


def _aborted(capsys: pytest.CaptureFixture[str]) -> tuple[str, str, str]:
    """``ABORT`` の verdict の reason / evidence / suggestion を返す。"""
    verdict = parse_verdict_block(capsys.readouterr().out, STATUSES)
    assert verdict is not None and verdict.status == "ABORT"
    return verdict.reason, verdict.evidence, verdict.suggestion


@pytest.mark.small
class TestProviderGuard:
    def test_provider_not_github_returns_abort(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("KAJI_PROVIDER_TYPE", "local")
        assert review_poll_entry.main() == 0
        assert "provider" in _aborted(capsys)[0]


@pytest.mark.small
class TestTarget:
    """Issue #816: どのリポジトリのどの PR を見張るか。"""

    def test_a_pr_of_another_branch_that_mentions_the_issue_is_not_chosen(
        self, github: GitHub
    ) -> None:
        """再現テスト 1: 番号の文字列検索には、別の branch の PR 901 が先頭で当たる。"""
        github.prs = [_pr(901, "feat/900"), _pr(42)]
        assert review_poll_entry.main() == 0
        assert [argv[1] for argv in github.polled] == ["42"]

    def test_reviews_are_read_from_the_configured_repo(self, github: GitHub) -> None:
        """再現テスト 2: git remote が fork を指していても、レビューは設定の repo から読む。"""
        assert review_poll_entry.main() == 0
        assert [argv[2:6] for argv in github.polled] == [["--owner", "owner", "--repo", "name"]]

    def test_every_query_goes_to_the_configured_repo(self, github: GitHub) -> None:
        github.body = _note(42)
        assert review_poll_entry.main() == 0
        assert [args[args.index("--repo") + 1] for args in github.gh.calls] == ["owner/name"] * 4
        assert github.gh.count("--search") == 0
        assert github.polled == [_expected(42)]

    def test_the_pr_number_of_the_environment_is_not_read(
        self, github: GitHub, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("KAJI_PR_ID", "901")
        assert review_poll_entry.main() == 0
        assert github.polled == [_expected(42)]

    def test_undecided_pr_aborts_with_the_candidates_and_how_to_name_one(
        self, github: GitHub, capsys: pytest.CaptureFixture[str]
    ) -> None:
        github.prs = [_pr(42), _pr(43)]
        assert review_poll_entry.main() == 0
        reason, evidence, suggestion = _aborted(capsys)
        assert "PR not resolved" in reason
        assert "#42 OPEN, #43 OPEN" in evidence
        assert "kaji issue set-pr-note" in evidence
        assert "kaji run <workflow> 204 --from review-poll" in suggestion
        assert github.polled == []

    @pytest.mark.parametrize("repo", ["name-only", "github.com/owner/name", "owner/"])
    def test_repo_that_is_not_owner_and_name_aborts(
        self, github: GitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str], repo: str
    ) -> None:
        config = tmp_path / ".kaji" / "config.toml"
        config.write_text(config.read_text().replace("owner/name", repo))
        assert review_poll_entry.main() == 0
        assert repr(repo) in _aborted(capsys)[1]
        assert github.polled == []

    def test_missing_commit_date_aborts(
        self, github: GitHub, capsys: pytest.CaptureFixture[str]
    ) -> None:
        github.committed_at = ""
        assert review_poll_entry.main() == 0
        assert "head committed_at unavailable" in _aborted(capsys)[0]


@pytest.mark.small
class TestEvidencePath:
    def test_verdict_path_adds_evidence_path_at_end(
        self, github: GitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        attempt_dir = tmp_path / "steps" / "review-poll" / "attempt-001"
        monkeypatch.setenv("KAJI_VERDICT_PATH", str(attempt_dir / "verdict.yaml"))
        assert review_poll_entry.main() == 0
        evidence = ["--evidence-path", str(attempt_dir / "review-poll-evidence.json")]
        assert github.polled == [[*_expected(42), *evidence]]

    def test_blank_verdict_path_keeps_argv_unchanged(
        self, github: GitHub, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("KAJI_VERDICT_PATH", "  ")
        assert review_poll_entry.main() == 0
        assert github.polled == [_expected(42)]


@pytest.mark.small
class TestWorktreeDirExistence:
    """Issue #218: KAJI_WORKTREE_DIR 不存在を ABORT verdict に変換する。"""

    def test_nonexistent_worktree_returns_abort(
        self,
        github: GitHub,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        bogus = tmp_path / "kaji-feat-218-missing"
        monkeypatch.setenv("KAJI_WORKTREE_DIR", str(bogus))
        assert review_poll_entry.main() == 0
        reason, evidence, _ = _aborted(capsys)
        assert "worktree directory does not exist" in reason
        assert str(bogus) in evidence

    def test_empty_worktree_skips_check(
        self, github: GitHub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """空文字 KAJI_WORKTREE_DIR は existence check を skip し、設定を今のディレクトリから探す。"""
        monkeypatch.setenv("KAJI_WORKTREE_DIR", "")
        monkeypatch.chdir(tmp_path)
        assert review_poll_entry.main() == 0
        assert github.polled == [_expected(42)]


@pytest.mark.small
class TestFailedLookup:
    """取得の失敗は verdict にせず、例外で step を失敗させる（Issue #783）。"""

    @pytest.mark.parametrize("command", ["issue view", "pr list", "pr view 42", "commits --jq"])
    def test_one_hang_is_tried_again(
        self, base_env: None, monkeypatch: pytest.MonkeyPatch, command: str
    ) -> None:
        github = GitHub(body=_note(42), hang={command: 1})
        github.install(monkeypatch)
        assert review_poll_entry.main() == 0
        assert len(github.gh.calls) == 5
        assert github.polled == [_expected(42)]

    def test_two_hangs_fail_the_step(self, base_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
        github = GitHub(hang={"pr list": 9})
        github.install(monkeypatch)
        with pytest.raises(GitHubProviderError, match="gh pr list"):
            review_poll_entry.main()
        assert github.gh.count("pr list") == 2
        assert github.polled == []

    def test_missing_config_fails_the_step(
        self, github: GitHub, monkeypatch: pytest.MonkeyPatch, outside_project_tmp_path: Path
    ) -> None:
        monkeypatch.setenv("KAJI_WORKTREE_DIR", str(outside_project_tmp_path))
        with pytest.raises(ConfigNotFoundError):
            review_poll_entry.main()
        assert github.gh.calls == []

    def test_empty_repo_fails_the_step(self, github: GitHub, tmp_path: Path) -> None:
        config = tmp_path / ".kaji" / "config.toml"
        config.write_text(config.read_text().replace("owner/name", ""))
        with pytest.raises(ValueError, match="provider.github.repo"):
            review_poll_entry.main()
        assert github.gh.calls == []
