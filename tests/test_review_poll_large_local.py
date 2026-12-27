"""Large (local) tests: `review_poll_entry` を実 subprocess として端から端まで検証する (Issue #429).

stub の `gh` / `git` 実行ファイルを `PATH` の先頭に置き、`gh` に fixture JSON を返させる。`git` は、
呼ばれたら失敗する（扱う repository は設定から決め、git remote を読まない。Issue #816）。
env の解釈 → argv の受け渡し → 取得 / 判定 → 証跡の保存 → stdout の verdict という経路を
実プロセスで通す。実 GitHub API（bot の非同期応答）に依存する確認は、ワークフロー完了後の
確認項目として実 PR で行う（CI で再現できないため恒久テストにしない）。
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from kaji_harness.review_poll_evidence import EVIDENCE_FILENAME, load_evidence
from kaji_harness.verdict import parse_verdict_block
from tests.runstate_helpers import write_config

pytestmark = [pytest.mark.large, pytest.mark.large_local]

REPO_ROOT = Path(__file__).resolve().parent.parent
HEAD = "91d11b151e50a90ff02ffd427205f78017205bb4"
HEAD_AT = "2026-09-08T01:23:50Z"
BOT = {"id": 199175422, "login": "chatgpt-codex-connector[bot]"}
PR_URL = "https://github.com/owner/repo/pull/163"
VALID_STATUSES = {"PASS", "RETRY", "BACK_FALLBACK", "ABORT"}

_GH_STUB = """
import json, os, sys

data = json.load(open(os.environ["STUB_DATA"]))
args = sys.argv[1:]
if args[:1] in (["issue"], ["pr"]) and args[args.index("--repo") + 1] != "owner/repo":
    sys.exit("the PR must be looked up in the configured repo: %r" % (args,))
if args[:3] == ["issue", "view", "162"]:
    note = "> [!NOTE]\\n> **Worktree**: `../kaji-fix-162`\\n> **Branch**: `fix/162`\\n"
    print(json.dumps({"number": 162, "title": "t", "body": note, "state": "OPEN", "labels": []}))
    sys.exit(0)
if args[:2] == ["pr", "list"]:
    assert args[args.index("--head") + 1] == "fix/162", args
    print(json.dumps([{"number": 163, "url": data["pulls"]["html_url"], "state": "OPEN",
                       "headRefName": "fix/162", "headRefOid": data["pr_view"]["headRefOid"],
                       "isCrossRepository": False}]))
    sys.exit(0)
if args[:3] == ["pr", "view", "163"]:
    assert args[args.index("--jq") + 1] == ".commits[-1].committedDate", args
    print(data["pr_view"]["committedDate"])
    sys.exit(0)
if args[:1] != ["api"]:
    sys.exit("unexpected gh invocation: %r" % (args,))
if args[:2] == ["api", "graphql"]:
    if "graphql" not in data:
        sys.exit("unexpected graphql call: %r" % (args,))
    if "number=163" not in args or "owner=owner" not in args or "name=repo" not in args:
        sys.exit("unexpected graphql variables: %r" % (args,))
    print(json.dumps(data["graphql"]))
    sys.exit(0)
path = args[-1]
paginated = "--paginate" in args and "--slurp" in args
if path.endswith("/pulls/163"):
    print(json.dumps(data["pulls"]))
else:
    kind = path.rsplit("/", 1)[1]
    pages = data["pages"][kind]
    if not paginated:
        sys.exit("list endpoint %s must be fetched with --paginate --slurp" % path)
    print(json.dumps(pages))
"""

_GIT_STUB = """
import sys

