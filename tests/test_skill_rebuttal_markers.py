"""反論の決まり（Issue #591）で skill に置いた外部レビューの対応付けを実 ``bash`` / ``jq`` で検証する。

ブロックは 1 行目の ``# rebuttal: <tag>`` で特定する（subprocess のため large_local）。
Issue コメントの verdict marker の読み取りは ``kaji issue read-verdicts`` が行い、
``tests/test_verdict_history.py`` が検証する（Issue #720）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_issue_close_reviewed_sha import extract_shell_blocks

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _REPO_ROOT / ".claude" / "skills"

pytestmark = [pytest.mark.large, pytest.mark.large_local]


def _result(proc: subprocess.CompletedProcess[str]) -> str:
    assert proc.returncode == 0, proc.stderr + proc.stdout
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT=")]
    assert len(lines) == 1, proc.stdout
    return lines[0].removeprefix("RESULT=")


# ============================================================
# pr-fix: 外部レビューの指摘をレビュー ID で対応付ける
# ============================================================

# 実際の kaji CLI（kaji pr reviews / review-comments）を偽 gh の上で動かし、skill と CLI の結合まで確かめる。
# 偽 gh は gh api --paginate --slurp に、fixture 配列を 30 件ずつのページに分けて [[...], [...]] の形で返す。
_FAKE_GH = """#!/bin/bash
set -eu
[ "$1" = "api" ] && [ "$2" = "--paginate" ] && [ "$3" = "--slurp" ] && [ $# -eq 4 ] \
  || { echo "unexpected: $*" >&2; exit 2; }
case "$4" in
  repos/o/r/pulls/7/reviews) data="$FIXTURE_DIR/reviews.json"; name=reviews ;;
  repos/o/r/pulls/7/comments) data="$FIXTURE_DIR/review-comments.json"; name=review-comments ;;
  *) echo "unexpected path: $4" >&2; exit 2 ;;
esac
if [ "${FAIL_ON:-}" = "$name" ]; then
  jq -c '[.[:30]]' "$data"
  echo "HTTP 502" >&2
  exit 1
fi
jq -c 'if length == 0 then [[]] else [range(0; length; 30) as $i | .[$i:$i+30]] end' "$data"
"""

_FAKE_KAJI = """#!/bin/bash
cd "$KAJI_REPO" && exec "$KAJI_PYTHON" -m kaji_harness.cli_main "$@"
"""

_KAJI_CONFIG = """[paths]
skill_dir = ".claude/skills"
artifacts_dir = ".kaji/artifacts"

[execution]
default_timeout = 60

[provider]
type = "github"

