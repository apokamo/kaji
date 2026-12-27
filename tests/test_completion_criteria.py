"""完了条件の読み取り、digest、チェック欄の更新を検証する（Issue #800）。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from kaji_harness.close_follow_up import FollowUpError, read_checks
from kaji_harness.completion_criteria import check_criteria, read_criteria
from kaji_harness.providers.context import set_design_note_line, set_pr_note_line

_ROOT = Path(__file__).resolve().parent.parent
_EXAMPLES = sorted((_ROOT / "tests/fixtures/close_follow_up").glob("*.json"))

_NOTE = "> [!NOTE]\n> **Worktree**: `../kaji-feat-12`\n> **Branch**: `feat/12`\n\n"
_BODY = (
    _NOTE
    + """\
## 概要

- [ ] 条件の節の外

## 完了条件

- [ ] 直下の条件
  - [ ] 入れ子の条件
- [x] 済みの条件

```text
- [ ] コードの例
出力の例
```

<!--
- [ ] コメントの中
-->

自由記述の条件

1. [ ] 番号付き
> - [ ] 引用

### 性能

* [ ] 小見出しの下

### ワークフロー完了後の確認項目

- [ ] 後で確かめる
  - [ ] 後で確かめる詳細

#### 確認できる時期

- 即時

### 互換

- [ ] 完了後の節の後にある条件

## 参考

