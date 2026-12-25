"""``kaji close finish`` の引き継ぎを、実際の Git repository と ``gh`` の代役で検証する（Issue #767。Medium）。

止まる条件では、親 Issue が open のままで、後の操作を呼ばないことを確かめる。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests.issue_close_helpers import ISSUE, PR, Result, World, make_world, note

pytestmark = pytest.mark.medium

_CHECKS = """
## 完了条件

- [x] 通常の条件（docs/new.md、docs/old.md）

### ワークフロー完了後の確認項目

- [ ] 後で確認する
  補足

#### 確認できる時期

- release: v9.0.0 の後
"""
_BODY = note(extra=_CHECKS)
_TITLE = f"[follow-up] 題名 (#{ISSUE})"
_PARENT_MARKER = f"<!-- kaji-follow-up-parent: #{ISSUE} -->"
_MARKER = "<!-- kaji-follow-up-issue: 800 -->"


def _follow_up(**changes: Any) -> dict[str, Any]:
    return {"title": _TITLE, "body": f"{_PARENT_MARKER}\n\n人が直した本文\n", **changes}


def _prepare(world: World, body: str = _BODY) -> Path:
    """引き継ぐ項目のある親で ``finish`` の直前まで進め、起動スクリプトを返す。"""
    world.update_issue(body=body)
    assert world.call("close", "merge", ISSUE, "--manual").code == 0
    done = world.call("close", "cleanup", ISSUE, "--pr", str(PR))
    assert done.code == 0, done
    return Path(done.report["next_kaji"])


@pytest.fixture()
def world(outside_project_tmp_path: Path) -> World:
    return make_world(outside_project_tmp_path)


def _finish(world: World, launcher: Path) -> Result:
    args = ("close", "finish", ISSUE, "--pr", str(PR), "--manual")
    return world.call(*args, launcher=launcher)


def _stopped(world: World, result: Result) -> tuple[str, str]:
    """親を close せずに止まったことを確かめ、理由と続け方を返す。"""
    assert result.code == 1, result
    assert world.issue()["state"] == "OPEN"
    assert world.gh_calls("issue", "close") == []
    assert "close_result" not in result.results
    assert "state:done" not in world.issue()["labels"]
    return result.report["reason"], result.report["resume"]


def _resume(world: World, launcher: Path, resume: str) -> Result:
    """``resume`` に書かれた ``finish`` のコマンドを、そのまま実行する。"""
    match = re.search(rf"{re.escape(str(launcher))} (close finish .*?)\. If", resume)
    assert match is not None, resume
    return world.call(*match.group(1).split(" "), launcher=launcher)


def _assert_finished(world: World, result: Result, value: str) -> None:
    assert result.code == 0, result
    assert result.results["follow_up_result"] == value
    assert (world.issue()["state"], world.issue()["labels"]) == ("CLOSED", ["state:done"])


# ============================================================
# 起票
# ============================================================


def test_creates_labels_marks_and_closes(outside_project_tmp_path: Path) -> None:
    world = make_world(
        outside_project_tmp_path,
        language="ja-JP",
        files={"docs/old.md": "x\n"},
        feature_files={"docs/new.md": "x\n"},
    )
    launcher = _prepare(world)
    (world.main / "docs/old.md").unlink()  # 更新後の checkout にあるものだけを載せる
    before = world.writes()
    result = _finish(world, launcher)
    _assert_finished(world, result, "created: 731")
    follow_up = world.issue("731")
    assert follow_up["title"] == _TITLE
    assert follow_up["labels"] == ["state:needs-maintainer"]
    assert follow_up["body"].startswith(
        f"{_PARENT_MARKER}\n\n## 親 Issue\n\n- #{ISSUE} 題名\n\n"
        "## 未完了の確認項目\n\n- [ ] 後で確認する\n  補足\n\n"
        "## 確認できる時期\n\n- release: v9.0.0 の後\n\n"
        "## 参照 docs\n\n- `docs/new.md`\n\n## 証跡の記録先\n"
    )
    assert world.issue()["body"] == f"{_BODY}\n<!-- kaji-follow-up-issue: 731 -->\n"
    # 起票 → ラベル → 印付け → close → state:done
    order = ["issue create", "issue edit", "issue edit", "issue close", "issue edit"]
    assert world.writes()[len(before) :] == order
    edited = [call[2] for call in world.gh_calls("issue", "edit")]
    assert edited == ["731", ISSUE, ISSUE]
    assert "kaji close finish: follow_up_result: created: 731\n" in result.stderr


@pytest.mark.parametrize(
    ("body", "end"),
    [
        ("{}", "\n<!-- kaji-follow-up-issue: 731 -->\n"),
        ("{}\n", "<!-- kaji-follow-up-issue: 731 -->\n"),
        ("{}終わり", "\n\n<!-- kaji-follow-up-issue: 731 -->\n"),
    ],
)
def test_parent_body_changes_only_by_the_marker(world: World, body: str, end: str) -> None:
    parent = body.format(_BODY).replace("\n", "\r\n")
    launcher = _prepare(world, parent)
    _assert_finished(world, _finish(world, launcher), "created: 731")
    assert world.issue()["body"] == parent + end


def test_unknown_subheading_is_transferred_and_named(world: World) -> None:
    launcher = _prepare(world, note(extra="\n## 完了条件\n\n### ワークフロー後の確認\n\n- [ ] x\n"))
    result = _finish(world, launcher)
    value = 'created: 731 (includes items under "ワークフロー後の確認")'
    _assert_finished(world, result, value)
    assert "\n- [ ] x\n" in world.issue("731")["body"]


@pytest.mark.parametrize(
    "lines",
    [
        ["~~~md", "    ~~~", "~~~"],
        ["~~~md", "  ~~~\u3000", "~~~"],
        ["~~~md", "\u3000\u3000~~~", "~~~"],
        ["- [x] example", "  ## Example"],
    ],
    ids=[
        "indented fence in code",
        "fence before a wide space in code",
        "fence after wide spaces in code",
        "heading in a list item",
    ],
)
def test_item_after_a_nested_block_is_transferred(world: World, lines: list[str]) -> None:
    section = ["", "## Completion criteria", "", "### Post-workflow checks", "", *lines]
    launcher = _prepare(world, note(extra="\n".join([*section, "- [ ] verify deployment", ""])))
    _assert_finished(world, _finish(world, launcher), "created: 731")
    assert "\n- [ ] verify deployment\n" in world.issue("731")["body"]


@pytest.mark.parametrize("heading", ["## Completion criteria", "## Checks"])
@pytest.mark.parametrize("lines", [["    - [ ] example only"], ["<!--", "- [ ] obsolete", "-->"]])
def test_items_in_indented_code_or_a_comment_do_not_stop_the_close(
    world: World, heading: str, lines: list[str]
) -> None:
    section = ["", heading, "", "### Post-workflow checks", "", *lines, ""]
    launcher = _prepare(world, note(extra="\n".join(section)))
    _assert_finished(world, _finish(world, launcher), "none")
    assert world.gh_calls("issue", "create") == []


def test_nothing_to_transfer_does_not_look_at_the_markers(world: World) -> None:
    body = note(extra=f"\n## 完了条件\n\n### 後で\n\n- [x] 済み\n\n{_MARKER}\n{_MARKER}\n")
    launcher = _prepare(world, body)
    _assert_finished(world, _finish(world, launcher), "none")
    assert world.issue()["body"] == body
    assert world.gh_calls("issue", "create") == world.gh_calls("api") == []


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ("\n## Criterios\n\n- [ ] x\n", "has no `## Completion criteria`"),
        (f"{_CHECKS}\n{_CHECKS}", "2 headings that mean"),
        (f"{_CHECKS}- [ ] x\n", "below the heading"),
        (f"{_CHECKS}\n### 後で\n\n- a\n  ```\n  x\n```\n- [ ] x\n", "closed outside the item"),
    ],
)
def test_unreadable_parent_stops_before_any_write(world: World, extra: str, reason: str) -> None:
    launcher = _prepare(world, note(extra=extra))
    before = world.writes()
    found, resume = _stopped(world, _finish(world, launcher))
    assert reason in found
    assert world.writes() == before
    world.update_issue(body=_BODY)
    _assert_finished(world, _resume(world, launcher, resume), "created: 731")


# ============================================================
# 再利用
# ============================================================


@pytest.mark.parametrize("marked", [True, False], ids=["marker", "title"])
def test_reuses_the_follow_up_without_changing_its_body(world: World, marked: bool) -> None:
    body = f"{_BODY}\n{_MARKER}\n"
    launcher = _prepare(world, body if marked else _BODY)
    world.update_issue("800", **_follow_up())
    world.update_issue("801", title=f"{_TITLE} ")  # 完全に一致する題名だけが候補になる
    _assert_finished(world, _finish(world, launcher), "reused: 800")
    assert world.issue("800")["body"] == _follow_up()["body"]
    assert world.issue("800")["labels"] == ["state:needs-maintainer"]
    assert world.issue()["body"] == body
    assert world.gh_calls("issue", "create") == []


_UNUSABLE = [
    pytest.param({"title": "別の題名"}, "its title is not", id="title"),
    pytest.param({"body": "本文"}, "has 0 parent marker lines", id="no-parent-marker"),
    pytest.param(
        {"body": f"{_PARENT_MARKER}\n{_PARENT_MARKER}"}, "has 2 parent marker lines", id="two"
    ),
    pytest.param({"body": "<!-- kaji-follow-up-parent: #9 -->"}, "has 0 parent", id="other-parent"),
    pytest.param({"state": "CLOSED"}, "it is not open", id="closed"),
]


@pytest.mark.parametrize(("change", "reason"), _UNUSABLE)
def test_marked_follow_up_that_cannot_be_used_stops(
    world: World, change: dict[str, Any], reason: str
) -> None:
    launcher = _prepare(world, f"{_BODY}\n{_MARKER}\n")
    world.update_issue("800", **_follow_up(**change))
    before = world.writes()
    found, resume = _stopped(world, _finish(world, launcher))
    assert "#800 cannot be used" in found and reason in found
    assert world.writes() == before
    world.update_issue("800", **_follow_up(state="OPEN"))
    _assert_finished(world, _resume(world, launcher, resume), "reused: 800")


@pytest.mark.parametrize(("change", "reason"), _UNUSABLE[1:4])
def test_titled_follow_up_needs_the_parent_marker(
    world: World, change: dict[str, Any], reason: str
) -> None:
    launcher = _prepare(world)
    world.update_issue("800", **_follow_up(**change))
    before = world.writes()
    found, _ = _stopped(world, _finish(world, launcher))
    assert "#800 cannot be used" in found and reason in found
    assert world.writes() == before


def test_closed_follow_up_with_the_title_is_not_a_candidate(world: World) -> None:
    launcher = _prepare(world)
    world.update_issue("800", **_follow_up(state="CLOSED"))
    _assert_finished(world, _finish(world, launcher), "created: 731")


@pytest.mark.parametrize("case", ["two-markers", "missing-issue", "two-titles"])
def test_ambiguous_or_missing_follow_up_stops(world: World, case: str) -> None:
    second = _MARKER.replace("800", "801")
    bodies = {"two-markers": f"{_MARKER}\n{second}\n", "missing-issue": f"{_MARKER}\n"}
    launcher = _prepare(world, f"{_BODY}\n{bodies.get(case, '')}")
    if case != "missing-issue":
        world.update_issue("800", **_follow_up())
        world.update_issue("801", **_follow_up())
    before = world.writes()
    found, _ = _stopped(world, _finish(world, launcher))
    if case != "missing-issue":
        assert "#800, #801" in found
    assert world.writes() == before


def test_search_reads_every_page_and_ignores_pull_requests(world: World) -> None:
    launcher = _prepare(world)
    for number in range(790, 800):
        world.update_issue(str(number))
    world.update_issue("800", **_follow_up())
    row = {"number": 900, "title": _TITLE, "body": _PARENT_MARKER, "state": "open", "labels": []}
    world.update(page_size=3, pr_rows=[row])
    _assert_finished(world, _finish(world, launcher), "reused: 800")
    assert world.gh_calls("api")[0][1:3] == ["--paginate", "--slurp"]


# ============================================================
# 途中の失敗とやり直し
# ============================================================


@pytest.mark.parametrize(
    ("failure", "created"),
    [
        ({"fail": ["api --paginate"]}, False),
        ({"fail": ["issue create"]}, False),
        ({"fail_after": {"issue view 731": 0}}, True),  # 起票の後の取得
        ({"labels": []}, True),  # ラベル: exit 2
        ({"fail_after": {"issue edit 731": 0}}, True),  # ラベル: exit 3
        ({"fail_after": {f"issue view {ISSUE}": 1}}, True),  # 親の読み直し
        ({"fail_after": {f"issue edit {ISSUE}": 0}}, True),  # 印付け
        ({"fail_after": {f"issue view {ISSUE}": 2}}, True),  # 印付けの後の取得
        ({"drop_body_edits": True}, True),  # 印が保存されない
        ({"on_create": {ISSUE: {"body": f"{_BODY}\n人の編集\n"}}}, True),  # 途中の編集
    ],
    ids=[
        "search", "create", "view-created", "label-2", "label-3",
        "reread", "mark", "view-marked", "not-saved", "edited",
    ],
)  # fmt: skip
def test_resume_never_creates_a_second_follow_up(
    world: World, failure: dict[str, Any], created: bool
) -> None:
    launcher = _prepare(world)
    good = world.state
    world.update(**failure)
    result = _finish(world, launcher)
    reason, resume = _stopped(world, result)
    assert reason
    assert ("731" in world.state["issues"]) is created
    if "on_create" in failure:
        assert world.issue()["body"] == f"{_BODY}\n人の編集\n"  # 古い本文で上書きしない
        assert "#731" in resume and "by hand" in resume

    world.update(**{key: good[key] for key in failure})
    parent = world.issue()["body"]
    follow_up = world.issue("731")["body"] if created else None
    done = _resume(world, launcher, resume)
    _assert_finished(world, done, "reused: 731" if created else "created: 731")
    marker = "<!-- kaji-follow-up-issue: 731 -->"
    assert world.issue()["body"] == (parent if marker in parent else f"{parent}\n{marker}\n")
    assert sorted(world.state["issues"]) == [ISSUE, "731"]
    if follow_up is not None:
        assert world.issue("731")["body"] == follow_up
    assert world.issue("731")["labels"] == ["state:needs-maintainer"]


@pytest.mark.parametrize("code", [2, 3])
def test_failed_label_names_the_follow_up_and_leaves_the_parent(world: World, code: int) -> None:
    launcher = _prepare(world)
    world.update(**({"labels": []} if code == 2 else {"fail": ["issue edit"]}))
    result = _finish(world, launcher)
    reason, _ = _stopped(world, result)
    assert f"#731 failed (exit {code})" in reason
    assert result.results["follow_up_result"] == "created: 731"
    assert world.issue()["body"] == _BODY


def test_unmerged_pr_stops_before_the_transfer(world: World) -> None:
    launcher = _prepare(world)
    world.pr(state="OPEN")
    before = world.writes()
    _stopped(world, _finish(world, launcher))
    assert world.writes() == before
