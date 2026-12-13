"""follow-up Issue の「確認できる時期」書式の契約テスト（Issue #538）。

書式の正本は ``docs/dev/workflow_completion_criteria.md`` § 確認できる時期の書き方 の表 1 か所。
本テストは正本表の「書き方」列からパターンを導出し、テンプレート・docs の例が正本に合うことを
確かめる。テスト側に書式を二重定義しない。
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SKILLS_DIR = _REPO_ROOT / ".claude/skills"
_DOCS_DIR = _REPO_ROOT / "docs"
_CRITERIA = _DOCS_DIR / "dev/workflow_completion_criteria.md"
_FOLLOW_UP_TEMPLATE = _SKILLS_DIR / "kaji-issue-close/templates/follow-up-issue.md"
_ISSUE_CLOSE_SKILL = _SKILLS_DIR / "kaji-issue-close/SKILL.md"
_ISSUE_CREATE_SKILL = _SKILLS_DIR / "kaji-issue-create/SKILL.md"
_ISSUE_CREATE_TEMPLATES = tuple(
    _SKILLS_DIR / f"kaji-issue-create/templates/issue-{kind}.md"
    for kind in ("feat", "bug", "refactor", "docs")
)
_OUTPUT_LANGUAGE = _SKILLS_DIR / "_shared/output-language.md"
_ISSUE_BODY_TABLE = "### Issue body (kaji-issue-create templates)"
_FOLLOW_UP_TABLE = "### Follow-up Issue body (kaji-issue-close template)"

_CANONICAL_HEADING = "## Check timing formats"
_CANONICAL_NAME = "Check timing formats"
_TABLE_HEADER = "| Form | When the time has come |"
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")

# 正本表の「書き方」セルに現れるパラメータ部分と、その値に合う正規表現。
_PARAMETER_PATTERNS = {
    "YYYY-MM-DD": r"\d{4}-\d{2}-\d{2}",
    "<n>": r"\d+",
    "vX.Y.Z": r"v\d+\.\d+\.\d+",
    "<自由記述>": r".+",
}
_PARAMETER_SPLIT_RE = re.compile("(" + "|".join(map(re.escape, _PARAMETER_PATTERNS)) + ")")
# 行末の全角括弧は理由の注記で、判定には使わない（任意）。
_ANNOTATION_PATTERN = r"(?:（[^（）]*）)?"

_EXPECTED_FORMS = (
    "- 即時",
    "- 日付: YYYY-MM-DD 以降",
    "- close: #<n> の close の後",
    "- release: vX.Y.Z の後",
    "- その他: <自由記述>",
)


def format_to_pattern(form: str) -> re.Pattern[str]:
    """正本表の「書き方」1 セルを、その書き方に合う行の正規表現へ変換する。

    Args:
        form: 正本表の「書き方」列の値（バッククォートを除いたもの）。

    Returns:
        行全体に一致させる正規表現。行末の全角括弧注記を任意で許容する。
    """
    parts = _PARAMETER_SPLIT_RE.split(form)
    body = "".join(
        _PARAMETER_PATTERNS[part] if part in _PARAMETER_PATTERNS else re.escape(part)
        for part in parts
    )
    return re.compile(f"^{body}{_ANNOTATION_PATTERN}$")


def matches_any(line: str, patterns: list[re.Pattern[str]]) -> bool:
    """行がいずれかのパターンに合うかを返す。"""
    return any(pattern.fullmatch(line) for pattern in patterns)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """見出し ``heading`` から、同じか上位の次の見出しまでを返す（コードフェンス内は見出しとみなさない）。"""
    lines = text.splitlines()
    begin = lines.index(heading)
    level = len(heading) - len(heading.lstrip("#"))
    in_fence = False
    for index in range(begin + 1, len(lines)):
        line = lines[index]
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not line.startswith("#"):
            continue
        line_level = len(line) - len(line.lstrip("#"))
        if line_level <= level and line[line_level : line_level + 1] == " ":
            return "\n".join(lines[begin:index])
    return "\n".join(lines[begin:])


@cache
def _heading_names(table_heading: str) -> dict[str, str]:
    """``_shared/output-language.md`` § 5 の見出し対応表を ``ja`` 列 → English 列の dict で返す。

    skill・テンプレートの見出しは翻訳後の English 名で書かれるため、テスト内に English 名を重複して書かず、
    書き直さない既存の日本語見出し（``ja`` 列）から対応表を引いて得る。
    """
    lines = _section(_read(_OUTPUT_LANGUAGE), table_heading).splitlines()
    header_index = lines.index("| English | ja |")
    names: dict[str, str] = {}
    for line in lines[header_index + 2 :]:
        if not line.startswith("|"):
            break
        english, ja = (cell.strip() for cell in line.strip("|").split("|"))
        names[ja] = english
    return names


def _issue_heading(ja: str) -> str:
    return _heading_names(_ISSUE_BODY_TABLE)[ja]


def _follow_up_heading(ja: str) -> str:
    return _heading_names(_FOLLOW_UP_TABLE)[ja]


@cache
def _timing_heading_re() -> re.Pattern[str]:
    """``確認できる時期`` 見出しに一致する正規表現（English 名と、docs の例に残る日本語名の両方）。"""
    names = (_issue_heading("確認できる時期"), "確認できる時期")
    return re.compile(r"^#{2,4} (?:" + "|".join(map(re.escape, names)) + r")$")


def _canonical_section() -> str:
    return _section(_read(_CRITERIA), _CANONICAL_HEADING)


def _canonical_forms() -> list[str]:
    lines = _canonical_section().splitlines()
    header_index = lines.index(_TABLE_HEADER)
    forms: list[str] = []
    for line in lines[header_index + 2 :]:
        if not line.startswith("|"):
            break
        first_cell = line.split("|")[1].strip()
        match = _INLINE_CODE_RE.fullmatch(first_cell)
        assert match is not None, f"書き方セルがインラインコードではない: {line}"
        forms.append(match.group(1))
    return forms


def _canonical_patterns() -> list[re.Pattern[str]]:
    return [format_to_pattern(form) for form in _canonical_forms()]


def _timing_block_lines(text: str) -> list[list[str]]:
    """``確認できる時期`` 見出し直下の箇条書きを、見出しごとに返す。"""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if _timing_heading_re().match(line):
            current = []
            blocks.append(current)
            continue
        if current is None:
            continue
        if line.startswith("#") or line.lstrip().startswith("```"):
            current = None
            continue
        if line.startswith("- "):
            current.append(line)
    return blocks


def _template_timing_examples(path: Path) -> list[str]:
    """kaji-issue-create テンプレートの時期ヒント行に載るインラインコードの例を返す。"""
    heading = f"#### {_issue_heading('確認できる時期')}"
    examples: list[str] = []
    for line in _read(path).splitlines():
        if heading not in line:
            continue
        examples.extend(code for code in _INLINE_CODE_RE.findall(line) if code.startswith("- "))
    return examples


# --- 観点 6: パターン変換の自己検査（Small） ---


@pytest.mark.small
@pytest.mark.parametrize(
    "line",
    [
        "- 即時",
        "- 日付: 2026-12-01 以降",
        "- 日付: 2026-12-01 以降（月次集計の後）",
        "- close: #546 の close の後",
        "- release: v0.25.0 の後",
        "- release: v0.25.0 の後（PyPI 配布物で確かめる）",
        "- その他: 運用者が手動で確かめられるようになった後",
    ],
)
def test_pattern_accepts_standard_lines(line: str) -> None:
    patterns = [format_to_pattern(form) for form in _EXPECTED_FORMS]
    assert matches_any(line, patterns)


@pytest.mark.small
@pytest.mark.parametrize(
    "line",
    [
        "- 営業日: 2026-11-04 から 3 営業日の後",
        "- deploy: staging の後",
        "- release: 0.25.0 の後",
        "- release: v0.25 の後",
        "- 日付: 2026/12/01 以降",
        "- close: 546 の close の後",
        "- 即時（理由）余分",
        "- その他: ",
        "即時",
    ],
)
def test_pattern_rejects_nonstandard_lines(line: str) -> None:
    patterns = [format_to_pattern(form) for form in _EXPECTED_FORMS]
    assert not matches_any(line, patterns)


# --- 観点 1: follow-up テンプレートの節（Medium） ---


@pytest.mark.medium
def test_follow_up_template_has_single_timing_section() -> None:
    lines = _read(_FOLLOW_UP_TEMPLATE).splitlines()
    heading = f"## {_follow_up_heading('確認できる時期')}"
    assert lines.count(heading) == 1
    index = lines.index(heading)
    assert lines[index + 1 : index + 3] == ["", "[check_timing]"]


@pytest.mark.medium
def test_follow_up_template_places_timing_after_unchecked_items() -> None:
    lines = _read(_FOLLOW_UP_TEMPLATE).splitlines()
    headings = [line for line in lines if line.startswith("## ")]
    unchecked = headings.index(f"## {_follow_up_heading('未完了の確認項目')}")
    assert headings[unchecked + 1] == f"## {_follow_up_heading('確認できる時期')}"


# --- 観点 2: 正本の書式表が人間決定どおり（Medium） ---


@pytest.mark.medium
def test_canonical_table_lists_exactly_the_decided_forms() -> None:
    forms = _canonical_forms()
    assert forms == list(_EXPECTED_FORMS)
    assert not any(form.startswith(("- 営業日:", "- deploy:")) for form in forms)


@pytest.mark.medium
def test_canonical_release_condition_requires_published_release() -> None:
    section = _canonical_section()
    release_row = next(line for line in section.splitlines() if line.startswith("| `- release:"))
    assert "not a draft" in release_row
    assert "a tag alone does not count" in release_row


# --- 観点 3: 例が正本と一致（Medium。文書間照合） ---


@pytest.mark.medium
def test_canonical_section_examples_match_canonical_forms() -> None:
    patterns = _canonical_patterns()
    blocks = _timing_block_lines(_canonical_section())
    examples = [line for block in blocks for line in block]
    assert examples, "正本節に例がない"
    assert [line for line in examples if not matches_any(line, patterns)] == []


@pytest.mark.medium
def test_issue_body_format_example_matches_canonical_forms() -> None:
    section = _section(_read(_CRITERIA), "### Issue body format")
    patterns = _canonical_patterns()
    blocks = _timing_block_lines(section)
    assert len(blocks) == 1, "Issue 本文の形式の例に #### 確認できる時期 が 1 つない"
    assert blocks[0], "Issue 本文の形式の例に時期の行がない"
    assert [line for line in blocks[0] if not matches_any(line, patterns)] == []


@pytest.mark.medium
@pytest.mark.parametrize("template", _ISSUE_CREATE_TEMPLATES, ids=lambda p: p.name)
def test_issue_create_template_examples_match_canonical_forms(template: Path) -> None:
    patterns = _canonical_patterns()
    examples = _template_timing_examples(template)
    assert examples, f"{template.name} に確認できる時期の例がない"
    assert [line for line in examples if not matches_any(line, patterns)] == []


# --- 観点 4: 正本は 1 か所（Medium。走査） ---


@pytest.mark.medium
def test_format_table_exists_only_in_canonical_file() -> None:
    holders = sorted(
        str(path.relative_to(_REPO_ROOT))
        for root in (_SKILLS_DIR, _DOCS_DIR)
        for path in root.rglob("*.md")
        if _TABLE_HEADER in _read(path)
    )
    assert holders == [str(_CRITERIA.relative_to(_REPO_ROOT))]


@pytest.mark.medium
@pytest.mark.parametrize(
    "path",
    (_ISSUE_CLOSE_SKILL, _ISSUE_CREATE_SKILL, *_ISSUE_CREATE_TEMPLATES),
    ids=lambda p: str(p.relative_to(_SKILLS_DIR)),
)
def test_referrers_link_to_canonical_section(path: Path) -> None:
    text = _read(path)
    assert "workflow_completion_criteria.md" in text
    assert _CANONICAL_NAME in text


# --- 観点 5: kaji-issue-close 手順（Medium） ---


@pytest.mark.medium
def test_issue_close_transfer_defines_check_timing() -> None:
    transfer = f"## Common: transfer of {_issue_heading('ワークフロー完了後の確認項目')}"
    section = _section(_read(_ISSUE_CLOSE_SKILL), transfer)
    assert "[check_timing]" in section
    assert f"#### {_issue_heading('確認できる時期')}" in section
    assert "- その他: 親 Issue [issue_ref] に確認できる時期の記載がない" in section
    assert "Never use `- 即時` as the default value" in section


# --- 観点 7: kaji-issue-close § 3 の転記・置換規則（Issue #582 M5。Medium） ---
#
# 置換文は kaji-issue-close の判定表から取り出し、標準・標準外の判定は正本の表から導いたパターンで行う。
# テスト側に書式も置換文も二重定義しない（skill から規則を消すと、ここで取り出せずに失敗する）。

_ORIGINAL_BODY = "<元の行の本文>"
_TIMING_STATE_HEADER = "| State of `TIMING_LINES` | `[check_timing]` |"


def _check_timing_rules() -> list[tuple[str, str]]:
    """kaji-issue-close § 3 の ``[check_timing]`` 判定表を (状態, 処置) の組で返す。"""
    transfer = f"## Common: transfer of {_issue_heading('ワークフロー完了後の確認項目')}"
    lines = _section(_read(_ISSUE_CLOSE_SKILL), transfer).splitlines()
    header_index = lines.index(_TIMING_STATE_HEADER)
    rules: list[tuple[str, str]] = []
    for line in lines[header_index + 2 :]:
        if not line.startswith("|"):
            break
        state, action = (cell.strip() for cell in line.strip().strip("|").split("|"))
        rules.append((state, action))
    return rules


def _replacement_template() -> str:
    """標準外の行を置き換える固定文（``<元の行の本文>`` を含む）を判定表から 1 つだけ取り出す。"""
    templates = [
        code
        for _, action in _check_timing_rules()
        for code in _INLINE_CODE_RE.findall(action)
        if _ORIGINAL_BODY in code
    ]
    assert len(templates) == 1, templates
    return templates[0]


def _missing_timing_line() -> str:
    """時期の記載が無い親に書く固定文を判定表から 1 つだけ取り出す。"""
    lines = [
        code
        for _, action in _check_timing_rules()
        for code in _INLINE_CODE_RE.findall(action)
        if code.startswith("- ") and "[issue_ref]" in code
    ]
    assert len(lines) == 1, lines
    return lines[0]


def _transfer(parent_lines: list[str], issue_ref: str = "#12") -> list[str]:
    """kaji-issue-close § 3 の判定表どおりに ``[check_timing]`` を組み立てる（テスト用の参照実装）。"""
    if not parent_lines:
        return [_missing_timing_line().replace("[issue_ref]", issue_ref)]
    patterns = _canonical_patterns()
    return [
        line
        if matches_any(line, patterns)
        else _replacement_template().replace(_ORIGINAL_BODY, line.removeprefix("- "))
        for line in parent_lines
    ]


@pytest.mark.medium
def test_issue_close_rules_cover_match_partial_and_missing() -> None:
    rules = _check_timing_rules()
    assert len(rules) == 3
    (all_state, all_action), (some_state, some_action), (none_state, none_action) = rules
    assert "Every line matches" in all_state
    assert "Copy each line as it is" in all_action
    assert "do not match" in some_state
    assert "Copy matching lines as they are" in some_action
    assert "replace each non-matching line with" in some_action
    assert f"`#### {_issue_heading('確認できる時期')}`" in none_state
    assert _missing_timing_line() in none_action


@pytest.mark.medium
def test_issue_close_replacement_lines_keep_fixed_parts() -> None:
    """置換文の固定部分は訳さない機械照合トークン（_shared/output-language.md § 4）のまま。"""
    assert _replacement_template() == "- その他: 親の記載「<元の行の本文>」は標準の書き方ではない"
    assert _missing_timing_line().startswith(
        "- その他: 親 Issue [issue_ref] に確認できる時期の記載がない"
    )
    rules_doc = _read(_OUTPUT_LANGUAGE)
    assert "`- その他: 親の記載「` … `」は標準の書き方ではない`" in rules_doc
    assert "`- その他: 親 Issue ` … `に確認できる時期の記載がない`" in rules_doc


@pytest.mark.medium
@pytest.mark.parametrize(
    "line",
    [
        # (1)(2) 既存の日本語の行（注記付きを含む）
        "- 即時",
        "- 日付: 2027-01-01 以降",
        "- close: #12 の close の後",
        "- release: v1.2.3 の後（PyPI 配布物で確かめる）",
        "- その他: 何か",
        # (3) en の出力: 書式は訳さず、自由記述と注記の中身だけ英語
        "- その他: after the rollout",
        "- release: v1.2.3 の後（verify on PyPI）",
        "- 日付: 2027-01-01 以降（after the monthly report）",
        # (4) ja の出力
        "- その他: 運用者が手動で確かめられるようになった後",
    ],
)
def test_transfer_copies_standard_lines_unchanged(line: str) -> None:
    assert _transfer([line]) == [line]


@pytest.mark.medium
@pytest.mark.parametrize(
    "line",
    [
        "- 営業日: 3",
        "- release: 1.2.3",
        "- immediate",
        "- release: after v1.2.3",
        "- other: after the rollout",
        "- date: 2027-01-01 or later",
    ],
)
def test_transfer_replaces_nonstandard_lines(line: str) -> None:
    patterns = _canonical_patterns()
    assert not matches_any(line, patterns)
    (replaced,) = _transfer([line])
    assert replaced == f"- その他: 親の記載「{line.removeprefix('- ')}」は標準の書き方ではない"
    # 置換後の行は正本の `その他:` 書式に合い、機械判定される書式（即時・日付・close・release）にはならない
    assert matches_any(replaced, patterns)
    assert replaced.startswith("- その他: ")


@pytest.mark.medium
def test_transfer_keeps_standard_and_replaces_nonstandard_in_one_block() -> None:
    parent = ["- release: v1.2.3 の後", "- immediate", "- その他: after the rollout"]
    assert _transfer(parent) == [
        "- release: v1.2.3 の後",
        "- その他: 親の記載「immediate」は標準の書き方ではない",
        "- その他: after the rollout",
    ]


@pytest.mark.medium
def test_transfer_without_timing_does_not_default_to_immediate() -> None:
    (line,) = _transfer([])
    assert line.startswith("- その他: 親 Issue #12 に確認できる時期の記載がない")
    assert line != "- 即時"
    assert matches_any(line, _canonical_patterns())
