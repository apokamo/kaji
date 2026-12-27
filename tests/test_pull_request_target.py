"""PR の決め方のうち、レビューの側が使う部分と、止まったときの案内を検証する（Issue #816。Small）。

``choose_target`` の判定の表は ``tests/test_issue_close.py`` にある。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from kaji_harness.errors import PullRequestTargetError
from kaji_harness.providers import Issue, PullRequest
from kaji_harness.providers.github import GitHubProviderError
from kaji_harness.pull_request_target import resolve_open_pull_request

pytestmark = pytest.mark.small

HOW_TO_NAME = "`kaji issue set-pr-note <issue_id> --pr <pr_number>`"
NOTE = ["> [!NOTE]", "> **Worktree**: `../kaji-feat-12`", "> **Branch**: `feat/12`"]


def _pr(
    number: int, state: str = "OPEN", branch: str = "feat/12", fork: bool = False
) -> PullRequest:
    return PullRequest(
        number=number,
        url=f"https://github.com/owner/name/pull/{number}",
        state=state,  # type: ignore[arg-type]
        head_branch=branch,
        head_sha="a" * 40,
        is_cross_repository=fork,
    )


@dataclass
class FakeProvider:
    """Issue 12 の本文と、番号で読める PR、branch の PR。"""

    noted: PullRequest | None = None
    on_branch: list[PullRequest] = field(default_factory=list)
    note: list[str] = field(default_factory=lambda: list(NOTE))
    pr_line: str | None = None
    list_error: str | None = None
    listed: list[str] = field(default_factory=list)

    def view_issue(self, issue_id: str) -> Issue:
        assert issue_id == "12"
        line = self.pr_line or (f"> **PR**: gh:{self.noted.number}" if self.noted else None)
        lines = [*self.note, *([line] if line else []), "", "本文"]
        return Issue(id="12", title="t", body="\n".join(lines), state="open", labels=[])

    def view_pull_request(self, number: int) -> PullRequest:
        if self.noted is None or self.noted.number != number:
            raise GitHubProviderError(f"gh pr view failed: no PullRequest with the number {number}")
        return self.noted

    def list_branch_pull_requests(self, branch_name: str) -> list[PullRequest]:
        self.listed.append(branch_name)
        if self.list_error is not None:
            raise GitHubProviderError(self.list_error)
        return self.on_branch


def _resolve(provider: FakeProvider) -> PullRequest:
    return resolve_open_pull_request(provider, "12")  # type: ignore[arg-type]


def _stopped(provider: FakeProvider) -> str:
    with pytest.raises(PullRequestTargetError) as raised:
        _resolve(provider)
    return str(raised.value)


def test_the_open_pr_of_the_branch_is_used() -> None:
    provider = FakeProvider(on_branch=[_pr(41, "CLOSED"), _pr(42)])
    assert _resolve(provider).number == 42
    assert provider.listed == ["feat/12"]


@pytest.mark.parametrize("noted", [None, _pr(42, "MERGED")])
def test_a_merged_pr_is_not_accepted(noted: PullRequest | None) -> None:
    message = _stopped(FakeProvider(noted, [_pr(41, "CLOSED"), _pr(42, "MERGED")]))
    assert "PR #42 of branch feat/12 is not open" in message
    assert "#41 CLOSED, #42 MERGED" in message
    assert HOW_TO_NAME in message


@pytest.mark.parametrize(
    ("on_branch", "candidates"),
    [([_pr(42), _pr(43)], "#42 OPEN, #43 OPEN"), ([], "none")],
)
def test_undecided_pr_shows_the_candidates(on_branch: list[PullRequest], candidates: str) -> None:
    message = _stopped(FakeProvider(on_branch=on_branch))
    assert "cannot decide which pull request" in message
    assert f"on the branch: {candidates})" in message
    assert HOW_TO_NAME in message


@pytest.mark.parametrize("noted", [_pr(901, branch="feat/900"), _pr(901, fork=True)])
@pytest.mark.parametrize(("on_branch", "candidates"), [([_pr(42)], "#42 OPEN"), ([], "none")])
def test_noted_pr_from_elsewhere_shows_the_candidates(
    noted: PullRequest, on_branch: list[PullRequest], candidates: str
) -> None:
    message = _stopped(FakeProvider(noted, on_branch))
    assert "PR #901 in the NOTE is not from branch feat/12" in message
    assert f"on the branch: {candidates})" in message
    assert HOW_TO_NAME in message


def test_noted_pr_that_cannot_be_read_stays_a_failed_lookup() -> None:
    """番号が存在しないのか通信の失敗かは見分けられないので、取得の失敗のまま候補を足す。"""
    provider = FakeProvider(on_branch=[_pr(42)], pr_line="> **PR**: gh:9999")
    with pytest.raises(GitHubProviderError) as raised:
        _resolve(provider)
    message = str(raised.value)
    assert "no PullRequest with the number 9999" in message
    assert "on the branch: #42 OPEN)" in message
    assert HOW_TO_NAME in message


@pytest.mark.parametrize(
    ("note", "pr_line", "expected"),
    [
        ([], None, "0 Worktree lines"),
        ([*NOTE, NOTE[2]], None, "2 Branch lines"),
        (NOTE, "> **PR**: soon", "unreadable PR line"),
        ([*NOTE, "> **PR**: gh:42"], "> **PR**: gh:43", "2 PR lines"),
    ],
)
def test_unreadable_note_stops_before_any_pr_is_read(
    note: list[str], pr_line: str | None, expected: str
) -> None:
    """branch を信用できないので、候補は出さない。"""
    provider = FakeProvider(on_branch=[_pr(42)], note=note, pr_line=pr_line)
    message = _stopped(provider)
    assert expected in message
    assert "#42" not in message
    assert provider.listed == []


def test_failed_lookup_is_not_reported_as_undecided() -> None:
    with pytest.raises(GitHubProviderError, match="^API down$"):
        _resolve(FakeProvider(list_error="API down"))