- [ ] 参考の項目
"""
)
_CHECKED = [
    "- [ ] 直下の条件",
    "  - [ ] 入れ子の条件",
    "* [ ] 小見出しの下",
    "- [ ] 完了後の節の後にある条件",
]


def _digest(body: str) -> str:
    return read_criteria(body).digest


def _expected(body: str) -> str:
    for line in _CHECKED:
        body = body.replace(line, line.replace("[ ]", "[x]"), 1)
    return body


def _in_english(body: str) -> str:
    return (
        body.replace("## 完了条件", "## Completion criteria")
        .replace("### ワークフロー完了後の確認項目", "### Post-workflow checks")
        .replace("#### 確認できる時期", "#### When it can be checked")
    )


# ============================================================
# チェック欄の更新
# ============================================================


@pytest.mark.small
@pytest.mark.parametrize("english", [False, True])
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_only_the_boxes_of_the_criteria_change(english: bool, newline: str) -> None:
    body = (_in_english(_BODY) if english else _BODY).replace("\n", newline)
    after = check_criteria(body)
    assert after == _expected(body)
    assert [a for a, b in zip(body, after, strict=True) if a != b] == [" "] * len(_CHECKED)
    assert check_criteria(after) == after


@pytest.mark.small
@pytest.mark.parametrize(
    "body",
    [
        "",
        "## 概要\n\n自由記述だけの Issue\n",
        "## 完了条件\n\n箇条書きのない条件\n",
        "## 完了条件\n\n- 印のない条件",
    ],
)
def test_a_body_without_boxes_does_not_change(body: str) -> None:
    assert check_criteria(body) == body
    assert len(_digest(body)) == 64


@pytest.mark.small
def test_only_the_post_workflow_checks_are_left_for_the_close() -> None:
    checks = read_checks(check_criteria(_BODY))
    assert checks.texts == ("後で確かめる", "後で確かめる詳細")
    assert checks.timing == ("- 即時",)
    assert checks.other_headings == ()


@pytest.mark.medium
@pytest.mark.parametrize("path", _EXAMPLES, ids=lambda path: path.stem)
def test_real_bodies_leave_only_the_post_workflow_checks(path: Path) -> None:
    """通常の条件をすべて ``[ ]`` に戻しても、close が引き継ぐ項目は変わらない。"""
    parent = "\n".join(json.loads(path.read_text(encoding="utf-8"))["parent"]["body"])
    transferred = read_checks(parent)
    unchecked = parent.replace("- [x] ", "- [ ] ")
    after = read_checks(check_criteria(unchecked))
    assert after.other_headings == ()
    if transferred.other_headings:  # 見出しが対応表にない節の項目は、通常の条件として扱う
        assert after.items == ()
    else:
        assert after.items == transferred.items
    assert _digest(check_criteria(unchecked)) == _digest(unchecked) == _digest(parent)


# ============================================================
# 照合する本文と digest
# ============================================================


@pytest.mark.small
def test_text_is_the_criteria_without_the_post_workflow_checks() -> None:
    text = read_criteria(_BODY).text
    start = _BODY.index("## 完了条件\n") + len("## 完了条件\n")
    checks = _BODY.index("### ワークフロー完了後の確認項目")
    after = _BODY.index("### 互換")
    assert text == _BODY[start:checks] + _BODY[after : _BODY.index("## 参考")]


@pytest.mark.small
def test_digest_is_the_sha256_of_the_normalized_text() -> None:
    criteria = read_criteria("## 完了条件\r\n- [x] 条件\r\n")
    assert criteria.text == "- [x] 条件\r\n"
    assert criteria.digest == hashlib.sha256("- [ ] 条件\n".encode()).hexdigest()


@pytest.mark.small
@pytest.mark.parametrize(
    "changed",
    [
        pytest.param(check_criteria(_BODY), id="checked"),
        pytest.param(_BODY.replace("- [x] 済みの条件", "- [X] 済みの条件"), id="upper-case"),
        pytest.param(_BODY.replace("\n", "\r\n"), id="crlf"),
        pytest.param(set_pr_note_line(_BODY, "9").body, id="pr-line"),
        pytest.param(set_design_note_line(_BODY, ["draft/design/issue-12-a.md"]), id="design-line"),
        pytest.param(_BODY.removeprefix(_NOTE), id="no-note"),
        pytest.param(_BODY.replace("- [ ] 後で確かめる\n", "- [x] 後の項目\n"), id="later-check"),
        pytest.param(_BODY.replace("- 即時", "- 日付: 2027-01-01 以降"), id="timing"),
        pytest.param(_BODY.replace("- [ ] 参考の項目", "- 別の参考"), id="other-section"),
        pytest.param(_in_english(_BODY), id="heading-language"),
    ],
)
def test_changes_outside_the_criteria_keep_the_digest(changed: str) -> None:
    assert changed != _BODY
    assert _digest(changed) == _digest(_BODY)


@pytest.mark.small
@pytest.mark.parametrize(
    "changed",
    [
        pytest.param(_BODY.replace("- [x] 済みの条件", "- [x] 済みの条件\n- [ ] 追加"), id="added"),
        pytest.param(_BODY.replace("直下の条件", "直下の条件（変更）"), id="edited"),
        pytest.param(_BODY.replace("- [ ] 直下の条件\n", ""), id="removed"),
        pytest.param(_BODY.replace("自由記述の条件", "自由記述の条件を変更"), id="prose"),
        pytest.param(_BODY.replace("1. [ ] 番号付き", "1. [x] 番号付き"), id="numbered-box"),
        pytest.param(_BODY.replace("### 性能", "### 速度"), id="subheading"),
        pytest.param(
            _BODY.replace("* [ ] 小見出しの下\n", "").replace(
                "- [ ] 後で確かめる\n", "- [ ] 後で確かめる\n* [ ] 小見出しの下\n"
            ),
            id="moved-to-the-later-checks",
        ),
        pytest.param(_BODY.replace("直下の条件", "直下の条件 "), id="trailing-space"),
        pytest.param(_BODY.replace("出力の例", "出力の例 "), id="trailing-space-in-code"),
        pytest.param(_BODY.replace("出力の例", "出力の例\n"), id="blank-line-in-code"),
        pytest.param(_BODY.replace("自由記述の条件", "自由記述の条件\n"), id="blank-line"),
        pytest.param(_BODY.replace("  - [ ] 入れ子", "    - [ ] 入れ子"), id="indent"),
        pytest.param(_BODY.replace("- [ ] コードの例", "- [x] コードの例"), id="box-in-code"),
        pytest.param(
            _BODY.replace("- [ ] コメントの中", "- [x] コメントの中"), id="box-in-comment"
        ),
    ],
)
def test_changes_of_the_criteria_change_the_digest(changed: str) -> None:
    assert changed != _BODY
    assert _digest(changed) != _digest(_BODY)


@pytest.mark.small
def test_without_the_heading_the_whole_body_but_the_note_is_compared() -> None:
    body = _NOTE + "## 受け入れ基準\n\n- 応答が速い\n"
    assert read_criteria(body).text == "\n## 受け入れ基準\n\n- 応答が速い\n"
    assert _digest(set_design_note_line(body, ["d/issue-12-a.md"])) == _digest(body)
    assert _digest(body + "- 追加\n") != _digest(body)


# ============================================================
# 読み取れない本文
# ============================================================


@pytest.mark.small
@pytest.mark.parametrize(
    ("body", "reason"),
    [
        pytest.param("## 受け入れ基準\n- [ ] 条件\n", "unchecked items are left", id="no-heading"),
        pytest.param(
            "## 完了条件\n### Post-workflow checks\n### ワークフロー完了後の確認項目\n",
            "2 headings",
            id="duplicated",
        ),
        pytest.param(
            "## 完了条件\n### ワークフロー完了後の確認項目\n#### 確認できる時期\n- [ ] 即時\n",
            "below the heading",
            id="box-below-the-timing",
        ),
        pytest.param(
            "## 完了条件\n- 例\n  ```\n  x\n```\n- [ ] 条件\n",
            "closed outside the item",
            id="misplaced-fence",
        ),
    ],
)
def test_unreadable_bodies_stop_with_a_fix(body: str, reason: str) -> None:
    with pytest.raises(FollowUpError, match=reason) as excinfo:
        read_criteria(body)
    assert excinfo.value.fix


@pytest.mark.small
def test_boxes_below_a_timing_heading_are_never_checked() -> None:
    """時期の下のチェック欄は、完了後の節の外でも条件とみなさない。close の読み取りが止める。"""
    body = "## 完了条件\n- [ ] 条件\n### 確認できる時期\n- [ ] 即時\n"
    assert check_criteria(body) == body.replace("- [ ] 条件", "- [x] 条件")
