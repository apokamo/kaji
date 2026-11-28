"""反論の決まり（Issue #591）で skill に置いた verdict marker 判定ブロックを実 ``bash`` / ``jq`` で検証する。

各ブロックは 1 行目の ``# rebuttal: <tag>`` で特定し、``kaji issue view [issue_id] --json comments`` を
fixture JSON の ``cat`` に差し替えて実行する（subprocess のため large_local）。
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from kaji_harness.providers.markers import parse_kaji_verdict_marker
from tests.test_issue_close_reviewed_sha import extract_shell_blocks

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
_FETCH = "kaji issue view [issue_id] --json comments"

pytestmark = [pytest.mark.large, pytest.mark.large_local]


def _marker(step: str, status: str) -> str:
    return f"<!-- kaji-verdict: step={step} status={status} -->\n本文 {step} {status}"


def _block(skill: str, tag: str) -> str:
    text = (_SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
    blocks = [b for b in extract_shell_blocks(text) if b.lstrip().startswith(f"# rebuttal: {tag}")]
    assert len(blocks) == 1, (skill, tag, len(blocks))
    assert _FETCH in blocks[0]
    return blocks[0]


def _run(
    skill: str,
    tag: str,
    variable: str,
    bodies: list[str] | None,
    tmp_path: Path,
    raw: str = "",
    fetch_exit: int = 0,
) -> subprocess.CompletedProcess[str]:
    """``fetch_exit`` が 0 以外なら、取得処理は fixture を出力してからその終了状態で終わる。"""
    assert shutil.which("jq"), "jq is required"
    fixture = tmp_path / "comments.json"
    if bodies is None:
        fixture.write_text(raw, encoding="utf-8")
    else:
        fixture.write_text(
            json.dumps({"comments": [{"body": body} for body in bodies]}), encoding="utf-8"
        )
    fetch = f"cat '{fixture}'" if fetch_exit == 0 else f"{{ cat '{fixture}'; exit {fetch_exit}; }}"
    script = _block(skill, tag).replace(_FETCH, fetch)
    script += f'\nprintf "RESULT=%s\\n" "${variable}"\n'
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, timeout=30, check=False
    )


def _result(proc: subprocess.CompletedProcess[str]) -> str:
    assert proc.returncode == 0, proc.stderr + proc.stdout
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT=")]
    assert len(lines) == 1, proc.stdout
    return lines[0].removeprefix("RESULT=")


# ============================================================
# final-check の BACK 回数
# ============================================================


@pytest.mark.parametrize("skill", ["i-dev-final-check", "i-doc-final-check"])
def test_final_check_retry_only_counts_zero(skill: str, tmp_path: Path) -> None:
    bodies = [_marker("implement", "PASS"), _marker("final-check", "RETRY")]
    assert _result(_run(skill, "final-check-back-count", "PRIOR", bodies, tmp_path)) == "0"


@pytest.mark.parametrize("skill", ["i-dev-final-check", "i-doc-final-check"])
def test_final_check_back_then_retry_counts_one(skill: str, tmp_path: Path) -> None:
    bodies = [
        _marker("final-check", "BACK_IMPLEMENT"),
        _marker("implement", "PASS"),
        _marker("final-check", "RETRY"),
    ]
    assert _result(_run(skill, "final-check-back-count", "PRIOR", bodies, tmp_path)) == "1"


@pytest.mark.parametrize("skill", ["i-dev-final-check", "i-doc-final-check"])
def test_final_check_ignores_quoted_marker_and_fallback(skill: str, tmp_path: Path) -> None:
    bodies = [
        "引用\n<!-- kaji-verdict: step=final-check status=BACK -->",
        _marker("final-check", "BACK_FALLBACK"),
        _marker("review-code", "BACK"),
        _marker("final-check", "BACK"),
        _marker("final-check", "BACK_DESIGN"),
    ]
    assert _result(_run(skill, "final-check-back-count", "PRIOR", bodies, tmp_path)) == "2"


@pytest.mark.parametrize("skill", ["i-dev-final-check", "i-doc-final-check"])
def test_final_check_broken_json_aborts(skill: str, tmp_path: Path) -> None:
    proc = _run(skill, "final-check-back-count", "PRIOR", None, tmp_path, raw="{broken")
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout
    assert "RESULT=" not in proc.stdout


# ============================================================
# 実装・docs 更新の再入
# ============================================================


def test_implement_reentry_open_after_checkpoint(tmp_path: Path) -> None:
    bodies = [
        _marker("implement", "PASS"),
        _marker("final-check", "BACK_IMPLEMENT"),
        _marker("implement", "RETRY"),
    ]
    assert _result(_run("issue-implement", "implement-reentry", "REENTRY", bodies, tmp_path)) == (
        "open"
    )


def test_implement_reentry_closed_after_pass(tmp_path: Path) -> None:
    bodies = [
        _marker("final-check", "BACK_IMPLEMENT"),
        _marker("implement", "RETRY"),
        _marker("implement", "PASS"),
    ]
    assert _result(_run("issue-implement", "implement-reentry", "REENTRY", bodies, tmp_path)) == (
        "closed"
    )


def test_implement_reentry_none_without_back(tmp_path: Path) -> None:
    bodies = [_marker("verify-design", "PASS"), _marker("final-check", "BACK_DESIGN")]
    assert _result(_run("issue-implement", "implement-reentry", "REENTRY", bodies, tmp_path)) == (
        "none"
    )


def test_implement_reentry_broken_json_aborts(tmp_path: Path) -> None:
    proc = _run("issue-implement", "implement-reentry", "REENTRY", None, tmp_path, raw="[oops")
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout


def test_doc_update_reentry(tmp_path: Path) -> None:
    open_bodies = [_marker("doc-update", "PASS"), _marker("final-check", "BACK")]
    assert _result(
        _run("i-doc-update", "doc-update-reentry", "REENTRY", open_bodies, tmp_path)
    ) == ("open")
    closed_bodies = [*open_bodies, _marker("doc-update", "PASS")]
    assert _result(
        _run("i-doc-update", "doc-update-reentry", "REENTRY", closed_bodies, tmp_path)
    ) == ("closed")


# ============================================================
# readiness の再レビュー
# ============================================================


def test_review_ready_processed_retry_is_normal(tmp_path: Path) -> None:
    bodies = [
        _marker("review-ready", "RETRY"),
        _marker("fix-ready", "PASS"),
        _marker("review-ready", "PASS"),
    ]
    proc = _run("issue-review-ready", "review-ready-rereview", "REREVIEW", bodies, tmp_path)
    assert _result(proc) == "normal"


def test_review_ready_after_fix_is_rereview(tmp_path: Path) -> None:
    bodies = [_marker("review-ready", "RETRY"), _marker("fix-ready", "PASS")]
    proc = _run("issue-review-ready", "review-ready-rereview", "REREVIEW", bodies, tmp_path)
    assert _result(proc) == "rereview"


def test_review_ready_first_run_is_normal(tmp_path: Path) -> None:
    proc = _run("issue-review-ready", "review-ready-rereview", "REREVIEW", [], tmp_path)
    assert _result(proc) == "normal"


# ============================================================
# 修正側の入力（issue-fix-design を代表に）
# ============================================================


def test_fix_design_picks_latest_retry(tmp_path: Path) -> None:
    bodies = [
        _marker("review-design", "RETRY"),
        _marker("fix-design", "PASS"),
        _marker("verify-design", "RETRY"),
        _marker("fix-design", "PASS"),
    ]
    proc = _run("issue-fix-design", "fix-input", "INPUT", bodies, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "本文 verify-design RETRY" in proc.stdout
    assert "本文 review-design RETRY" not in proc.stdout


def test_fix_design_broken_json_aborts(tmp_path: Path) -> None:
    proc = _run("issue-fix-design", "fix-input", "INPUT", None, tmp_path, raw="not json")
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout


# ============================================================
# 設計の再入（消費済みの final-check BACK_DESIGN を再適用しない）
# ============================================================


def test_design_consumed_back_design_is_not_counted(tmp_path: Path) -> None:
    bodies = [_marker("final-check", "BACK_DESIGN"), _marker("design", "PASS")]
    assert _result(_run("issue-design", "design-back-count", "BACK_COUNT", bodies, tmp_path)) == "0"
    proc = _run("issue-design", "design-back-select", "LAST_BACK", bodies, tmp_path)
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout


def test_design_open_back_design_is_selected(tmp_path: Path) -> None:
    bodies = [
        _marker("final-check", "BACK_DESIGN"),
        _marker("design", "PASS"),
        _marker("final-check", "BACK_DESIGN") + " 2 回目",
    ]
    assert _result(_run("issue-design", "design-back-count", "BACK_COUNT", bodies, tmp_path)) == "1"
    proc = _run("issue-design", "design-back-select", "LAST_BACK", bodies, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "2 回目" in proc.stdout


def test_design_bare_back_counting_is_unchanged(tmp_path: Path) -> None:
    bodies = [
        _marker("review-code", "BACK"),
        _marker("design", "PASS"),
        _marker("final-check", "BACK_DESIGN"),
        _marker("design", "PASS"),
    ]
    assert _result(_run("issue-design", "design-back-count", "BACK_COUNT", bodies, tmp_path)) == "1"
    proc = _run("issue-design", "design-back-select", "LAST_BACK", bodies, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "本文 review-code BACK" in proc.stdout
    assert "本文 final-check BACK_DESIGN" not in proc.stdout


def test_design_back_count_ignores_other_statuses(tmp_path: Path) -> None:
    bodies = [
        _marker("final-check", "BACK_IMPLEMENT"),
        _marker("review-poll", "BACK_FALLBACK"),
        "引用 <!-- kaji-verdict: step=final-check status=BACK_DESIGN -->",
    ]
    assert _result(_run("issue-design", "design-back-count", "BACK_COUNT", bodies, tmp_path)) == "0"


def test_design_back_count_broken_json_aborts(tmp_path: Path) -> None:
    proc = _run("issue-design", "design-back-count", "BACK_COUNT", None, tmp_path, raw="not json")
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout


def test_design_repost_of_unmarked_back_after_pass_is_selected(tmp_path: Path) -> None:
    """fail-safe ABORT の (ii): 直近の design PASS より後の marker 無しコメントを再投稿すると、それが選ばれる。"""
    bodies = [
        _marker("final-check", "BACK_DESIGN") + " 1 回目",
        _marker("design", "PASS"),
        "marker 無しの差し戻し 2 回目",
    ]
    assert _result(_run("issue-design", "design-back-count", "BACK_COUNT", bodies, tmp_path)) == "0"
    bodies.append(_marker("final-check", "BACK_DESIGN") + " 2 回目の再投稿")
    assert _result(_run("issue-design", "design-back-count", "BACK_COUNT", bodies, tmp_path)) == "1"
    proc = _run("issue-design", "design-back-select", "LAST_BACK", bodies, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "2 回目の再投稿" in proc.stdout
    assert "1 回目" not in proc.stdout


# ============================================================
# 全ブロック共通: 1 行目全体の照合と、取得の終了状態
# ============================================================

_EXAMPLE = " は例です。"
_Line = Callable[[str, str], str]

# (skill, tag, 変数) — Issue のコメントから verdict marker を読む判定ブロックすべて
_MARKER_BLOCKS = [
    ("i-dev-final-check", "final-check-back-count", "PRIOR"),
    ("i-doc-final-check", "final-check-back-count", "PRIOR"),
    ("issue-implement", "implement-reentry", "REENTRY"),
    ("i-doc-update", "doc-update-reentry", "REENTRY"),
    ("issue-review-ready", "review-ready-rereview", "REREVIEW"),
    ("issue-fix-code", "fix-input", "INPUT"),
    ("issue-fix-design", "fix-input", "INPUT"),
    ("issue-design", "design-back-count", "BACK_COUNT"),
    ("issue-design", "design-back-select", "LAST_BACK"),
]


def _example(step: str, status: str) -> str:
    """1 行目が marker の後ろに説明文の続く行（marker ではない）。"""
    return f"<!-- kaji-verdict: step={step} status={status} -->{_EXAMPLE}\n説明 {step} {status}"


def _duplicate_key(step: str, status: str) -> str:
    """1 行目の metadata に同じキーが 2 回ある行（CLI の parse_kaji_verdict_marker が拒否する。marker ではない）。"""
    return (
        f"<!-- kaji-verdict: step={step} status={status} run=r1 attempt=a1 run=r2 -->"
        f"\n説明 {step} {status}"
    )


# 1 行目が marker に見えるが CLI が拒否する行の 2 種類
_INVALID = pytest.mark.parametrize("invalid", [_example, _duplicate_key], ids=["text", "dup-key"])


@pytest.mark.parametrize("skill", ["i-dev-final-check", "i-doc-final-check"])
@_INVALID
def test_final_check_ignores_marker_followed_by_text(
    skill: str, invalid: _Line, tmp_path: Path
) -> None:
    """1 行目の marker の後ろに説明文が続く BACK は数えない。metadata 付きの正規の marker は数える。"""
    bodies = [
        invalid("final-check", "BACK_IMPLEMENT"),
        invalid("final-check", "BACK"),
        "<!-- kaji-verdict: step=final-check status=BACK_DESIGN run=r1 attempt=a1 -->\n本文",
    ]
    assert _result(_run(skill, "final-check-back-count", "PRIOR", bodies, tmp_path)) == "1"


@_INVALID
def test_implement_reentry_ignores_pass_followed_by_text(invalid: _Line, tmp_path: Path) -> None:
    bodies = [_marker("final-check", "BACK_IMPLEMENT"), invalid("implement", "PASS")]
    assert _result(_run("issue-implement", "implement-reentry", "REENTRY", bodies, tmp_path)) == (
        "open"
    )
    bodies = [invalid("final-check", "BACK_IMPLEMENT")]
    assert _result(_run("issue-implement", "implement-reentry", "REENTRY", bodies, tmp_path)) == (
        "none"
    )


@_INVALID
def test_doc_update_reentry_ignores_pass_followed_by_text(invalid: _Line, tmp_path: Path) -> None:
    bodies = [_marker("final-check", "BACK"), invalid("doc-update", "PASS")]
    assert _result(_run("i-doc-update", "doc-update-reentry", "REENTRY", bodies, tmp_path)) == (
        "open"
    )


@_INVALID
def test_review_ready_ignores_marker_followed_by_text(invalid: _Line, tmp_path: Path) -> None:
    bodies = [
        _marker("review-ready", "RETRY"),
        _marker("fix-ready", "PASS"),
        invalid("review-ready", "PASS"),
    ]
    proc = _run("issue-review-ready", "review-ready-rereview", "REREVIEW", bodies, tmp_path)
    assert _result(proc) == "rereview"


@pytest.mark.parametrize(
    ("skill", "review", "verify"),
    [
        ("issue-fix-code", "review-code", "verify-code"),
        ("issue-fix-design", "review-design", "verify-design"),
    ],
)
@_INVALID
def test_fix_input_ignores_retry_followed_by_text(
    skill: str, review: str, verify: str, invalid: _Line, tmp_path: Path
) -> None:
    bodies = [_marker(review, "RETRY"), invalid(verify, "RETRY")]
    proc = _run(skill, "fix-input", "INPUT", bodies, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert f"本文 {review} RETRY" in proc.stdout
    assert "説明" not in proc.stdout


@_INVALID
def test_design_ignores_marker_followed_by_text(invalid: _Line, tmp_path: Path) -> None:
    """説明文の続く design PASS は差し戻しを消費しない。説明文の続く BACK は数えない。"""
    bodies = [
        _marker("final-check", "BACK_DESIGN"),
        invalid("design", "PASS"),
        invalid("review-code", "BACK"),
    ]
    assert _result(_run("issue-design", "design-back-count", "BACK_COUNT", bodies, tmp_path)) == "1"
    proc = _run("issue-design", "design-back-select", "LAST_BACK", bodies, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert "本文 final-check BACK_DESIGN" in proc.stdout
    assert "説明" not in proc.stdout


_MARKER_LINES = [
    "<!-- kaji-verdict: step=implement status=PASS -->",
    "<!-- kaji-verdict: step=final-check status=BACK_IMPLEMENT run=r1 -->",
    "<!-- kaji-verdict: step=final-check status=BACK attempt=a1 run=r1 -->",
    "<!-- kaji-verdict: step=implement status=PASS run=r1 run=r2 -->",
    "<!-- kaji-verdict: step=implement status=PASS run=r1 run=r1 -->",
    "<!-- kaji-verdict: step=implement status=PASS run=r1 attempt=a1 run=r2 -->",
    "<!-- kaji-verdict: step=implement status=PASS run=r1 runx=r2 -->",
    "<!-- kaji-verdict: step=implement status=PASS --> は例です。",
    "<!-- kaji-verdict: step=implement status=DONE -->",
    "<!-- kaji-verdict: step=Implement status=PASS -->",
    "<!-- kaji-verdict: step=implement status=PASS run=-x -->",
    " <!-- kaji-verdict: step=implement status=PASS -->",
    "本文",
]


@pytest.mark.parametrize(("skill", "tag", "variable"), _MARKER_BLOCKS)
def test_marker_def_matches_cli_parser(skill: str, tag: str, variable: str) -> None:
    """各ブロックの ``def marker`` が受理する 1 行目は、CLI の parse_kaji_verdict_marker と一致する。"""
    match = re.search(r"def marker:.*?;", _block(skill, tag), re.S)
    assert match is not None
    program = f"{match.group(0)} .[] | [marker] | length"
    proc = subprocess.run(
        ["jq", "-c", program],
        input=json.dumps(_MARKER_LINES),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    got = [line == "1" for line in proc.stdout.split()]
    expected = [parse_kaji_verdict_marker(line) is not None for line in _MARKER_LINES]
    assert got == expected


@pytest.mark.parametrize(("skill", "tag", "variable"), _MARKER_BLOCKS)
@pytest.mark.parametrize("fetch_exit", [1, 2])
def test_marker_block_aborts_when_fetch_exits_nonzero_after_output(
    skill: str, tag: str, variable: str, fetch_exit: int, tmp_path: Path
) -> None:
    """取得処理が有効な JSON を出力してから非 0 で終了しても、その出力で判定を進めず ABORT する。"""
    for bodies in ([], [_marker("final-check", "BACK_IMPLEMENT"), _marker("review-code", "RETRY")]):
        proc = _run(skill, tag, variable, bodies, tmp_path, fetch_exit=fetch_exit)
        assert proc.returncode != 0, proc.stdout
        assert "status: ABORT" in proc.stdout
        assert "RESULT=" not in proc.stdout


# ============================================================
# pr-fix: 外部レビューの指摘をレビュー ID で対応付ける
# ============================================================

_FAKE_KAJI = """#!/usr/bin/env bash
# kaji pr <reviews|review-comments> <pr_id> --jq <expr> を、fixture 配列の最初のページへの jq に置き換える
# （CLI は gh api を --paginate なしで呼ぶため、GitHub API の既定の 1 ページ 30 件だけに --jq を適用する）
set -eu
case "$2" in
  reviews) data="$FIXTURE_DIR/reviews.json" ;;
  review-comments) data="$FIXTURE_DIR/review-comments.json" ;;
  *) echo "unexpected: $*" >&2; exit 2 ;;
