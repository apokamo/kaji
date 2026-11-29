"""Large-local: ``kaji pr reviews`` / ``review-comments`` の全ページ取得（Issue #597）。

PATH の先頭に偽の ``gh`` を置き、実際の ``kaji`` CLI（subprocess）と実際の ``jq`` を通す。
偽 ``gh`` は実際の ``gh`` の 2 つの経路を真似る。

- ``--paginate --slurp`` 付き（修正後の経路）: 全ページを ``[[page1...], [page2...]]`` の形で出す
- ``--paginate`` なし（修正前の経路）: 1 ページ目（先頭 30 件）に、``--jq <expr>`` があれば
  ``jq -r -c <expr>`` を適用した結果を、無ければ 1 ページ目の配列を出す
- ``FAIL_ON_PAGE`` 指定時: 1 ページ目を出力してから非 0 で終了する

ネットワークは使わない。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_JQ = shutil.which("jq")
_REPO_ROOT = Path(__file__).resolve().parents[1]

_FAKE_GH = """#!/bin/bash
set -eu
[ "$1" = "api" ] || { echo "unexpected: $*" >&2; exit 2; }
shift
paginate=0; slurp=0; has_jq=0; jq_expr=""; path=""
while [ $# -gt 0 ]; do
  case "$1" in
    --paginate) paginate=1 ;;
    --slurp) slurp=1 ;;
    --jq) has_jq=1; jq_expr="$2"; shift ;;
    *) path="$1" ;;
  esac
  shift
done
case "$path" in
  repos/o/r/pulls/7/reviews) data="$FIXTURE_DIR/reviews.json" ;;
  repos/o/r/pulls/7/comments) data="$FIXTURE_DIR/comments.json" ;;
  *) echo "unexpected path: $path" >&2; exit 2 ;;
esac
if [ "$paginate" = 1 ]; then
  if [ "$slurp" != 1 ] || [ "$has_jq" = 1 ]; then echo "unexpected: $*" >&2; exit 2; fi
  if [ -n "${FAIL_ON_PAGE:-}" ]; then
    "$JQ_BIN" -c '[.[:30]]' "$data"
    echo "HTTP 502 on page $FAIL_ON_PAGE" >&2
    exit 1
  fi
  "$JQ_BIN" -c 'if length == 0 then [[]] else [range(0; length; 30) as $i | .[$i:$i+30]] end' "$data"
  exit 0
fi
if [ "$has_jq" = 1 ]; then
  "$JQ_BIN" -r -c ".[:30] | ($jq_expr)" "$data"
else
  "$JQ_BIN" -c '.[:30]' "$data"
fi
"""

_CONFIG = """[paths]
skill_dir = ".claude/skills"
artifacts_dir = ".kaji/artifacts"

[execution]
default_timeout = 60

[provider]
type = "github"

