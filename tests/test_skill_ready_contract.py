"""着手前レビューの基準、それを参照する側、指摘に対応する skill を検証する（Issue #802、#804）。

skill は agent 向けの手順書で kaji のコードではないため、文章の完全一致ではなく、節の中の要点の語と、
参照先の実在で照合する（ファイル I/O のため medium）。

- 人の決定の扱い、停止の条件、再レビューの判定が残っていること
- 差し戻しの条件が 1 か所にあり、それ以外の指摘は改善の提案として残ること
- 基準を参照する側が、番号ではなく、実在する節を指すこと
- 指摘に対応する skill（fix-ready）に、入力・反論・停止の条件と、本文とラベルの直し方が残っていること
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.skill_blocks import extract_shell_blocks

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
        if line.lstrip().startswith("|")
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


# ============================================================
# 維持: 指摘への対応（fix-ready）の条件
# ============================================================


def _between(text: str, begin: str, end: str) -> str:
    start = text.index(begin)
    return text[start : text.index(end, start)]


def _fix_step(number: int) -> str:
    """Step の節を返す。コードブロックに ``# `` で始まる行があるので、次の節の名前で区切る。"""
    end = "\n## Verdict output" if number == 4 else f"\n### Step {number + 1}: "
    return _between(_FIX_READY.read_text(encoding="utf-8"), f"### Step {number}: ", end)


def _items(text: str) -> list[str]:
    """一覧の各項目を、折り返しをつなげて返す。"""
    return [_flat(item) for item in re.split(r"^- ", text, flags=re.MULTILINE)[1:]]


def test_fix_ready_goes_on_only_after_exit_code_0() -> None:
    rows = [row for row in _rows(_fix_step(1)) if "xit code" in row[0]]
    going_on = [row for row in rows if "go to Step 2" in row[1]]
    assert len(going_on) == 1 and going_on[0][0].startswith("Exit code 0")
    stopping = {row[0]: row[1] for row in rows if not row[0].startswith("Exit code 0")}
    assert list(stopping) == ["Exit code 4", "Exit code 5", "Any other exit code"]
    assert all(action.startswith("ABORT") for action in stopping.values())
    assert re.search(r"do not go on to fix the Issue body or post a comment", _flat(_fix_step(1)))


def test_fix_ready_decides_each_row_by_the_shared_rules() -> None:
    step = _fix_step(2)
    assert "**one at a time**" in step and "_shared/rebuttal.md" in step
    items = _items(step)
    assert any("§ 2" in item and "ebut" in item for item in items)
    assert any("§ 3" in item and "What to write in a `Rebuttal` row" in item for item in items)
    human = next(item for item in items if "needs a human decision" in item)
    assert "one-way door" in human and "not rebutted" in human and "`ABORT`" in human


def test_fix_ready_changes_only_what_it_agreed_to() -> None:
    step = _flat(_fix_step(3))
    assert re.search(r"Fix only the places .*?match `Agree` rows", step)
    assert re.search(r"Do not change `Rebuttal` rows or unrelated sections", step)
    assert re.search(r"every row is `Rebuttal`, do not edit the (Issue )?body", step)
    assert "Keep the wording and the check state of the item" in step
    assert "do not leave it on both sides" in step


# ============================================================
# 整理: 指摘への対応（fix-ready）と、共通の規約との一致
# ============================================================


def test_fix_ready_stops_without_rows_of_the_remaining_items() -> None:
    """終了コード 0 は、印のあるコメントを取得できたことだけを示す。"""
    rows = [row for row in _rows(_fix_step(1)) if row[0].startswith("Exit code 0")]
    assert len(rows) == 2
    given, missing = rows
    assert "rows of the Remaining items" in given[0] and "go to Step 2" in given[1]
    assert "no such rows" in missing[0]
    action = missing[1]
    assert action.startswith("ABORT")
    assert re.search(r"[Dd]o not .*earlier reports", action)
    assert re.search(r"[Dd]o not .*`PASS`", action)
    assert "`created_at`" in action and "/kaji-issue-review-ready [issue_id]" in action