[provider.github]
repo = "o/r"
"""


def _run_pr_fix(
    reviews: object, comments: object, tmp_path: Path, fail_on: str = ""
) -> subprocess.CompletedProcess[str]:
    assert shutil.which("jq"), "jq is required"
    text = (_SKILLS / "kaji-pr-fix" / "SKILL.md").read_text(encoding="utf-8")
    blocks = [
        b
        for b in extract_shell_blocks(text)
        if b.lstrip().startswith("# rebuttal: pr-fix-external-review")
    ]
    assert len(blocks) == 1, len(blocks)
    repo = tmp_path / "repo"
    (repo / ".kaji" / "artifacts").mkdir(parents=True)
    (repo / ".claude" / "skills").mkdir(parents=True)
    (repo / ".kaji" / "config.toml").write_text(_KAJI_CONFIG, encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("kaji", _FAKE_KAJI), ("gh", _FAKE_GH)):
        fake = bin_dir / name
        fake.write_text(body, encoding="utf-8")
        fake.chmod(0o755)
    (tmp_path / "reviews.json").write_text(json.dumps(reviews), encoding="utf-8")
    (tmp_path / "review-comments.json").write_text(json.dumps(comments), encoding="utf-8")
    script = blocks[0].replace("[pr_id]", "7")
    script += '\nprintf "RESULT=%s\\n" "$REVIEW_ID"\n'
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "PYTHONPATH": str(_REPO_ROOT),
        "KAJI_REPO": str(repo),
        "KAJI_PYTHON": sys.executable,
        "FIXTURE_DIR": str(tmp_path),
        "FAIL_ON": fail_on,
    }
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, timeout=60, check=False, env=env
    )


def _review(review_id: int, state: str, body: str) -> dict[str, object]:
    return {
        "id": review_id,
        "user": {"login": "alice"},
        "state": state,
        "submitted_at": f"2026-11-01T00:{review_id // 60 % 60:02d}:{review_id % 60:02d}Z",
        "body": body,
    }


def _comment(comment_id: int, review_id: int, body: str, reply_to: int | None = None) -> dict:
    return {
        "id": comment_id,
        "pull_request_review_id": review_id,
        "in_reply_to_id": reply_to,
        "path": "a.py",
        "line": 1,
        "body": body,
        "user": {"login": "alice"},
    }


def test_pr_fix_maps_only_latest_changes_requested_review(tmp_path: Path) -> None:
    """同じレビュアーの 2 件の Changes Requested のうち、最新のレビューに属する根コメントだけを拾う。"""
    reviews = [
        _review(101, "CHANGES_REQUESTED", "古いレビュー本文"),
        _review(102, "COMMENTED", "途中のコメント"),
        _review(103, "CHANGES_REQUESTED", "新しいレビュー本文"),
        _review(104, "COMMENTED", "後のコメントだけのレビュー"),
    ]
    comments = [
        _comment(1, 101, "古いレビューの inline"),
        _comment(2, 103, "新しいレビューの inline A"),
        _comment(3, 104, "別レビューの inline"),
        _comment(4, 103, "新しいレビュー内の返信", reply_to=2),
        _comment(5, 103, "新しいレビューの inline B"),
    ]
    proc = _run_pr_fix(reviews, comments, tmp_path)
    assert _result(proc) == "103"
    assert "新しいレビュー本文" in proc.stdout
    assert "新しいレビューの inline A" in proc.stdout
    assert "新しいレビューの inline B" in proc.stdout
    assert proc.stdout.index("inline A") < proc.stdout.index("inline B")
    for other in ("古いレビュー本文", "古いレビューの inline", "別レビューの inline", "返信"):
        assert other not in proc.stdout
    # 返信先（Step 5.1）は最新レビューの根コメント 2・5 だけ。古いレビューの 1、別レビューの 3、返信の 4 は含まない
    reply = [ln for ln in proc.stdout.splitlines() if ln.startswith("REPLY_IDS=")]
    assert reply == ["REPLY_IDS=2 5"], proc.stdout


def test_pr_fix_maps_when_both_lists_fit_in_first_page(tmp_path: Path) -> None:
    """レビュー・inline comment がともに 29 件なら 1 ページに収まり、最新レビューと根コメントを選ぶ。"""
    reviews = [_review(1, "CHANGES_REQUESTED", "古いレビュー本文")]
    reviews += [_review(i, "COMMENTED", f"コメント {i}") for i in range(2, 29)]
    reviews += [_review(29, "CHANGES_REQUESTED", "最新本文")]
    comments = [_comment(i, 1, f"古いレビューの inline {i}") for i in range(1, 27)]
    comments += [_comment(28, 29, "最新の inline B"), _comment(27, 29, "最新の inline A")]
    comments += [_comment(29, 29, "最新の返信", reply_to=27)]
    assert len(reviews) == 29 and len(comments) == 29
    proc = _run_pr_fix(reviews, comments, tmp_path)
    assert _result(proc) == "29"
    assert "REPLY_IDS=27 28" in proc.stdout
    assert "最新本文" in proc.stdout
    assert proc.stdout.index("最新の inline A") < proc.stdout.index("最新の inline B")
    for other in ("古いレビュー本文", "古いレビューの inline", "最新の返信"):
        assert other not in proc.stdout


def test_pr_fix_maps_latest_review_and_root_comments_on_second_page(tmp_path: Path) -> None:
    """最新の Changes Requested（ID 31）と、その根コメントが 2 ページ目にあっても ABORT せず対応付ける（Issue #597）。"""
    reviews = [
        _review(i, "CHANGES_REQUESTED", "古いレビュー本文")
        if i == 2
        else _review(i, "COMMENTED", f"コメント {i}")
        for i in range(1, 31)
    ]
    reviews += [_review(31, "CHANGES_REQUESTED", "最新本文")]
    comments = [_comment(1, 31, "最新の inline 1 ページ目")]
    comments += [_comment(i, 2, f"古いレビューの inline {i}") for i in range(2, 31)]
    comments += [
        _comment(31, 31, "最新の inline 2 ページ目"),
        _comment(32, 31, "最新の返信", reply_to=31),
        _comment(33, 2, "古いレビューの inline 33"),
    ]
    assert len(reviews) == 31 and len(comments) == 33
    proc = _run_pr_fix(reviews, comments, tmp_path)
    # REVIEW_ID は引用符なしの 31 で、数字の検査を通る
    assert _result(proc) == "31"
    assert "最新本文" in proc.stdout
    assert "最新の inline 1 ページ目" in proc.stdout
    assert "最新の inline 2 ページ目" in proc.stdout
    assert "REPLY_IDS=1 31" in proc.stdout
    for other in ("古いレビュー本文", "古いレビューの inline", "最新の返信", "status: ABORT"):
        assert other not in proc.stdout


def test_pr_fix_aborts_without_changes_requested(tmp_path: Path) -> None:
    proc = _run_pr_fix([_review(101, "APPROVED", "ok")], [], tmp_path)
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout


@pytest.mark.parametrize("fail_on", ["reviews", "review-comments"])
def test_pr_fix_aborts_on_fetch_failure(tmp_path: Path, fail_on: str) -> None:
    """レビュー・inline comment のどちらかで途中のページの取得に失敗したら、一部だけで番号を振らずに ABORT する。"""
    reviews = [_review(i, "COMMENTED", f"コメント {i}") for i in range(1, 31)]
    reviews += [_review(31, "CHANGES_REQUESTED", "最新本文")]
    comments = [_comment(i, 31, f"inline {i}") for i in range(1, 32)]
    proc = _run_pr_fix(reviews, comments, tmp_path, fail_on=fail_on)
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout
    assert "最新本文" not in proc.stdout