[provider.github]
repo = "o/r"
"""


def _review(review_id: int, state: str = "COMMENTED") -> dict[str, object]:
    return {
        "id": review_id,
        "user": {"login": "alice"},
        "state": state,
        "submitted_at": f"2026-11-01T00:{review_id // 60 % 60:02d}:{review_id % 60:02d}Z",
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
    }


class _Kaji:
    """偽 ``gh`` と最小 config を置いた一時 repo で実際の ``kaji`` CLI を動かす。"""

    def __init__(self, tmp_path: Path) -> None:
        assert _JQ is not None, "jq is required"
        self.root = tmp_path / "repo"
        (self.root / ".kaji" / "artifacts").mkdir(parents=True)
        (self.root / ".claude" / "skills").mkdir(parents=True)
        (self.root / ".kaji" / "config.toml").write_text(_CONFIG, encoding="utf-8")
        self.bin_dir = tmp_path / "bin"
        self.bin_dir.mkdir()
        fake = self.bin_dir / "gh"
        fake.write_text(_FAKE_GH, encoding="utf-8")
        fake.chmod(0o755)
        self.jq_dir = tmp_path / "jq-bin"
        self.jq_dir.mkdir()
        (self.jq_dir / "jq").symlink_to(_JQ)
        self.reviews: list[dict[str, object]] = []
        self.comments: list[dict[str, object]] = []

    def run(
        self,
        *args: str,
        with_jq: bool = True,
        fail_on_page: str = "",
        io_encoding: str | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        (self.root / "reviews.json").write_text(json.dumps(self.reviews), encoding="utf-8")
        (self.root / "comments.json").write_text(json.dumps(self.comments), encoding="utf-8")
        path = str(self.bin_dir) + (os.pathsep + str(self.jq_dir) if with_jq else "")
        env = {
            **os.environ,
            "PATH": path,
            "PYTHONPATH": str(_REPO_ROOT),
            "FIXTURE_DIR": str(self.root),
            "JQ_BIN": str(_JQ),
            "FAIL_ON_PAGE": fail_on_page,
        }
        if io_encoding is not None:
            env["PYTHONIOENCODING"] = io_encoding
        return subprocess.run(
            [sys.executable, "-m", "kaji_harness.cli_main", "pr", *args],
            cwd=self.root,
            env=env,
            capture_output=True,
            timeout=60,
            check=False,
        )


@pytest.fixture
def kaji(tmp_path: Path) -> _Kaji:
    return _Kaji(tmp_path)


_LATEST_CR = (
    '[.[] | select(.state == "CHANGES_REQUESTED")] | sort_by(.submitted_at, .id) | last | .id'
)


def test_reviews_selects_latest_changes_requested_on_second_page(kaji: _Kaji) -> None:
    """ケース A: 最新の CHANGES_REQUESTED（ID 31）が 2 ページ目にあっても選ばれる（修正前は 2）。"""
    kaji.reviews = [_review(i) for i in range(1, 32)]
    kaji.reviews[1]["state"] = "CHANGES_REQUESTED"
    kaji.reviews[30]["state"] = "CHANGES_REQUESTED"
    proc = kaji.run("reviews", "7", "--jq", _LATEST_CR)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"31\n"


def test_review_comments_include_root_comment_on_second_page(kaji: _Kaji) -> None:
    """ケース B: 2 ページ目の根コメント ID 31 も結果に含まれる（修正前は欠ける）。"""
    kaji.comments = [_comment(1, 2)] + [_comment(i, 1) for i in range(2, 31)]
    kaji.comments.append(_comment(31, 2))
    proc = kaji.run(
        "review-comments",
        "7",
        "--jq",
        "[.[] | select(.pull_request_review_id == 2 and .in_reply_to_id == null) | .id]",
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"[1,31]\n"


@pytest.mark.parametrize("sub", ["reviews", "review-comments"])
def test_whole_array_expressions_see_every_page(kaji: _Kaji, sub: str) -> None:
    """``length`` / ``sort_by | last`` が 3 ページ分（65 件）の全件に対して評価される。"""
    kaji.reviews = [_review(i) for i in range(1, 66)]
    kaji.comments = [_comment(i, 1) for i in range(1, 66)]
    proc = kaji.run(sub, "7", "--jq", "length")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"65\n"
    proc = kaji.run(sub, "7", "--jq", "sort_by(.id) | last | .id")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"65\n"


@pytest.mark.parametrize("sub", ["reviews", "review-comments"])
def test_json_projection_then_jq_on_every_page(kaji: _Kaji, sub: str) -> None:
    """``--json`` で絞った全件の配列に ``--jq`` を適用する（絞る前の配列には評価しない）。"""
    kaji.reviews = [_review(i, "APPROVED") for i in range(1, 32)]
    kaji.comments = [_comment(i, 1) for i in range(1, 32)]
    proc = kaji.run(sub, "7", "--json", "id,state", "--jq", "length")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b"31\n"
    proc = kaji.run(sub, "7", "--json", "id", "--jq", "map(.state)")
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == [None] * 31


@pytest.mark.parametrize("sub", ["reviews", "review-comments"])
@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ('"42"', b"42\n"),
        ('"a\\nb"', b"a\nb\n"),
        ("null", b"\n"),
        ('{a:1,b:"x"}', b'{"a":1,"b":"x"}\n'),
        (".[].id", b"1\n2\n"),
        ("empty", b""),
    ],
)
def test_jq_stdout_matches_gh_builtin_format(
    kaji: _Kaji, sub: str, expr: str, expected: bytes
) -> None:
    """``--jq`` の標準出力は修正前（gh 内蔵 jq）と同じ形式を保つ。"""
    kaji.reviews = [_review(1), _review(2)]
    kaji.comments = [_comment(1, 1), _comment(2, 1)]
    proc = kaji.run(sub, "7", "--jq", expr)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == expected


@pytest.mark.parametrize("sub", ["reviews", "review-comments"])
def test_failure_on_later_page_prints_nothing(kaji: _Kaji, sub: str) -> None:
    """途中のページで取得に失敗したら非 0 で終了し、1 ページ目の結果も出さない。"""
    kaji.reviews = [_review(i) for i in range(1, 32)]
    kaji.comments = [_comment(i, 1) for i in range(1, 32)]
    for args in ((), ("--jq", "length"), ("--json", "id")):
        proc = kaji.run(sub, "7", *args, fail_on_page="2")
        assert proc.returncode != 0
        assert proc.stdout == b""


@pytest.mark.parametrize("sub", ["reviews", "review-comments"])
def test_missing_jq_fails_only_for_jq_flag(kaji: _Kaji, sub: str) -> None:
    """``jq`` が PATH に無い: ``--jq`` は非 0・stdout 空・導入案内、``--json`` だけなら成功する。"""
    kaji.reviews = [_review(1), _review(2)]
    kaji.comments = [_comment(1, 1), _comment(2, 1)]
    proc = kaji.run(sub, "7", "--jq", "length", with_jq=False)
    assert proc.returncode != 0
    assert proc.stdout == b""
    assert b"jq" in proc.stderr
    proc = kaji.run(sub, "7", "--json", "id", with_jq=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == b'[{"id":1},{"id":2}]\n'


@pytest.mark.parametrize("sub", ["reviews", "review-comments"])
@pytest.mark.parametrize("io_encoding", ["ascii", "latin-1", "utf-8"])
def test_non_ascii_stdout_is_utf8_regardless_of_python_io_encoding(
    kaji: _Kaji, sub: str, io_encoding: str
) -> None:
    """stdout は Python の stdout エンコーディングに依らず UTF-8（修正前の gh 直結と同じバイト列）。"""
    kaji.reviews = [{**_review(1), "body": "日本語 é"}, _review(2)]
    kaji.comments = [{**_comment(1, 1), "body": "日本語 é"}, _comment(2, 1)]
    cases: list[tuple[tuple[str, ...], bytes]] = [
        (("--json", "body"), '[{"body":"日本語 é"},{"body":"review 2"}]\n'.encode()),
        (("--jq", '"日本語", "é", null'), "日本語\né\n\n".encode()),
        (("--jq", "{x: .[0].body}"), '{"x":"日本語 é"}\n'.encode()),
    ]
    if sub == "review-comments":
        cases[0] = (
            ("--json", "body"),
            '[{"body":"日本語 é"},{"body":"comment 2"}]\n'.encode(),
        )
    for args, expected in cases:
        proc = kaji.run(sub, "7", *args, io_encoding=io_encoding)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == expected
    proc = kaji.run(sub, "7", io_encoding=io_encoding)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout.decode("utf-8"))[0]["body"] == "日本語 é"
