"""``kaji close``: PR の merge から後片付けまでの決まった処理（Issue #721、ADR 008 決定 3）。

``merge`` → ``cleanup`` → ``finish`` の 3 段階に分かれる。完了後の確認項目の引き継ぎは ``finish`` が行い、
本文の読み取りと作成は ``close_follow_up`` に任せる（Issue #767）。止まる条件と、見送って続ける条件の
正本は ``docs/cli-guides/issue-close.md``。

状態ファイルは持たない。どの段階も、GitHub と Git の現在の状態から判断する。``merge`` の後で
止まったときは ``cleanup`` 以降から続け、``merge`` をやり直さない。
"""

from __future__ import annotations

import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from kaji_harness.close_follow_up import (
    Checks,
    FollowUpError,
    build_follow_up_body,
    count_parent_markers,
    follow_up_ids,
    follow_up_marker,
    follow_up_title,
    read_checks,
)

from .artifact_verdict import RunContext, resolve_artifact_verdict, run_context_from_verdict_path
from .close_launcher import LauncherContext, prepare_launcher
from .config import KajiConfig
from .errors import (
    CloseInputError,
    CloseStoppedError,
    HarnessError,
    MainCheckoutSelectionError,
    VerdictArtifactNotFoundError,
    VerdictArtifactSourceUnknownError,
    VerdictMarkerNotFoundError,
    VerdictPublishContextError,
)
from .issue_tmp import delete_issue_tmp_dir
from .providers import (
    GitHubProvider,
    Issue,
    PullRequest,
    git_common_dir,
    is_worktree_top,
    list_worktree_records,
    select_main_checkout,
)
from .providers.context import WorktreeNote, read_worktree_note
from .providers.github import GitHubProviderError
from .review_poll_evidence import (
    EVIDENCE_FILENAME,
    ReviewPollEvidenceV2,
    ReviewPollEvidenceV3,
    load_evidence,
)
from .scripts.watch_labels import mark_for_checkout
from .verdict_history import resolve_latest_verdict
from .verdict_publish import VERDICT_CONTRACT_ENV, load_verdict_contract

Phase = Literal["merge", "cleanup", "finish"]

REVIEW_POLL_STEP = "review-poll"
_NEEDS_ACTION = "manual action needed"
# merge の反映の遅れを待つ回数と間隔（秒）
_MERGED_CHECKS = 5
_MERGED_CHECK_INTERVAL = 1.0


# ============================================================
# 入力と結果
# ============================================================


@dataclass(frozen=True)
class CloseReport:
    """1 段階の結果。標準出力の JSON になる。

    Attributes:
        issue: 正規化済みの Issue ID。
        phase: 実行した段階。
        pr: 対象の PR の番号。決まる前に止まったら ``None``。
        results: 終わった項目と失敗した項目。まだ始めていない項目は入れない。
        reason: 止まった理由。終わったら ``None``。
        resume: 止まったときの続け方。終わったら ``None``。
        next_kaji: ``cleanup`` が作った起動スクリプト。
        mark_done_exit_code: ``state:done`` の付与に失敗したときの元の終了コード。
    """

    issue: str
    phase: Phase
    pr: int | None
    results: Mapping[str, str]
    reason: str | None = None
    resume: str | None = None
    next_kaji: str | None = None
    mark_done_exit_code: int | None = None

    @property
    def stopped(self) -> bool:
        """安全確認か操作の失敗で止まったか。"""
        return self.reason is not None

    def as_json(self) -> dict[str, object]:
        """標準出力に書く形を返す。"""
        payload: dict[str, object] = {
            "issue": self.issue,
            "pr": self.pr,
            "phase": self.phase,
            "outcome": "stopped" if self.stopped else "done",
            "results": dict(self.results),
        }
        if self.next_kaji is not None:
            payload["next_kaji"] = self.next_kaji
        if self.mark_done_exit_code is not None:
            payload["mark_done_exit_code"] = self.mark_done_exit_code
        return {**payload, "reason": self.reason, "resume": self.resume}


