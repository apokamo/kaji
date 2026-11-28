"""反論の決まり（Issue #591）で skill に置いた verdict marker 判定ブロックを実 ``bash`` / ``jq`` で検証する。

各ブロックは 1 行目の ``# rebuttal: <tag>`` で特定し、``kaji issue view [issue_id] --json comments`` を
fixture JSON の ``cat`` に差し替えて実行する（subprocess のため large_local）。
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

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
    skill: str, tag: str, variable: str, bodies: list[str] | None, tmp_path: Path, raw: str = ""
) -> subprocess.CompletedProcess[str]:
    assert shutil.which("jq"), "jq is required"
    fixture = tmp_path / "comments.json"
    if bodies is None:
        fixture.write_text(raw, encoding="utf-8")
    else:
        fixture.write_text(
            json.dumps({"comments": [{"body": body} for body in bodies]}), encoding="utf-8"
        )
    script = _block(skill, tag).replace(_FETCH, f"cat '{fixture}'")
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
