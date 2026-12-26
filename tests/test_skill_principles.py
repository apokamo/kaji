"""大方針の文書 ``_shared/principles.md`` への道筋と、それに合わせた指示を検証する（Issue #781）。

文書の文面は実案件の結果で見直すため固定しない。指示が示す場所に文書があること、方針を決める skill から
たどり着けること、変更の小ささで選ばせる指示がないことを、実ファイルで確かめる（ファイル I/O のため medium）。
設計・コードの修正の範囲（``review-proportionality.md`` § 3）は ``tests/test_skill_review_proportionality.py``
が検査する。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kaji_harness.models import Step, Workflow
from kaji_harness.prompt import build_prompt
from kaji_harness.state import SessionState
from tests.conftest import make_issue_context

_SKILLS = Path(__file__).resolve().parent.parent / ".claude" / "skills"
_SHARED = _SKILLS / "_shared"
_LINK = "](../_shared/principles.md)"

POLICY_SKILLS = ("kaji-issue-create", "kaji-grill-me", "kaji-issue-policy-check")
TYPE_GUIDES = ("design-by-type/bug.md", "implement-by-type/bug.md", "implement-by-type/feat.md")


def _flat(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


@pytest.mark.medium
def test_prompt_points_to_an_existing_document(tmp_path: Path) -> None:
    """prompt のパスは Markdown のリンクではなく、リンク検査では不一致が見つからない。"""
    step = Step(id="implement", skill="kaji-issue-implement", agent="claude", on={"PASS": "end"})
    workflow = Workflow(name="w", description="", execution_policy="auto", steps=[step])
    prompt = build_prompt(
        step,
        "42",
        SessionState(issue_number="42", artifacts_dir=tmp_path),
        workflow,
        issue_context=make_issue_context(issue_id="42"),
        skill_root=str(_SKILLS),
    )

    match = re.search(r"Read `([^`]+)` first and follow it", prompt)
    assert match is not None
    assert Path(match.group(1)).is_file()


@pytest.mark.medium
@pytest.mark.parametrize("name", POLICY_SKILLS)
def test_policy_skill_links_to_the_principles(name: str) -> None:
    """共通の指示を通らずに方針を決める skill は、最初の節より前で文書を示す。"""
    text = (_SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    assert _LINK in text[: text.index("\n## ")]


@pytest.mark.medium
def test_policy_check_hands_the_principles_to_the_reviewer() -> None:
    text = (_SKILLS / "kaji-issue-policy-check" / "SKILL.md").read_text(encoding="utf-8")
    material = text[text.index("- **Material**") : text.index("- **Severity**")]
    assert _LINK in material


@pytest.mark.medium
@pytest.mark.parametrize("guide", TYPE_GUIDES)
def test_type_guide_does_not_choose_by_the_size_of_the_change(guide: str) -> None:
    text = _flat(_SHARED / guide)
    for wording in ("east invasive", "keep the impact local", "existing code minimal"):
        assert wording not in text, wording
    # 関係のないリファクタリングだけを禁じ、必要な構造の変更は含める
    assert re.search(r"Do not mix in refactoring unrelated to the (bug|feature)", text)
    assert "structural" in text


@pytest.mark.medium
def test_implement_makes_designed_structural_changes_in_green() -> None:
    text = (_SKILLS / "kaji-issue-implement" / "SKILL.md").read_text(encoding="utf-8")
    step4 = text[text.index("### Step 4:") : text.index("### Step 5:")]
    assert "structural changes in the design document are part of this step" in step4