def test_fix_ready_separates_sources_from_missing_decisions() -> None:
    section = _section(_fix_step(2), "When a finding asks for a human decision or its source")
    actions = {row[0]: row[1] for row in _rows(section)}
    found = actions["The body lacks the decision or its source"]
    missing = actions["You cannot find the human decision"]

    assert "the human comments" in found and "the existing contracts" in found
    assert "the decision, its source, or both" in found
    record = "Provenance record format"
    assert record in found and "_shared/critical-decision-checklist.md" in found
    checklist = (_SKILLS / "_shared" / "critical-decision-checklist.md").read_text(encoding="utf-8")
    assert f"\n## {record}\n" in checklist

    # 見つからない決定は、変えられるものだけを仮定にし、それ以外は止める
    assert "Do not write it as a human decision" in missing
    assumption, separator, abort = missing.partition("where later steps check it")
    assert separator
    assert "can be changed later" in assumption and "AI assumption" in assumption
    assert "hard to change later" in abort and "cannot tell" in abort
    assert "contradict" in abort and "`ABORT`" in abort

    # 探す先を読めないことは、見つからないことと違う
    unreadable = next(item for item in _items(section) if "cannot be read" in item)
    assert "not the same as" in unreadable
    assert "once more" in unreadable and "`ABORT`" in unreadable


def _edit_commands() -> list[str]:
    blocks = extract_shell_blocks(_fix_step(3))
    return [
        line
        for block in blocks
        for line in block.splitlines()
        if line.startswith("kaji issue edit")
    ]


def test_fix_ready_changes_only_the_type_label() -> None:
    labels = [command for command in _edit_commands() if "-label" in command]
    assert len(labels) == 1
    values = re.findall(r'--(add|remove)-label "([^"]*)"', labels[0])
    assert [flag for flag, _ in values] == ["add", "remove"]
    assert all(value.startswith("type:") for _, value in values)
    assert "--body" not in labels[0]

    step = _flat(_fix_step(3))
    assert "exactly one `type:` label" in step and "#readiness-criteria" in step
    assert re.search(r"every row is `Rebuttal`, do not edit the body or the labels", step)
    # 合うラベルを、動いている workflow が扱えない場合
    anchor = "kaji-issue-review-ready/SKILL.md#stop-conditions-abort"
    assert anchor in step
    assert "\n### Stop conditions (`ABORT`)\n" in _text()
    stop = step[step.index("running workflow cannot handle") :]
    assert "do not change the label" in stop and "`ABORT`" in stop


def test_fix_ready_passes_the_body_as_a_file() -> None:
    """引数で渡すと、本文のバッククォートや ``$`` を shell が展開する。"""
    bodies = [command for command in _edit_commands() if "--body" in command]
    assert len(bodies) == 1
    assert '--body-file "[skill_tmp_dir]/issue-body.md"' in bodies[0]


def test_fix_ready_report_has_both_versions() -> None:
    template = next(
        block for block in extract_shell_blocks(_fix_step(4)) if "--verdict-step fix-ready" in block
    )
    versions = _between(template, "- Versions", "\n| Finding |")
    lines = {
        line.strip().removeprefix("- ").split(":")[0]: line
        for line in versions.splitlines()[1:]
        if line.strip()
    }
    assert set(lines) == {"Body", "Labels"}
    for line in lines.values():
        assert "before" in line and "→" in line and "after" in line and '"no change"' in line


def test_fix_ready_lists_every_reason_to_abort() -> None:
    section = _section(_FIX_READY.read_text(encoding="utf-8"), "Choosing the status")
    reasons = [row[1] for row in _rows(section) if row[0].strip("`") == "ABORT"]
    for reason in ("Remaining items", "human decision", "unsuitable", "`[skill_tmp_dir]`"):
        assert len([row for row in reasons if reason in row]) == 1, reason
    assert len(reasons) == 4
    suggestion = _flat(section[section.index("`suggestion`") :])
    for part in ("the items to decide", "the competing options and sources", "the conditions for"):
        assert part in suggestion, part
    assert "_shared/critical-decision-checklist.md" in suggestion
