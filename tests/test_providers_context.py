"""Tests for IssueContext builders + _mappings.

phase3-design.md § Small / IssueContext builder 全パターン。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kaji_harness.providers._mappings import (
    DEFAULT_BRANCH_PREFIX,
    LABEL_TO_PREFIX,
    labels_to_branch_prefix,
)
from kaji_harness.providers.context import (
    build_branch_name,
    build_design_path,
    build_worktree_dir,
    build_worktree_note_body,
    derive_slug_from_title,
    parse_pr_number,
    read_worktree_note,
    set_design_note_line,
    set_pr_note_line,
    strip_leading_note,
    validate_slug,
)

pytestmark = pytest.mark.small


class TestLabelMapping:
    def test_dict_order_is_priority(self) -> None:
        # type:feature が type:bug より先 → feat 採用
        prefix, fallback = labels_to_branch_prefix(["type:bug", "type:feature"])
        assert prefix == "feat"
        assert fallback is False

    def test_single_label(self) -> None:
        assert labels_to_branch_prefix(["type:docs"]) == ("docs", False)

    def test_no_type_label_falls_back(self) -> None:
        prefix, fallback = labels_to_branch_prefix(["priority:high"])
        assert prefix == DEFAULT_BRANCH_PREFIX
        assert fallback is True

    def test_empty_labels_falls_back(self) -> None:
        prefix, fallback = labels_to_branch_prefix([])
        assert prefix == DEFAULT_BRANCH_PREFIX
        assert fallback is True

    def test_all_known_types_present(self) -> None:
        # phase3-design.md § branch_prefix mapping の正本化 で挙げた 8 種
        assert set(LABEL_TO_PREFIX.values()) >= {
            "feat",
            "fix",
            "refactor",
            "docs",
            "test",
            "chore",
            "perf",
            "security",
        }


class TestSlug:
    def test_validate_slug_ok(self) -> None:
        validate_slug("foo-bar")
        validate_slug("a")
        validate_slug("a" * 40)

    def test_validate_slug_rejects_uppercase(self) -> None:
        with pytest.raises(ValueError):
            validate_slug("Foo")

    def test_validate_slug_rejects_leading_hyphen(self) -> None:
        with pytest.raises(ValueError):
            validate_slug("-foo")

    def test_validate_slug_rejects_too_long(self) -> None:
        with pytest.raises(ValueError):
            validate_slug("a" * 41)

    def test_derive_slug_lowercases_and_separates(self) -> None:
        assert (
            derive_slug_from_title("Add Feature: Local Provider!") == "add-feature-local-provider"
        )

    def test_derive_slug_compresses_repeats(self) -> None:
        assert derive_slug_from_title("foo --- bar") == "foo-bar"

    def test_derive_slug_trims_to_40_no_trailing_hyphen(self) -> None:
        long = "a" * 50
        assert derive_slug_from_title(long) == "a" * 40

    def test_derive_slug_empty_yields_untitled(self) -> None:
        assert derive_slug_from_title("!!!") == "untitled"
        assert derive_slug_from_title("") == "untitled"


class TestPathBuilders:
    def test_branch_name(self) -> None:
        assert build_branch_name("feat", "153") == "feat/153"
        assert build_branch_name("fix", "local-pc1-3") == "fix/local-pc1-3"

    def test_worktree_dir(self, tmp_path: Path) -> None:
        repo = tmp_path / "main"
        repo.mkdir()
        result = build_worktree_dir("feat", "153", repo)
        assert result == str(tmp_path / "kaji-feat-153")

    def test_design_path(self) -> None:
        assert build_design_path("153", "auth") == "draft/design/issue-153-auth.md"
        assert (
            build_design_path("local-pc1-3", "local-mode")
            == "draft/design/issue-local-pc1-3-local-mode.md"
        )


class TestBuildWorktreeNoteBody:
    def test_blank_line_guaranteed_between_note_and_heading(self) -> None:
        result = build_worktree_note_body(
            "## 概要\n\n本文",
            worktree="kaji-fix-200",
            branch="fix/200",
        )
        assert "> **Branch**: `fix/200`\n\n## 概要" in result
        assert "`fix/200`## 概要" not in result

    def test_full_note_block_layout(self) -> None:
        result = build_worktree_note_body(
            "## 概要",
            worktree="kaji-fix-200",
            branch="fix/200",
        )
        assert result == (
            "> [!NOTE]\n> **Worktree**: `../kaji-fix-200`\n> **Branch**: `fix/200`\n\n## 概要"
        )

    def test_leading_blank_lines_normalized_to_one(self) -> None:
        result = build_worktree_note_body(
            "\n\n\n## 概要",
            worktree="kaji-fix-200",
            branch="fix/200",
        )
        assert "> **Branch**: `fix/200`\n\n## 概要" in result
        assert "`fix/200`\n\n\n" not in result

    @pytest.mark.parametrize("body", ["", "\n\n"])
    def test_empty_body_produces_note_only(self, body: str) -> None:
        result = build_worktree_note_body(
            body,
            worktree="kaji-fix-200",
            branch="fix/200",
        )
        assert result == ("> [!NOTE]\n> **Worktree**: `../kaji-fix-200`\n> **Branch**: `fix/200`\n")

    def test_special_chars_in_body_preserved(self) -> None:
        body = "## 概要\n\n`code` と $VAR を含む `inline`\n- 行 2"
        result = build_worktree_note_body(
            body,
            worktree="kaji-fix-200",
            branch="fix/200",
        )
        assert result.endswith(body)


_NOTE = "> [!NOTE]\n> **Worktree**: `../kaji-fix-713`\n> **Branch**: `fix/713`\n"
_PR_LINE = "> **PR**: gh:715"


class TestParsePrNumber:
    """``--pr`` の表記（Issue #713）。"""

    @pytest.mark.parametrize(
        "raw", ["715", "gh:715", "#715", "https://github.com/apokamo/kaji/pull/715"]
    )
    def test_accepts_known_notations(self, raw: str) -> None:
        assert parse_pr_number(raw) == "715"

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "0",
            "gh:0",
            "0715",
            "７１５",
            "gh:７１５",
            "7１5",
            "-1",
            "715\n",
            " 715",
            "gh:#715",
            "https://github.com/apokamo/kaji/issues/715",
            "https://github.com/apokamo/kaji/pull/715/files",
            "https://example.com/apokamo/kaji/pull/715",
        ],
    )
    def test_rejects_everything_else(self, raw: str) -> None:
        with pytest.raises(ValueError, match="invalid PR"):
            parse_pr_number(raw)


