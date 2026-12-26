"""コードのレビュー skill の取り決めを検証する（Issue #787）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節の中の要点の語で照合する
（ファイル I/O のため medium）。

- 差し戻しの条件（独立したテスト実行、設計した検証、実装の担当の証跡）が残っていること
- 種類ごとの観点とラベルの扱いが、設計・実装の担当が従う規約と同じであること
- 文書が名前で指す節と観点が実在すること
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

_ROOT = Path(__file__).resolve().parent.parent
_REVIEW_CODE = _ROOT / ".claude" / "skills" / "kaji-issue-review-code" / "SKILL.md"
_DOCS = _ROOT / "docs" / "dev"


def _section(begin: str, end: str) -> str:
    """レビュー skill の ``begin`` から次の ``end`` の手前までを返す。"""
    text = _REVIEW_CODE.read_text(encoding="utf-8")
    start = text.index(begin)
    return text[start : text.index(end, start + len(begin))]


def _flat(text: str) -> str:
    return " ".join(text.split())


def _rows(text: str) -> list[list[str]]:
    """表の行を、セルの並びで返す。"""
    return [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("|")
    ]


def _step_2() -> str:
    return _section("### Step 2: ", "\n### ")


def _type_aspects() -> dict[str, list[str]]:
    """本文の表から、観点の記号ごとのセルを返す。同じ記号が 2 回あれば失敗する。"""
    rows = [row for row in _rows(_step_2()) if re.match(r"[A-F]\. ", row[0])]
    aspects = {row[0][0]: row for row in rows}
    assert len(aspects) == len(rows)
    return aspects


def _common_aspect(number: int) -> str:
    """共通観点の 1 項目を返す。"""
    common = _step_2().partition("#### Common aspects")[2]
    items = re.split(r"^(\d)\. ", common, flags=re.MULTILINE)
    return _flat(dict(zip(items[1::2], items[2::2], strict=True))[str(number)])


# ============================================================
# 維持: 差し戻しの条件
# ============================================================


def test_independent_run_failures_are_changes_requested() -> None:
    decision = _flat(_section("4. **Pass/fail decision**", "\n5. "))
    assert "exit 0 required" in decision
    assert "0 regressions required" in decision
    failure = decision[decision.index("A failing gate command") :]
    assert "a regression" in failure
    assert "stale / missing baseline" in failure
    assert "**Changes Requested**" in failure


def test_missing_verification_is_changes_requested() -> None:
    tests = _common_aspect(4)
    assert '"Test strategy" of the design document' in tests
    assert "change-specific verification" in tests
    assert re.search(r"not done: \*\*Changes Requested\*\* unless approved in the design", tests)


def test_missing_implementer_output_is_changes_requested() -> None:
    """実装の担当が実行した証跡の有無は、レビュー役の独立した実行（Step 1.5）では分からない。"""
    tests = _common_aspect(4)
    assert "output of the resolved `test` / `commit` commands" in tests
    assert "Issue comments" in tests
    assert "`known_failures`, the comparison result" in tests
    assert re.search(r"no (such )?output[^.]*: \*\*Changes Requested\*\*", tests)


@pytest.mark.parametrize("name", ["development_workflow.md", "development_workflow.ja.md"])
def test_development_workflow_points_to_existing_places(name: str) -> None:
    """skill の節や観点だけを変えて文書の表を直し忘れると、確かめる場所にたどり着けない。"""
    lines = (_DOCS / name).read_text(encoding="utf-8").splitlines()
    places = [
        place
        for line in lines
        if line.startswith("|")
        for place in re.findall(r"`/kaji-issue-review-code` (Step [^|`]*)", line)
    ]
    text = _REVIEW_CODE.read_text(encoding="utf-8")
    for step in re.findall(r"Step (\d+(?:\.\d+)?)", " ".join(places)):
        assert f"\n### Step {step}: " in text, step
    joined = " ".join(places)
    assert re.findall(r"(?:, aspect |の観点 )([A-F])", joined) == ["F"]
    assert "scope mixing" in _type_aspects()["F"][0]
    assert re.findall(r"(?:common aspect |共通観点 )(\d)", joined) == ["4"]
    assert _common_aspect(4).startswith("**Tests**")


# ============================================================
# 整理: 設計・実装の担当が従う規約との一致
# ============================================================


@pytest.mark.parametrize(
    ("label", "destination"),
    [("None, or two or more", "/kaji-issue-review-ready"), ("`type:docs`", "/kaji-i-doc-update")],
)
def test_undecided_type_aborts_before_the_review(label: str, destination: str) -> None:
    """``RETRY`` を返すと、コードのレビューが行われないまま final-check まで進みうる。"""
    actions = [row[1] for row in _rows(_step_2()) if row[0] == label]
    assert len(actions) == 1
    assert "Do not start the review" in actions[0]
    assert "`ABORT`" in actions[0]
    assert destination in actions[0]
    status = _rows(_section("### Choosing the status", "\n> "))
    abort = next(row[1] for row in status if row[0] == "ABORT")
    assert "no type label" in abort and "several" in abort and "`type:docs`" in abort


def test_type_aspects_are_listed_once_with_their_types() -> None:
    assert {letter: row[1] for letter, row in _type_aspects().items()} == {
        "A": "feat",
        "B": "bug",
        "C": "bug",
        "D": "refactor",
        "E": "refactor",
        "F": "feat, bug, refactor",
    }
    # 報告の雛形に一覧の写しを置くと、片方だけが直されて食い違う
    report = _section("### Step 3: ", "\n## Verdict output")
    assert [row for row in _rows(report) if re.match(r"[A-F]\. ", row[0])] == []


def test_unchanged_behavior_follows_step_1_5_and_the_implementer_report() -> None:
    aspect = _type_aspects()["D"][0]
    assert "Step 1.5" in aspect
    assert "all existing tests" not in aspect.lower()
    assert "where the existing tests were not enough" in aspect
    assert "implementation completion report" in aspect
    # 設計書の根拠は変更前の見積もりなので、置き場所として認めない
    assert "design document" not in aspect
    assert "behavior change" in aspect


@pytest.mark.parametrize(
    ("name", "report", "design"),
    [
        ("workflow_completion_criteria.md", "implementation completion report", "design document"),
        ("workflow_completion_criteria.ja.md", "実装完了報告", "設計書"),
    ],
)
def test_completion_criteria_match_the_unchanged_behavior_aspect(
    name: str, report: str, design: str
) -> None:
    rows = _rows((_DOCS / name).read_text(encoding="utf-8"))
    cells = [row[3] for row in rows if row[0] == "`kaji-issue-review-code`" and len(row) == 4]
    # 同じ skill の行がほかの表にもあるため、種類別の表の refactor のセルを内容で選ぶ
    cell = next(cell for cell in cells if "safety net" in cell)
    assert "Step 1.5" in cell
    assert report in cell
    assert design not in cell


def test_scope_mixing_allows_structural_changes_of_the_design() -> None:
    aspect = _type_aspects()["F"][0]
    assert "beyond the scope of the Issue" in aspect
    assert "another feature" in aspect
    assert "another bug" in aspect
    allowed = aspect[aspect.index("A structural change") :]
    assert "approved design document" in allowed
    assert "not scope mixing" in allowed


def test_common_aspects_leave_language_rules_to_the_develop_procedure() -> None:
    robustness, quality = _common_aspect(2), _common_aspect(3)
    for rule in ("generic Exception", "`Any`", "type hints"):
        assert rule not in robustness + quality
    assert "swallow" in robustness
    assert "boundary values" in robustness and "null" in robustness
    assert "coding conventions of the resolved `develop` procedure" in quality


def test_real_log_substitute_points_to_the_source_of_truth() -> None:
    section = _section("#### Type-specific additional aspects", "\n#### ")
    paragraph = next(part for part in section.split("\n\n") if "failure log" in part)
    link = re.search(r"\]\(([^)#]+)#([^)]+)\)", paragraph)
    assert link is not None
    target = (_REVIEW_CODE.parent / link.group(1)).resolve()
    assert target == _DOCS / "workflow_completion_criteria.md"
    headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert link.group(2) in [heading.lower().replace(" ", "-") for heading in headings]
    flat = _flat(paragraph)
    assert re.search(r"do not send .*back only because", flat)
    assert "where the log is" in flat
