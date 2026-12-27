"""Entry module for the `kaji-review-poll` skill (exec_script dispatch).

env から argv 変換と PR / head 解決を担当し、polling 本体である
``codex_review_poll.main()`` に委譲する薄い shim。polling ロジックには手を入れず、
``KAJI_VERDICT_PATH`` から承認証跡の保存先 ``--evidence-path`` を導出して渡すだけ
（Issue #204 スコープ境界、Issue #429）。

ABORT verdict は **stdout に emit して return 0**。``gh`` CLI 不在のような
catastrophic 失敗は raise させ harness 側で ``ScriptExecutionError`` として
fail-loud に扱わせる（exit code と verdict の優先順位は設計書参照）。

PR は、ほかの工程と同じ決め方（``pull_request_target``）で決める。PR もレビューも、実行した場所の
設定の ``[provider.github] repo`` から読む。git remote が fork を指していても対象を保つためである
（Issue #816）。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from kaji_harness.config import KajiConfig
from kaji_harness.errors import PullRequestTargetError
from kaji_harness.gh import GhCall, run_gh
from kaji_harness.providers import GitHubProvider, get_provider
from kaji_harness.pull_request_target import resolve_open_pull_request
from kaji_harness.review_poll_evidence import EVIDENCE_FILENAME

from . import codex_review_poll

_CHECK_MANUALLY = "Check the review-poll skill env and the PR state manually, then rerun."


def _abort(reason: str, evidence: str, suggestion: str = _CHECK_MANUALLY) -> int:
    sys.stdout.write(
        "---VERDICT---\n"
        "status: ABORT\n"
        f"reason: |\n  {reason}\n"
        f"evidence: |\n  {evidence}\n"
        f"suggestion: |\n  {suggestion}\n"
        "---END_VERDICT---\n"
    )
    return 0


def _configured_provider(start_dir: Path) -> GitHubProvider:
    """``start_dir`` の設定から provider を作る。

    Raises:
        ConfigNotFoundError: 設定がない。
        ConfigLoadError: 設定を読めない。
        ValueError: ``[provider]`` がない、または ``repo`` が空。
    """
    provider = get_provider(KajiConfig.discover(start_dir=start_dir))
    assert isinstance(provider, GitHubProvider)
    return provider


def _gh_raw(args: list[str], cwd: str | None = None) -> str:
    """``gh`` を実行し ``--jq`` スカラーの生 stdout を返す（json.loads しない）。

    ``gh pr view --jq '.commits[-1].committedDate'`` 等は string scalar を
    クォートなし生文字列で出力する。失敗は raise（catastrophic）。
    """
    result: subprocess.CompletedProcess[str] = run_gh(
        args, call=GhCall.READ, check=True, capture_output=True, text=True, cwd=cwd
    )
    return result.stdout.strip()


def main(argv: list[str] | None = None) -> int:
    """見張る PR と head を決めて codex_review_poll.main へ委譲。

    Args:
        argv: 未使用。harness は env のみ渡す。テスト互換のため受け取る。
    """
    del argv  # 互換用、env-driven なので未使用

    provider_type = os.environ.get("KAJI_PROVIDER_TYPE", "")
    if provider_type != "github":
        return _abort(
            "review-poll requires provider.type='github' (codex auto-review is GitHub-only).",
            f"provider_type was {provider_type!r}",
        )

    issue_id = os.environ.get("KAJI_ISSUE_ID", "")
    if not issue_id:
        return _abort(
            "KAJI_ISSUE_ID env is required to resolve PR.",
            "KAJI_ISSUE_ID was empty",
        )

    worktree_dir = os.environ.get("KAJI_WORKTREE_DIR", "")
    # Issue #218: worktree dir 不存在を Python traceback ではなく ABORT verdict に変換
    if worktree_dir and not Path(worktree_dir).is_dir():
        return _abort(
            "worktree directory does not exist.",
            f"KAJI_WORKTREE_DIR={worktree_dir!r}",
        )

    provider = _configured_provider(Path(worktree_dir) if worktree_dir else Path.cwd())
    owner, _, repo = provider.repo.partition("/")
    if not owner or not repo or "/" in repo:
        return _abort(
            "[provider.github] repo is not in 'owner/name' form.",
            f"repo={provider.repo!r}",
        )

    try:
        target = resolve_open_pull_request(provider, issue_id)
    except PullRequestTargetError as exc:
        return _abort(
            "PR not resolved: there is no single open PR to watch.",
            str(exc),
            "Fix what the evidence shows, then resume with "
            f"`kaji run <workflow> {issue_id} --from review-poll`.",
        )

    # head committed_at を取得（--jq スカラーは生日付文字列。json.loads 不可）
    head_committed_at = _gh_raw(
        [
            "pr",
            "view",
            str(target.number),
            "--json",
            "commits",
            "--jq",
            ".commits[-1].committedDate",
            "--repo",
            provider.repo,
        ],
        cwd=worktree_dir or None,
    )
    if not head_committed_at:
        return _abort(
            "head committed_at unavailable: pr commits[-1].committedDate missing.",
            f"pr_id={target.number}",
        )

    poll_argv = [
        "--pr",
        str(target.number),
        "--owner",
        owner,
        "--repo",
        repo,
        "--head-sha",
        target.head_sha,
        "--head-committed-at",
        head_committed_at,
    ]
    # Issue #429: PASS 時の承認証跡は step attempt dir（verdict.yaml の隣）に保存する。
    # KAJI_VERDICT_PATH がない手動実行では渡さず、poller 側が PASS を ABORT に変える。
    verdict_path = os.environ.get("KAJI_VERDICT_PATH", "").strip()
    if verdict_path:
        poll_argv += ["--evidence-path", str(Path(verdict_path).parent / EVIDENCE_FILENAME)]
    return codex_review_poll.main(poll_argv)


if __name__ == "__main__":
    raise SystemExit(main())