@dataclass
class CloseSession:
    """1 段階の実行中の状態。

    Attributes:
        config: 実行中の設定。
        provider: GitHub provider。
        issue_id: 正規化済みの Issue ID。
        phase: 実行する段階。
        resume: いま止まった場合の続け方。段階が進むと置き換える。
        pr: 対象の PR の番号。
        results: 報告する結果。
        next_kaji: ``cleanup`` が作った起動スクリプト。
        mark_done_exit_code: ``state:done`` の付与に失敗したときの元の終了コード。
    """

    config: KajiConfig
    provider: GitHubProvider
    issue_id: str
    phase: Phase
    resume: str
    pr: int | None = None
    results: dict[str, str] = field(default_factory=dict)
    next_kaji: str | None = None
    mark_done_exit_code: int | None = None

    @property
    def default_branch(self) -> str:
        """設定の default branch。"""
        return self.provider.default_branch

    @property
    def remote(self) -> str:
        """設定の git remote 名。"""
        return self.provider.git_remote

    def record(self, key: str, value: str) -> None:
        """結果を残し、強制終了に備えて標準エラーにもすぐ出す。"""
        self.results[key] = value
        print(f"kaji close {self.phase}: {key}: {value}", file=sys.stderr, flush=True)

    def run(self, steps: Callable[[], None]) -> CloseReport:
        """段階を実行し、想定内の失敗を ``stopped`` の報告に変える。"""
        reason: str | None = None
        resume: str | None = None
        try:
            steps()
        except (HarnessError, GitHubProviderError, OSError) as exc:
            reason = str(exc) or type(exc).__name__
            own_resume = exc.resume if isinstance(exc, CloseStoppedError) else None
            resume = own_resume or self.resume
        return CloseReport(
            issue=self.issue_id,
            phase=self.phase,
            pr=self.pr,
            results=self.results,
            reason=reason,
            resume=resume,
            next_kaji=self.next_kaji if reason is None else None,
            mark_done_exit_code=self.mark_done_exit_code,
        )


def resolve_start(
    issue_id: str,
    *,
    current_verdict_path: str | None,
    environ: Mapping[str, str],
) -> RunContext | None:
    """起動のしかたを決める。

    ``KAJI_VERDICT_CONTRACT`` は、runner が agent の step にだけ渡す。これと食い違う指定は、
    承認の照合を避ける道になるため拒否する。

    Args:
        issue_id: 正規化済みの Issue ID。
        current_verdict_path: この step の ``verdict_path``。手動の起動なら ``None``。
        environ: 環境変数。

    Returns:
        harness の run。手動の起動なら ``None``。

    Raises:
        CloseInputError: path の形が違う、別の Issue のもの、または環境変数と食い違う。
    """
    if environ.get(VERDICT_CONTRACT_ENV):
        try:
            _, contract = load_verdict_contract(environ)
        except VerdictPublishContextError as exc:
            raise CloseInputError(str(exc)) from exc
        if current_verdict_path is None:
            raise CloseInputError(
                f"--manual is not allowed inside a kaji agent step ({VERDICT_CONTRACT_ENV} is "
                f"set). Use --current-verdict-path {contract.verdict_path}"
            )
        if Path(current_verdict_path).resolve() != Path(contract.verdict_path).resolve():
            raise CloseInputError(
                f"--current-verdict-path {current_verdict_path} is not the verdict path of this "
                f"step ({contract.verdict_path})"
            )
    if current_verdict_path is None:
        return None
    try:
        return run_context_from_verdict_path(current_verdict_path, issue_id=issue_id)
    except ValueError as exc:
        raise CloseInputError(str(exc)) from exc


# ============================================================
# merge
# ============================================================


def run_merge(
    config: KajiConfig,
    provider: GitHubProvider,
    issue_id: str,
    *,
    run: RunContext | None,
    cwd: Path,
    sleep: Callable[[float], None] = time.sleep,
) -> CloseReport:
    """対象の PR を確かめて merge する。

    Args:
        config: 実行中の設定。
        provider: GitHub provider。
        issue_id: 正規化済みの Issue ID。
        run: ``resolve_start()`` の結果。
        cwd: 実行場所。main checkout でなければ止まる。
        sleep: merge の反映を待つ関数（テスト用）。

    Returns:
        段階の結果。
    """
    # 新しい run からは、この run の review-poll の PASS が見えない。close から始めると承認の照合が
    # 外れるため、harness の経路では、どの理由で止まっても承認の取り直しを案内する
    again = (
        "run the same command again"
        if run is None
        else (
            f"get a new approval with: kaji run <workflow> {issue_id} --from review-poll (not from "
            "close: a new run does not see the approval of this run)"
        )
    )
    session = CloseSession(
        config,
        provider,
        issue_id,
        "merge",
        resume=f"This command merged nothing. Fix the cause, then {again}",
    )

    def steps() -> None:
        _require_main_checkout(session, cwd)
        note = _read_note(session)
        pull_request = _find_target(session, note)
        session.pr = pull_request.number
        evidence = _approved_evidence(session, run)
        if evidence is not None:
            _match_approval(session, pull_request, evidence)
        elif pull_request.state == "MERGED":
            session.record("pr_merge_result", "already merged")
            return
        approved_sha = None if evidence is None else evidence.reviewed_head.sha
        _merge(session, pull_request.number, approved_sha, again=again, sleep=sleep)

    return session.run(steps)