sys.exit("unexpected git invocation: %r" % (sys.argv[1:],))
"""


def _write_stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f"#!{sys.executable}\n{textwrap.dedent(body)}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


_REVIEW_STATE = (
    '<!-- codex-review-state:v1 {"code_review":{"commit_sha":"' + HEAD + '",'
    '"has_any_findings":false,"has_unresolved_findings":false,"status":"completed"},'
    '"security_review":{"commit_sha":null,"has_any_findings":null,'
    '"has_unresolved_findings":null,"status":null}} -->\n'
)
# Issue #557: security_review が head の completed / has_any_findings=null
_REVIEW_STATE_SECURITY_NULL = (
    '<!-- codex-review-state:v1 {"code_review":{"commit_sha":"' + HEAD + '",'
    '"has_any_findings":false,"has_unresolved_findings":false,"status":"completed"},'
    '"security_review":{"commit_sha":"' + HEAD + '","has_any_findings":null,'
    '"has_unresolved_findings":null,"status":"completed"}} -->\n'
)


def _summary_comment(review_state: str = _REVIEW_STATE) -> dict[str, Any]:
    body = (
        "<!-- codex-pull-request-review-summary -->\n"
        + review_state
        + "\n## Codex Review Summary\n\n"
        "| Review | Status | Commit | Review trigger |\n| --- | --- | --- | --- |\n"
        "| 📝 **Code Review** | ✅ **Completed** "
        '<relative-time datetime="2026-09-08T01:33:32.391219Z">x</relative-time> '
        "| `91d11b1` | PR opened |\n"
    )
    return {
        "id": 5577710898,
        "html_url": f"{PR_URL}#issuecomment-5577710898",
        "user": BOT,
        "created_at": "2026-09-08T01:30:05Z",
        "updated_at": "2026-09-08T01:33:33Z",
        "body": body,
    }


def _plus_one() -> dict[str, Any]:
    return {"id": 4242, "user": BOT, "content": "+1", "created_at": "2026-09-08T01:33:35Z"}


def _data(*, pr_head: str = HEAD, review_state: str = _REVIEW_STATE) -> dict[str, Any]:
    return {
        "pulls": {"head": {"sha": pr_head}, "state": "open", "html_url": PR_URL},
        "pr_view": {"headRefOid": HEAD, "committedDate": HEAD_AT},
        # 各リストを 2 ページに分け、2 ページ目にしかないシグナルも拾えることを確かめる
        "pages": {
            "reactions": [[], [_plus_one()]],
            "reviews": [[], []],
            "comments": [[], [_summary_comment(review_state)]],
        },
    }


def _review_threads(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "data": {
            "repository": {
                "pullRequest": {
                    "reviewThreads": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "nodes": nodes,
                    }
                }
            }
        }
    }


def _security_null_data(threads: list[dict[str, Any]]) -> dict[str, Any]:
    return {**_data(review_state=_REVIEW_STATE_SECURITY_NULL), "graphql": _review_threads(threads)}


def _run_entry(
    tmp_path: Path, data: dict[str, Any], *, with_verdict_path: bool = True
) -> tuple[subprocess.CompletedProcess[str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_stub(bin_dir, "gh", _GH_STUB)
    _write_stub(bin_dir, "git", _GIT_STUB)
    data_path = tmp_path / "stub-data.json"
    data_path.write_text(json.dumps(data), encoding="utf-8")

    attempt_dir = tmp_path / "steps" / "review-poll" / "attempt-001"
    attempt_dir.mkdir(parents=True)
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    config = write_config(worktree)
    config.write_text(config.read_text().replace("owner/name", "owner/repo"), encoding="utf-8")

    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": str(REPO_ROOT),
        "STUB_DATA": str(data_path),
        "KAJI_PROVIDER_TYPE": "github",
        "KAJI_ISSUE_ID": "162",
        "KAJI_WORKTREE_DIR": str(worktree),
    }
    env.pop("KAJI_VERDICT_PATH", None)
    if with_verdict_path:
        env["KAJI_VERDICT_PATH"] = str(attempt_dir / "verdict.yaml")

    proc = subprocess.run(
        [sys.executable, "-m", "kaji_harness.scripts.review_poll_entry"],
        env=env,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return proc, attempt_dir / EVIDENCE_FILENAME


class TestReviewPollEntryEndToEnd:
    def test_pass_saves_head_bound_evidence_and_verdict(self, tmp_path: Path) -> None:
        proc, evidence_path = _run_entry(tmp_path, _data())
        assert proc.returncode == 0, proc.stderr

        verdict = parse_verdict_block(proc.stdout, VALID_STATUSES)
        assert verdict is not None and verdict.status == "PASS", proc.stdout
        assert f"head_sha={HEAD}" in verdict.evidence
        assert "pr=owner/repo#163" in verdict.evidence
        assert f"evidence_path={evidence_path}" in verdict.evidence

        evidence = load_evidence(evidence_path)
        assert evidence.repository.owner == "owner" and evidence.repository.name == "repo"
        assert evidence.pull_request.number == 163
        assert evidence.reviewed_head.sha == HEAD
        assert evidence.approval.reaction.id == 4242
        assert evidence.approval.review_state.comment_id == 5577710898

    def test_state_pass_saves_v3_evidence_without_deprecation(self, tmp_path: Path) -> None:
        # stub は graphql を持たない: security の null 経路でなければ reviewThreads を引かない
        proc, evidence_path = _run_entry(tmp_path, _data())
        assert proc.returncode == 0, proc.stderr

        verdict = parse_verdict_block(proc.stdout, VALID_STATUSES)
        assert verdict is not None and verdict.status == "PASS", proc.stdout
        assert f"head_sha={HEAD}" in verdict.evidence

        evidence = load_evidence(evidence_path)
        assert evidence.schema_version == 3
        assert evidence.checks.security_null_checks is None
        assert evidence.reviewed_head.sha == HEAD
        assert evidence.approval.reaction.id == 4242
        assert "deprecation" not in proc.stderr

    def test_head_moved_after_resolution_aborts_without_evidence(self, tmp_path: Path) -> None:
        # entry が解決した head と、API が返す現在の head が違う（push された）
        proc, evidence_path = _run_entry(tmp_path, _data(pr_head="1" * 40))
        assert proc.returncode == 0, proc.stderr
        verdict = parse_verdict_block(proc.stdout, VALID_STATUSES)
        assert verdict is not None and verdict.status == "ABORT", proc.stdout
        assert "head changed" in verdict.evidence
        assert not evidence_path.exists()

    def test_pass_condition_without_verdict_path_aborts(self, tmp_path: Path) -> None:
        proc, _ = _run_entry(tmp_path, _data(), with_verdict_path=False)
        assert proc.returncode == 0, proc.stderr
        verdict = parse_verdict_block(proc.stdout, VALID_STATUSES)
        assert verdict is not None and verdict.status == "ABORT", proc.stdout
        assert "evidence unavailable" in verdict.evidence
        assert not list(tmp_path.rglob(EVIDENCE_FILENAME))


class TestReviewPollEntrySecurityNull:
    """Issue #557: security_review の completed/null を条件付きで受け入れる経路を実プロセスで通す。"""

    def test_null_without_unresolved_bot_thread_passes_with_v3_evidence(
        self, tmp_path: Path
    ) -> None:
        proc, evidence_path = _run_entry(tmp_path, _security_null_data([]))
        assert proc.returncode == 0, proc.stderr
        verdict = parse_verdict_block(proc.stdout, VALID_STATUSES)
        assert verdict is not None and verdict.status == "PASS", proc.stdout

        evidence = load_evidence(evidence_path)
        assert evidence.schema_version == 3
        assert evidence.approval.review_state.security_review.has_any_findings is None
        checks = evidence.checks.security_null_checks
        assert checks is not None
        assert (checks.unresolved_head_bot_threads, checks.bot_non_summary_issue_comments) == (0, 0)

    def test_unresolved_head_bot_thread_falls_back_without_evidence(self, tmp_path: Path) -> None:
        thread = {
            "isResolved": False,
            "comments": {
                "pageInfo": {"hasNextPage": False},
                "nodes": [
                    {
                        "author": {"__typename": "Bot", "databaseId": BOT["id"]},
                        "commit": {"oid": HEAD},
                        "originalCommit": {"oid": HEAD},
                    }
                ],
            },
        }
        proc, evidence_path = _run_entry(tmp_path, _security_null_data([thread]))
        assert proc.returncode == 0, proc.stderr
        verdict = parse_verdict_block(proc.stdout, VALID_STATUSES)
        assert verdict is not None and verdict.status == "BACK_FALLBACK", proc.stdout
        assert "unresolved_head_bot_threads=1" in verdict.evidence
        assert not evidence_path.exists()


