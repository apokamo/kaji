"""PR の工程が扱う PR を 1 つに決める（Issue #816）。

harness が渡す番号、``kaji pr review-poll``、``kaji issue resolve-pr``、``kaji close merge`` が、
どれもこれを使う。1 つに決まらなければ、先頭を選ばずに止まる。決め方の説明の正本は
``docs/cli-guides/github-mode.md`` の「Which PR a workflow uses」。
"""

from __future__ import annotations

from collections.abc import Sequence

from .errors import PullRequestTargetError
from .providers import IssueProvider, PullRequest
from .providers.context import WorktreeNote, read_worktree_note
from .providers.github import GitHubProviderError

_SET_PR_NOTE = "`kaji issue set-pr-note <issue_id> --pr <pr_number>`"


def resolve_open_pull_request(provider: IssueProvider, issue_id: str) -> PullRequest:
    """レビュー・修正・確認の工程が扱う、開いた PR を決める。

    Args:
        provider: 設定の repository を読む provider。
        issue_id: 正規化済みの Issue ID。

    Returns:
        対象の PR。必ず ``OPEN`` である。

    Raises:
        PullRequestTargetError: NOTE を読めない、1 つに決められない、または開いていない。
        GitHubProviderError: GitHub から取得できない。
    """
    try:
        note = read_worktree_note(provider.view_issue(issue_id).body, issue_id)
    except ValueError as exc:
        raise PullRequestTargetError(str(exc)) from exc
    noted, on_branch = _read_candidates(provider, note)
    target = choose_target(noted, on_branch)
    if target.state != "OPEN":
        raise PullRequestTargetError(
            f"PR #{target.number} of branch {note.branch} is not open ({_found(on_branch)}). Open a "
            f"pull request, or name an open one with {_SET_PR_NOTE}"
        )
    return target


def find_target(provider: IssueProvider, note: WorktreeNote) -> PullRequest:
    """NOTE と branch から対象の PR を決める。merge 済みの PR も返す。

    Args:
        provider: 設定の repository を読む provider。
        note: Issue 本文の NOTE。

    Returns:
        対象の PR。``OPEN`` か ``MERGED``。

    Raises:
        PullRequestTargetError: 1 つに決められない、または NOTE の PR が別の branch か fork のもの。
        GitHubProviderError: GitHub から取得できない。
    """
    return choose_target(*_read_candidates(provider, note))


def choose_target(noted: PullRequest | None, on_branch: Sequence[PullRequest]) -> PullRequest:
    """対象の PR を 1 つに決める。

    branch 名は再利用されうるため、NOTE が指す PR を優先し、決められなければ止める。

    Args:
        noted: NOTE の PR の行が指す PR。行がなければ ``None``。
        on_branch: head が NOTE の branch の、この repository のすべての PR。

    Returns:
        対象の PR。

    Raises:
        PullRequestTargetError: 1 つに決められない。
    """
    opened = [pr for pr in on_branch if pr.state == "OPEN"]
    merged = [pr for pr in on_branch if pr.state == "MERGED"]
    if noted is not None and noted.state == "OPEN":
        return noted
    if noted is not None and noted.state == "MERGED":
        if not opened:
            return noted
    elif len(opened) + len(merged) == 1:
        return (opened + merged)[0]
    raise PullRequestTargetError(f"cannot decide which pull request to use ({_name_one(on_branch)}")


def is_from_branch(pull_request: PullRequest, branch: str) -> bool:
    """PR の head が、この repository の ``branch`` か（fork の同名の branch は違う）。"""
    return pull_request.head_branch == branch and not pull_request.is_cross_repository


def _read_candidates(
    provider: IssueProvider, note: WorktreeNote
) -> tuple[PullRequest | None, list[PullRequest]]:
    """NOTE の PR と、branch の PR を読む。

    branch の PR を先に読むのは、NOTE の番号が誤っているときに、正しい候補を示すためである。
    ``kaji issue set-pr-note`` は、書く番号の branch を確かめない。
    """
    on_branch = provider.list_branch_pull_requests(note.branch)
    if note.pr_number is None:
        return None, on_branch
    try:
        noted = provider.view_pull_request(note.pr_number)
    except GitHubProviderError as exc:
        # 番号が存在しないのか通信の失敗かは、gh の終了コードでは分からない
        raise GitHubProviderError(
            f"cannot read PR #{note.pr_number} in the NOTE: {exc} ({_name_one(on_branch)}"
        ) from exc
    if not is_from_branch(noted, note.branch):
        raise PullRequestTargetError(
            f"PR #{noted.number} in the NOTE is not from branch {note.branch} of this repository "
            f"(head: {noted.head_branch}; {_name_one(on_branch)}"
        )
    return noted, on_branch


def _found(on_branch: Sequence[PullRequest]) -> str:
    listed = ", ".join(f"#{pr.number} {pr.state}" for pr in on_branch) or "none"
    return f"on the branch: {listed}"


def _name_one(on_branch: Sequence[PullRequest]) -> str:
    """候補と、NOTE での指定のしかた。開いた括弧の続きに置く。"""
    return f"{_found(on_branch)}). If one of them is the right one, name it with {_SET_PR_NOTE}"
