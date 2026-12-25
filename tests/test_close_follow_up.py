"""完了後の確認項目の読み取りと、follow-up の本文の作成を検証する（Issue #767）。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from markdown_it import MarkdownIt

from kaji_harness.close_follow_up import (
    Checks,
    FollowUpError,
    build_follow_up_body,
    count_parent_markers,
    follow_up_ids,
    follow_up_title,
    read_checks,
)
from kaji_harness.scripts.maintainer_sweep.checklist import parse_checklist
from kaji_harness.scripts.maintainer_sweep.sections import (
    CHECKLIST_HEADINGS,
    TIMING_HEADINGS,
    find_sections,
    split_lines,
)

_ROOT = Path(__file__).resolve().parent.parent
_SKILLS = _ROOT / ".claude/skills"
_EXAMPLES = sorted((_ROOT / "tests/fixtures/close_follow_up").glob("*.json"))
_ITEM = "- [ ] リリース後に確認する"
_CHECKS = "### ワークフロー完了後の確認項目"
_TIMING = "#### 確認できる時期"


def _criteria(*lines: str, heading: str = _CHECKS) -> str:
    return "\n".join(["## 完了条件", "- [ ] 前の項目", heading, *lines])


def _build(checks: Checks, *, language: str = "ja", existing: tuple[str, ...] = ()) -> str:
    return build_follow_up_body(
        checks,
        parent_id="12",
        parent_title="親の題名",
        language=language,
        doc_exists=lambda ref: ref in existing,
    )


def _section(body: str, headings: tuple[str, ...]) -> str:
    lines = split_lines(body)
    [(first, end)] = find_sections(lines, headings)
    return "\n".join(lines[first:end]).strip()


# ============================================================
# 引き継ぐかどうかの判定
# ============================================================


@pytest.mark.small
@pytest.mark.parametrize(
    "body",
    [
        _criteria(_ITEM),
        _criteria(_ITEM + "\r"),
        _criteria("- [x] 済み", _ITEM),
        _criteria(_TIMING, "- 即時", "#### その他", _ITEM),
        _criteria("```", "# コード", "```", _ITEM),
        _criteria("### 次の小節", _ITEM),
        _criteria("```", "```", heading="#### 小見出し") + f"\n{_ITEM}",
        "\n".join(["## 完了条件", "## 次の節", "## 完了条件", _CHECKS, _ITEM]),
        "## Completion criteria\n### Post-workflow checks\n- [ ] check later",
        "## Completion criteria\n### Post-workflow checks ###\n* [ ] check later",
    ],
)
def test_items_below_a_subheading_are_transferred(body: str) -> None:
    [item] = read_checks(body).items
    assert item in (_ITEM, "- [ ] check later")


@pytest.mark.small
@pytest.mark.parametrize(
    "body",
    [
        "本文",
        "## 完了条件\n\n```\n- [ ] 例\n```".replace("## 完了条件\n", "## 条件\n"),
        _criteria("- なし"),
        _criteria("- [x] 済み"),
        _criteria("```", _ITEM, "```"),
        _criteria("~~~~", "~~~", _ITEM, "~~~~"),
        _criteria("- [x] 済み", "## 次の節", _ITEM),
        _criteria("- [x] 済み", "  ```", f"  {_ITEM}", "  ```"),
        _criteria("- [x] 済み", "  - [x] 内側", "    ```", f"    {_ITEM}", "    ```"),
        # 字下げのコード
        _criteria("例:", "", f"    {_ITEM}"),
        _criteria(f"    {_ITEM}"),
        _criteria("", f"\t{_ITEM}", "", f"\t{_ITEM}"),
        _criteria("- [x] 済み", "", f"      {_ITEM}"),
        f"例:\n\n    {_ITEM}",
        # HTML コメント
        _criteria("<!--", _ITEM, "", _ITEM, "-->"),
        _criteria("<!-- 古い項目", f"{_ITEM} -->"),
        _criteria("- [x] 済み", "  <!--", f"  {_ITEM}", "  -->"),
        f"<!--\n{_ITEM}\n-->",
        "## 完了条件\n- [ ] 前の項目",
        f"## 完了条件\n\n## 概要\n{_CHECKS}\n{_ITEM}",
    ],
)
def test_nothing_is_transferred(body: str) -> None:
    assert read_checks(body).items == ()


@pytest.mark.small
@pytest.mark.parametrize(
    "heading", ["## Criterios", "# 完了条件", "### 完了条件", "```\n## 完了条件\n```"]
)
def test_unknown_criteria_heading_stops_while_items_are_left(heading: str) -> None:
    with pytest.raises(FollowUpError, match="has no `## Completion criteria`") as raised:
        read_checks(f"{heading}\n\n{_ITEM}\n")
    assert _ITEM in str(raised.value)
    assert "`### ワークフロー完了後の確認項目`" in raised.value.fix


@pytest.mark.small
@pytest.mark.parametrize(
    "lines",
    [
        [_CHECKS, "- なし"],
        ["### Post-workflow checks", _ITEM],
        [_ITEM, _TIMING, "- 即時", _TIMING, "- 即時"],
        [_ITEM, _TIMING, "- 即時", "#### When it can be checked", "- 即時"],
        [_ITEM, _TIMING, "- 即時", "## 完了条件", _CHECKS],
    ],
)
def test_duplicated_headings_stop(lines: list[str]) -> None:
    with pytest.raises(FollowUpError, match="2 headings that mean"):
        read_checks(_criteria(*lines))


@pytest.mark.small
@pytest.mark.parametrize("before", [[], [_ITEM]])
def test_item_below_the_timing_heading_stops(before: list[str]) -> None:
    with pytest.raises(FollowUpError, match="below the heading") as raised:
        read_checks(_criteria(*before, _TIMING, "- 即時", "- [ ] どちらか"))
    assert "- [ ] どちらか" in str(raised.value)


@pytest.mark.small
def test_names_of_other_subheadings_are_reported_once() -> None:
    checks = read_checks(
        _criteria(_ITEM, "### 後で", _ITEM, _ITEM, "#### 内側", _ITEM, "### 空", "- [x] 済み")
    )
    assert len(checks.texts) == 4
    assert checks.other_headings == ("後で",)


@pytest.mark.small
@pytest.mark.parametrize("level", ["###", "####", "#####"])
def test_timing_is_read_at_any_level(level: str) -> None:
    checks = read_checks(_criteria(_ITEM, f"{level} 確認できる時期", "", "- 即時（理由）", "説明"))
    assert (checks.items, checks.timing) == ((_ITEM,), ("- 即時（理由）",))


@pytest.mark.small
def test_timing_in_code_or_a_comment_is_not_read() -> None:
    hidden = ["<!--", "- 即時", "-->", "", "    - 即時", ""]
    assert read_checks(_criteria(_ITEM, _TIMING, *hidden, "- その他: x")).timing == ("- その他: x",)


@pytest.mark.small
@pytest.mark.parametrize(
    "lines",
    [
        # コードの終わり: 閉じフェンスは、含むリスト項目の中身から 3 列までの字下げに限る
        ["~~~md", "    ~~~", "~~~"],
        ["```md", "    ```", "```"],
        ["- 補足", "  ~~~", "      ~~~", "  ~~~"],
        ["- 補足", "  ~~~", "  閉じ忘れ"],
        ["1. 補足", "   ~~~", "   閉じ忘れ"],
        ["- 補足", "折り返し", "  ~~~"],
        ["- ~~~", "  x", "  ~~~"],
        ["- > 引用", "  ~~~"],
        # 行の区別に使う空白は、空白とタブだけ。全角空白などが付いた行は、フェンスや空のリスト項目ではない
        ["~~~md", "  ~~~\u3000", "~~~"],
        ["~~~md", "\u3000\u3000~~~", "~~~"],
        ["```md", "```\u00a0", "```"],
        ["- a", "\u3000", "x", "  ~~~"],
        ["- a", "-\u3000", "x", "  ~~~"],
        ["- a", "\u3000x", "  ## 例"],
        ["- a", "---\u3000", "  ~~~"],
        ["~~~md", "x\r~~~"],
        # 節の境界: リスト項目とコメントの中の見出しは、境界ではない
        ["- [x] 済み", "  ## 例"],
        ["- [x] 済み", "", "  ## 例", ""],
        ["1. 補足", "   # 例"],
        ["- # 例"],
        ["- [x] 済み", "  - 内側", "    # 例"],
        ["<!--", "## 例", "~~~", "-->"],
        # 字下げのコードと HTML コメントの終わり
        ["例:", "", "    - [ ] 例"],
        ["<!--", "- [ ] 例", "-->"],
        ["<!-- 1 行 -->"],
        ["- 補足", "  <!--", "  閉じ忘れ"],
    ],
)
def test_item_after_a_nested_block_is_not_lost(lines: list[str]) -> None:
    body = _criteria(*lines, _ITEM)
    tokens = MarkdownIt("commonmark").parse(body)
    assert "[ ] リリース後に確認する" in [token.content for token in tokens]  # GitHub でも項目
    assert read_checks(body).items == (_ITEM,)


@pytest.mark.small
def test_heading_beside_a_list_item_still_ends_the_criteria() -> None:
    assert read_checks(_criteria("- [x] 済み", " ## 次の節", _ITEM)).items == ()


@pytest.mark.small
def test_item_hidden_by_a_misplaced_closing_fence_stops() -> None:
    lines = ["- [x] 済み", "  ```", "  x", "```"]
    assert read_checks(_criteria(*lines, "地の文")).items == ()
    with pytest.raises(FollowUpError, match="closed outside the item") as raised:
        read_checks(_criteria(*lines, _ITEM))
    assert _ITEM in str(raised.value)
    assert "indent the closing fence" in raised.value.fix


# ============================================================
# 項目の範囲
# ============================================================


@pytest.mark.small
@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["- [ ] a", "  補足", "", "  次の段落", "", "地の文"], ["- [ ] a\n  補足\n\n  次の段落"]),
        (["- [ ] a", "折り返し", "- 別の箇条書き", "  続き"], ["- [ ] a\n折り返し"]),
        (["- [ ] a", "  - 補足", "  - [ ] b"], ["- [ ] a\n  - 補足\n  - [ ] b"]),
        (
            ["- [ ] a", "  ```bash", "  # 例", "  - [ ] 例", "", "  ```", "地の文"],
            None,  # 読み手がコードやコメントの中の `- [ ]` を数えるので、本文を作るときに止まる
        ),
        (["- [ ] a", "  ```", "  # 例", "", "  x", "  ```", "地の文"],
         ["- [ ] a\n  ```\n  # 例\n\n  x\n  ```"]),
        (["- [ ] a", "", "      x", "", "  補足"], ["- [ ] a\n\n      x\n\n  補足"]),
        (["- [ ] a", "<!--", "- [ ] 例", "-->", "- [ ] b"], ["- [ ] a", "- [ ] b"]),
        (["- [ ] a", "  <!-- 注記", "  続き -->", "  補足"],
         ["- [ ] a\n  <!-- 注記\n  続き -->\n  補足"]),
        (["- [ ] a", "  <!--", "  - [ ] 例", "  -->"], None),
        (["- [ ] a", "", "      - [ ] 例"], None),
        (["- [ ] a", "  ```", "  x", "- [ ] b"], ["- [ ] a\n  ```\n  x", "- [ ] b"]),
        (["- [ ] a", "```", "x", "```", "地の文"], ["- [ ] a"]),
        (["- [ ] a", "  - [x] 済み", "  ## 例", "  補足", "- [ ] b"],
         ["- [ ] a\n  ## 例\n  補足", "- [ ] b"]),
        (["- [x] 済み", "  補足", "- [ ] a"], ["- [ ] a"]),
        (["- [x] 済み", "  - [ ] a", "    補足", "", "  済みの補足"], ["- [ ] a\n  補足"]),
        (["- [ ] a", "  - [x] 済み", "    補足", "    - [ ] b", "", "  a の補足"],
         ["- [ ] a\n  - [ ] b\n\n  a の補足"]),
        (["*  [ ] a", "+ [ ] b", "\t- [ ] c"], ["- [ ] a", "- [ ] b\n    - [ ] c"]),
        (["- [ ] a\r", "  補足\r", "\r"], ["- [ ] a\n  補足"]),
        (["- [ ] a", "<!-- kaji-follow-up-issue: 5 -->"], ["- [ ] a"]),
        (["- [ ] a", "---"], ["- [ ] a"]),
        (["- [ ]"], ["- [ ]"]),
    ],
)  # fmt: skip
def test_item_keeps_its_own_lines(lines: list[str], expected: list[str] | None) -> None:
    checks = read_checks(_criteria(*lines))
    if expected is None:
        with pytest.raises(FollowUpError, match="cannot be read back"):
            _build(checks)
        return
    assert list(checks.items) == expected
    parsed = parse_checklist(_build(checks))
    assert parsed.error is None
    assert [(item.checked, item.text) for item in parsed.items] == [
        (False, text) for text in checks.texts
    ]
    assert len(checks.texts) == "\n".join(expected).count("- [ ]")


# ============================================================
# 印
# ============================================================


@pytest.mark.small
def test_only_whole_lines_are_markers() -> None:
    marker = "<!-- kaji-follow-up-issue: 731 -->"
    others = [
        f"例: `{marker}`",
        f"| {marker} |",
        "<!-- kaji-follow-up-issue: N -->",
        "<!-- kaji-follow-up-issue: 7\r31 -->",
        f"{marker}\r\r",
        f" {marker}",
    ]
    assert follow_up_ids("\n".join(others)) == []
    assert follow_up_ids("\n".join([*others, f"{marker}\r", ""])) == ["731"]
    assert follow_up_ids(f"{marker}\n{marker.replace('731', '732')}") == ["731", "732"]


@pytest.mark.small
def test_only_whole_lines_for_the_parent_are_parent_markers() -> None:
    marker = "<!-- kaji-follow-up-parent: #12 -->"
    others = [f"例: `{marker}`", marker.replace("#12", "#1\r2"), marker.replace("#12", "#123")]
    assert count_parent_markers("\n".join(others), "12") == 0
    assert count_parent_markers("\r\n".join([marker, *others, marker]), "12") == 2


# ============================================================
# follow-up の本文
# ============================================================


@pytest.mark.small
def test_english_body_equals_the_template_of_the_skill() -> None:
    """#767 自身と、同じ時期に動いている close は、skill のテンプレートから本文を作る。"""
    values = {
        "[parent_issue_ref]": "#12",
        "[parent_issue_title]": "親の題名",
        "[unchecked_items]": "- [ ] a\n- [ ] b",
        "[check_timing]": "- 即時",
        "[reference_docs]": "- `docs/a.md`",
    }
    expected = (_SKILLS / "kaji-issue-close/templates/follow-up-issue.md").read_text("utf-8")
    for name, value in values.items():
        assert name in expected
        expected = expected.replace(name, value)
    checks = Checks(
        items=("- [ ] a", "- [ ] b"), texts=("a", "b"), timing=("- 即時",), doc_refs=("docs/a.md",)
    )
    assert _build(checks, language="en", existing=("docs/a.md",)) == expected