# Issue #572: PR #571 の実 summary（code_review が head で failed、security_review が completed/null）
PR571_HEAD = "476c7b51c7a6ef3abb0f5eda61b6507f5152ae2e"
PR571_HEAD_AT = "2026-11-14T07:55:36Z"
PR571_COMMENTS = json.loads(
    (REPO_ROOT / "tests" / "fixtures" / "codex_review_poll" / "kaji_pr571_comments.json").read_text(
        encoding="utf-8"
    )
)


def _pr571_failed_data() -> dict[str, Any]:
    eyes = {"id": 572, "user": BOT, "content": "eyes", "created_at": "2026-11-14T08:00:00Z"}
    return {
        "pulls": {"head": {"sha": PR571_HEAD}, "state": "open", "html_url": PR_URL},
        "pr_view": {"headRefOid": PR571_HEAD, "committedDate": PR571_HEAD_AT},
        "pages": {
            "reactions": [[eyes]],
            "reviews": [[]],
            "comments": [PR571_COMMENTS],
        },
    }


class TestReviewPollEntryFailedReview:
    """Issue #572: 現在 head の review `failed` は `eyes` が残っていても即時 BACK_FALLBACK。"""

    def test_failed_code_review_falls_back_without_evidence(self, tmp_path: Path) -> None:
        proc, evidence_path = _run_entry(tmp_path, _pr571_failed_data())
        assert proc.returncode == 0, proc.stderr
        verdict = parse_verdict_block(proc.stdout, VALID_STATUSES)
        assert verdict is not None and verdict.status == "BACK_FALLBACK", proc.stdout
        assert "codex-review-state: code review failed on head 476c7b5" in verdict.evidence
        assert not evidence_path.exists()
        assert not list(tmp_path.rglob(EVIDENCE_FILENAME))
