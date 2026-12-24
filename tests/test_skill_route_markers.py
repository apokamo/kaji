"""Pre-Handoff Review の機械照合（Issue #582 の M2 / M3）を skill の bash ブロックで検証する。

``kaji-issue-review-code`` Step 1.4 の hard gate は ``## Pre-Handoff Review`` 見出し（M2）と経路の行（M3）を
``grep`` で数え、どちらかが 0 件なら ``BACK_IMPLEMENT`` にする。経路の行は訳さない ``- **Route**:`` で書き、
skill の英訳前に書かれた既存コメントの ``- **経路**:`` も読む。経路の値は照合しないので、subagent を廃止する前
（Issue #711）の ``subagent`` と、いまの ``self-check`` のどちらも通る。

ブロックを SKILL.md から抽出し、``kaji issue view [issue_id] --comments`` を fixture の ``cat`` に差し替えて
実 ``bash`` で実行する（subprocess のため large_local）。照合は出力言語の設定を参照しないため、設計の
4 組み合わせのうち (1)(2)（既存の日本語コメント × 既定 ``en`` / ``ja``）は同じ fixture、(3)(4)（新しい出力）は
訳さない ``- **Route**:`` の同じ fixture で確かめる。
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_issue_close_reviewed_sha import extract_shell_blocks

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _REPO_ROOT / ".claude" / "skills"
_REVIEW_CODE = _SKILLS / "kaji-issue-review-code" / "SKILL.md"
_PRE_HANDOFF = _SKILLS / "kaji-issue-implement" / "references" / "pre-handoff-review.md"
_FETCH = "kaji issue view [issue_id] --comments"
_GATE_RULE = "`PHR_COUNT == 0` or `PHR_ROUTE_COUNT == 0` → **BACK_IMPLEMENT**"

pytestmark = [pytest.mark.large, pytest.mark.large_local]

_HEADING = "## Pre-Handoff Review"
_ROUTE_JA = "- **経路**: subagent"
_ROUTE_EN_SUBAGENT = "- **Route**: subagent"
_ROUTE_EN = "- **Route**: self-check"


def _block(path: Path, variable: str) -> str:
    """``variable`` を代入する shell ブロックを 1 つだけ返す。"""
    text = path.read_text(encoding="utf-8")
    blocks = [b for b in extract_shell_blocks(text) if f"{variable}=$(" in b]
    assert len(blocks) == 1, (path, variable, len(blocks))
    assert _FETCH in blocks[0]
    return blocks[0]


def _comments(*bodies: str) -> str:
    """``kaji issue view --comments``（``gh issue view --comments`` の非 TTY 出力）の形に整える。"""
    parts = [
        f"author:\tkaji-bot\nassociation:\towner\nedited:\tfalse\nstatus:\tnone\n--\n{body}\n--"
        for body in bodies
    ]
    return "title:\tissue\nstate:\tOPEN\n--\n本文\n" + "\n".join(parts) + "\n"


def _counts(block: str, comments: str, tmp_path: Path, variables: tuple[str, ...]) -> list[int]:
    assert shutil.which("grep"), "grep is required"
    fixture = tmp_path / "comments.txt"
    fixture.write_text(comments, encoding="utf-8")
    script = block.replace(_FETCH, f"cat '{fixture}'")
    for variable in variables:
        script += f'\nprintf "{variable}=%s\\n" "${variable}"\n'
    proc = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, timeout=30, check=False
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    values: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        name, _, value = line.partition("=")
        if name in variables:
            values[name] = value
    return [int(values[variable]) for variable in variables]


def _gate(comments: str, tmp_path: Path) -> tuple[int, int]:
    """review-code Step 1.4 のブロックで ``(PHR_COUNT, PHR_ROUTE_COUNT)`` を数える。"""
    block = _block(_REVIEW_CODE, "PHR_ROUTE_COUNT")
    phr, route = _counts(block, comments, tmp_path, ("PHR_COUNT", "PHR_ROUTE_COUNT"))
    return phr, route


def _decision(phr: int, route: int) -> str:
    """Step 1.4 の判定（``_GATE_RULE``）。どちらかが 0 件なら差し戻す。"""
    return "BACK_IMPLEMENT" if phr == 0 or route == 0 else "Step 1.5"


# ============================================================
# 照合ブロックの前提
# ============================================================


def test_gate_block_and_rule_exist() -> None:
    block = _block(_REVIEW_CODE, "PHR_ROUTE_COUNT")
    assert "grep -c '^## Pre-Handoff Review$'" in block
    assert r"grep -cE '^- \*\*(Route|経路)\*\*:'" in block
    # 照合は出力言語の設定を読まない（(1)(2)・(3)(4) が同じ判定になる根拠）
    assert "kaji config" not in block
    assert "output" not in block
    assert _GATE_RULE in _REVIEW_CODE.read_text(encoding="utf-8")


def test_writer_format_satisfies_gate(tmp_path: Path) -> None:
    """Pre-Handoff Review の記録の書式をそのまま投稿すると、hard gate の両方の照合が 1 件になる。"""
    text = _PRE_HANDOFF.read_text(encoding="utf-8")
    begin = text.index("```markdown\n## Pre-Handoff Review\n")
    template = text[begin + len("```markdown\n") : text.index("\n```", begin)]
    assert _ROUTE_EN in template.splitlines()
    assert _gate(_comments(template), tmp_path) == (1, 1)


# ============================================================
# M2 / M3 の 4 組み合わせと反例
# ============================================================


@pytest.mark.parametrize(
    "route",
    [
        pytest.param(_ROUTE_JA, id="existing-ja-comment"),  # (1)(2)
        pytest.param(_ROUTE_EN_SUBAGENT, id="existing-subagent-comment"),
        pytest.param(_ROUTE_EN, id="new-output"),  # (3)(4)
    ],
)
def test_heading_and_route_found(route: str, tmp_path: Path) -> None:
    body = f"{_HEADING}\n\n{route}\n- **対象 commit**: abc1234\n"
    phr, count = _gate(_comments("実装完了報告", body), tmp_path)
    assert (phr, count) == (1, 1)
    assert _decision(phr, count) == "Step 1.5"


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("", id="no-route-line"),
        pytest.param("- **Routes**: subagent", id="routes"),
        pytest.param("メモ: **経路**: subagent", id="ja-not-line-start"),
        pytest.param("note **Route**: subagent", id="en-not-line-start"),
        pytest.param("  - **経路**: subagent", id="indented"),
    ],
)
def test_route_line_missing_backs_to_implement(line: str, tmp_path: Path) -> None:
    body = f"{_HEADING}\n\n{line}\n- **Target commit**: abc1234\n"
    phr, route = _gate(_comments(body), tmp_path)
    assert (phr, route) == (1, 0)
    assert _decision(phr, route) == "BACK_IMPLEMENT"


@pytest.mark.parametrize(
    "heading",
    [
        pytest.param("", id="no-heading"),
        pytest.param("## Pre-Handoff Review (draft)", id="suffixed"),
        pytest.param("### Pre-Handoff Review", id="h3"),
        pytest.param("## 引き渡し前レビュー", id="translated"),
    ],
)
def test_heading_missing_backs_to_implement(heading: str, tmp_path: Path) -> None:
    body = f"{heading}\n\n{_ROUTE_EN}\n"
    phr, route = _gate(_comments(body), tmp_path)
    assert (phr, route) == (0, 1)
    assert _decision(phr, route) == "BACK_IMPLEMENT"


def test_counts_each_posted_review(tmp_path: Path) -> None:
    """再実行ごとの専用コメントを数える（既存の日本語コメントと新しいコメントの混在）。"""
    old = f"{_HEADING}\n\n{_ROUTE_JA}\n"
    new = f"{_HEADING}\n\n{_ROUTE_EN}\n"
    assert _gate(_comments(old, new, "実装完了報告"), tmp_path) == (2, 2)


def test_phr_count_matches_heading_only(tmp_path: Path) -> None:
    """M2 の ``PHR_COUNT`` は見出しだけを数え、似た見出しを数えない。"""
    block = _block(_REVIEW_CODE, "PHR_COUNT")
    comments = _comments(f"{_HEADING}\n", "## Pre-Handoff Review (draft)\n", "実装完了報告")
    assert _counts(block, comments, tmp_path, ("PHR_COUNT",)) == [1]