def _heading_table() -> dict[str, str]:
    text = (_SKILLS / "_shared/output-language.md").read_text(encoding="utf-8")
    table = text.split("### Follow-up Issue body", 1)[1].split("\n### ", 1)[0]
    rows = re.findall(r"^\| ([^|]+) \| ([^|]+) \|$", table, re.MULTILINE)
    return {english: ja for english, ja in rows if english != "English"}


@pytest.mark.small
@pytest.mark.parametrize(
    ("language", "japanese"), [("ja", True), ("ja-JP", True), ("en", False), ("pt-BR", False)]
)
def test_headings_follow_the_output_language(language: str, japanese: bool) -> None:
    body = _build(Checks(items=("- [ ] a",), texts=("a",)), language=language)
    table = _heading_table()
    assert len(table) == 6
    found = {line.removeprefix("## ") for line in body.splitlines() if line.startswith("## ")}
    assert found == set(table.values() if japanese else table)
    note = "未完了の確認項目から判断する" if japanese else "Decide from the unchecked items"
    assert _section(body, TIMING_HEADINGS) == (
        f"- その他: 親 Issue #12 に確認できる時期の記載がない。{note}"
    )


@pytest.mark.small
def test_reference_docs_are_the_existing_files_named_in_the_criteria() -> None:
    body = "\n".join(
        [
            "docs/outside.md",
            "## 完了条件",
            "- [x] `docs/a.md`、[b](docs/b.ja.md#x)、docs/gone.md、docs/a.md。",
            "- [x] src/docs/a.md と docs/../docs/a.md と docs/c.mdx",
            _CHECKS,
            "- [ ] docs/c.mdを読む",
        ]
    )
    checks = read_checks(body)
    everything = ("docs/a.md", "docs/b.ja.md", "docs/c.md", "docs/outside.md", "docs/../docs/a.md")
    docs = _build(checks, existing=everything).split("## 参照 docs\n\n")[1].split("\n\n")[0]
    assert docs.splitlines() == ["- `docs/a.md`", "- `docs/b.ja.md`", "- `docs/c.md`"]
    default = _build(checks).split("## 参照 docs\n\n")[1].split("\n\n")[0]
    assert default == "- `docs/dev/workflow_completion_criteria.md`"


