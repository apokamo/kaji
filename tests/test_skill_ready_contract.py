"""着手前レビューの基準と、それを参照する skill・テンプレート・文書を検証する（Issue #802）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節の中の要点の語と、
参照先の実在で照合する（ファイル I/O のため medium）。

- 人の決定の扱い、停止の条件、再レビューの判定が残っていること
- 差し戻しの条件が 1 か所にあり、それ以外の指摘は改善の提案として残ること
- 基準を参照する側が、番号ではなく、実在する節を指すこと
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.medium

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude" / "skills"
_REVIEW_READY = _SKILLS / "kaji-issue-review-ready" / "SKILL.md"
_FIX_READY = _SKILLS / "kaji-issue-fix-ready" / "SKILL.md"
_CREATE = _SKILLS / "kaji-issue-create"

_CRITERIA = (
    "Target decided",
    "Completion judgeable",
    "Premises grounded",
    "Human decisions traceable",
    "Type fits",
)
_REFERRERS = (
    _FIX_READY,
    _CREATE / "SKILL.md",
    *(_CREATE / "templates" / f"issue-{kind}.md" for kind in ("feat", "bug", "refactor", "docs")),
)
_DOCS = tuple(
    _ROOT / "docs" / "dev" / f"{name}{suffix}"
    for name in ("workflow_completion_criteria", "development_workflow")
    for suffix in (".md", ".ja.md")
)
_NUMBERED_ASPECT = re.compile(r"\baspects? \d|観点 ?\d", re.IGNORECASE)


def _text() -> str:
    return _REVIEW_READY.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """``heading`` で始まる見出しの節を、同じか上の階層の次の見出しの手前まで返す。"""
    match = re.search(rf"^(#+) {re.escape(heading)}.*$", text, flags=re.MULTILINE)
    assert match, heading
    rest = text[match.end() :]
    end = re.search(rf"^#{{1,{len(match[1])}}} ", rest, flags=re.MULTILINE)
    return match[0] + (rest[: end.start()] if end else rest)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _rows(text: str) -> list[list[str]]:
    """表の行を、セルの並びで返す。"""
    return [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("|")
    ]


def _abort_text() -> str:
    """``ABORT`` を返すと書いた行と、見出しに ``ABORT`` がある節をつなげて返す。"""
    text = _text()
    headings = re.findall(r"^#+ (.*ABORT.*)$", text, flags=re.MULTILINE)
    lines = [line for line in text.splitlines() if "ABORT" in line]
    return _flat("\n".join([*lines, *(_section(text, heading) for heading in headings)]))


def _template(status: str) -> str:
    """``status`` のコメントの雛形（heredoc の中身）を返す。"""
    match = re.search(
        rf"--verdict-status {status} \\\n.*?<<'EOF'\n(.*?)\nEOF\n", _text(), flags=re.DOTALL
    )
    assert match, status
    return match[1]


# ============================================================
# 維持: 人の決定、停止、再レビュー、対象にしないこと
# ============================================================


def test_unclear_comment_is_not_a_human_decision() -> None:
    step = _flat(_section(_text(), "Step 1: "))
    assert "human comments" in step
    assert re.search(r"cannot tell whether a comment is output of an AI", step)
    assert "do not use that comment alone as the basis of a human decision" in step


def test_rereview_covers_the_whole_body_and_every_row() -> None:
    step = _flat(_section(_text(), "Step 1.5: "))
    assert "re-reviewing the whole body" in step
    assert "**Disposition table**" in step and "row by row" in step
    # 行が丸ごとない場合と、変更前後の記録がない場合は、閉じたことにしない
    missing = step[step.index("missing") :]
    assert "`Unresolved / remains`" in missing and "§ 1.4" in missing
    assert "`Regression N`" in step and "`RETRY`" in step


def test_failed_read_verdicts_aborts() -> None:
    rows = _rows(_section(_text(), "Step 1.5: "))
    handling = next(row[1] for row in rows if row[0] == "Exit code other than 0")
    assert "ABORT" in handling and "stderr" in handling


@pytest.mark.parametrize("condition", ["evidence at all", "one-way door", "duplicate"])
def test_stop_conditions_remain(condition: str) -> None:
    assert condition in _abort_text()


def test_design_level_issues_are_not_reported() -> None:
    text = _flat(_text())
    assert re.search(r"[Dd]o not point out detailed-design-level issues", text)
    assert "`kaji-issue-review-design`" in text


# ============================================================
# 整理: 差し戻しの条件は 1 か所
# ============================================================


def test_five_criteria_are_defined_once() -> None:
    section = _section(_text(), "Readiness criteria")
    assert re.findall(r"^\| \*\*(.+?)\*\* \|", section, flags=re.MULTILINE) == list(_CRITERIA)
    outside = _text().replace(section, "")
    assert not re.search(r"^\| \*\*", outside, flags=re.MULTILINE)


def test_only_unmet_criteria_send_the_issue_back() -> None:
    rows = [row for row in _rows(_text()) if row[0].strip("`") in ("PASS", "RETRY", "ABORT")]
    assert [row[0].strip("`") for row in rows] == ["ABORT", "RETRY", "PASS"]
    conditions = {row[0].strip("`"): row[1] for row in rows}
    assert "(#readiness-criteria)" in conditions["RETRY"]
    assert "Disposition table" in conditions["RETRY"] and "regression" in conditions["RETRY"]
    assert "(#stop-conditions-abort)" in conditions["ABORT"]
    assert "Improvement suggestions" in conditions["PASS"]
    assert "There are findings" not in _text()


def test_timing_format_is_only_a_suggestion() -> None:
    section = _section(_text(), "Readiness criteria")
    suggestions = _section(section, "Improvement suggestions")
    assert "When it can be checked" in suggestions
    # 残したときの影響も書く
    assert "`その他:`" in suggestions
    assert "When it can be checked" not in section.replace(suggestions, "")


@pytest.mark.parametrize("status", ["PASS", "RETRY"])
def test_reports_keep_suggestions_out_of_the_remaining_items(status: str) -> None:
    """fix-ready が入力にするのは残件表だけなので、提案が表に入ると修正の対象になる。"""
    template = _template(status)
    assert "- " in _section(template, "Improvement suggestions")
    if status == "RETRY":
        assert "suggestion" not in _section(template, "Remaining items").lower()
    else:
        assert "Remaining items" not in template


def test_criteria_are_checked_with_the_command_that_reads_them() -> None:
    """見出しの有無や終了コードだけでは、後の工程が条件を読み取れるかは決まらない。"""
    assert "kaji issue criteria [issue_id]" in _section(_text(), "Step 1: ")
    section = _flat(_section(_text(), "Readiness criteria"))
    assert "`text`" in section
    assert re.search(r"[Nn]ot decide from the heading or the exit code alone", section)


def test_docs_label_with_code_changes_depends_on_the_workflow() -> None:
    section = _flat(_section(_text(), "Readiness criteria"))
    rule = section[section.index("`pr_requires_code_review`") :]
    assert "`true`" in rule and "`false`" in rule
    assert rule.index("`RETRY`") < rule.index("`ABORT`")


def test_real_log_conditions_are_referenced_not_copied() -> None:
    link = "docs/dev/workflow_completion_criteria.md#items-to-check-additionally-per-type"
    assert link in _section(_text(), "Readiness criteria")
    source = (_ROOT / "docs/dev/workflow_completion_criteria.md").read_text(encoding="utf-8")
    assert "**Escape clause" in _section(source, "Items to check additionally per type")
    for path in (_REVIEW_READY, _CREATE / "templates" / "issue-bug.md"):
        assert "Red evidence" not in path.read_text(encoding="utf-8"), path


# ============================================================
# 整理: 参照する側
# ============================================================


@pytest.mark.parametrize("path", _REFERRERS, ids=lambda path: path.name + ":" + path.parent.name)
def test_skills_and_templates_point_to_the_criteria(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)#]*)#readiness-criteria\)", text)
    assert links
    assert {(path.parent / link).resolve() for link in links} == {_REVIEW_READY}
    assert "\n## Readiness criteria\n" in _text()
    assert not _NUMBERED_ASPECT.search(text)


@pytest.mark.parametrize("path", _DOCS, ids=lambda path: path.name)
def test_docs_point_to_the_criteria(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    rows = [
        line
        for line in text.splitlines()
        if re.match(r"\| (`kaji-issue-review-ready`|review-ready) \|", line)
    ]
    assert len(rows) == 1
    links = re.findall(r"\]\(([^)#]*)#readiness-criteria\)", rows[0])
    assert [(path.parent / link).resolve() for link in links] == [_REVIEW_READY]
    assert not _NUMBERED_ASPECT.search(rows[0])


def test_review_ready_has_no_numbered_aspects() -> None:
    assert not _NUMBERED_ASPECT.search(_text())