class TestSetPrNoteLine:
    """``set_pr_note_line`` は PR の行だけを変える（Issue #713）。"""

    def test_adds_line_after_branch(self) -> None:
        update = set_pr_note_line(_NOTE + "\n## 概要\n", "715")
        assert update.result == "added"
        assert update.body == _NOTE + _PR_LINE + "\n\n## 概要\n"

    def test_adds_line_between_branch_and_later_note_lines(self) -> None:
        update = set_pr_note_line(_NOTE + "> memo\n\nbody", "715")
        assert update.body == _NOTE + _PR_LINE + "\n> memo\n\nbody"

    def test_adds_line_at_note_end_without_branch(self) -> None:
        note = "> [!NOTE]\n> **Worktree**: `../kaji-fix-713`\n> memo\n"
        update = set_pr_note_line(note + "\nbody", "715")
        assert update.body == note + _PR_LINE + "\n\nbody"

    @pytest.mark.parametrize(
        "body",
        [
            _NOTE,
            _NOTE.rstrip("\n"),
            "\n\n" + _NOTE + "\n\n\nbody",
            _NOTE + "\nbody without a trailing newline",
            _NOTE + "\nbody\n\n\n",
            (_NOTE + "\n## 概要\n\n本文\n").replace("\n", "\r\n"),
            _NOTE.replace("\n", "\r\n").removesuffix("\r\n"),
            _NOTE + "\nLF\r\nCRLF\nLF\n",
            _NOTE + "\nline\u2028separator\u0085next\x0cform\x0bfeed\n",
            _NOTE + "\n絵文字 👩‍💻🇯🇵 と 𠮟る\n",
            _NOTE + "\n<details>\n\n" + _NOTE + "> **PR**: #456\n\n</details>\n\n## 完了条件\n",
        ],
    )
    def test_removing_the_added_line_restores_the_body(self, body: str) -> None:
        update = set_pr_note_line(body, "715")
        assert update.result == "added"
        newline = "\r\n" if "NOTE]\r\n" in body else "\n"
        # 既存の行の直後に「改行 + PR の行」が入る。
        assert update.body.count(_PR_LINE) == 1
        assert update.body.replace(newline + _PR_LINE, "", 1) == body
        assert update.body.startswith(body[: body.index("`fix/713`")] + "`fix/713`" + newline)

    @pytest.mark.parametrize(
        "value",
        ["gh:715", "`gh:715`", "#715", "https://github.com/o/r/pull/715", "gh:715  ", "gh:715\r"],
    )
    def test_same_number_is_unchanged(self, value: str) -> None:
        body = _NOTE + f"> **PR**: {value}\n\nbody"
        update = set_pr_note_line(body, "715")
        assert (update.result, update.body) == ("unchanged", body)

    @pytest.mark.parametrize("value", ["gh:71", "#7150", "", " TBD", " [#715](https://x)"])
    @pytest.mark.parametrize("eol", ["\n", "\r\n"])
    def test_other_or_unreadable_number_replaces_only_that_line(self, value: str, eol: str) -> None:
        head = _NOTE.replace("\n", eol)
        tail = f"{eol}> memo{eol}{eol}body{eol}"
        update = set_pr_note_line(f"{head}> **PR**:{value}{tail}", "715")
        assert update.result == "updated"
        assert update.body == f"{head}{_PR_LINE}{tail}"

    def test_replaces_line_at_end_of_body(self) -> None:
        update = set_pr_note_line(_NOTE + "> **PR**: gh:1", "715")
        assert update.body == _NOTE + _PR_LINE

    def test_several_pr_lines_are_rejected(self) -> None:
        with pytest.raises(ValueError, match="2 PR lines"):
            set_pr_note_line(_NOTE + "> **PR**: gh:715\n> **PR**: gh:716\n", "715")

    @pytest.mark.parametrize(
        "body",
        [
            "## 概要\n\n本文\n",
            "\n\n## 概要",
            "> quote\n\n本文",
            "> [!NOTE]\n> 別の NOTE\n\n本文\n",
            "> [!WARNING]\n> **Branch**: `x`\n",
            "## 設計書\n\n" + _NOTE + "> **PR**: #456\n",
            "```markdown\n" + _NOTE + "```\n",
        ],
    )
    def test_without_kaji_note_a_note_is_prepended(self, body: str) -> None:
        update = set_pr_note_line(body, "715")
        assert update.result == "added"
        assert update.body == f"> [!NOTE]\n{_PR_LINE}\n\n{body}"

    def test_prepended_note_follows_crlf(self) -> None:
        update = set_pr_note_line("## 概要\r\n本文\n", "715")
        assert update.body == f"> [!NOTE]\r\n{_PR_LINE}\r\n\r\n## 概要\r\n本文\n"

    def test_empty_body_gets_only_the_note(self) -> None:
        assert set_pr_note_line("", "715").body == f"> [!NOTE]\n{_PR_LINE}\n"

    @pytest.mark.parametrize("body", ["", "本文", _NOTE, _NOTE.rstrip("\n"), "\r\n" + _NOTE])
    def test_second_run_is_unchanged(self, body: str) -> None:
        first = set_pr_note_line(body, "715")
        second = set_pr_note_line(first.body, "715")
        assert (second.result, second.body) == ("unchanged", first.body)