def choose_target(noted: PullRequest | None, on_branch: Sequence[PullRequest]) -> PullRequest:
    """close の対象の PR を 1 つに決める。

    branch 名は再利用されうるため、NOTE が指す PR を優先し、決められなければ止める。

    Args:
        noted: NOTE の PR の行が指す PR。行がなければ ``None``。
        on_branch: head が NOTE の branch の、この repository のすべての PR。

    Returns:
        対象の PR。

    Raises:
        CloseStoppedError: 1 つに決められない。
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
    found = ", ".join(f"#{pr.number} {pr.state}" for pr in on_branch) or "none"
    raise CloseStoppedError(
        f"cannot decide which pull request to close with (on the branch: {found}). If one of them "
        "is the right one, name it with `kaji issue set-pr-note <issue_id> --pr <pr_number>`"
    )


def _find_target(session: CloseSession, note: WorktreeNote) -> PullRequest:
    noted = None
    if note.pr_number is not None:
        noted = session.provider.view_pull_request(note.pr_number)
        _require_head_branch(noted, note)
    return choose_target(noted, session.provider.list_branch_pull_requests(note.branch))


def _approved_evidence(
    session: CloseSession, run: RunContext | None
) -> ReviewPollEvidenceV2 | ReviewPollEvidenceV3 | None:
    """承認の照合に使う証跡を返す。照合しない経路なら ``None``。

    照合しないのは、手動の起動（起動した人が承認者）と、``review-poll`` が PASS でない経路
    （``review`` / ``pr-verify`` の PASS が承認）である。GitHub の ``reviewDecision`` は、
    self-PR では常に空のため、どの経路でも判断に使わない。
    """
    if run is None:
        return None
    try:
        resolve_latest_verdict(
            session.provider.list_issue_comments_all(session.issue_id), step=REVIEW_POLL_STEP
        )
    except VerdictMarkerNotFoundError:
        pass
    else:
        raise CloseStoppedError(
            "a review-poll verdict was found in an Issue comment, but review-poll does not post one"
        )
    assert run.run_dir is not None  # verdict_path から作った RunContext は必ず場所を持つ
    try:
        verdict = resolve_artifact_verdict(run.run_dir, step=REVIEW_POLL_STEP)
    except VerdictArtifactSourceUnknownError:
        raise  # PASS だった可能性が残るので、照合しない経路として扱わない
    except VerdictArtifactNotFoundError:
        return None
    if verdict.status != "PASS":
        return None
    path = verdict.verdict_path.parent / EVIDENCE_FILENAME
    try:
        return load_evidence(path)
    except (OSError, ValueError, RecursionError) as exc:
        raise CloseStoppedError(
            f"the review-poll approval evidence {path} is missing or invalid: {exc}"
        ) from exc


def _match_approval(
    session: CloseSession,
    pull_request: PullRequest,
    evidence: ReviewPollEvidenceV2 | ReviewPollEvidenceV3,
) -> None:
    checks = {
        "number": pull_request.number == evidence.pull_request.number,
        "url": pull_request.url == evidence.pull_request.url,
        "head": pull_request.head_sha == evidence.reviewed_head.sha,
        "state": pull_request.state == "OPEN",
    }
    mismatched = [name for name, ok in checks.items() if not ok]
    if not mismatched:
        return
    raise CloseStoppedError(
        f"PR #{pull_request.number} ({pull_request.state}, {pull_request.head_sha}) does not match "
        f"the approved evidence: {', '.join(mismatched)}",
        resume=(
            _resume_cleanup(session.issue_id, pull_request.number)
            if pull_request.state == "MERGED"
            else None
        ),
    )


def _merge(
    session: CloseSession,
    number: int,
    approved_sha: str | None,
    *,
    again: str,
    sleep: Callable[[float], None],
) -> None:
    session.resume = (
        f"Check the state of PR #{number} on GitHub (kaji pr view {number} --json state). If it is "
        f"MERGED, resume from: kaji close cleanup {session.issue_id} --pr {number} (do not run "
        f"kaji close merge again). If it is not, find out why GitHub did not merge it, then {again}"
    )
    try:
        session.provider.merge_pull_request(number, match_head_commit=approved_sha)
    except GitHubProviderError:
        session.record("pr_merge_result", f"merge not confirmed ({_NEEDS_ACTION})")
        raise
    detail = ""
    # このループが読み直すので、時間切れの読み取りを provider ではやり直さない（Issue #783）
    provider = session.provider.without_read_retry()
    for attempt in range(_MERGED_CHECKS):
        if attempt:
            sleep(_MERGED_CHECK_INTERVAL)
        try:
            state = provider.view_pull_request(number).state
        except GitHubProviderError as exc:
            detail = str(exc)
            continue
        if state == "MERGED":
            session.record("pr_merge_result", "merged")
            return
        detail = f"its state is {state}"
    session.record("pr_merge_result", f"merge not confirmed ({_NEEDS_ACTION})")
    raise CloseStoppedError(f"PR #{number} is not confirmed as merged: {detail}")


# ============================================================
# cleanup
# ============================================================


def run_cleanup(
    config: KajiConfig, provider: GitHubProvider, issue_id: str, *, pr_number: int, cwd: Path
) -> CloseReport:
    """worktree と branch を削除し、続きの実行環境を固定してから main を更新する。

    Args:
        config: 実行中の設定。
        provider: GitHub provider。
        issue_id: 正規化済みの Issue ID。
        pr_number: ``merge`` が出力した PR の番号。
        cwd: 実行場所。main checkout でなければ止まる。

    Returns:
        段階の結果。成功すると ``next_kaji`` に起動スクリプトが入る。
    """
    session = CloseSession(
        config,
        provider,
        issue_id,
        "cleanup",
        resume=_resume_cleanup(issue_id, pr_number),
        pr=pr_number,
    )

    def steps() -> None:
        main = _require_main_checkout(session, cwd)
        note = _read_note(session)
        _require_merged(session, note, pr_number)
        reused = [
            pr.number
            for pr in provider.list_branch_pull_requests(note.branch)
            if pr.state == "OPEN"
        ]
        if reused:
            # remote の branch を消すと、その PR が閉じてしまう
            raise CloseStoppedError(f"branch {note.branch} has another open PR: {reused}")
        _remove_worktree(session, main, note)
        _delete_branches(session, main, note.branch)
        launcher = prepare_launcher(config, main_checkout=main, issue_id=issue_id)
        _update_main(session, main)
        # ここから後は、更新後のコードを読み込みうる import を増やさない
        session.next_kaji = str(launcher)

    return session.run(steps)


def _resume_cleanup(issue_id: str, pr_number: int) -> str:
    return (
        f"PR #{pr_number} is merged. Fix the cause, then resume from: "
        f"kaji close cleanup {issue_id} --pr {pr_number} (do not run kaji close merge again)"
    )


def _remove_worktree(session: CloseSession, main: Path, note: WorktreeNote) -> None:
    target = main.parent / note.worktree
    if not target.exists() and not target.is_symlink():
        for record in list_worktree_records(main):
            if record.path == str(target) or record.branch == f"refs/heads/{note.branch}":
                raise CloseStoppedError(
                    f"{target} does not exist, but a worktree is still registered for it or for "
                    f"{note.branch}: {record.path}"
                )
        session.record("worktree_result", "already removed")
        return
    try:
        ours = is_worktree_top(target) and git_common_dir(target) == git_common_dir(main)
    except MainCheckoutSelectionError as exc:
        raise CloseStoppedError(f"cannot identify the worktree {target}: {exc}") from exc
    if not ours or target.resolve() == main:
        raise CloseStoppedError(
            f"{target} is not the top of a feature worktree of the main checkout's repository"
        )
    # 同じ repository の別の作業を消さない（symlink の先や、branch を切り替えた worktree）
    top, ref = target.resolve(), f"refs/heads/{note.branch}"
    if not any(
        record.branch == ref and Path(record.path).resolve() == top
        for record in list_worktree_records(main)
    ):
        raise CloseStoppedError(f"the worktree {target} does not have {note.branch} checked out")
    proc = _git(main, "worktree", "remove", str(target))
    if proc.returncode != 0:
        session.record("worktree_result", f"remove failed ({_NEEDS_ACTION})")
        raise CloseStoppedError(f"git worktree remove failed: {_detail(proc)}")
    session.record("worktree_result", "removed")


def _delete_branches(session: CloseSession, main: Path, branch: str) -> None:
    """local と remote の branch を別々に削除する。どちらの失敗でも止めない。"""
    session.record("local_branch_result", _delete_local_branch(session, main, branch))
    session.record("remote_branch_result", _delete_remote_branch(session, main, branch))
    _git(main, "fetch", "--prune", session.remote)


def _delete_local_branch(session: CloseSession, main: Path, branch: str) -> str:
    ref = f"refs/heads/{branch}"
    exists = _git(main, "show-ref", "--verify", "--quiet", ref).returncode
    if exists == 1:
        return "confirmed absent"
    if exists != 0:
        return "skipped (cannot check the branch)"
    # 追跡参照は、fetch が成功しても refspec によっては古いままなので、remote の現在の head と比べる
    default_ref = f"refs/heads/{session.default_branch}"
    listed = _git(main, "ls-remote", session.remote, default_ref)
    heads = [
        sha
        for sha, _, name in (line.partition("\t") for line in listed.stdout.splitlines())
        if name == default_ref
    ]
    if listed.returncode != 0 or len(heads) != 1:
        return f"skipped (cannot confirm that it is merged: cannot read {default_ref} of {session.remote})"
    if _git(main, "fetch", session.remote, default_ref).returncode != 0:
        return f"skipped (cannot confirm that it is merged: git fetch {session.remote} failed)"
    merged = _git(main, "merge-base", "--is-ancestor", ref, heads[0])
    if merged.returncode == 1:
        return "skipped (not merged)"
    if merged.returncode != 0:
        return f"skipped (cannot confirm that it is merged: {_detail(merged)})"
    if _git(main, "branch", "-D", branch).returncode != 0:
        return f"delete failed ({_NEEDS_ACTION})"
    return "deleted"


def _delete_remote_branch(session: CloseSession, main: Path, branch: str) -> str:
    ref = f"refs/heads/{branch}"
    exists = _git(main, "ls-remote", "--exit-code", "--heads", session.remote, ref).returncode
    if exists == 2:
        return "confirmed absent"
    if exists == 0 and _git(main, "push", session.remote, "--delete", ref).returncode == 0:
        return "deleted"
    return f"delete failed ({_NEEDS_ACTION})"


def _update_main(session: CloseSession, main: Path) -> None:
    proc = _git(main, "pull", "--no-edit", session.remote, session.default_branch)
    if proc.returncode != 0:
        session.record("pull_result", f"update failed ({_NEEDS_ACTION})")
        raise CloseStoppedError(f"git pull failed: {_detail(proc)}")
    session.record("pull_result", "updated")


# ============================================================
# finish
# ============================================================


@dataclass(frozen=True)
class FinishRequest:
    """``finish`` の入力。

    Attributes:
        pr_number: ``merge`` が出力した PR の番号。
        via_harness: harness から起動されたか。
        environ: 環境変数。
    """

    pr_number: int
    via_harness: bool
    environ: Mapping[str, str]


def run_finish(
    config: KajiConfig,
    provider: GitHubProvider,
    issue_id: str,
    *,
    launcher: LauncherContext,
    request: FinishRequest,
) -> CloseReport:
    """確認項目を引き継いで Issue を close し、``state:done`` と一時ディレクトリを片付ける。

    Args:
        config: 更新前の設定。
        provider: GitHub provider。
        issue_id: 正規化済みの Issue ID。
        launcher: 起動スクリプトの文脈。
        request: 引数と環境変数。

    Returns:
        段階の結果。一時ディレクトリの削除を見送っても成功とする。
    """
    script = shlex.quote(str(launcher.launcher))
    session = CloseSession(
        config,
        provider,
        issue_id,
        "finish",
        resume=(
            f"PR #{request.pr_number} is merged. Fix the cause, then resume from: {script} close "
            f"finish {issue_id} --pr {request.pr_number} --manual. If that script no longer exists, "
            f"resume from: kaji close cleanup {issue_id} --pr {request.pr_number} (do not run kaji "
            "close merge again)"
        ),
        pr=request.pr_number,
    )

    def steps() -> None:
        issue = provider.view_issue(issue_id)
        _require_merged(session, _parse_note(issue.body, issue_id), request.pr_number)
        try:
            _transfer_checks(session, issue, launcher.main_checkout)
        except FollowUpError as exc:
            raise CloseStoppedError(str(exc), resume=f"{exc.fix}. {session.resume}") from exc
        if issue.state != "closed":
            _close_issue(session)
        session.record("close_result", "closed")
        _mark_done(session, launcher.main_checkout, script)
        session.record(
            "tmp_cleanup_result",
            delete_issue_tmp_dir(
                issue_id,
                start_dir=launcher.main_checkout,
                default_branch=session.default_branch,
                via_harness=request.via_harness,
                environ=request.environ,
            ),
        )

    return session.run(steps)


def _close_issue(session: CloseSession) -> None:
    try:
        session.provider.close_issue(session.issue_id, reason="completed")
    except GitHubProviderError:
        session.record("close_result", f"close failed ({_NEEDS_ACTION})")
        raise


def _mark_done(session: CloseSession, main: Path, script: str) -> None:
    outcome = mark_for_checkout(main, session.provider, "mark-done", session.issue_id)
    if outcome.exit_code != 0:
        session.mark_done_exit_code = outcome.exit_code
        session.record("watch_labels_result", "failed (rerun needed)")
        raise CloseStoppedError(
            f"adding state:done failed (exit {outcome.exit_code}): {outcome.message}",
            resume=(
                "The Issue is already closed. Fix the cause, then rerun only this command: "
                f"{script} close mark-done {session.issue_id}"
            ),
        )
    session.record("watch_labels_result", "skipped" if outcome.skipped else "mark-done done")


# ============================================================
# 確認項目の引き継ぎ
# ============================================================


def _transfer_checks(session: CloseSession, parent: Issue, main: Path) -> None:
    """親に残る確認項目を follow-up Issue に引き継ぐ。

    状態は持たない。親の印と open な Issue の題名から、済んだところを判断する。

    Raises:
        FollowUpError: 親か follow-up を人が直さないと続けられない。
        CloseStoppedError: ラベルを付けられない。
        GitHubProviderError: GitHub の読み書きに失敗した。
    """
    checks = read_checks(parent.body)
    if not checks.items:
        session.record("follow_up_result", "none")
        return
    note = "".join(f' (includes items under "{name}")' for name in checks.other_headings)
    marked = _marked_follow_up(session, parent)
    follow_up = marked or _titled_follow_up(session, parent)
    if follow_up is None:
        follow_up = _create_follow_up(session, parent, checks, main)
        session.record("follow_up_result", f"created: {follow_up.id}{note}")
        _require_usable(follow_up, parent)
    else:
        _require_usable(follow_up, parent)
        session.record("follow_up_result", f"reused: {follow_up.id}{note}")
    outcome = mark_for_checkout(main, session.provider, "mark-follow-up", follow_up.id)
    if outcome.exit_code != 0:
        raise CloseStoppedError(
            f"adding the label to the follow-up Issue #{follow_up.id} failed "
            f"(exit {outcome.exit_code}): {outcome.message}"
        )
    if marked is None:
        _mark_parent(session, parent, follow_up.id)


def _marked_follow_up(session: CloseSession, parent: Issue) -> Issue | None:
    ids = follow_up_ids(parent.body)
    if len(ids) > 1:
        raise FollowUpError(
            f"the parent Issue body has {len(ids)} follow-up markers: "
            + ", ".join(f"#{found}" for found in ids),
            fix="Keep only the marker line of the right follow-up Issue in the parent Issue body",
        )
    return session.provider.view_issue(ids[0]) if ids else None


def _titled_follow_up(session: CloseSession, parent: Issue) -> Issue | None:
    title = follow_up_title(session.issue_id, parent.title)
    found = [
        issue
        for issue in session.provider.search_issues_all(labels=[], state="open")
        if issue.title == title
    ]
    if len(found) > 1:
        raise FollowUpError(
            f"{len(found)} open Issues have the title of the follow-up: "
            + ", ".join(f"#{issue.id}" for issue in found),
            fix="Close or rename all of them but the right one",
        )
    return found[0] if found else None


def _create_follow_up(session: CloseSession, parent: Issue, checks: Checks, main: Path) -> Issue:
    body = build_follow_up_body(
        checks,
        parent_id=session.issue_id,
        parent_title=parent.title,
        language=session.config.output.language,
        doc_exists=lambda ref: (main / ref).is_file(),
    )
    return session.provider.create_issue(
        title=follow_up_title(session.issue_id, parent.title), body=body
    )


def _require_usable(follow_up: Issue, parent: Issue) -> None:
    """follow-up が open で、題名が合い、親を指す印がちょうど 1 行あることを確かめる。"""
    title = follow_up_title(parent.id, parent.title)
    markers = count_parent_markers(follow_up.body, parent.id)
    problems = []
    if follow_up.state != "open":
        problems.append(f"it is not open (state: {follow_up.state})")
    if follow_up.title != title:
        problems.append(f"its title is not {title!r}")
    if markers != 1:
        problems.append(f"its body has {markers} parent marker lines for #{parent.id}, not 1")
    if problems:
        raise FollowUpError(
            f"the follow-up Issue #{follow_up.id} cannot be used: {'; '.join(problems)}",
            fix=(
                f"Correct #{follow_up.id} (open, with that title and exactly one line "
                f"`<!-- kaji-follow-up-parent: #{parent.id} -->`), or check the items that are done "
                f"in the parent Issue, or, to use another follow-up, remove the marker line of "
                f"#{follow_up.id} from the parent Issue and rename #{follow_up.id}"
            ),
        )


def _mark_parent(session: CloseSession, parent: Issue, follow_up_id: str) -> None:
    """親の本文の末尾に印を加える。読んだ後に編集されていたら、上書きせずに止まる。"""
    provider = session.provider
    if provider.view_issue(parent.id).body != parent.body:
        raise FollowUpError(
            "the parent Issue body was edited during the transfer, so the marker was not added",
            fix=(
                f"The follow-up Issue #{follow_up_id} was made from the earlier body and is used as "
                "it is. If the edit changed the checks or their timing, correct them in "
                f"#{follow_up_id} by hand"
            ),
        )
    marker = follow_up_marker(follow_up_id)
    updated = provider.edit_issue(parent.id, body=f"{parent.body}{_blank(parent.body)}{marker}\n")
    if follow_up_ids(updated.body) != [follow_up_id]:
        raise FollowUpError(
            f"the updated parent Issue body does not have exactly one marker, for #{follow_up_id}",
            fix=f"Check that the parent Issue body has one line `{marker}`",
        )


def _blank(body: str) -> str:
    """末尾に加える行との間に、空行を 1 つ置くための改行を返す。"""
    if body.endswith(("\n\n", "\n\r\n")):
        return ""
    return "\n" if body.endswith("\n") else "\n\n"


# ============================================================
# 共通の確認
# ============================================================


def _require_main_checkout(session: CloseSession, cwd: Path) -> Path:
    """main checkout を選び、実行場所がそこであることを確かめる。

    worktree を削除した後も次のコマンドを起動できるように、実行場所も条件にする。
    """
    main = select_main_checkout(cwd, session.default_branch)
    if cwd.resolve() != main:
        raise CloseStoppedError(
            f"this command must start in the main checkout {main}, not in {cwd}. Start the close "
            "step with the main checkout as the working directory, and do not put `cd` before it"
        )
    return main


def _read_note(session: CloseSession) -> WorktreeNote:
    return _parse_note(session.provider.view_issue(session.issue_id).body, session.issue_id)


def _parse_note(body: str, issue_id: str) -> WorktreeNote:
    try:
        return read_worktree_note(body, issue_id)
    except ValueError as exc:
        raise CloseStoppedError(str(exc)) from exc


def _require_head_branch(pull_request: PullRequest, note: WorktreeNote) -> None:
    if pull_request.head_branch != note.branch or pull_request.is_cross_repository:
        raise CloseStoppedError(
            f"PR #{pull_request.number} is not from branch {note.branch} of this repository "
            f"(head: {pull_request.head_branch})"
        )


def _require_merged(session: CloseSession, note: WorktreeNote, pr_number: int) -> None:
    pull_request = session.provider.view_pull_request(pr_number)
    _require_head_branch(pull_request, note)
    if pull_request.state != "MERGED":
        raise CloseStoppedError(
            f"PR #{pr_number} is not merged (state: {pull_request.state})",
            resume=f"Check that --pr is right. Merge PR #{pr_number} before this command",
        )
    session.record("pr_merge_result", "merged")


def _git(directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(directory), *args],
        capture_output=True,
        text=True,
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
    )


def _detail(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