esac
[ "$1" = "pr" ] && [ "$3" = "7" ] && [ "$4" = "--jq" ] || { echo "unexpected: $*" >&2; exit 2; }
if [ "${FAIL_ON:-}" = "$2" ]; then echo "HTTP 502" >&2; exit 1; fi
jq -c -r ".[:30] | ($5)" "$data"
"""


def _run_pr_fix(
    reviews: object, comments: object, tmp_path: Path, fail_on: str = ""
) -> subprocess.CompletedProcess[str]:
    assert shutil.which("jq"), "jq is required"
    text = (_SKILLS / "pr-fix" / "SKILL.md").read_text(encoding="utf-8")
    blocks = [
        b
        for b in extract_shell_blocks(text)
        if b.lstrip().startswith("# rebuttal: pr-fix-external-review")
    ]
    assert len(blocks) == 1, len(blocks)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "kaji"
    fake.write_text(_FAKE_KAJI, encoding="utf-8")
    fake.chmod(0o755)
    (tmp_path / "reviews.json").write_text(json.dumps(reviews), encoding="utf-8")
    (tmp_path / "review-comments.json").write_text(json.dumps(comments), encoding="utf-8")
    script = blocks[0].replace("[pr_id]", "7")
    script += '\nprintf "RESULT=%s\\n" "$REVIEW_ID"\n'
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "FIXTURE_DIR": str(tmp_path), "FAIL_ON": fail_on}
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, timeout=30, check=False, env=env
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


@pytest.mark.parametrize("count", [30, 32])
def test_pr_fix_aborts_when_reviews_fill_first_page(tmp_path: Path, count: int) -> None:
    """レビューが 30 件以上（1 ページ目が埋まる）なら、最新を確かめられないため古いレビューを選ばず ABORT する。"""
    reviews = [_review(1, "CHANGES_REQUESTED", "古いレビュー本文")]
    reviews += [_review(i, "COMMENTED", f"コメント {i}") for i in range(2, count)]
    reviews += [_review(count, "CHANGES_REQUESTED", "最新本文")]
    assert len(reviews) == count
    comments = [_comment(1, 1, "古いレビューの inline"), _comment(2, count, "最新の inline")]
    proc = _run_pr_fix(reviews, comments, tmp_path)
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout
    assert "30 件" in proc.stdout
    for leaked in ("古いレビュー", "最新本文", "最新の inline", "RESULT="):
        assert leaked not in proc.stdout


@pytest.mark.parametrize("count", [30, 33])
def test_pr_fix_aborts_when_review_comments_fill_first_page(tmp_path: Path, count: int) -> None:
    """inline comment が 30 件以上なら、根コメントの漏れを確かめられないため一部だけで番号を振らず ABORT する。"""
    reviews = [_review(1, "COMMENTED", "前のコメント"), _review(2, "CHANGES_REQUESTED", "最新本文")]
    comments = [_comment(i, 1, f"前のレビューの inline {i}") for i in range(1, count - 1)]
    comments += [_comment(count - 1, 2, "最新の inline A"), _comment(count, 2, "最新の inline B")]
    assert len(comments) == count
    proc = _run_pr_fix(reviews, comments, tmp_path)
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout
    assert "30 件" in proc.stdout
    for leaked in ("最新本文", "最新の inline", "前のレビューの inline", "RESULT="):
        assert leaked not in proc.stdout


def test_pr_fix_aborts_without_changes_requested(tmp_path: Path) -> None:
    proc = _run_pr_fix([_review(101, "APPROVED", "ok")], [], tmp_path)
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout


@pytest.mark.parametrize("fail_on", ["reviews", "review-comments"])
def test_pr_fix_aborts_on_fetch_failure(tmp_path: Path, fail_on: str) -> None:
    """レビュー・inline comment のどちらの取得に失敗しても、一部だけで番号を振らずに ABORT する。"""
    reviews = [_review(1, "CHANGES_REQUESTED", "最新本文")]
    proc = _run_pr_fix(reviews, [_comment(1, 1, "inline")], tmp_path, fail_on=fail_on)
    assert proc.returncode != 0
    assert "status: ABORT" in proc.stdout
    assert "最新本文" not in proc.stdout
