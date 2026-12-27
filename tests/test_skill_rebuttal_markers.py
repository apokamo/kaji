"""``kaji-pr-fix`` に書かれた取得の例を、実 ``bash`` / ``jq`` / ``kaji`` で検証する（Issue #591 / #807）。

差し戻した工程を ``run.log`` から求めるコマンドと、レビュー・根コメントを絞り込むコマンドを、skill の
文面から取り出して実行する（subprocess のため large_local）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _REPO_ROOT / ".claude" / "skills"
_CODEX_ID = 199175422
_HEAD = "41ee8bed" + "0" * 32
_OLD_HEAD = "fbded2d0" + "0" * 32

pytestmark = [pytest.mark.large, pytest.mark.large_local]


def _blocks() -> list[str]:
    text = (_SKILLS / "kaji-pr-fix" / "SKILL.md").read_text(encoding="utf-8")
    return extract_shell_blocks(text)


# ============================================================
# 差し戻した工程を run.log から求める
# ============================================================


def _start(step: str, second: int) -> dict[str, object]:
    return {"ts": f"2026-12-01T00:00:{second:02d}", "event": "step_start", "step_id": step}


def _end(step: str, second: int, status: str, evidence: str = "e") -> dict[str, object]:
    verdict = {"status": status, "evidence": evidence}
    return {**_start(step, second), "event": "step_end", "verdict": verdict}


_WORKFLOW_START = {"ts": "2026-12-01T00:00:00", "event": "workflow_start"}
_POLL = [
    _WORKFLOW_START,
    _start("pr", 1),
    _end("pr", 2, "PASS"),
    _start("review-poll", 3),
    _end("review-poll", 4, "RETRY", "codex-review-state: code review found issues on head 41ee8be"),
    _start("pr-fix", 5),
]


def _sent_back_by(events: list[dict[str, object]], tmp_path: Path) -> object:
    assert shutil.which("jq"), "jq is required"
    blocks = [block for block in _blocks() if "run.log" in block]
    assert len(blocks) == 1, len(blocks)
    log = tmp_path / "run.log"
    log.write_text("".join(f"{json.dumps(event)}\n" for event in events), encoding="utf-8")
    command = blocks[0].replace("[step_id]", "pr-fix").replace("<run_dir>", str(tmp_path))
    proc = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_run_log_gives_the_review_poll_that_sent_the_pr_back(tmp_path: Path) -> None:
    assert _sent_back_by(_POLL, tmp_path) == {
        "step": "review-poll",
        "status": "RETRY",
        "evidence": "codex-review-state: code review found issues on head 41ee8be",
        "started": "2026-12-01T00:00:03",
        "ended": "2026-12-01T00:00:04",
    }


@pytest.mark.parametrize("step", ["review", "pr-verify"])
def test_run_log_gives_the_last_step_before_the_second_fix(step: str, tmp_path: Path) -> None:
    """2 回目の pr-fix では、最初の差し戻しではなく、直前の工程とその実行の時間を返す。"""
    events = [
        *_POLL,
        _end("pr-fix", 6, "PASS"),
        _start(step, 7),
        _end(step, 8, "RETRY"),
        _start("pr-fix", 9),
    ]
    found = _sent_back_by(events, tmp_path)
    assert isinstance(found, dict)
    assert (found["step"], found["status"]) == (step, "RETRY")
    assert (found["started"], found["ended"]) == ("2026-12-01T00:00:07", "2026-12-01T00:00:08")


@pytest.mark.parametrize(
    ("events", "expected"),
    [
        # --from pr-fix で始めた実行
        ([_WORKFLOW_START, _start("pr-fix", 1)], "none"),
        # 別の工程の開始で終わった実行（途中からの再開で、前の実行を見たとき）
        (_POLL[:4], "other"),
        ([_WORKFLOW_START], "other"),
    ],
)
def test_run_log_does_not_name_a_step_that_did_not_send_the_pr_back(
    events: list[dict[str, object]], expected: str, tmp_path: Path
) -> None:
    assert _sent_back_by(events, tmp_path) == expected


# ============================================================
# レビューと根コメントの取得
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


def _fetch(
    command: str,
    reviews: list[dict[str, object]],
    comments: list[dict[str, object]],
    tmp_path: Path,
    fail_on: str = "",
    review_id: int = 0,
) -> subprocess.CompletedProcess[str]:
    """skill に書かれた ``command`` で始まる取得の例を、偽 gh の上の実際の kaji で実行する。"""
    assert shutil.which("jq"), "jq is required"
    lines = [line for block in _blocks() for line in block.splitlines()]
    examples = [line.strip() for line in lines if line.strip().startswith(f"{command} ")]
    assert len(examples) == 1, examples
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
    script = examples[0]
    for placeholder, value in (
        ("[pr_id]", "7"),
        ("<head>", _HEAD),
        ("<review id>", str(review_id)),
    ):
        script = script.replace(placeholder, value)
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


def _ids(proc: subprocess.CompletedProcess[str]) -> list[int]:
    assert proc.returncode == 0, proc.stderr
    return [item["id"] for item in json.loads(proc.stdout)]


def _review(
    review_id: int, state: str, *, user_id: int = 1, head: str = _HEAD, second: int | None = None
) -> dict[str, object]:
    at = review_id if second is None else second
    return {
        "id": review_id,
        "html_url": f"https://example.com/{review_id}",
        "user": {"id": user_id, "login": f"user-{user_id}"},
        "state": state,
        "commit_id": head,
        "submitted_at": f"2026-11-01T00:{at // 60 % 60:02d}:{at % 60:02d}Z",
        "body": f"review {review_id}",
    }


def _comment(comment_id: int, review_id: int, reply_to: int | None = None) -> dict[str, object]:
    return {
        "id": comment_id,
        "pull_request_review_id": review_id,
        "in_reply_to_id": reply_to,
        "path": "a.py",
        "line": 1,
        "body": f"comment {comment_id}",
        "user": {"id": 1, "login": "user-1"},
    }


def test_reviews_example_returns_only_the_candidates(tmp_path: Path) -> None:
    reviews = [
        _review(101, "COMMENTED", user_id=_CODEX_ID, head=_OLD_HEAD),
        _review(102, "CHANGES_REQUESTED"),
        _review(103, "COMMENTED", user_id=_CODEX_ID),
        _review(104, "COMMENTED"),
        # この skill のスレッド返信も、本人の COMMENTED のレビューとして並ぶ
        _review(105, "COMMENTED", user_id=2),
        _review(106, "APPROVED"),
    ]
    proc = _fetch("kaji pr reviews", reviews, [], tmp_path)
    assert _ids(proc) == [102, 103, 106]
    codex = json.loads(proc.stdout)[1]
    assert (codex["state"], codex["commit_id"]) == ("COMMENTED", _HEAD)
    assert codex["submitted_at"] and codex["html_url"] and codex["body"] == "review 103"


def test_reviews_example_puts_the_largest_id_last_at_the_same_time(tmp_path: Path) -> None:
    reviews = [
        _review(9, "CHANGES_REQUESTED", second=30),
        _review(8, "CHANGES_REQUESTED", second=30),
        _review(10, "CHANGES_REQUESTED", second=20),
    ]
    assert _ids(_fetch("kaji pr reviews", reviews, [], tmp_path)) == [10, 8, 9]


def test_reviews_example_reads_the_second_page(tmp_path: Path) -> None:
    reviews = [_review(i, "COMMENTED") for i in range(1, 31)]
    reviews += [_review(31, "COMMENTED", user_id=_CODEX_ID), _review(32, "CHANGES_REQUESTED")]
    assert _ids(_fetch("kaji pr reviews", reviews, [], tmp_path)) == [31, 32]


def test_comments_example_returns_the_root_comments_of_the_review(tmp_path: Path) -> None:
    comments = [_comment(5, 103), _comment(1, 101), _comment(2, 103), _comment(4, 103, reply_to=2)]
    # 2 ページ目にある根コメントも返す
    comments += [_comment(i, 101) for i in range(10, 40)]
    comments += [_comment(40, 103), _comment(41, 103, reply_to=40)]
    proc = _fetch("kaji pr review-comments", [], comments, tmp_path, review_id=103)
    assert _ids(proc) == [2, 5, 40]


@pytest.mark.parametrize("name", ["reviews", "review-comments"])
def test_examples_fail_without_a_partial_result(name: str, tmp_path: Path) -> None:
    """途中のページの取得に失敗したら、非 0 で終わり、取れた分だけを出さない。"""
    reviews = [_review(i, "CHANGES_REQUESTED") for i in range(1, 32)]
    comments = [_comment(i, 31) for i in range(1, 32)]
    proc = _fetch(f"kaji pr {name}", reviews, comments, tmp_path, fail_on=name, review_id=31)
    assert proc.returncode != 0
    assert proc.stdout == ""