_DESIGN_LINE = "> **Design**: `draft/design/issue-713-a.md`"
_DESIGNS = ["draft/design/issue-713-a.md"]


@pytest.mark.small
class TestSetDesignNoteLine:
    """``set_design_note_line`` は設計書の行だけを変える（Issue #800）。"""

    @pytest.mark.parametrize("newline", ["\n", "\r\n"])
    def test_added_below_the_branch_line(self, newline: str) -> None:
        body = (_NOTE + _PR_LINE + "\n\n## 概要\n").replace("\n", newline)
        expected = (_NOTE + _DESIGN_LINE + "\n" + _PR_LINE + "\n\n## 概要\n").replace("\n", newline)
        assert set_design_note_line(body, _DESIGNS) == expected
        assert set_design_note_line(expected, _DESIGNS) == expected

    def test_replaced(self) -> None:
        body = _NOTE + "> **Design**: `old.md`\r\n" + _PR_LINE + "\n\nbody"
        expected = _NOTE + _DESIGN_LINE + "\r\n" + _PR_LINE + "\n\nbody"
        assert set_design_note_line(body, _DESIGNS) == expected

    def test_several_documents_are_on_one_line(self) -> None:
        body = set_design_note_line(_NOTE, ["d/issue-713-a.md", "d/issue-713-b.md"])
        assert body == _NOTE + "> **Design**: `d/issue-713-a.md`, `d/issue-713-b.md`\n"

    def test_several_design_lines_are_rejected(self) -> None:
        with pytest.raises(ValueError, match="2 Design lines"):
            set_design_note_line(_NOTE + f"{_DESIGN_LINE}\n{_DESIGN_LINE}\n", _DESIGNS)

    def test_other_note_lines_are_read_and_set_as_before(self) -> None:
        body = set_design_note_line(_NOTE + "\nbody", _DESIGNS)
        with_pr = set_pr_note_line(body, "715")
        assert with_pr.result == "added"
        assert with_pr.body == _NOTE + f"{_PR_LINE}\n{_DESIGN_LINE}\n\nbody"
        note = read_worktree_note(with_pr.body, "713")
        assert (note.worktree, note.branch, note.pr_number) == ("kaji-fix-713", "fix/713", 715)


@pytest.mark.small
@pytest.mark.parametrize(
    ("body", "rest"),
    [
        (_NOTE + "\nbody\n", "\nbody\n"),
        ("\n" + _NOTE + "body", "body"),
        (_NOTE.rstrip("\n"), ""),
        ("body\n" + _NOTE, "body\n" + _NOTE),
        ("", ""),
    ],
)
def test_strip_leading_note(body: str, rest: str) -> None:
    assert strip_leading_note(body) == rest