@pytest.mark.small
@pytest.mark.parametrize(
    "item",
    ["- [ ] a\n## 見出し", "- [ ] a\n<!-- kaji-follow-up-parent: #12 -->", "- [ ] a\n- [x] b"],
)
def test_body_that_the_reader_would_misread_is_refused(item: str) -> None:
    with pytest.raises(FollowUpError, match="cannot be read back"):
        _build(Checks(items=(item,), texts=("a",)))


# ============================================================
# 実例との比較
# ============================================================


def _load(path: Path, side: str) -> tuple[str, str, str]:
    found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))[side]
    return str(found["number"]), found["title"], "\n".join(found["body"])


def _normalized(text: str) -> str:
    """チェックの有無と空白の差を無視する。"""
    return re.sub(r"\s+", "", text.replace("[x]", "[ ]"))


@pytest.mark.medium
@pytest.mark.parametrize("path", _EXAMPLES, ids=lambda path: path.stem)
def test_transfer_matches_the_follow_ups_made_by_agents(path: Path) -> None:
    """2026-12-26 の親と follow-up の本文。項目と時期は、起票時から書き直されていない。"""
    parent_id, parent_title, parent = _load(path, "parent")
    number, title, actual = _load(path, "follow_up")
    checks = read_checks(parent)
    body = build_follow_up_body(
        checks,
        parent_id=parent_id,
        parent_title=parent_title,
        language="ja",
        doc_exists=lambda ref: (_ROOT / ref).is_file(),
    )
    for headings in (CHECKLIST_HEADINGS, TIMING_HEADINGS):
        assert _normalized(_section(body, headings)) == _normalized(_section(actual, headings))
    assert follow_up_title(parent_id, parent_title) == title
    assert follow_up_ids(parent) == [number]
    assert count_parent_markers(actual, parent_id) == 1
    unknown = ("ワークフロー後の確認",) if number in ("718", "663") else ()
    assert checks.other_headings == unknown
    assert (checks.timing == ()) is (number == "561")


@pytest.mark.small
def test_all_comparable_examples_are_kept() -> None:
    assert len(_EXAMPLES) == 14


@pytest.mark.small
def test_marker_line_rule_is_documented_in_the_criteria() -> None:
    text = (_ROOT / "docs/dev/workflow_completion_criteria.md").read_text(encoding="utf-8")
    section = text.split("\n## Transfer to a follow-up Issue\n", 1)[1].split("\n## ", 1)[0]
    assert "only a line that is the marker and nothing else" in section
