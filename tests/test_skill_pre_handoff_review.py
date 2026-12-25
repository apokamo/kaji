"""hand-off 前の確認を絞った契約を skill の文言で検証する。

実装側は Pre-Handoff Review を設計書との照合だけにした（Issue #711）。設計側は自己採点を外し、判定の基準の
場所だけを案内する（Issue #736）。

skill は agent 向けの手順書で kaji のコードではないため、照合の手順・残した不足の判断・廃止した仕組みの不在を
キー文字列で確かめる（ファイル I/O のため medium）。機械照合トークンを読む Step 1.4 の bash は
``tests/test_skill_route_markers.py`` が実行して検査する。
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_IMPLEMENT = _SKILLS / "kaji-issue-implement"
_REFERENCE = _IMPLEMENT / "references" / "pre-handoff-review.md"
_REVIEW_CODE = _SKILLS / "kaji-issue-review-code" / "SKILL.md"
_DESIGN = _SKILLS / "kaji-issue-design" / "SKILL.md"
_REVIEW_DESIGN = _SKILLS / "kaji-issue-review-design" / "SKILL.md"
_INCIDENT_REVIEW = _SKILLS / "kaji-incident-review" / "SKILL.md"

pytestmark = pytest.mark.medium


def _flat(path: Path, begin: str = "", end: str = "") -> str:
    """``begin`` から次の ``end`` の手前までを、改行と連続する空白を 1 つの空白にして返す。"""
    text = path.read_text(encoding="utf-8")
    if begin:
        text = text[text.index(begin) :]
    if end:
        text = text[: text.index(end, len(begin))]
    return " ".join(text.split())


# ============================================================
# 設計書を判定する基準への案内: kaji-issue-design
# ============================================================


def test_design_points_to_existing_review_criteria() -> None:
    """案内が指す Step の見出しが変わると、設計の session は基準にたどり着けない。"""
    background = _flat(_DESIGN, "## Background knowledge to load", "\n## ")
    assert "`.claude/skills/kaji-issue-review-design/SKILL.md` Step 1.5 and Step 2." in background
    headings = _REVIEW_DESIGN.read_text(encoding="utf-8").splitlines()
    for step in ("### Step 1.5: ", "### Step 2: "):
        assert [line for line in headings if line.startswith(step)], step


# ============================================================
# 照合する側: kaji-issue-implement Step 8.5
# ============================================================


def test_reference_compares_design_items_by_outcome() -> None:
    section = _flat(_REFERENCE, "## Compare", "\n## ")
    assert "every item of the design document's interface, error handling, and test strategy" in (
        section
    )
    assert "Judge the outcome, not the wording." in section
    assert "under a different name, file, structure, or means is not a gap" in section
    assert "Do not add anything the design does not require." in section


def test_reference_limits_open_gaps_to_rebuttal_conditions() -> None:
    section = _flat(_REFERENCE, "## Close the gaps", "\n## ")
    assert "only when one of the four conditions of" in section
    assert "(../../_shared/rebuttal.md) § 2 applies" in section
    assert "Record the condition, the evidence, and the remaining risk" in section


@pytest.mark.parametrize("retired", ["kaji-code-reviewer", "PHR_COUNT", "With fixes"])
def test_implement_skill_has_no_retired_mechanism(retired: str) -> None:
    """subagent・回数の管理・自己評価の指示が、skill のどのファイルにも残っていない。"""
    files = sorted(_IMPLEMENT.rglob("*.md"))
    assert _REFERENCE in files
    found = [
        p.relative_to(_ROOT).as_posix() for p in files if retired in p.read_text(encoding="utf-8")
    ]
    assert found == []


def test_step_8_5_compares_once_after_commit() -> None:
    step = _flat(_IMPLEMENT / "SKILL.md", "### Step 8.5: Pre-Handoff Review (MANDATORY)", "\n### ")
    assert "After the commit" in step
    assert "(references/pre-handoff-review.md)" in step
    assert "once" in step


# ============================================================
# 残した不足を判断する側: kaji-issue-review-code Step 2
# ============================================================


def test_review_code_judges_recorded_reason_of_open_gaps() -> None:
    aspect = _flat(_REVIEW_CODE, "1. **Consistency with the design**:", "\n2. **")
    assert "When the latest Pre-Handoff Review comment leaves a gap uncorrected" in aspect
    assert "[_shared/rebuttal.md](../_shared/rebuttal.md) § 4" in aspect
    assert "[_shared/review-proportionality.md](../_shared/review-proportionality.md) § 4" in aspect
    # 理由が成り立たなくても一律に必須とせず、不足そのものを Must Fix の定義で判定する
    assert (
        "When the reason does not hold, or the condition, the evidence, or the remaining risk is "
        "missing, judge the gap itself by" in aspect
    )
    assert "[_shared/review-proportionality.md](../_shared/review-proportionality.md) § 2" in aspect
    assert "the gap is a `Must Fix`" not in aspect


def test_review_code_asks_nothing_without_open_gaps() -> None:
    """残した不足がないコメントと、以前の書式のコメントでは何も求めない。"""
    aspect = _flat(_REVIEW_CODE, "1. **Consistency with the design**:", "\n2. **")
    assert (
        "A comment that leaves no gap uncorrected, including one in the earlier format, "
        "asks for nothing here." in aspect
    )


# ============================================================
# 廃止した文書に頼らない切り替え: kaji-incident-review Step 3
# ============================================================


def test_incident_review_states_its_own_fallback_conditions() -> None:
    step = _flat(_INCIDENT_REVIEW, "### Step 3: Start the reviewer", "\n### ")
    assert "kaji-issue-implement" not in step
    assert "pre-handoff" not in step.lower()
    # 分岐の条件は Agent tool の起動を試した結果だけ
    assert "environment variables" in step
    route_b = step[step.index("**Route B") :]
    for condition in (
        "the Agent tool is not available",
        "starting it fails",
        "the agent definition is not loaded",
        "cannot be decided",
    ):
        assert condition in route_b, condition
